"""Resume the existing full-weight run on B200 and evaluate a retained checkpoint."""

import json
import re
import shutil
import tempfile
import time
from pathlib import Path

import modal

from modal_rl.app import image, mount, mount_project, volume
from modal_rl.blackwell import blackwell

app = modal.App("cmu-swebench-blackwell-training")
TRAIN_TIMEOUT = 3 * 3600
TRAIN_RATE = 11.0  # USD/hour, including CPU, memory and rollout sandbox limits.
EVAL_TIMEOUT = 2 * 3600


@app.function(cpu=(0.125, 0.125), memory=(256, 256),
              volumes={mount: volume.with_mount_options(read_only=True)},
              timeout=2 * 3600, retries=0, max_containers=1, scaledown_window=2)
def handoff_after_replay(run_name: str, replay_id: str, legacy_root_id: str, training_budget: float):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_name) or not 33 <= training_budget <= 295:
        raise ValueError("Invalid run name or training allocation")
    benchmark = modal.FunctionCall.from_id(replay_id)
    legacy_root = modal.FunctionCall.from_id(legacy_root_id)
    legacy = modal.Function.from_name("cmu-swebench-full-grpo", "run_phase")
    root = Path(mount) / run_name
    print(f"Waiting for Blackwell verification {replay_id}", flush=True)
    replay_deadline = time.monotonic() + 105 * 60
    while time.monotonic() < replay_deadline:
        try:
            result = benchmark.get(timeout=30)
            break
        except TimeoutError:
            continue
    else:
        raise TimeoutError("B200 replay is still queued or running")
    if result["gpu"] != "NVIDIA B200" or not result["updated"]:
        raise RuntimeError("The B200 replay did not verify a weight update")
    print(f"B200 replay verified: {json.dumps(result)}", flush=True)

    # Follow the original cloud call's descendants so a boundary reached while
    # the replay was running does not invalidate the handoff.
    handoff_deadline = time.monotonic() + 14 * 60
    while time.monotonic() < handoff_deadline:
        volume.reload()
        state = json.loads((root / "state.json").read_text())
        latest = state["latest"]
        if not all((root / latest / name).is_file() for name in ("model.safetensors", "optimizer.pt")):
            raise RuntimeError("The committed checkpoint is incomplete")
        stats = legacy.get_current_stats()
        if not (stats.num_running_inputs or stats.backlog):
            break
        graph = legacy_root.get_call_graph()
        active = []
        while graph:
            node = graph.pop()
            graph.extend(node.children)
            if node.function_name == "run_phase" and node.status.name == "PENDING":
                active.append(node.function_call_id)
        next_batch = state["completed"] + 1
        cache = root / "rollouts" / f"batch-{next_batch:02d}-{latest}"
        if len(active) == 1 and sum(1 for _ in cache.glob("*.json.gz")) == 16:
            # All sampled episodes were committed before interrupting computation.
            old_call = modal.FunctionCall.from_id(active[0])
            old_call.cancel()
            print(f"Released H200 call {active[0]} with batch {next_batch} rollouts saved", flush=True)
        time.sleep(5)
    else:
        raise TimeoutError("H200 did not reach a handoff with all rollouts persisted")
    stats = continue_training.get_current_stats()
    if stats.num_running_inputs or stats.backlog:
        raise RuntimeError("Blackwell continuation is already active")
    call = continue_training.spawn(run_name, training_budget)
    print(f"Submitted B200 training continuation {call.object_id}", flush=True)
    return {"call_id": call.object_id, "checkpoint": latest, "completed_before_switch": state["completed"],
            "benchmark": result}


@app.function(image=mount_project(image), gpu="H200", cpu=(8, 8), memory=(65536, 65536),
              volumes={mount: volume}, max_containers=1, retries=1, timeout=EVAL_TIMEOUT,
              scaledown_window=2)
def evaluate_poster(run_name: str, checkpoint: str, snapshot_current: bool = False):
    from experiment import splits
    from worker import save_json, score

    volume.reload()
    root = Path(mount) / run_name
    state = json.loads((root / "state.json").read_text())
    model = root / checkpoint
    if snapshot_current:
        snapshots = root / "poster-snapshots"
        snapshot = snapshots / checkpoint
        if not snapshot.exists():
            if checkpoint != state["latest"]:
                raise ValueError("The selected checkpoint is no longer the current checkpoint")
            snapshots.mkdir(exist_ok=True)
            with tempfile.TemporaryDirectory(dir=snapshots) as tmp:
                staged = Path(tmp) / checkpoint
                shutil.copytree(model, staged, ignore=shutil.ignore_patterns("optimizer.pt"))
                staged.rename(snapshot)
            volume.commit()
            print(f"Retained {checkpoint} for the matched poster evaluation", flush=True)
        model = snapshot
    elif checkpoint != state["poster_checkpoint"]:
        raise ValueError("The checkpoint must be retained before evaluation")
    early = json.loads((root / "poster-validation.json").read_text())
    ids = early["ids"]
    training_batch = int(checkpoint.split("-")[1])
    results = {f"base/{h}": early["results"][f"base/{h}"] for h in ("start", "joint")}
    if len(ids) != 12 or len(set(ids)) != len(ids) or not set(ids) <= splits()["val"].keys():
        raise ValueError("The evaluation panel does not match the held-out validation sample")
    for h in ("start", "joint"):
        tag = f"poster-{checkpoint}"
        result = score(root, model, "val", h, ids, tag, volume.commit)
        by_id = {}
        for index, issue in enumerate(ids):
            episode = json.loads((root / "eval" / tag / h / f"{issue}.json").read_text())
            if episode["id"] != issue or episode["seed"] != 33000 + index:
                raise ValueError(f"Unmatched episode for {issue}")
            by_id[issue] = episode["reward"]
        if sum(by_id.values()) != result["resolved"]:
            raise ValueError(f"Per-issue grades disagree with the {h} score")
        results[f"trained/{h}"] = {**result, "checkpoint": checkpoint, "by_id": by_id}
    summary = {"split": "validation", "ids": ids, "results": results, "training_batch": training_batch}
    save_json(root / "poster-later-validation.json", summary)
    volume.commit()
    publisher = modal.Function.from_name("cmu-swebench-poster", "publish_later")
    call = publisher.spawn(run_name)
    print(f"Submitted poster render {call.object_id}", flush=True)
    return summary


@app.function(image=blackwell, gpu="B200", cpu=(8, 8), memory=(65536, 65536),
              volumes={mount: volume}, max_containers=1, retries=0, timeout=TRAIN_TIMEOUT,
              scaledown_window=2)
def continue_training(run_name: str, training_budget: float):
    import torch
    from transformers.models.qwen3_5 import modeling_qwen3_5 as qwen
    from worker import save_json, train

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", run_name):
        raise ValueError("Invalid run name")
    if not 0 < training_budget <= 295:
        raise ValueError("Training allocation must be within the approved project envelope")
    old = modal.Function.from_name("cmu-swebench-full-grpo", "run_phase").get_current_stats()
    if old.num_running_inputs or old.backlog:
        raise RuntimeError("The H200 trainer still owns the checkpoint")
    if qwen.chunk_gated_delta_rule is None:
        raise RuntimeError("Qwen did not load the fused delta-rule kernel")

    started = time.monotonic()
    volume.reload()
    root = Path(mount) / run_name
    progress = root / "state.json"
    state = json.loads(progress.read_text())
    if state["completed"] >= 40:
        return state
    ledger = root / "blackwell-training-budget.json"
    charged = json.loads(ledger.read_text())["estimated_usd"] if ledger.exists() else 0
    reservation = TRAIN_TIMEOUT / 3600 * TRAIN_RATE
    if charged + reservation > training_budget:
        print(f"Stopped at batch {state['completed']} within the training allocation of USD {training_budget:g}.",
              flush=True)
        return state
    save_json(ledger, {"estimated_usd": charged + reservation, "limit_usd": training_budget})
    volume.commit()

    stage = state["completed"] + 1
    retry = root / f"retry-blackwell-{stage:02d}.json"
    try:
        if state["latest"] and int(state["latest"].split("-")[1]) >= 10 and "poster_checkpoint" not in state:
            state["poster_checkpoint"] = state["latest"]
            save_json(progress, state)
            volume.commit()
        print(f"Resuming batch {stage} on {torch.cuda.get_device_name()}", flush=True)
        state = train(root, volume.commit, stage, deadline=started + TRAIN_TIMEOUT,
                      pin_poster_at=10)
    except Exception as exc:
        if retry.exists():
            raise
        save_json(retry, {"error": str(exc)})
        volume.commit()
        print(f"Retrying batch {stage} after {type(exc).__name__}: {exc}", flush=True)
    finally:
        charged += (time.monotonic() - started) / 3600 * TRAIN_RATE
        save_json(ledger, {"estimated_usd": charged, "limit_usd": training_budget})
        volume.commit()

    if state.get("poster_checkpoint") and not (root / "poster-later-call.json").exists():
        call = evaluate_poster.spawn(run_name, state["poster_checkpoint"])
        save_json(root / "poster-later-call.json", {"call": call.object_id, "checkpoint": state["poster_checkpoint"]})
        volume.commit()
        print(f"Submitted later-checkpoint evaluation {call.object_id}", flush=True)
    if state["completed"] < 40:
        successor = continue_training.spawn(run_name, training_budget)
        print(f"Submitted next Blackwell segment {successor.object_id}", flush=True)
    return state
