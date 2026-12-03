# Running GRPO on Modal

GRPO training of Qwen3.5-4B on SWE-bench (Django). Training and sampling run on Modal GPUs;
the SWE-bench sandboxes (the agent's sandbox and the grader's) run on Sail. Everything is in
`scripts/train_modal.py`; the environment is `scottyrl/envs/swebench.py`.

## What one training step does

1. Starts `vllm serve` on GPU 0 with the current weights.
2. Picks `--groups` train tasks and runs `--group-size` episodes of each (default 4 x 8 = 32).
   Each episode is scottyrl's `XMLToolCallAgent` talking to `SWEBenchEnv`:
   - tools: `execute("<bash>")` in `/testbed`, and `submit()`;
   - `submit()` (or running out of turns) grades `git diff` in a fresh sandbox with the hidden
     tests: reward 1 if resolved, else 0.
3. Computes advantages within each group (reward minus group mean, no std division). Groups where
   every episode got the same reward carry no signal and are skipped.
4. Stitches each episode into token sequences (only the model's own tokens are trained) and takes
   one clipped-PPO step on GPU 1. This is full-parameter training with fp32 master weights and
   bf16 compute; the vision tower stays frozen.
5. Saves bf16 weights and restarts vLLM on them for the next step.

Data: the 160 train tasks from `data/swebench_train.jsonl`. The 40 val tasks
(`harness_opt/results/run2/all/val_ids.json`, the same ones the harness optimizer used) are held
out and scored every `--eval-every` steps. The 100 test tasks are never touched here.

## One-time setup

1. **Modal CLI.** Install it and log in: `pip install modal` (or `uv tool install modal`), then
   `modal setup`. Check with `modal profile current`.
2. **`.env`** (repo root, gitignored). The run reads it on your machine and sends it to Modal as a
   secret, so every key in it reaches the container. Required:
   ```
   SAIL_API_KEY=...          # sandboxes
   VLLM_API_KEY=<any long random string>   # only for `serve` (protects the endpoint)
   ```
   Make one with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
3. **Sail capacity.** Each running episode holds one 2-vCPU sandbox (agent), then one for grading.
   `--max-parallel 16` keeps it to about 16 at a time (32 vCPU). Raise it only if your Sail vCPU
   cap allows. Change the sandbox size with `SAIL_VCPU`, `SAIL_MEMORY_GIB` and `SAIL_DISK_GIB` in `.env`.

Run every command below from the repo root.

## 1. Smoke test (do this first)

```bash
modal run scripts/train_modal.py --run-name smoke --steps 1 --groups 1 --group-size 2 \
    --max-turns 8 --eval-every 0
```

The first run builds the image and downloads the model into the `rl-vs-harness-hf-cache` volume,
which takes a while. A healthy smoke test prints one `"phase": "train"` JSON line with
`episodes: 2`. If both episodes got the same reward, `groups_with_signal` is 0 and no training
step happens; that's expected for 2 episodes, and the other code paths still ran. To exercise the
training step too, rerun with `--group-size 4`.

**If it fails:**
- **vLLM never comes up:** read `vllm.log` (see "Logs and results" below). Qwen3.5 needs a recent
  vLLM; the image installs the latest one.
- **`logits_to_keep` error, or out of memory in the training step:** see "Known limits".

## 2. Real run

```bash
modal run --detach scripts/train_modal.py --run-name grpo1 --steps 40
```

`--detach` keeps the run going after you close the terminal. Watch it with `modal app logs
rl-vs-harness-grpo`, or on the Modal dashboard.

| Flag | Default | Meaning |
|---|---|---|
| `--steps` | 40 | optimizer steps (40 x 4 = 160 tasks = one epoch of train) |
| `--groups` | 4 | tasks per step |
| `--group-size` | 8 | episodes per task (the GRPO group) |
| `--lr` | 1e-6 | AdamW learning rate (full-parameter) |
| `--eps` | 0.2 | PPO clip range |
| `--temperature` | 1.0 | sampling temperature (untruncated: top_p 1, top_k off) |
| `--max-tokens` | 2048 | max tokens per model turn |
| `--max-model-len` | 32768 | vLLM context limit for a whole episode |
| `--max-turns` | 0 | override each task's turn budget (0 = the task's own, 40) |
| `--max-parallel` | 16 | episodes running at once (Sail load) |
| `--eval-every` | 10 | val resolve rate every N steps and at the end (0 = off) |
| `--save-every` | 5 | copy weights to the volume every N steps (used for resume) |
| `--thinking` | off | let Qwen think before each tool call (far more tokens) |

**Time and cost.** A step takes roughly the slowest episode plus about 5 minutes of vLLM restarts,
training and saving. On 2 x H200, budget about 15–30 minutes per step. Modal caps one call at 24
hours.

**Resume.** If a run stops, rerun the same command with the same `--run-name`. It picks up from
the last `--save-every` checkpoint. Optimizer state starts fresh, so expect a small bump.

## Logs and results

Everything is on the Modal volume `rl-vs-harness-runs`, under `/<run-name>/`:

| Path | Contents |
|---|---|
| `metrics.jsonl` | one line per step (`phase: train`: reward_mean, groups_with_signal, grad_norm, ratio_mean, clip_frac, action_tokens, timings) and per eval (`phase: eval`: val_resolved) |
| `episodes.jsonl` | reward and turns of every training episode |
| `vllm.log` | the vLLM server's output |
| `latest/` | last saved weights, plus `state.json` |
| `final/` | weights at the end of the run |

```bash
modal volume ls rl-vs-harness-runs grpo1
modal volume get rl-vs-harness-runs grpo1/metrics.jsonl .
```

**What healthy looks like:**
- `ratio_mean` stays near 1.0 and `clip_frac` stays small (on-policy, one step per batch).
- `groups_with_signal` is mostly at least 1. If it stays 0, every group is all-0 or all-1: pick
  easier or harder tasks, or raise `--group-size`.
- `val_resolved` trends up.

## 3. Use the trained model with the harness (the RL x harness experiment)

Serve the checkpoint as an OpenAI-compatible endpoint with native tool calling:

```bash
SERVE_MODEL=/runs/grpo1/final modal deploy scripts/train_modal.py
```

Modal prints a URL like `https://<you>--rl-vs-harness-grpo-serve.modal.run`. Point the harness
at it in `.env`:

```
OPENAI_BASE_URL=https://<you>--rl-vs-harness-grpo-serve.modal.run/v1
OPENAI_API_KEY=<your VLLM_API_KEY>
OPENAI_MODEL=qwen3.5-4b
```

Then run the same harnesses as before, for example:

```bash
uv run python harness_opt/run_eval.py harness_opt/configs/a1_react --split test --out artifacts/eval/rl_start
uv run python harness_opt/run_eval.py harness_opt/results/run2/all/harnesses/round_08 --split test --out artifacts/eval/rl_all
```

For a fair baseline, serve the base model the same way (`SERVE_MODEL=Qwen/Qwen3.5-4B modal deploy
scripts/train_modal.py`) and rerun the start harness on it. The earlier harness numbers used
Fireworks serving, which may differ slightly.

- **Tool calls fail to parse:** redeploy with `SERVE_TOOL_PARSER=hermes`. The default,
  `qwen3_coder`, is a guess for Qwen3.5's tool format.
- **Stop paying for the endpoint:** `modal app stop rl-vs-harness-grpo`. It also scales to zero
  after 15 idle minutes.

## Known limits (read before a long run)

- **Unverified on real hardware.** The env and the data path are covered by offline tests
  (`uv run pytest`), but the Modal pieces (image build, vLLM on Qwen3.5, the HF training step)
  only get exercised by the smoke test.
- **Long episodes are dropped, not scored 0.** If an episode outgrows `--max-model-len`, vLLM
  rejects the request and the episode is discarded (it's a broken trace, not a model failure).
  Watch `dropped` in `metrics.jsonl`. If it's high, raise `--max-model-len` or lower `--max-turns`.
- **Memory.** Full-parameter AdamW with fp32 master weights is about 64 GB before activations, on
  a 141 GB H200. With very long episodes, the per-sequence logits (vocab of 248k) can still run
  out of memory: lower `--max-model-len`.
- **`logits_to_keep`.** The training step asks the HF model for logits only at action positions.
  If the installed transformers' Qwen3.5 class rejects this argument, the smoke test fails in
  `token_logprobs`.
- **Unpinned image versions.** `vllm` and `transformers` aren't pinned, because Qwen3.5 needs
  recent ones. Once a build works, pin the versions it used in `scripts/train_modal.py`.
- **Resume isn't exact.** Optimizer state isn't saved.
