"""Detached Blackwell verification and checkpoint continuation."""

import gc
import gzip
import json
import math
import random
import tempfile
import time
from pathlib import Path

import modal

from modal_rl.app import image, mount, mount_project, volume

app = modal.App("cmu-swebench-blackwell")
# Keep the serving stack pinned. This FLA release supports the Triton bundled
# with the existing torch wheel and supplies Qwen's chunked delta-rule kernel.
blackwell = mount_project(image.uv_pip_install("fla-core==0.4.2"))


def batch_one(root):
    from experiment import train_batches

    rng = random.Random(768)
    cache = root / "rollouts" / "batch-01-base"
    groups = []
    for issue in train_batches()[0]:
        group = []
        for _ in range(4):
            seed = rng.randrange(2**30)
            with gzip.open(cache / f"{issue}-{seed}.json.gz", "rt", encoding="utf8") as stream:
                episode = json.load(stream)
            if episode["id"] != issue or episode["seed"] != seed or not episode["turns"]:
                raise ValueError("Saved trajectory does not match the original batch")
            group.append(episode)
        groups.append(group)
    return groups


def compare_update(base, prior, actual):
    from contextlib import ExitStack

    import torch
    from safetensors import safe_open

    with ExitStack() as stack:
        load = lambda p: stack.enter_context(safe_open(str(p), framework="pt"))
        expected = load(prior / "model.safetensors")
        replay = load(actual / "model.safetensors")
        shards = [load(p) for p in sorted(base.glob("*.safetensors"))]
        keys = {key: shard for shard in shards for key in shard.keys()}
        names = [k for k in keys if ".layers." in k and k.endswith(".weight") and k in expected.keys()]
        expected_deltas, replay_deltas = [], []
        for name in random.Random(768).sample(names, 32):
            before = keys[name].get_slice(name)[:8].float().flatten()
            # Concatenate matching slices from several parameter tensors.
            expected_deltas.append(expected.get_slice(name)[:8].float().flatten() - before)
            replay_deltas.append(replay.get_slice(name)[:8].float().flatten() - before)
        a, b = torch.cat(expected_deltas).double(), torch.cat(replay_deltas).double()
        if not (torch.isfinite(a).all() and torch.isfinite(b).all()) or not a.norm() or not b.norm():
            raise RuntimeError("Invalid sampled parameter deltas")
        return float(torch.nn.functional.cosine_similarity(a, b, dim=0)), float(b.norm() / a.norm())


def compare_gradients(prior, actual):
    import torch

    def load(checkpoint):
        return torch.load(checkpoint / "optimizer.pt", map_location="cpu", weights_only=True, mmap=True)

    first, replay = load(prior), load(actual)
    if first["param_groups"] != replay["param_groups"] or first["state"].keys() != replay["state"].keys():
        raise RuntimeError("Optimizer parameter groups changed during replay")
    keys = random.Random(768).sample(sorted(first["state"]), 96)

    def sample(optimizer):
        return torch.cat([optimizer["state"][k]["exp_avg"].flatten()[:4096] for k in keys]).double()

    # At Adam's first step, small differences around zero can flip an update's
    # sign. Compare the underlying moment and sign agreement where it is large.
    a, b = sample(first), sample(replay)
    if not (torch.isfinite(a).all() and torch.isfinite(b).all()) or not a.norm() or not b.norm():
        raise RuntimeError("Invalid sampled optimizer moments")
    magnitudes = a.abs()
    strong = (magnitudes > 0) & (magnitudes >= magnitudes.quantile(0.90))
    return {
        "moment_cosine": float(torch.nn.functional.cosine_similarity(a, b, dim=0)),
        "moment_norm_ratio": float(b.norm() / a.norm()),
        "strong_gradient_sign_agreement": float((a[strong].sign() == b[strong].sign()).float().mean()),
    }


@app.function(image=blackwell, gpu="B200", cpu=(8, 8), memory=(65536, 65536),
              volumes={mount: volume.with_mount_options(read_only=True)}, max_containers=1,
              timeout=100 * 60, retries=0, scaledown_window=2)
def replay_batch_one(run_name: str):
    import torch
    from openai import OpenAI
    from transformers.models.qwen3_5 import modeling_qwen3_5 as qwen
    from experiment import update
    from worker import base_model, serving

    root = Path(mount) / run_name
    state = json.loads((root / "state.json").read_text())
    reference = json.loads((root / "batch-01.json").read_text())["metrics"]
    base = base_model()
    groups = batch_one(root)
    if qwen.chunk_gated_delta_rule is None:
        raise RuntimeError("Qwen did not load the fused delta-rule kernel")
    device = torch.cuda.get_device_name()
    print(f"Starting replay on {device}, Torch {torch.__version__}, CUDA {torch.version.cuda}", flush=True)
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "checkpoint"
        metrics = update(base, groups, output)
        prior = root / state["first_update"]
        cosine, magnitude = compare_update(base, prior, output)
        grad_ratio = metrics["grad_norm"] / reference["grad_norm"]
        comparison = {"delta_cosine": cosine, "delta_norm_ratio": magnitude, "grad_norm_ratio": grad_ratio,
                      **compare_gradients(prior, output)}
        print(json.dumps({**metrics, **comparison}), flush=True)
        if not all(math.isfinite(x) for x in comparison.values()):
            raise RuntimeError("Blackwell replay produced non-finite comparison metrics")
        if not (0.90 <= magnitude <= 1.10 and 0.95 <= grad_ratio <= 1.05
                and comparison["moment_cosine"] >= 0.99 and 0.95 <= comparison["moment_norm_ratio"] <= 1.05
                and comparison["strong_gradient_sign_agreement"] >= 0.97):
            raise RuntimeError("Blackwell replay differs from the saved H200 update")
        gc.collect()
        torch.cuda.empty_cache()
        start = time.monotonic()
        with serving(output):
            with OpenAI(base_url="http://127.0.0.1:8000/v1", api_key="local", timeout=60) as client:
                reply = client.chat.completions.create(
                    model="policy", messages=[{"role": "user", "content": "Reply with OK."}],
                    max_completion_tokens=32, temperature=0, extra_body={"return_token_ids": True},
                )
                if not reply.prompt_token_ids or not reply.choices[0].token_ids:
                    raise RuntimeError("Serving smoke test did not return sampled token IDs")
    return {**metrics, **comparison, "gpu": device, "cuda": torch.version.cuda,
            "serving_smoke_seconds": time.monotonic() - start}
