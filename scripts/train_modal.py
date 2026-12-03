"""GRPO for Qwen3.5-4B on SWE-bench, with training and sampling on Modal GPUs (sandboxes on Sail).

One container, two GPUs, one synchronous loop per step:
  1. GPU 0: `vllm serve` the current weights.
  2. Run groups x group_size episodes: scottyrl's XMLToolCallAgent (token-space, append-only)
     against SWEBenchEnv (Sail sandbox, reward = resolved from the hidden tests).
  3. Group-relative advantages (scottyrl.advantages, Dr.GRPO: no std division), stitch each
     episode into masked token sequences (scottyrl.datagen).
  4. GPU 1: one clipped-PPO step over all sequences (full-parameter, fp32 master weights,
     bf16 autocast), save bf16 weights, restart vLLM on them.

    modal run --detach scripts/train_modal.py --run-name grpo1 --steps 40
    modal run scripts/train_modal.py --run-name smoke --steps 1 --groups 1 --group-size 2 --max-turns 8

Serving a checkpoint (or the base model) as an OpenAI-compatible endpoint for harness_opt/run_eval.py:
    SERVE_MODEL=/runs/grpo1/final modal deploy scripts/train_modal.py
Full instructions: docs/RL_ON_MODAL.md.
"""

from __future__ import annotations

import json
import os
import random
import shutil
import subprocess
import time
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parents[1]
REMOTE = "/root/project"
BASE_MODEL = "Qwen/Qwen3.5-4B"
SERVED_NAME = "policy"
VLLM_PORT = 8000

app = modal.App("rl-vs-harness-grpo")
runs = modal.Volume.from_name("rl-vs-harness-runs", create_if_missing=True)
hf_cache = modal.Volume.from_name("rl-vs-harness-hf-cache", create_if_missing=True)

# ponytail: vllm/transformers unpinned so they resolve to versions that know qwen3_5; pin them after the first good build.
image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git")
    .pip_install("vllm", "flash-linear-attention", "sail==0.20.0", "python-dotenv", "pyyaml", "jinja2", "httpx")
    .env({"HF_HOME": "/hf", "PYTHONPATH": REMOTE, "TOKENIZERS_PARALLELISM": "false"})
    .add_local_dir(ROOT / "scottyrl", f"{REMOTE}/scottyrl", ignore=["**/__pycache__"])
    .add_local_dir(ROOT / "harness", f"{REMOTE}/harness", ignore=["**/__pycache__"])
    .add_local_file(ROOT / "data/swebench_train.jsonl", f"{REMOTE}/data/swebench_train.jsonl")
    .add_local_file(ROOT / "harness_opt/results/run2/all/val_ids.json", f"{REMOTE}/data/val_ids.json")
)
# .env must hold SAIL_API_KEY (and VLLM_API_KEY for `serve`). Read locally, sent as a Modal secret.
secrets = [modal.Secret.from_dotenv(ROOT)]


# ---------------------------------------------------------------- rollouts


def start_vllm(model_dir: str, max_model_len: int, log_path: Path) -> subprocess.Popen:
    import httpx

    cmd = ["vllm", "serve", model_dir, "--served-model-name", SERVED_NAME, "--port", str(VLLM_PORT),
           "--dtype", "bfloat16", "--max-model-len", str(max_model_len), "--gpu-memory-utilization", "0.88",
           "--enable-prefix-caching", "--tokenizer", BASE_MODEL]
    proc = subprocess.Popen(cmd, env={**os.environ, "CUDA_VISIBLE_DEVICES": "0"},
                            stdout=open(log_path, "a"), stderr=subprocess.STDOUT)
    for _ in range(180):  # up to 30 min (first boot compiles)
        if proc.poll() is not None:
            raise RuntimeError(f"vllm exited with {proc.returncode}; see {log_path}")
        try:
            if httpx.get(f"http://127.0.0.1:{VLLM_PORT}/health", timeout=5).status_code == 200:
                return proc
        except httpx.HTTPError:
            pass
        time.sleep(10)
    proc.kill()
    raise TimeoutError(f"vllm did not come up; see {log_path}")


def stop_vllm(proc: subprocess.Popen) -> None:
    proc.terminate()
    try:
        proc.wait(timeout=120)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def make_policy(tokenizer, max_tokens: int, temperature: float, enable_thinking: bool):
    import httpx

    from scottyrl.policy import ChatTemplatePolicy, Completion, load_chat_template

    class VLLMPolicy(ChatTemplatePolicy):
        """Samples token ids + their sampling logprobs from the local vLLM server."""

        def __init__(self):
            super().__init__(tokenizer, max_tokens, temperature,
                             load_chat_template("scottyrl/chat_templates/qwen3_5.jinja"),
                             enable_thinking=enable_thinking, stop_sequences=("<|im_end|>",))
            self.http = httpx.AsyncClient(base_url=f"http://127.0.0.1:{VLLM_PORT}/v1", timeout=900)

        async def complete(self, prompt_tokens: list[int]) -> Completion:
            r = await self.http.post("/completions", json={
                "model": SERVED_NAME, "prompt": prompt_tokens, "max_tokens": self.max_tokens,
                "temperature": self.temperature, "top_p": 1.0, "top_k": -1,  # untruncated, as the loss assumes
                "stop_token_ids": self.stop_token_ids, "skip_special_tokens": False,
                "include_stop_str_in_output": True, "logprobs": 1, "return_tokens_as_token_ids": True,
            })
            r.raise_for_status()  # e.g. prompt longer than max_model_len: the episode is abandoned
            lp = r.json()["choices"][0]["logprobs"]
            tokens = [int(t.split(":", 1)[1]) for t in lp["tokens"]]  # "token_id:123"
            logprobs = [0.0 if x is None else float(x) for x in lp["token_logprobs"]]
            text = self.tokenizer.decode(tokens, skip_special_tokens=False)
            return Completion(text=text, tokens=tokens, logprobs=logprobs)

    return VLLMPolicy()


async def run_episodes(tasks, policy, max_parallel: int):
    """One trajectory per task (None when the episode crashed or was abandoned)."""
    import asyncio

    from scottyrl.agents.xml_tool_call import XMLToolCallAgent
    from scottyrl.envs.swebench import SWEBenchEnv
    from scottyrl.rollout import run_episode

    sem = asyncio.Semaphore(max_parallel)

    async def one(task):
        async with sem:
            env = SWEBenchEnv(task)
            try:
                traj = await run_episode(XMLToolCallAgent(policy), env)
            except Exception as e:  # sandbox boot, sampler errors before the first turn
                print(f"[rollout] {task.id}: {type(e).__name__}: {str(e)[:300]}")
                await env.close()
                return None
            # Abandoned mid-episode (e.g. context overflow): a broken trace, not a real 0.
            return None if traj.info.get("stop_reason") else traj

    return await asyncio.gather(*(one(t) for t in tasks))


# ---------------------------------------------------------------- training


def token_logprobs(model, seq, device):
    """Current-policy logprobs of the action tokens of one TokenSequence."""
    import torch

    ids = torch.tensor(seq.tokens, device=device)[None]
    pos = torch.tensor([j for j, m in enumerate(seq.mask) if m], device=device)
    with torch.autocast("cuda", dtype=torch.bfloat16):
        logits = model(input_ids=ids, logits_to_keep=pos, use_cache=False).logits[0]  # [K, V]
    logits = logits.float()
    targets = ids[0, pos + 1]  # mask[j] describes tokens[j + 1]
    return logits.gather(-1, targets[:, None])[:, 0] - torch.logsumexp(logits, -1), pos.cpu()


def ppo_step(model, opt, seqs, eps: float, device) -> dict:
    import torch

    total = sum(s.num_action_tokens for s in seqs)
    ratios, clipped = [], 0
    for s in seqs:
        new, pos = token_logprobs(model, s, device)
        old = torch.tensor(s.logprobs, device=device)[pos.to(device)]
        adv = torch.tensor(s.advantages, device=device)[pos.to(device)]
        ratio = torch.exp(new - old)
        surr = torch.minimum(ratio * adv, ratio.clamp(1 - eps, 1 + eps) * adv)
        (-surr.sum() / total).backward()
        ratios.append(ratio.detach().mean().item())
        clipped += ((ratio - 1).abs() > eps).sum().item()
    grad_norm = torch.nn.utils.clip_grad_norm_([p for p in model.parameters() if p.requires_grad], 1.0).item()
    opt.step()
    opt.zero_grad(set_to_none=True)
    return {"grad_norm": grad_norm, "ratio_mean": sum(ratios) / len(ratios), "clip_frac": clipped / total,
            "action_tokens": total, "sequences": len(seqs)}


def save_for_vllm(model, base_dir: str, out_dir: Path) -> None:
    """bf16 weights + the base snapshot's tokenizer/processor files, loadable by vllm serve."""
    import torch

    if out_dir.exists():
        shutil.rmtree(out_dir)
    shutil.copytree(base_dir, out_dir, ignore=shutil.ignore_patterns("*.safetensors", "*.safetensors.index.json"))
    state = {k: v.detach().to("cpu", torch.bfloat16) for k, v in model.state_dict().items()}
    model.save_pretrained(out_dir, state_dict=state, safe_serialization=True)


@app.function(image=image, gpu="H200:2", volumes={"/runs": runs, "/hf": hf_cache}, secrets=secrets,
              timeout=24 * 3600)
def train(run_name: str = "grpo", steps: int = 40, groups: int = 4, group_size: int = 8,
          lr: float = 1e-6, eps: float = 0.2, temperature: float = 1.0, max_tokens: int = 2048,
          max_model_len: int = 32768, max_turns: int = 0, max_parallel: int = 16,
          eval_every: int = 10, save_every: int = 5, thinking: bool = False, seed: int = 0) -> None:
    import asyncio

    import torch
    import transformers
    from huggingface_hub import snapshot_download

    from scottyrl.advantages import compute_group_advantages
    from scottyrl.datagen import trajectory_to_training_sequences
    from scottyrl.types import load_tasks

    os.chdir(REMOTE)
    out = Path("/runs") / run_name
    out.mkdir(parents=True, exist_ok=True)
    metrics_path, episodes_path = out / "metrics.jsonl", out / "episodes.jsonl"
    state_path = out / "state.json"

    def log(path: Path, record: dict) -> None:
        with open(path, "a") as f:
            f.write(json.dumps(record) + "\n")
        print(json.dumps(record))

    # Data: train on the 160 train tasks, hold out the same 40 val tasks as the harness optimizer.
    val_ids = set(json.loads(Path("data/val_ids.json").read_text()))
    tasks = load_tasks("data/swebench_train.jsonl")
    if max_turns:
        for t in tasks:
            t.max_steps = max_turns
    train_tasks = [t for t in tasks if t.id not in val_ids]
    val_tasks = [t for t in tasks if t.id in val_ids]

    # Weights: resume from the last saved step, else the base model.
    base_dir = snapshot_download(BASE_MODEL)
    start_step = 0
    load_from = base_dir
    if state_path.exists():
        start_step = json.loads(state_path.read_text())["step"]
        load_from = str(out / "latest")
        print(f"Resuming at step {start_step} from {load_from} (optimizer state starts fresh)")

    device = torch.device("cuda:1")
    config = transformers.AutoConfig.from_pretrained(base_dir)
    model_cls = getattr(transformers, config.architectures[0])  # Qwen3_5ForConditionalGeneration
    model = model_cls.from_pretrained(load_from, torch_dtype=torch.float32).to(device)
    model.gradient_checkpointing_enable()
    model.config.use_cache = False
    for name, p in model.named_parameters():
        if "visual" in name:  # text-only task: keep the vision tower frozen
            p.requires_grad = False
    opt = torch.optim.AdamW([p for p in model.parameters() if p.requires_grad], lr=lr, weight_decay=0.0)
    tokenizer = transformers.AutoTokenizer.from_pretrained(base_dir)
    policy_dir = Path("/tmp/policy")
    serve_dir = load_from

    rng = random.Random(seed)
    order: list = []

    def next_batch() -> list:
        nonlocal order
        if len(order) < groups:
            order = order + rng.sample(train_tasks, len(train_tasks))
        batch, order = order[:groups], order[groups:]
        return batch

    for _ in range(start_step):  # keep the task order reproducible across resumes
        next_batch()

    def episodes(task_list):
        async def go():  # the policy's HTTP client must live on this event loop
            return await run_episodes(task_list, make_policy(tokenizer, max_tokens, temperature, thinking),
                                      max_parallel)
        return asyncio.run(go())

    def evaluate(step: int) -> None:
        trajs = episodes(val_tasks)
        done = [t for t in trajs if t is not None]
        log(metrics_path, {"step": step, "phase": "eval", "val_resolved": sum(t.reward for t in done) / max(1, len(done)),
                           "val_episodes": len(done), "val_dropped": len(trajs) - len(done)})

    for step in range(start_step, steps):
        t0 = time.time()
        vllm = start_vllm(serve_dir, max_model_len, out / "vllm.log")
        try:
            if eval_every and step % eval_every == 0:
                evaluate(step)
            batch = next_batch()
            trajs = episodes([t for t in batch for _ in range(group_size)])
        finally:
            stop_vllm(vllm)
        t_rollout = time.time() - t0

        seqs, rewards, kept_groups = [], [], 0
        for g, task in enumerate(batch):
            group = [t for t in trajs[g * group_size:(g + 1) * group_size] if t is not None]
            for t in group:
                log(episodes_path, {"step": step, "task": task.id, "reward": t.reward, "turns": t.num_steps})
            rewards += [t.reward for t in group]
            if len(group) < 2:
                continue
            advs = compute_group_advantages([t.reward for t in group], "grpo")
            if advs is None:  # all solved or all failed: no signal
                continue
            kept_groups += 1
            for t, a in zip(group, advs):
                seqs += trajectory_to_training_sequences(t, a)

        record = {"step": step, "phase": "train", "reward_mean": sum(rewards) / max(1, len(rewards)),
                  "episodes": len(rewards), "dropped": len(trajs) - len(rewards), "groups_with_signal": kept_groups,
                  "rollout_s": round(t_rollout)}
        if seqs:
            model.train()
            record.update(ppo_step(model, opt, seqs, eps, device))
            save_for_vllm(model, base_dir, policy_dir)
            serve_dir = str(policy_dir)
        record["step_s"] = round(time.time() - t0)
        log(metrics_path, record)

        if (step + 1) % save_every == 0 or step + 1 == steps:
            shutil.copytree(serve_dir, out / "latest", dirs_exist_ok=True)
            state_path.write_text(json.dumps({"step": step + 1}))
        runs.commit()

    # Final checkpoint + held-out score on the final weights.
    shutil.copytree(serve_dir, out / "final", dirs_exist_ok=True)
    runs.commit()
    if eval_every:
        vllm = start_vllm(serve_dir, max_model_len, out / "vllm.log")
        try:
            evaluate(steps)
        finally:
            stop_vllm(vllm)
        runs.commit()


# ---------------------------------------------------------------- serving for harness eval

# Read on your machine at deploy time and baked into the deployment as a secret.
serve_config = modal.Secret.from_dict({"SERVE_MODEL": os.environ.get("SERVE_MODEL", BASE_MODEL),
                                       "SERVE_TOOL_PARSER": os.environ.get("SERVE_TOOL_PARSER", "qwen3_coder")})


@app.function(image=image, gpu="H100", volumes={"/runs": runs, "/hf": hf_cache},
              secrets=secrets + [serve_config], timeout=24 * 3600, scaledown_window=15 * 60, max_containers=1)
@modal.concurrent(max_inputs=64)
@modal.web_server(VLLM_PORT, startup_timeout=30 * 60)
def serve() -> None:
    """OpenAI-compatible endpoint (native tool calling) for the harness agent."""
    cmd = ["vllm", "serve", os.environ["SERVE_MODEL"], "--served-model-name", "qwen3.5-4b", "--port", str(VLLM_PORT),
           "--max-model-len", "65536", "--enable-auto-tool-choice",
           "--tool-call-parser", os.environ["SERVE_TOOL_PARSER"],
           "--tokenizer", BASE_MODEL]
    if os.environ.get("VLLM_API_KEY"):
        cmd += ["--api-key", os.environ["VLLM_API_KEY"]]
    subprocess.Popen(cmd)
