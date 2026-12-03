"""GRPO on SWE-bench with the Fireworks Training API.

Recipe: `training.recipes.async_rl_loop` (fireworks-training-cookbook, pinned in
pyproject). The recipe owns the trainer + deployment, weight sync, grouping, GRPO
advantages, the built-in clipped PPO/GRPO loss and the optimizer step. We own the
rows and `rollout_fn(row) -> RolloutRun | None`.

Rollout plan: Qwen3.5-4B has no TITO renderer, so use a strict append-only adapter.
scottyrl's XMLToolCallAgent already keeps the prompt in token space; back it with a
Policy that samples through `setup.sampler`, run it against SWEBenchEnv, then turn
the scottyrl Trajectory into one RolloutSample (prompt/obs tokens masked 0,
completion tokens masked 1, sampler logprobs aligned).

Custom loss / KL / TIS: `main()` has no loss hook. Fork the recipe's train step
(see the fireworks-training skill reference `rl-custom-loss.md`).

    export FIREWORKS_API_KEY=...   # or put it in .env (gitignored)
    uv run python scripts/train_fireworks.py --training-shape accounts/fireworks/trainingShapes/<shape>
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os

from dotenv import load_dotenv

from scottyrl.policy import Completion
from scottyrl.types import Trajectory, load_tasks
from training.recipes.async_rl_loop import Config, RolloutFn, RolloutSetup, main
from training.utils import DeployConfig, TrainerConfig, WandBConfig
from training.utils.rl.rollout import RolloutRun, RolloutSample

logger = logging.getLogger(__name__)


class FireworksPolicy:
    """scottyrl `Policy` (render / encode / complete) backed by the recipe's sampler."""

    def __init__(self, setup: RolloutSetup, chat_template: str, enable_thinking: bool):
        self.setup = setup  # setup.sampler is borrowed: share it, never close it
        # TODO(user): keep tokenizer = setup.tokenizer; render with the Qwen3.5 template
        # (scottyrl/chat_templates/qwen3_5.jinja), like scottyrl.policy.ChatTemplatePolicy.
        raise NotImplementedError

    def render(self, messages: list[dict], add_generation_prompt: bool = True) -> str:
        raise NotImplementedError  # TODO(user)

    def encode(self, text: str) -> list[int]:
        raise NotImplementedError  # TODO(user)

    async def complete(self, prompt_tokens: list[int]) -> Completion:
        # TODO(user): (await self.setup.sampler.sample_with_prompt_tokens(prompt_tokens, n=1,
        #   max_tokens=..., temperature=..., stop=...))[0] -> SampledCompletion with
        #   full_tokens[prompt_len:] as completion tokens and sampling_logprobs as logprobs.
        raise NotImplementedError


def trajectory_to_rollout_run(traj: Trajectory) -> RolloutRun | None:
    """One episode -> one RolloutRun. Return None for a broken trace (never fake reward 0)."""
    # TODO(user): stitch traj.calls into tokens/logprobs/loss_mask (same idea as scottyrl.datagen);
    # assert the three lists have equal length; reward = traj reward (e.g. resolved -> 1.0).
    raise NotImplementedError


def make_rollout_fn(setup: RolloutSetup) -> RolloutFn:
    """Called once by the recipe; the returned fn is called completions_per_prompt times per row."""

    async def rollout_fn(row: dict) -> RolloutRun | None:
        # TODO(user): Task.from_dict(row) -> SWEBenchEnv + XMLToolCallAgent(FireworksPolicy(setup, ...))
        # -> scottyrl.rollout.run_episode -> trajectory_to_rollout_run. Close the env in finally.
        raise NotImplementedError

    return rollout_fn


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--base-model", default="accounts/fireworks/models/qwen3p5-4b")
    p.add_argument("--tokenizer-model", default="Qwen/Qwen3.5-4B")
    p.add_argument("--training-shape", default=os.environ.get("TRAINING_SHAPE", ""))
    p.add_argument("--train-tasks", default="data/swebench_train.jsonl")
    p.add_argument("--log-path", default="runs/fireworks_swebench_grpo")
    p.add_argument("--policy-job-id", help="reattach an existing trainer job")
    p.add_argument("--deployment-id", help="reattach an existing deployment")
    # TODO(user): tune all of these.
    p.add_argument("--max-rows", type=int, default=100)
    p.add_argument("--epochs", type=int, default=1)
    p.add_argument("--completions-per-prompt", type=int, default=8)
    p.add_argument("--prompt-groups-per-step", type=int, default=4)
    p.add_argument("--max-head-offpolicy-versions", type=int, default=0)
    p.add_argument("--max-concurrency-rollout-sample", type=int, default=32)
    p.add_argument("--learning-rate", type=float, default=1e-5)
    p.add_argument("--temperature", type=float, default=1.0)
    p.add_argument("--max-completion-tokens", type=int, default=2048)
    p.add_argument("--lora-rank", type=int, default=0, help="0 = full-parameter (needs a full-param shape)")
    p.add_argument("--wandb-project", default=os.environ.get("WANDB_PROJECT", "rl-vs-harness"))
    p.add_argument("--skip-cleanup", action="store_true", help="keep trainer + deployment after the run")
    p.add_argument("--output-model-id", help="promote the final checkpoint to this model id")
    return p.parse_args()


def main_cli() -> None:
    load_dotenv()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    args = parse_args()
    if not os.environ.get("FIREWORKS_API_KEY"):
        raise SystemExit("Set FIREWORKS_API_KEY (export it or put it in .env).")
    rows = [t.to_dict() for t in load_tasks(args.train_tasks)]

    config = Config(
        log_path=args.log_path,
        base_model=args.base_model,
        learning_rate=args.learning_rate,
        completions_per_prompt=args.completions_per_prompt,
        prompt_groups_per_step=args.prompt_groups_per_step,
        max_head_offpolicy_versions=args.max_head_offpolicy_versions,
        max_concurrency_rollout_sample=args.max_concurrency_rollout_sample,
        max_completion_tokens=args.max_completion_tokens,
        temperature=args.temperature,
        epochs=args.epochs,
        max_rows=args.max_rows,
        lora_rank=args.lora_rank,
        dcp_save_interval=10,
        cleanup_on_exit=not args.skip_cleanup,
        output_model_id=args.output_model_id,
        trainer=TrainerConfig(job_id=args.policy_job_id, training_shape_id=args.training_shape or None),
        deployment=DeployConfig(deployment_id=args.deployment_id, tokenizer_model=args.tokenizer_model),
        wandb=WandBConfig(project=args.wandb_project),
    )
    # TODO(user): evaluation_fn=..., evaluation_interval=N for periodic val resolve rate.
    asyncio.run(main(config, rollout_fn_factory=make_rollout_fn, rows=rows))


if __name__ == "__main__":
    main_cli()
