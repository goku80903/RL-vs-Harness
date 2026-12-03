"""Finish the matched component ablations under the extended project budget."""

import time

import modal

from modal_rl import evaluation_handoff as ev

app = modal.App("cmu-swebench-remaining-ablations")
worker_usd_per_hour = ev.wave_rate / 8
# Covers billing lag, shutdown, and sandbox cleanup after an interrupted worker.
budget_buffer = 40
max_attempts = 3


def previous_spend(legacy, now):
    """Conservatively charge unfinished legacy waves up to their old allowance."""
    return legacy["cost_anchor"] + sum(
        wave["reserved_usd"] if "reserved_usd" in wave else
        ev.wave_rate * max(0, min(now, wave["stop"]) - wave["started"]) / 3600
        for wave in legacy["waves"].values()
    )


def projected_spend(journal, now):
    return journal["cost_anchor"] + worker_usd_per_hour * sum(
        max(0, attempt.get("finished", now) - attempt["started"]) + 60
        for history in journal["jobs"].values() for attempt in history
    ) / 3600


def job_key(job):
    return "/".join(map(str, job))


def saved_shard(checkpoint, panel, job):
    model, harness, index, count = job
    try:
        return ev.grade_panel(ev.results_dir(checkpoint, model, harness, False),
                              panel, set(panel[index::count]))
    except FileNotFoundError:
        return None


@app.function(image=ev.runtime, gpu="H200", cpu=(8, 8), memory=(65536, 65536),
              volumes=ev.volumes, max_containers=8, single_use_containers=True,
              timeout=3*3600, retries=0)
def evaluate(checkpoint, job):
    from worker import base_model, score

    ev.volume.reload()
    if ev.final_checkpoint(ev.read(ev.root/"state.json")) != checkpoint:
        raise ValueError("Checkpoint differs from the completed core comparison")
    model, harness, index, count = job
    panel = sorted(ev.splits()["test"])
    dest = ev.results_dir(checkpoint, model, harness, False)
    tag = str(dest.parent.relative_to(ev.root/"eval"))
    score(ev.root, base_model() if model == "base" else ev.root/checkpoint,
          "test", harness, panel[index::count], tag, ev.volume.commit, panel_ids=panel)
    grades = saved_shard(checkpoint, panel, job)
    if grades is None:
        raise RuntimeError("Shard returned without all grades")
    return grades


def run_group(checkpoint, panel, group, journal, save):
    work = ev.jobs(group)
    limit = journal["project_cap"] - budget_buffer
    while True:
        ev.volume.reload()
        running = []
        ready = []
        failures = []
        for job in work:
            key = job_key(job)
            history = journal["jobs"].setdefault(key, [])
            latest = history[-1] if history else None
            if latest is not None and "finished" not in latest:
                if "id" not in latest:
                    raise RuntimeError(f"Reconcile unacknowledged launch for {key}")
                call = modal.FunctionCall.from_id(latest["id"])
                try:
                    call.get(timeout=0)
                except TimeoutError:
                    running.append((call, latest))
                    continue
                except Exception as error:
                    latest["error"] = repr(error)
                latest["finished"] = time.time()
                ev.volume.reload()
                save()
            if saved_shard(checkpoint, panel, job) is None:
                if len(history) >= max_attempts:
                    failures.append(key)
                else:
                    ready.append((job, history))
        if not (running or ready or failures):
            return None
        if projected_spend(journal, time.time()) >= limit:
            for call, attempt in running:
                call.cancel(terminate_containers=True)
                attempt["finished"] = time.time()
                attempt["error"] = "Project budget reserve reached"
            save()
            return "Stopped at project spending limit"
        for job, history in ready:
            if projected_spend(journal, time.time()) >= limit:
                break
            attempt = {"started": time.time()}
            history.append(attempt)
            save()
            attempt["id"] = evaluate.spawn(checkpoint, job).object_id
            save()
        if failures and not (running or ready):
            return "Retries exhausted for " + ", ".join(failures)
        time.sleep(30)


@app.function(image=ev.runtime, cpu=0.25, memory=512, volumes=ev.volumes,
              timeout=8*3600, max_containers=1)
def finish(previous_call, project_cap):
    # The already-running shards have their own deployed configuration.
    # Let those finish or stop before any new worker writes into their folders.
    print(f"Waiting for the previous coordinator before using the ${project_cap:g} cap", flush=True)
    old = modal.FunctionCall.from_id(previous_call)
    while True:
        try:
            old.get(timeout=45)
            break
        except TimeoutError:
            continue
        except Exception as error:
            print("Previous coordinator ended:", repr(error), flush=True)
            break
    old_worker = modal.Function.from_name("cmu-swebench-poster-test", "shard")
    while True:
        stats = old_worker.get_current_stats()
        if not (stats.backlog or stats.num_running_inputs):
            break
        time.sleep(15)

    ev.volume.reload()
    state = ev.read(ev.root/"state.json")
    checkpoint = ev.final_checkpoint(state)
    panel = sorted(ev.splits()["test"])
    legacy = ev.read(ev.folder/"ablation-schedule.json")
    out = ev.folder/"results.json"
    results = ev.read(out)
    if not checkpoint or legacy["checkpoint"] != checkpoint or results["checkpoint"] != checkpoint:
        raise ValueError("Ablation checkpoint differs from the completed core comparison")
    if results["ids"] != panel:
        raise ValueError("Ablation test panel differs from the completed core comparison")
    manifest = ev.folder/"extended-ablation-schedule.json"
    journal = ev.read(manifest) if manifest.exists() else {
        "checkpoint": checkpoint, "project_cap": project_cap, "jobs": {},
        "cost_anchor": max(previous_spend(legacy, time.time()), ev.project_estimate()),
    }
    if journal["checkpoint"] != checkpoint or journal["project_cap"] != project_cap:
        raise ValueError("Ablation schedule already exists with different settings")

    def save():
        ev.persist(manifest, journal)

    print(f"Accounted prior spend: ${journal['cost_anchor']:.2f}", flush=True)
    arms = list(ev.stages[0])
    for group in ev.stages[1:]:
        name = group[0]
        if all(f"{model}/{name}" in results["wins"] for model in ("base", "rl")):
            arms.extend(group)
            continue
        journal["status"] = "Running " + name
        print(journal["status"], flush=True)
        save()
        reason = run_group(checkpoint, panel, group, journal, save)
        if reason:
            journal["status"] = reason + " during " + name
            save()
            return journal["status"]
        arms.extend(group)
        ev.volume.reload()
        results = ev.summarize(checkpoint, state["best"], panel, arms)
        ev.persist(out, results)
    journal["status"] = "Complete"
    save()
    return journal["status"]
