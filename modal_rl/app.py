"""Modal CLI entry points, from the repository root: modal run modal_rl/app.py --help."""

import json
import random
import re
import sys
import time
from pathlib import Path

import modal

app = modal.App("cmu-swebench-full-grpo")
volume = modal.Volume.from_name("cmu-swebench-full-grpo", create_if_missing=True)
root = Path(__file__).resolve().parents[1]
remote = "/opt/project"
mount = "/runs"
image = (modal.Image.debian_slim(python_version="3.12")
         .apt_install("git", "build-essential", "libgomp1", "libgl1", "ffmpeg")
         .uv_pip_install("vllm==0.20.2", "transformers==5.5.4", "sail==0.20.0",
                         "modal==1.5.5", "python-dotenv", "pyyaml")
         .env({"HF_HOME": "/runs/hf", "PYTHONPATH": "/opt/project:/opt/project/modal_rl",
               "PYTHONUNBUFFERED": "1", "TOKENIZERS_PARALLELISM": "false"}))
def mount_project(image):
    if not modal.is_local():
        return image
    for directory in ["harness", "modal_rl", "harness_opt/configs/a1_react"]:
        image = image.add_local_dir(root / directory, f"{remote}/{directory}",
                                    ignore=["**/__pycache__/**", "**/*.pyc"])
    for split in ("train", "test"):
        path = f"data/swebench_{split}.jsonl"
        image = image.add_local_file(root / path, f"{remote}/{path}")
    image = image.add_local_file(root / "data/swebench_split.json",
                                f"{remote}/data/swebench_split.json")
    for path in ("all/harnesses/round_08", "skills/harnesses/round_08",
                 "prompt/harnesses/round_01", "memory/harnesses/round_07", "combined"):
        part = f"harness_opt/results/run2/{path}"
        image = image.add_local_dir(root / part, f"{remote}/{part}")
    val = "harness_opt/results/run2/all/val_ids.json"
    image = image.add_local_file(root / val, f"{remote}/{val}")
    return image


@app.function(image=mount_project(image), cpu=(1, 1), memory=(4096, 4096), timeout=1800, retries=0)
def check_patch_transfer():
    from experiment import splits
    from rollout import grade

    payload = "x" * 140000
    patch = ("diff --git a/transport-fixture.txt b/transport-fixture.txt\n"
             "new file mode 100644\n--- /dev/null\n+++ b/transport-fixture.txt\n"
             "@@ -0,0 +1 @@\n+" + payload + "\n")
    report = grade(splits()["val"]["django__django-11583"], patch)
    if not report.patch_applied or report.error or not report.fail_to_pass or report.resolved:
        raise RuntimeError(f"Large-patch grading check failed: {report.error}")
    return {"patch_bytes": len(patch), "tests": len(report.results), "resolved": report.resolved}


@app.function(image=mount_project(image), cpu=(1, 1), memory=(4096, 4096), timeout=1800, retries=0)
def check_testbeds():
    from concurrent.futures import ThreadPoolExecutor
    from experiment import splits, train_batches
    from rollout import grade, testbed

    data = splits()
    records = [data["val"][i] for i in sorted(data["val"])[:4]]
    records += [data["train"][i] for i in train_batches()[0]]

    def check(record):
        with testbed(record) as env:
            result = env.execute("python --version")
            return {"id": record["id"], "python": result["output"].strip()}

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(check, records))
    record = data["val"]["django__django-11583"]
    report = grade(record, None)
    if report.error or not report.fail_to_pass:
        raise RuntimeError(f"Baseline grading failed: {report.error}")
    return {"testbeds": results, "grader_tests": len(report.results),
            "baseline_resolved": report.resolved}


@app.function(image=mount_project(image), gpu="H200", cpu=(8, 8), memory=(65536, 65536),
              volumes={mount: volume}, max_containers=1, retries=0, timeout=6 * 3600,
              scaledown_window=2)
def run_phase(run_name: str, phase: str, finish_by: float = 0):
    from worker import base_model, save_json, score, train
    from experiment import HARNESSES, splits

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_name):
        raise ValueError("Invalid run name")
    # This function is the sole writer, with one container and one input at a time.
    started = time.monotonic()
    ledger = Path(mount) / "allocated-hours.json"
    budget_reserved = False
    retry_file = None
    try:
        volume.reload()
        used = json.loads(ledger.read_text()) if ledger.exists() else 0
        # Reserve the hard timeout before work. A killed process keeps its reservation.
        if finish_by and time.time() >= finish_by:
            return {"stopped": "poster deadline reached"}
        if used + 6 > 36:
            return {"stopped": "remaining allocation below six-hour reservation"}
        save_json(ledger, used + 6)
        volume.commit()
        budget_reserved = True
        target = Path(mount) / run_name
        target.mkdir(exist_ok=True)
        data = splits()
        if phase == "poster":
            if not finish_by:
                raise ValueError("Supply the absolute poster deadline")
            progress = target / "state.json"
            state = json.loads(progress.read_text()) if progress.exists() else {"completed": 0}
            panel = random.Random(768).sample(sorted(data["val"]), 12)
            summary_file = target / "poster-validation.json"
            summary = json.loads(summary_file.read_text()) if summary_file.exists() else {
                "split": "validation", "ids": panel, "results": {}}
            arms = [(weights, h) for h in ("start", "joint") for weights in ("base", "first_update")]
            next_arm = next(((w, h) for w, h in arms if f"{w}/{h}" not in summary["results"]), None)
            stage = f"batch-{state['completed'] + 1}"
            if state.get("first_update") and next_arm:
                stage = "-".join(next_arm)
            retry_file = target / f"retry-{stage}.json"
            if state.get("first_update") and next_arm:
                weights, h = next_arm
                checkpoint = state["first_update"] if weights == "first_update" else None
                tag = f"poster-{checkpoint or 'base'}"
                model = target / checkpoint if checkpoint else base_model()
                result = score(target, model, "val", h, panel, tag, volume.commit)
                folder = target / "eval" / tag / h
                result["by_id"] = {i: json.loads((folder / f"{i}.json").read_text())["reward"]
                                   for i in panel}
                result["checkpoint"] = checkpoint or state["revision"]
                summary["results"][f"{weights}/{h}"] = result
                save_json(summary_file, summary)
                volume.commit()
            elif state["completed"] < 40:
                state = train(target, volume.commit, state["completed"] + 1,
                              deadline=time.monotonic() + max(0, finish_by - time.time()))
            else:
                return state
        elif phase in ("train", "pilot"):
            # Paired base-model reference under this Modal agent and decoding stack.
            score(target, base_model(), "val", "start", sorted(data["val"])[:4],
                  "step-zero-smoke", volume.commit)
            return train(target, volume.commit, 1 if phase == "pilot" else 40,
                         deadline=started + 5 * 3600)
        elif phase.startswith("base-"):
            condition = phase.removeprefix("base-")
            return score(target, base_model(), "test", condition, sorted(data["test"]),
                         "base-test", volume.commit)
        else:
            if phase not in HARNESSES:
                raise ValueError("Unknown checkpoint evaluation condition")
            state = json.loads((target / "state.json").read_text())
            if state["completed"] != 40 or not state["best"]:
                raise ValueError("Finish training and validation before evaluating the test set")
            return score(target, target / state["best"], "test", phase, sorted(data["test"]),
                         "selected-test", volume.commit)
    except Exception as exc:
        if retry_file is None or retry_file.exists() or time.time() >= finish_by:
            raise
        save_json(retry_file, {"error": str(exc), "time": time.time()})
        volume.commit()
        retry = run_phase.spawn(run_name, phase, finish_by)
        print(f"Scheduled one recovery attempt for {stage}: {retry.object_id}", flush=True)
        raise
    finally:
        if budget_reserved:
            save_json(ledger, used + (time.monotonic() - started) / 3600)
            volume.commit()
    if time.time() < finish_by and (state["completed"] < 40 or len(summary["results"]) < 4):
        successor = run_phase.spawn(run_name, phase, finish_by)
        print(f"Submitted next segment {successor.object_id}", flush=True)
    return state


@app.local_entrypoint()
def main(phase: str = "train", run_name: str = "django-qwen35-4b"):
    sys.path.insert(0, str(root / "modal_rl"))
    from experiment import HARNESSES, splits
    choices = {"train", "pilot", *HARNESSES, *("base-" + h for h in HARNESSES)}
    if phase not in choices:
        raise ValueError(f"Choose a phase from {sorted(choices)}")
    splits()
    call = run_phase.spawn(run_name, phase)
    print(f"Submitted {phase} for {run_name}. Function call ID: {call.object_id}")
