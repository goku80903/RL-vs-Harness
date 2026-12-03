"""One-shot, detached SWE-bench test handoff for the December 2 poster."""
import json
import os
import random
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Timer

import modal
from modal_rl.app import image, mount_project, volume
if modal.is_local():
    from modal_rl.experiment import REVISION, splits
else:
    # The image mounts the dataset beside /opt/project/modal_rl/experiment.py.
    from experiment import REVISION, splits

app = modal.App("cmu-swebench-poster-test")
runtime = mount_project(image)
volumes = {"/runs": volume}
root = Path("/runs/django-native-20261130")
folder = root / "poster-test-v1"
noon = datetime(2026, 12, 2, 17, tzinfo=timezone.utc).timestamp()
stages = (("start", "joint"), ("skills",), ("prompt",), ("memory",))
# Eight concurrent H200s. Per worker: GPU 4.99/h, 8 CPUs and 64 GiB ~0.89/h,
# up to eight 1-CPU/4-GiB sandboxes ~1.91/h. Reserve $9/h per slot.
wave_rate = 72


def read(path):
    return json.loads(path.read_text())


def persist(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(data, indent=2))
    temp.replace(path)
    volume.commit()


def final_checkpoint(state):
    if state["completed"] == 40 and state.get("validated_batch") == 40:
        return state["latest"]
    return None


def budget_seconds(project_estimate, now, *, deadline=noon):
    # Hold $15 for control-plane, storage, retries of preempted containers,
    # straggling sandboxes and billing lag. All eight slots share one cutoff.
    seconds = (500 - 15 - project_estimate) * 3600 / wave_rate
    if deadline is not None:
        seconds = min(seconds, deadline - now - 60)
    return max(0, seconds)


def jobs(harnesses):
    count = 4 // len(harnesses)
    return [(model, harness, index, count) for model in ("base", "rl")
            for harness in harnesses for index in range(count)]


def grade_panel(directory, panel, subset):
    grades = {}
    for i, issue in enumerate(panel):
        if issue in subset:
            e = read(directory / (issue + ".json"))
            if e["id"] != issue or e["seed"] != 33000+i or e["reward"] not in (0, 1):
                raise ValueError(f"Invalid result for {issue}")
            grades[issue] = e["reward"]
    return grades


def results_dir(checkpoint, model, harness, smoke):
    tag = "poster-test-smoke-v1" if smoke else "poster-test-v1-" + checkpoint
    return root / "eval" / tag / model / harness


@app.function(image=runtime, gpu="H200", cpu=(8, 8), memory=(65536, 65536),
              volumes=volumes, max_containers=8, single_use_containers=True, timeout=3*3600, retries=0)
def shard(checkpoint, job, stop_at, smoke=False):
    from worker import base_model, score
    volume.reload()
    model, harness, index, count = job
    state = read(root / "state.json")
    if not smoke and final_checkpoint(state) != checkpoint:
        raise ValueError("Final checkpoint has not passed validation")
    panel = sorted(splits()["val" if smoke else "test"])
    ids = [panel[1]] if smoke else panel[index::count]
    seconds = stop_at - time.time()
    if seconds < 5:
        raise TimeoutError("Shard budget or deadline reached")
    # Each input gets its own container. Enforce the absolute cutoff even if a
    # sandbox API call or vLLM stalls; sandbox TTLs inherit the same cutoff.
    os.environ["EVAL_STOP_AT"] = str(stop_at)
    guard = Timer(seconds, os._exit, args=(70,))
    guard.daemon = True
    guard.start()
    try:
        dest = results_dir(checkpoint, model, harness, smoke)
        tag = str(dest.parent.relative_to(root / "eval"))
        score(root, base_model() if model == "base" else root / checkpoint,
              "val" if smoke else "test", harness, ids, tag, volume.commit, panel_ids=panel)
        grades = grade_panel(dest, panel, set(ids))
        if not smoke and harness in ("skills", "prompt", "memory"):
            persist(folder/"ablation-timing"/checkpoint/harness/f"{model}-{index}.json",
                    {"finished":time.time(), "count":count, "stop":stop_at})
        return grades
    finally:
        guard.cancel()


def paired_change(per_issue):
    rng = random.Random(768)
    n = len(per_issue)
    boot = sorted(100 * statistics.mean(rng.choices(per_issue, k=n)) for _ in range(4000))
    return {"points": 100 * statistics.mean(per_issue), "ci95": [boot[99], boot[3899]]}


def summarize(checkpoint, best, panel, harnesses):
    grades = {}
    for model in ("base", "rl"):
        for h in harnesses:
            dest = results_dir(checkpoint, model, h, False)
            grades[model+"/"+h] = grade_panel(dest, panel, set(panel))
    interactions = {}
    for h in harnesses:
        if h != "start":
            interactions[h] = paired_change([
                (grades["rl/"+h][i] - grades["rl/start"][i])
                - (grades["base/"+h][i] - grades["base/start"][i]) for i in panel])
    return {"checkpoint": checkpoint, "validation_best": best, "base_revision": REVISION,
            "split": "test", "ids": panel, "wins": {k:sum(v.values()) for k,v in grades.items()},
            "paired_interaction": interactions, "by_id": grades}


def project_estimate():
    # 03:00 ET billing was $246.08; $265 includes the unbilled gap to
    # the 03:07 ledger snapshot and smoke. Count subsequent training at its
    # conservative reserved rates. Prefer a larger live billing estimate.
    training = read(root / "parallel-budget.json")["estimated_usd"]
    estimate = 265 + max(0, training - 194.93)
    try:
        rows = modal.Workspace.from_context().billing.report(
            start=datetime(2026,11,30,tzinfo=timezone.utc), resolution="h")
        billed = sum(float(r.cost) for r in rows if r.description.startswith("cmu-swebench"))
        return max(estimate, billed + 24)
    except modal.exception.Error as exc:
        print("Using the anchored training ledger", type(exc).__name__, flush=True)
        return estimate


def run_wave(checkpoint, harnesses, wave, save, *, worker=None):
    worker = shard if worker is None else worker
    # Record a launch intent before submitting. A restart resumes known call IDs.
    # An unacknowledged launch is never blindly duplicated.
    for job in jobs(harnesses):
        key = "/".join(map(str, job))
        if key in wave["done"]:
            continue
        entry = wave["calls"].get(key)
        if entry is not None:
            if "id" not in entry:
                return False
            continue
        if time.time() >= wave["stop"]:
            return False
        entry = {"attempt":1}
        wave["calls"][key] = entry
        save()
        entry["id"] = worker.spawn(checkpoint, job, wave["stop"]).object_id
        save()
    for key, entry in list(wave["calls"].items()):
        if key in wave["done"]:
            continue
        while time.time() < wave["stop"]:
            try:
                modal.FunctionCall.from_id(entry["id"]).get(timeout=min(45, wave["stop"]-time.time()))
            except TimeoutError:
                continue
            except Exception:
                if entry["attempt"] >= 2 or time.time()+180 >= wave["stop"]:
                    return False
                model,h,i,n = key.split("/")
                entry.update(attempt=2)
                del entry["id"]
                save()
                entry["id"] = worker.spawn(checkpoint,(model,h,int(i),int(n)),wave["stop"]).object_id
                save()
                continue
            wave["done"].append(key)
            save()
            break
    return len(wave["done"]) == 8


@app.function(image=runtime, volumes=volumes, cpu=0.25, memory=512,
              timeout=12*3600, max_containers=1, retries=0)
def handoff(preflight=False):
    volume.reload()
    panel = sorted(splits()["test"])
    val = sorted(splits()["val"])
    assert len(panel)==100 and len(val)==40 and not set(panel)&set(val)
    if preflight:
        return {"issues":len(panel), "jobs_per_wave":len(jobs(stages[0])),
                "estimated_project_usd":project_estimate(),
                "ready":bool(final_checkpoint(read(root/"state.json")))}
    while time.time() < noon:
        volume.reload()
        state = read(root/"state.json")
        checkpoint = final_checkpoint(state)
        if checkpoint and "phase" not in read(root/"parallel-budget.json"):
            break
        time.sleep(min(45,max(0,noon-time.time())))
    else:
        return "Deadline reached before validation"
    grade_panel(root/"eval"/f"val-40-{checkpoint}"/"start",val,set(val))
    if not (root/checkpoint/"model.safetensors").is_file():
        raise ValueError("Missing final model")
    ledger = folder/"schedule.json"
    budget = read(ledger) if ledger.exists() else {
        "checkpoint":checkpoint, "admitted":time.time(), "waves":{},
        "project_at_start":project_estimate()}
    if budget["checkpoint"] != checkpoint:
        raise ValueError("Evaluation manifest checkpoint changed")
    save = lambda: persist(ledger,budget)
    save()
    complete = []
    for harnesses in stages:
        name = "-".join(harnesses)
        waves = budget["waves"]
        if name not in waves:
            now = time.time()
            estimate = budget["project_at_start"] + wave_rate * (now-budget["admitted"])/3600
            remaining = budget_seconds(estimate,now)
            # Observed 40 validation episodes/hour; 50 or 25 issues per slot.
            needed = (75 if len(harnesses)==2 else 38)*60
            if remaining < needed:
                budget["status"] = "Insufficient budget or time for "+name
                save()
                return budget["status"]
            waves[name] = {"stop": now+min(remaining,needed*1.55), "done":[], "calls":{}}
            save()
        wave = waves[name]
        if not run_wave(checkpoint,harnesses,wave,save):
            budget["status"] = "Incomplete "+name+"; saved individual grades"
            save()
            return budget["status"]
        complete.extend(harnesses)
        volume.reload()
        persist(folder/"results.json",summarize(checkpoint,state["best"],panel,complete))
    budget["status"] = "Complete"
    save()
    return budget["status"]
