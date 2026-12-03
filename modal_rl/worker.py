"""GPU worker. vLLM samples first and releases its GPU before the optimizer starts."""

import gc
import gzip
import json
import os
import random
import shutil
import signal
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from pathlib import Path
from urllib.request import urlopen

from experiment import HARNESSES, MODEL, REVISION, splits, train_batches, update
from rollout import episode


@contextmanager
def serving(model_dir):
    env = os.environ
    env.update(OPENAI_BASE_URL="http://127.0.0.1:8000/v1", OPENAI_API_KEY="local",
               OPENAI_MODEL="policy", OPENAI_MAX_RETRIES="1",
               VLLM_USE_DEEP_GEMM="0", VLLM_DEEP_GEMM_WARMUP="skip")
    command = [
        "vllm", "serve", str(model_dir), "--host", "127.0.0.1", "--port", "8000",
        "--served-model-name", "policy", "--dtype", "bfloat16", "--max-model-len", "32768",
        "--max-num-seqs", env.get("ROLLOUT_WORKERS", "8"), "--gpu-memory-utilization", "0.85", "--enforce-eager",
        "--generation-config", "vllm", "--reasoning-parser", "qwen3",
        "--gdn-prefill-backend", "triton",
        "--enable-auto-tool-choice", "--tool-call-parser", "qwen3_coder",
        "--limit-mm-per-prompt", '{"image":0,"video":0}',
    ]
    process = subprocess.Popen(command, start_new_session=True)
    try:
        deadline = time.monotonic() + 900
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f"vLLM exited during startup ({process.returncode})")
            try:
                with urlopen("http://127.0.0.1:8000/health", timeout=3) as response:
                    if response.status == 200:
                        break
            except OSError:
                pass
            time.sleep(2)
        else:
            raise RuntimeError("vLLM startup timed out")
        yield
    finally:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=35)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()
        except ProcessLookupError:
            pass


def save_json(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, indent=2))
    tmp.replace(path)


def collect(records, harness, group_size, seed, cache, commit, model_dir):
    rng = random.Random(seed)
    jobs = [(record, rng.randrange(2**30)) for record in records for _ in range(group_size)]
    cache.mkdir(parents=True, exist_ok=True)
    episodes = [None] * len(jobs)
    missing = {}
    for index, (rec, s) in enumerate(jobs):
        path = cache / f"{rec['id']}-{s}.json.gz"
        if path.exists():
            with gzip.open(path, "rt") as stream:
                episodes[index] = json.load(stream)
        else:
            missing[index] = path
    if missing:
        with serving(model_dir):
            sample_missing(jobs, missing, episodes, harness, commit)
    return [episodes[i:i + group_size] for i in range(0, len(episodes), group_size)]


def sample_missing(jobs, missing, episodes, harness, commit):
    with ThreadPoolExecutor(max_workers=int(os.environ.get("ROLLOUT_WORKERS", "8"))) as pool:
        errors = []
        pending = {pool.submit(episode, jobs[i][0], harness, True, jobs[i][1]): (i, path)
                   for i, path in missing.items()}
        for future in as_completed(pending):
            index, path = pending[future]
            try:
                episodes[index] = future.result()
            except Exception as exc:
                print(f"Rollout {path.stem} interrupted: {type(exc).__name__}: {exc}", flush=True)
                errors.append(exc)
                continue
            tmp = path.with_suffix(".tmp")
            with gzip.open(tmp, "wt", compresslevel=1) as stream:
                json.dump(episodes[index], stream)
            tmp.replace(path)
            commit()
            print(f"Saved rollout {path.stem}, reward={episodes[index]['reward']}", flush=True)
        if errors:
            raise RuntimeError(f"{len(errors)} rollouts interrupted; successful episodes are saved") from errors[0]


def base_model():
    from huggingface_hub import snapshot_download
    return Path(snapshot_download(MODEL, revision=REVISION,
                allow_patterns=["*.json", "*.safetensors", "*.txt", "*.jinja", "*.model"]))


def score(root, model_dir, split, harness, ids, tag, commit, *, panel_ids=None):
    out = root / "eval" / tag / harness
    out.mkdir(parents=True, exist_ok=True)
    records = splits()[split]
    panel = ids if panel_ids is None else panel_ids
    seeds = {issue: 33000 + index for index, issue in enumerate(panel)}
    if len(seeds) != len(panel) or len(set(ids)) != len(ids) or not set(ids) <= seeds.keys():
        raise ValueError("Invalid evaluation panel or shard")
    missing = [i for i in ids if not (out / f"{i}.json").exists()]
    if missing:
        with serving(model_dir):
            for pos in range(0, len(missing), 8):
                batch = [records[i] for i in missing[pos:pos + 8]]
                # Seed assigned to the task, independent of resume position or harness.
                with ThreadPoolExecutor(max_workers=8) as pool:
                    fs = [pool.submit(episode, r, HARNESSES[harness], False,
                                      seeds[r["id"]]) for r in batch]
                    for future in as_completed(fs):
                        ep = future.result()
                        ep.pop("turns")
                        save_json(out / f"{ep['id']}.json", ep)
                        commit()
    wins = sum(json.loads((out / f"{i}.json").read_text())["reward"] for i in ids)
    return {"resolved": wins, "n": len(ids)}


def train(root, commit, stop_after, deadline, pin_poster_at=None):
    import torch
    data = splits()
    batches = train_batches()
    progress = root / "state.json"
    state = json.loads(progress.read_text()) if progress.exists() else {
        "completed": 0, "latest": None, "best": None, "best_val": -1,
        "model": MODEL, "revision": REVISION,
    }
    for index in range(state["completed"], stop_after):
        if time.monotonic() >= deadline:
            break
        previous = state["latest"]
        model_dir = root / previous if previous else base_model()
        print(f"Sampling batch {index + 1}/40 from {model_dir}", flush=True)
        cache = root / "rollouts" / f"batch-{index + 1:02d}-{previous or 'base'}"
        started = time.monotonic()
        groups = collect([data["train"][i] for i in batches[index]], HARNESSES["start"],
                         group_size=4, seed=768 + index, cache=cache, commit=commit,
                         model_dir=model_dir)
        sampled = time.monotonic()
        name = f"step-{index + 1:02d}-{uuid.uuid4().hex[:8]}"
        metrics = update(model_dir, groups, root / name,
                         model_dir / "optimizer.pt" if previous else None)
        metrics["rollout_seconds"] = sampled - started
        metrics["gpu"] = torch.cuda.get_device_name()
        if metrics["updated"]:
            state["latest"] = name
            state.setdefault("first_update", name)
            if pin_poster_at is not None and index + 1 >= pin_poster_at:
                state.setdefault("poster_checkpoint", name)
        summaries = [{k: v for k, v in ep.items() if k != "turns"}
                     for group in groups for ep in group]
        save_json(root / f"batch-{index + 1:02d}.json", dict(metrics=metrics, episodes=summaries))
        del groups
        gc.collect()
        torch.cuda.empty_cache()
        # Choose between the midpoint and final trained checkpoints on all 40 validation IDs.
        old_best = state["best"]
        if index + 1 in (20, 40) and state["latest"]:
            val = score(root, root / state["latest"], "val", "start", sorted(data["val"]),
                        f"val-{index + 1}-{state['latest']}", commit)
            if val["resolved"] > state["best_val"]:
                state.update(best=state["latest"], best_val=val["resolved"])
        state["completed"] = index + 1
        save_json(progress, state)
        commit()
        retained = {None, state["latest"], state["best"], state.get("first_update"),
                    state.get("poster_checkpoint")}
        for retired in {previous, old_best} - retained:
            shutil.rmtree(root / retired)
        commit()
        print(json.dumps({**state, **metrics}), flush=True)
    if stop_after == 40 and state["completed"] == 40 and not state["best"]:
        raise RuntimeError("No full-weight update produced a trained checkpoint")
    return state
