"""Course ReAct agent and Django grader, operating on separate Modal sandboxes."""

import json
import math
import os
import shlex
import time
from contextlib import contextmanager
from types import SimpleNamespace

import modal
from harness.agent import CodeAgent, StepLimitError
import harness.agent.base as agent_base
from harness.eval.harness import Report, _grade


class Testbed:
    def __init__(self, sandbox):
        self.sandbox = sandbox

    def execute(self, command, cwd=None, timeout=None, shell=True, env=None, **_):
        if shell is False:
            args = shlex.split(command) if isinstance(command, str) else command
        else:
            args = ["bash", "-c", command if isinstance(command, str) else shlex.join(command)]
        process = self.sandbox.exec(*args, workdir=cwd or "/testbed", env=env or {},
                                    timeout=min(600, max(1, math.ceil(timeout or 120))))
        stdout, stderr = process.stdout.read(), process.stderr.read()
        code = process.wait()
        return dict(output=stdout + stderr, stdout=stdout, stderr=stderr,
                    returncode=code, exception_info="")


@contextmanager
def testbed(record):
    info = record["info"]
    ttl = 7200
    if "EVAL_STOP_AT" in os.environ:
        ttl = min(ttl, int(float(os.environ["EVAL_STOP_AT"]) - time.time()))
        if ttl < 1:
            raise TimeoutError("Evaluation deadline reached")
    sb = modal.Sandbox.create(
        "sleep", "7200", image=modal.Image.from_registry(info["image"]),
        cpu=(1, 1), memory=(4096, 4096), timeout=ttl, block_network=True,
        env={"PATH": "/opt/miniconda3/envs/testbed/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"},
    )
    try:
        env = Testbed(sb)
        actual = env.execute("git rev-parse HEAD")
        if actual["stdout"].strip() != info["base_commit"]:
            # Published SWE-bench images may add a setup commit changing file modes.
            # Compare tracked blobs so that packaging metadata is allowed.
            verify = (
                "import subprocess,sys; "
                "r=subprocess.run(['git','diff','--raw','--no-abbrev',sys.argv[1],'HEAD'],"
                "stdout=subprocess.PIPE,stderr=subprocess.PIPE,universal_newlines=True,check=True); "
                "changed=[x for x in r.stdout.splitlines() if x.split()[2]!=x.split()[3]]; "
                "print('content differences',len(changed)); sys.exit(bool(changed))"
            )
            result = env.execute(["/opt/miniconda3/envs/testbed/bin/python", "-c",
                                  verify, info["base_commit"]], shell=False)
            if result["returncode"]:
                raise RuntimeError(f"Testbed content differs for {record['id']}: {result}")
        env.system, env.release, env.version, env.machine = env.execute(
            "uname -s; uname -r; uname -v; uname -m")["stdout"].splitlines()
        yield env
    finally:
        sb.terminate()


def grade(record, patch):
    info = record["info"]
    with testbed(record) as env:
        return _grade(env, Report(task_id=record["id"], patch_applied=patch is None),
                      test_patch=info["test_patch"], patch=patch,
                      test_cmd=info["test_cmd"].replace("{python}", "/opt/miniconda3/envs/testbed/bin/python"),
                      fail_to_pass=info["fail_to_pass"], pass_to_pass=info["pass_to_pass"],
                      timeout=600, framework="django")


def episode(record, harness, capture, seed):
    started = time.monotonic()
    config = json.loads((harness / "harness.json").read_text())
    # A batch runs a single immutable harness in all its threads.
    agent_base.COMPACTION_SYSTEM_PROMPT = (harness / "compaction.md").read_text()
    turns = []
    prompt_tokens = completion_tokens = requests = 0
    with testbed(record) as env:
        agent = CodeAgent(task=record["goal"], environment=env, model="policy",
                          step_limit=config["step_limit"], auto_stop_environment=False,
                          compact_threshold_tokens=config["compact_threshold_tokens"],
                          skills_path=str(harness / "skills"))
        template = (harness / "system.md").read_text()
        for key in ("system", "version", "release", "machine"):
            template = template.replace("{" + key + "}", getattr(env, key))
        if agent.skills:
            catalog = "\n".join(s["metadata"] for s in agent.skills.values())
            template += ("\nReusable skills are available. Call `invoke_skill` with a skill's name to load its "
                         f"instructions.\n\n<skills>\n{catalog}\n</skills>\n")
        agent.system_prompt = template
        agent.task_prompt = (harness / "task.md").read_text().replace("{problem_statement}", record["goal"])
        client = agent.client

        def sample(**kwargs):
            nonlocal prompt_tokens, completion_tokens, requests
            response = client.chat.completions.create(
                **kwargs, temperature=1.0, top_p=1.0, seed=seed + requests,
                extra_body={"return_token_ids": capture})
            requests += 1
            prompt_tokens += response.usage.prompt_tokens
            completion_tokens += response.usage.completion_tokens
            if capture:
                prompt, answer = response.prompt_token_ids, response.choices[0].token_ids
                if not prompt or not answer:
                    raise RuntimeError("Sampler did not return the original prompt and completion IDs")
                turns.append((prompt, answer))
            return response

        agent.client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=sample)))
        limited = False
        try:
            try:
                agent.run()
            except StepLimitError:
                limited = True
            result = env.execute("if test -s patch.txt; then cat patch.txt; else git -c core.pager=cat diff; fi")
            if result["returncode"]:
                raise RuntimeError("Failed to read the candidate patch")
            patch = result["stdout"]
        finally:
            client.close()
    report = grade(record, patch.rstrip("\n") + "\n") if patch.strip() else None
    reward = int(bool(report and report.resolved))
    return dict(id=record["id"], reward=reward, turns=turns, steps=agent.steps_taken,
                limited=limited, seconds=round(time.monotonic() - started, 2), seed=seed,
                prompt_tokens=prompt_tokens, completion_tokens=completion_tokens,
                error=report.error if report else "empty patch", patch=patch)
