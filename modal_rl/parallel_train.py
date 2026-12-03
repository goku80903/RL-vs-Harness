"""Detached pipeline with one rollout GPU and four optimizer GPUs, billed by phase."""
import json
import os
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import modal

from modal_rl.app import image, mount_project, volume

app = modal.App("cmu-swebench-parallel-h200")
gpu_image = mount_project(image)
root = Path("/runs/django-native-20261130")
volumes = {"/runs": volume}
phase_seconds = 90 * 60
# Conservative hourly totals including CPU, RAM and up to 16 concurrent sandboxes.
rates = {"sample": 12, "optimize": 24, "validate": 12}
allowance = 340


def read(path):
    return json.loads(path.read_text())


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(path)


@app.function(image=gpu_image, gpu="H200", cpu=(8, 8), memory=(65536, 65536),
              volumes=volumes, timeout=phase_seconds, retries=0, max_containers=1, scaledown_window=2)
def sample(step, parent):
    from experiment import HARNESSES, splits, train_batches
    from worker import collect

    volume.reload()
    os.environ["ROLLOUT_WORKERS"] = "16"
    cache = root / "rollouts" / f"batch-{step:02d}-{parent}"
    records = splits()["train"]
    collect([records[i] for i in train_batches()[step-1]], HARNESSES["start"], 4, 768 + step-1,
            cache, volume.commit, root / parent)
    return step


@app.function(image=gpu_image, gpu="H200:4", cpu=(24, 24), memory=(163840, 163840),
              volumes=volumes, timeout=phase_seconds, retries=0, max_containers=1, scaledown_window=2)
def optimize(step, parent, deadline):
    volume.reload()
    state = read(root / "state.json")
    if state["completed"] >= step and (root / f"batch-{step:02d}.json").exists():
        return state
    if state["completed"] != step-1 or state["latest"] != parent:
        raise ValueError("Checkpoint changed before optimization")
    name = f"step-{step:02d}-{uuid.uuid4().hex[:8]}"
    metrics = root / f"batch-{step:02d}.json"
    subprocess.run([sys.executable, "-m", "torch.distributed.run", "--standalone", "--nproc-per-node=4",
                    "/opt/project/modal_rl/parallel_update.py", str(root), str(step), parent,
                    str(root / name), str(metrics)], check=True,
                   timeout=max(1, min(phase_seconds-90, deadline-time.time())),
                   env={**os.environ, "OMP_NUM_THREADS": "4"})
    result = read(metrics)["metrics"]
    if result["updated"]:
        if not all((root / name / f).is_file() for f in ["model.safetensors", "optimizer.pt"]):
            raise RuntimeError("Incomplete model or optimizer checkpoint")
        state["latest"] = name
    state["completed"] = step
    volume.commit()
    save(root / "state.json", state)
    volume.commit()
    if parent not in {state["latest"], state.get("best"), state.get("first_update"), state.get("poster_checkpoint")}:
        shutil.rmtree(root / parent)
        volume.commit()
    print(f"Committed four-GPU batch {step}: {result}", flush=True)
    return state


@app.function(image=gpu_image, gpu="H200", cpu=(8, 8), memory=(65536, 65536),
              volumes=volumes, timeout=phase_seconds, retries=0, max_containers=1, scaledown_window=2)
def validate(step, parent):
    from experiment import splits
    from worker import score
    volume.reload()
    result = score(root, root / parent, "val", "start", sorted(splits()["val"]), f"val-{step}-{parent}", volume.commit)
    state = read(root / "state.json")
    assert state["completed"] == step and state["latest"] == parent
    if result["resolved"] > state["best_val"]:
        state.update(best=parent, best_val=result["resolved"])
    state["validated_batch"] = step
    save(root / "state.json", state)
    volume.commit()
    return result


@app.function(cpu=(0.25, 0.25), memory=(512, 512), volumes=volumes, timeout=23*3600, retries=0,
              max_containers=1, scaledown_window=2)
def run(deadline):
    old = modal.Function.from_name("cmu-swebench-full-grpo", "run_phase").get_current_stats()
    if old.num_running_inputs or old.backlog:
        raise RuntimeError("Original trainer still active")
    volume.reload()
    ledger = root / "parallel-budget.json"
    progress = root / "state.json"
    def finish_phase(entry):
        call = modal.FunctionCall.from_id(entry["call_id"])
        def settle():
            volume.reload()
            elapsed = time.time() - entry["started"]
            spent = entry["prior_usd"] + rates[entry["phase"]] * (elapsed / 3600 + 0.025)
            save(ledger, {"estimated_usd": spent, "limit_usd": allowance, "last_call": call.object_id})
            volume.commit()
        try:
            result = call.get(timeout=max(1, deadline-time.time()))
        except TimeoutError:
            call.cancel()
            settle()
            raise
        settle()
        return result

    if ledger.exists():
        entry = read(ledger)
        if entry.get("call_id"):
            print(f"Reattaching to {entry['phase']} {entry['step']}: {entry['call_id']}", flush=True)
            finish_phase(entry)

    def run_phase(fn, label, *args):
        spent = read(ledger)["estimated_usd"] if ledger.exists() else 0
        reserve = rates[label] * (phase_seconds / 3600 + 0.025)
        if spent + reserve > allowance or time.time() >= deadline:
            raise RuntimeError("Reached parallel-run budget or noon cutoff")
        entry = {"estimated_usd": spent + reserve, "prior_usd": spent, "phase": label,
                 "step": args[0], "started": time.time(), "limit_usd": allowance}
        save(ledger, entry)
        volume.commit()
        call = fn.spawn(*args)
        entry["call_id"] = call.object_id
        save(ledger, entry)
        volume.commit()
        print(f"{label} {args[0]}: {call.object_id}", flush=True)
        return finish_phase(entry)
    while time.time() < deadline:
        state = read(progress)
        current, parent = state["completed"], state["latest"]
        if current in (20, 40) and state.get("validated_batch") != current:
            run_phase(validate, "validate", current, parent)
        if current == 40:
            return read(progress)
        step = current + 1
        cache = root / "rollouts" / f"batch-{step:02d}-{parent}"
        for attempt in range(2):
            if len(list(cache.glob("*.json.gz"))) == 16:
                break
            try:
                run_phase(sample, "sample", step, parent)
            except Exception:
                if attempt:
                    raise
        run_phase(optimize, "optimize", step, parent, deadline)
