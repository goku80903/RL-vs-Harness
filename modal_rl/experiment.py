"""Data, harness registry and on-policy group-relative loss for the Modal run."""

import json
import random
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "Qwen/Qwen3.5-4B"
REVISION = "851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a"
START = ROOT / "harness_opt/configs/a1_react"
ROUNDS = ROOT / "harness_opt/results/run2"
HARNESSES = {
    "start": START,
    "joint": ROUNDS / "all/harnesses/round_08",
    "skills": ROUNDS / "skills/harnesses/round_08",
    "prompt": ROUNDS / "prompt/harnesses/round_01",
    "memory": ROUNDS / "memory/harnesses/round_07",
    "merged": ROUNDS / "combined",
}


def splits():
    manifest = json.loads((ROOT / "data/swebench_split.json").read_text())
    val = set(json.loads((ROUNDS / "all/val_ids.json").read_text()))
    result = {}
    for name in ("train", "test"):
        path = ROOT / f"data/swebench_{name}.jsonl"
        records = [json.loads(line) for line in path.read_text(encoding="utf8").splitlines()]
        by_id = {r["id"]: r for r in records}
        if len(records) != len(by_id) or set(by_id) != set(manifest[name]):
            raise ValueError(f"{name} data differ from the split manifest")
        result[name] = by_id
    if (set(result["train"]) & set(result["test"]) or
            not val <= result["train"].keys() or
            (len(result["train"]), len(val), len(result["test"])) != (200, 40, 100)):
        raise ValueError("Unexpected project split")
    result["val"] = {i: result["train"].pop(i) for i in sorted(val)}
    return result


def train_batches():
    ids = sorted(splits()["train"])
    random.Random(768).shuffle(ids)
    return [ids[i:i + 4] for i in range(0, len(ids), 4)]


def advantages(rewards):
    mean = statistics.mean(rewards)
    std = statistics.pstdev(rewards)
    return [(reward - mean) / std if std else 0.0 for reward in rewards]


def update(model_dir, groups, output, prior_optimizer=None):
    """One on-policy GRPO step, one epoch, no KL. Each trajectory has equal weight."""
    import torch
    import torch.distributed as dist
    from transformers import AutoModelForImageTextToText

    batch = []
    for group in groups:
        weights = advantages([ep["reward"] for ep in group])
        batch.extend(zip(group, weights))
    if not any(weight for _, weight in batch):
        return {"updated": False, "reason": "all reward groups constant"}

    world = dist.get_world_size() if dist.is_initialized() else 1
    rank = dist.get_rank() if world > 1 else 0
    work = []
    for ep, weight in batch:
        if weight:
            count = sum(len(answer) for _, answer in ep["turns"])
            if not count:
                raise RuntimeError("No sampled actions in a graded trajectory")
            work.extend((prompt, answer, weight / (len(batch) * count)) for prompt, answer in ep["turns"])
    if world > 1:
        # Greedy token balancing. Each original turn contributes exactly once.
        loads = [0] * world
        assigned = []
        for turn in sorted(work, key=lambda t: len(t[0]) + len(t[1]), reverse=True):
            owner = loads.index(min(loads))
            loads[owner] += len(turn[0]) + len(turn[1])
            if owner == rank:
                assigned.append(turn)
        work = assigned
    started = time.monotonic()
    torch.cuda.reset_peak_memory_stats()
    # FP32 master parameters and Adam states keep small full-weight updates representable.
    model = AutoModelForImageTextToText.from_pretrained(
        model_dir, dtype=torch.float32, attn_implementation="sdpa"
    ).to("cuda")
    model.train()
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-6, weight_decay=0, fused=True) if rank == 0 else None
    if rank == 0 and prior_optimizer:
        optimizer.load_state_dict(torch.load(prior_optimizer, map_location="cpu", weights_only=True, mmap=True))
    torch.cuda.synchronize()
    loaded = time.monotonic()
    total_loss = torch.zeros((), device="cuda")
    for prompt, answer, coefficient in work:
        ids = torch.tensor([prompt + answer], device="cuda")
        with torch.autocast("cuda", dtype=torch.bfloat16):
            logits = model(input_ids=ids[:, :-1], use_cache=False,
                           logits_to_keep=len(answer)).logits
            nll = torch.nn.functional.cross_entropy(logits[0].float(), ids[0, -len(answer):], reduction="sum")
            loss = nll * coefficient
        loss.backward()
        total_loss += loss.detach()
        del ids, logits, nll, loss
    if world > 1:
        params = list(model.parameters())
        used = torch.tensor([p.grad is not None for p in params], dtype=torch.int32, device="cuda")
        dist.all_reduce(used, op=dist.ReduceOp.MAX)
        for param, active in zip(params, used.tolist()):
            if active:
                if param.grad is None:
                    param.grad = torch.zeros_like(param)
                dist.reduce(param.grad, dst=0, op=dist.ReduceOp.SUM)
        dist.reduce(total_loss, dst=0)
        if rank != 0:
            return {}
    torch.cuda.synchronize()
    backward = time.monotonic()
    norm = torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True)
    if norm.item() == 0:
        raise RuntimeError("Mixed rewards produced zero gradient")
    optimizer.step()
    torch.cuda.synchronize()
    stepped = time.monotonic()
    loss_value = total_loss.item()
    if not torch.isfinite(total_loss).item():
        raise RuntimeError("Non-finite rollout loss")
    output.mkdir(parents=True, exist_ok=False)
    torch.save(optimizer.state_dict(), output / "optimizer.pt")
    # Preserve FP32 master weights across rounds. vLLM samples the BF16 cast.
    model.save_pretrained(output)
    from transformers import AutoProcessor
    AutoProcessor.from_pretrained(model_dir).save_pretrained(output)
    return {
        "updated": True, "grad_norm": norm.item(), "loss": loss_value,
        "peak_gpu_gib": round(torch.cuda.max_memory_allocated() / 2**30, 2),
        "load_seconds": loaded - started, "backward_seconds": backward - loaded,
        "optimizer_seconds": stepped - backward, "save_seconds": time.monotonic() - stepped,
    }


if __name__ == "__main__":
    data = splits()
    batches = train_batches()
    assert set(sum(batches, [])) == set(data["train"]) and len(batches) == 40
    assert advantages([0, 0, 1, 1]) == [-1, -1, 1, 1]
    assert advantages([0, 0]) == [0, 0]
    assert all((p / "harness.json").is_file() for p in HARNESSES.values())
    print({k: len(v) for k, v in data.items()}, "40 batches, six harnesses")
