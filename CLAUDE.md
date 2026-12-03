# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project goal

Two independent ways of improving Qwen3.5-4B on SWE-bench, then a test of whether they compose:
1. **RL**: full-parameter GRPO on **Modal GPUs** (`scripts/train_modal.py`, run instructions in `docs/RL_ON_MODAL.md`). Sandboxes are Sail.
2. **Harness optimization**: improve the agent scaffold (prompts, tools, context compaction, skills) in `harness`, holding the model fixed.

Infrastructure: **Modal** for RL training and sampling, and for serving checkpoints. **Fireworks** for inference in the harness experiments. **Sail** for sandboxes. The user has no Fireworks training permission, so `scripts/train_fireworks.py` is a dead end; it is kept only for reference. No Tinker credits.

The user writes most of the code themselves. Prefer small, targeted help over large rewrites, and don't scaffold ahead of what's asked.

## Commands

```bash
uv sync                                   # install
uv run pytest                             # offline tests (`sail`-marked tests deselected by default)
uv run pytest -m sail                     # boots real Sailboxes (slow, billable)
uv run pytest tests/test_contracts.py::<name>   # single test

# Harness: run the code agent on a vendored SWE-bench instance, then grade the patch
uv run swebench-agent django__django-15368 --model <m> --trajectory artifacts/t.json \
    --patch-output artifacts/p.patch --skills-path tasks/code-skills [--compact-threshold-tokens 6000]
uv run python scripts/evaluate_swebench.py django__django-15368 --patch artifacts/p.patch -v

# RL on Modal (see docs/RL_ON_MODAL.md)
modal run scripts/train_modal.py --run-name smoke --steps 1 --groups 1 --group-size 2 --max-turns 8 --eval-every 0
modal run --detach scripts/train_modal.py --run-name grpo1 --steps 40
SERVE_MODEL=/runs/grpo1/final modal deploy scripts/train_modal.py   # OpenAI endpoint for harness_opt/run_eval.py
```

Credentials go in `.env` (gitignored; see `.env.example`): `SAIL_API_KEY` for sandboxes, `FIREWORKS_API_KEY` for training, and `OPENAI_BASE_URL`/`OPENAI_API_KEY`/`OPENAI_MODEL` for the harness agent's OpenAI-compatible endpoint.

## Architecture

There are two packages, copied from earlier course assignments, plus the Fireworks cookbook. **The harness and scottyrl agents don't share any code.** Connecting them is the core work of the project.

### `harness/` (from Assignment 1): SWE-bench agent scaffold
- `env.py` `Environment`: a synchronous **Sail Sailbox** booted with `sail.Image.from_registry(image)`. `execute(cmd)` returns `{"output", "returncode", ...}`. SWE-bench images need `conda_env="testbed"` and `cwd="/testbed"`. Shell commands run as `bash -c` rather than through Sail's `run(str)`: that uses `sh -lc`, and Debian's `/etc/profile` resets `PATH`, which would undo the conda activation. `max_lifetime_seconds` caps leaked Sailboxes.
- `agent/base.py` `Agent`: a ReAct loop over an **OpenAI-compatible chat API** with native function calling. It includes context compaction (`compact_threshold_tokens`) and skills (`SKILL.md` folders loaded through the `invoke_skill` tool). `agent/code_agent.py` `CodeAgent` holds the system prompt and runs the `execute`/`send_message` tools. The agent submits by writing `patch.txt` in the sandbox.
- `eval/instances.py`: SWE-bench instances are **vendored** under `tasks/swebench/<id>/` (`instance.json`, `problem_statement.md`, `test_patch.diff`), and nothing is fetched at runtime. Adding an instance means adding a directory.
- **Train/test split** (`scripts/build_swebench_data.py`, shared with a teammate, so don't regenerate it casually): `data/swebench_{train,test}.jsonl` plus the id manifest `data/swebench_split.json`. Test = 100 Django SWE-bench Verified instances (no "1-4 hours"); train = 200 Django instances from full SWE-bench minus Verified. Both are stratified to the same version and patch-size mix, at pinned dataset revisions. Build a spec with `Instance(instance_id=t.id, problem_statement=t.goal, **t.info)`; it carries its own `image`, which `resolve_image` uses.
- `eval/harness.py` `evaluate(spec, patch)`: boots the published image, applies the candidate patch and then the test patch, runs the tests, and checks `FAIL_TO_PASS`/`PASS_TO_PASS`. `Report.resolved` is the natural RL reward. Only published images are supported.

### `scottyrl/` (from Assignment 3): agentic RL building blocks
- `types.py` comes first: `Task`, `LLMCall`, `Trajectory`, `TokenSequence`.
- `envs/base.py` `Env`: an **async** interface (`tool_docs`, `initial_observation`, `apply(ToolCall)`). The env owns the step budget (`task.max_steps`). Envs are registered in `envs/__init__.py` `ENV_REGISTRY`. `number_search` and `textcraft` are reference envs.
- `agents/xml_tool_call.py` `XMLToolCallAgent`: one `<tool>name(args)</tool>` call per turn, parsed from text instead of native function calling. The prompt is kept in **token space** so every turn's prompt strictly extends the previous prompt plus its completion. `datagen.py` relies on this "sequence-extension" property to stitch an episode into one masked training sequence, so don't break it with re-tokenization or prompt rewriting mid-episode. That includes harness-style compaction, which breaks it too.
- `policy.py` defines the `Policy` protocol (`render`/`encode`/`complete`), `MockPolicy` for tests, and the chat template `chat_templates/qwen3_5.jinja`.
- Legacy code: `tinker_adapter.py`, `TinkerPolicy`, and the `train/` trainers targeted the old self-hosted Tinker server. No script uses them now, but `tests/test_contracts.py` still covers them.


### Modal RL (`scripts/train_modal.py`)
- One function on 2 GPUs, a synchronous loop per step: `vllm serve` the current weights on GPU 0, run groups of episodes (`XMLToolCallAgent` + `SWEBenchEnv`), compute `compute_group_advantages` and `trajectory_to_training_sequences`, take one clipped-PPO step on GPU 1, save bf16 weights, and restart vLLM.
- `VLLMPolicy` gets the sampled token ids and logprobs from `/v1/completions` (`return_tokens_as_token_ids`). Abandoned episodes, such as ones that hit the context limit, are dropped, not scored 0.
- The HF class comes from the config: `Qwen3_5ForConditionalGeneration`, a vision-language model with hybrid linear attention. The vision tower is frozen. Logits are computed only at action positions (`logits_to_keep`).
- Outputs go to the Modal volume `rl-vs-harness-runs/<run>/`. The 40 val tasks (`harness_opt/results/run2/all/val_ids.json`) are held out of training.
- `SWEBenchEnv` tools are `execute(cmd)` and `submit()`. Running out of steps auto-submits, so every finished episode is graded.

### Fireworks RL (`scripts/train_fireworks.py`; unusable, no training permission)
- `fireworks-training-cookbook` is pinned in `pyproject.toml`; its Python package is `training.*`. The recipe owns the trainer and deployment, weight sync, GRPO advantages, the clipped PPO loss and the optimizer step. We supply the rows and `rollout_fn(row) -> RolloutRun | None`.
- `RolloutSample` holds aligned `tokens`/`logprobs`/`loss_mask` (mask 1 only on policy-generated tokens) plus one scalar `reward`. Return `None` for broken traces; don't use reward 0 for them.
- Qwen3.5-4B has no TITO renderer in the cookbook, so the rollout reuses scottyrl's token-space `XMLToolCallAgent` (strict append-only) through a `FireworksPolicy` that samples via `setup.sampler.sample_with_prompt_tokens`.
- A custom loss, KL or TIS needs a fork of the recipe's train step. `main()` has no loss hook. The `fireworks-training` Claude Code plugin (`research`/`configure`/`debug` skills) has references for this, including `rl-custom-loss.md`.
- Not yet confirmed: that `accounts/fireworks/models/qwen3p5-4b` is trainable, and which training shape to use. Check against the live catalog with an API key.

### `harness_opt/`: harness-optimization loop (done; results in `harness_opt/results/README.md`)
- A harness is a folder: `harness.json` (`graph`: `react`|`single_call`, `step_limit`, `compact_threshold_tokens`), `system.md`, `task.md`, `compaction.md`, `skills/<name>/SKILL.md`. Start config: `configs/a1_react`.
- `run_eval.py <harness> --split train|test --out <dir> [--ids ...] [--limit N]` runs `CodeAgent` per task and grades it, writing `results.csv`. Sandbox size comes from `SAIL_VCPU`/`SAIL_MEMORY_GIB`/`SAIL_DISK_GIB` (default 2/8/32).
- `optimize.py --out <dir> --edit prompt|memory|skills|control[,...]`: an optimizer LLM (`OPTIMIZER_MODEL`, Fireworks by default) edits the harness. Each edit is kept only if the val score does not drop. `skills/submit-task/SKILL.md` is locked. Run it from `harness_opt/`, or put it on the path: it does `from run_eval import ...`.
- Trajectories and logs go to `artifacts/harness_opt/` (gitignored, large). `harness_opt/results/` holds the committed CSVs, patches and histories.

### Placeholders the user will implement (stubs raise `NotImplementedError`, marked `TODO(user)`)
- `scripts/run_harness_eval.py`: the harness-optimization experiment runner (superseded by `harness_opt/run_eval.py`)
- `scripts/train_fireworks.py`: `FireworksPolicy`, `trajectory_to_rollout_run`, `make_rollout_fn` (moot without Fireworks training access)

Fill in these stubs. Don't replace them with your own designs unless asked.

### Bridging the two
`SWEBenchEnv` is a `scottyrl.envs.base.Env` that wraps `harness.env.Environment`. `Environment` is synchronous, so its calls need `asyncio.to_thread` inside the async `apply` (Sail also offers `.aio` twins). The env releases the Sailbox in `close()`, and its terminal reward comes from `harness.eval.harness.evaluate(...).resolved`. To compare fairly, keep in mind that the two agents differ in tool-call format (XML text vs. OpenAI function calling) and context handling (token-space append-only vs. compaction).
