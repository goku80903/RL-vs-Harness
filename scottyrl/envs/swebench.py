"""SWE-bench env for RL: wraps a harness.env.Environment sandbox.

Task layout (data/swebench_{train,test}.jsonl, built by scripts/build_swebench_data.py):
    goal = problem statement, id = instance_id, info = {image, test_patch,
    fail_to_pass, pass_to_pass, framework, test_cmd, ...}

Tools: execute(cmd) runs bash in /testbed; submit() grades `git diff`. When the step
budget runs out the env grades the diff anyway, so every finished episode gets a
real 0/1 reward.

Reward: harness.eval.harness.evaluate(...).resolved on the final patch, graded in a
fresh sandbox (the agent cannot touch the graded tests).
"""

from __future__ import annotations

import asyncio
import functools
import os

import harness.eval.harness as grader
from harness.env import Environment
from harness.eval import evaluate
from harness.eval.instances import Instance
from scottyrl.envs.base import Env
from scottyrl.types import Observation, ToolCall

# Same sizing as harness_opt/run_eval.py: Sail's default Sailbox (8 vCPU) is far more than a Django task needs.
SANDBOX = {"vcpu_count": int(os.environ.get("SAIL_VCPU", "2")),
           "memory_limit_gib": int(os.environ.get("SAIL_MEMORY_GIB", "8")),
           "disk_limit_gib": int(os.environ.get("SAIL_DISK_GIB", "32"))}
# ponytail: the grader builds its own Environment; patch its module global so grading uses the same size.
grader.Environment = functools.partial(Environment, **SANDBOX)

MAX_OUTPUT_CHARS = 4000
COMMAND_TIMEOUT = 180

TOOL_DOCS = """\
execute(cmd: str): run a bash command in the repository (/testbed) and see its
  output. Example: <tool>execute("grep -rn 'def get_prep_value' django/db/models/fields/__init__.py")</tool>
  To edit files, use sed, python -c, or a heredoc (cat > file <<'EOF' ... EOF).
submit(): finish. Your current changes (`git diff`) are graded against hidden
  tests. Example: <tool>submit()</tool>"""


def _clip(text: str) -> str:
    if len(text) <= MAX_OUTPUT_CHARS:
        return text
    half = MAX_OUTPUT_CHARS // 2
    return f"{text[:half]}\n... [{len(text) - MAX_OUTPUT_CHARS} chars cut] ...\n{text[-half:]}"


class SWEBenchEnv(Env):
    def __init__(self, task):
        super().__init__(task)
        self.instance = Instance(instance_id=task.id, problem_statement=task.goal, **task.info)
        self.sandbox: Environment | None = None

    @property
    def tool_docs(self) -> str:
        return TOOL_DOCS

    async def initial_observation(self) -> str:
        return (
            "The repository is checked out at /testbed with its dependencies installed. "
            "Fix the issue above with a minimal change to the source code (do not edit tests), "
            f"then call submit(). You have {self.task.max_steps} tool calls."
        )

    async def _reset_state(self) -> None:
        await self.close()
        self.sandbox = await asyncio.to_thread(
            Environment, image=self.instance.image, cwd="/testbed", conda_env="testbed", **SANDBOX
        )

    async def apply(self, call: ToolCall) -> Observation:
        if call.name == "submit":
            return await self._submit()
        if call.name != "execute" or len(call.args) != 1 or not isinstance(call.args[0], str):
            obs = Observation(text="Unknown tool or bad arguments. Use execute(\"<bash>\") or submit().")
        else:
            result = await asyncio.to_thread(self.sandbox.execute, call.args[0], timeout=COMMAND_TIMEOUT)
            obs = Observation(text=f"exit code {result['returncode']}\n{_clip(result['output'])}")
        if self._steps_used >= self.task.max_steps:
            # Last step: grade what is there instead of ending on reward 0 unseen.
            return await self._submit(prefix=obs.text + "\n(Out of steps; submitting your changes.)\n")
        return obs

    async def _submit(self, prefix: str = "") -> Observation:
        diff = (await asyncio.to_thread(self.sandbox.execute, "git -c core.pager=cat diff"))["output"]
        await self.close()  # free the agent's sandbox before booting the grader's
        if not diff.strip():
            return Observation(text=prefix + "No changes to grade.", reward=0.0, done=True)
        report = await asyncio.to_thread(evaluate, self.instance, diff)
        resolved = bool(report.resolved)
        return Observation(text=prefix + f"Graded: {'resolved' if resolved else 'not resolved'}.",
                           reward=float(resolved), done=True)

    async def close(self) -> None:
        if self.sandbox is not None:
            sandbox, self.sandbox = self.sandbox, None
            await asyncio.to_thread(sandbox.stop)
