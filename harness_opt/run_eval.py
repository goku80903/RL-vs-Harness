"""Run one harness over SWE-bench instances, grade each patch on Sail, write results.csv.

A harness is a folder (see harness_opt/configs/blank, seeded with the Assignment 1 prompts):
  harness.json                {"graph": "single_call" | "react", "step_limit", "compact_threshold_tokens"}
  system.md                   system message; {machine} {release} {system} {version} filled from the sandbox
  task.md                     user message; {problem_statement} is the issue text
  compaction.md               react only: summarizer system prompt (memory)
  skills/<name>/SKILL.md      react only: skills loaded with invoke_skill
"single_call" sends system+task once and extracts a diff from the reply (no tools, no repo).
"react" runs harness.agent.CodeAgent in the SWE-bench sandbox with these prompts.

    uv run python harness_opt/run_eval.py harness_opt/configs/blank --split test --out artifacts/eval/blank
"""

from __future__ import annotations

import argparse
import csv
import functools
import json
import os
import re
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

import harness.agent.base as agent_base
import harness.eval.harness as grader
from harness.agent import CodeAgent, StepLimitError
from harness.env import Environment
from harness.eval import TestStatus, evaluate
from harness.eval.instances import Instance
from scottyrl.types import load_tasks

load_dotenv()

FIELDS = ["instance_id", "outcome", "resolved", "f2p_passed", "f2p_total", "p2p_broken",
          "steps", "patch_lines", "seconds", "error", "trajectory"]
DEFAULT_COMPACTION_PROMPT = agent_base.COMPACTION_SYSTEM_PROMPT
# Sail's default Sailbox is size "l" (8 vCPU, 64 GiB, 256 GiB disk), far more than one Django task needs.
SANDBOX = {"vcpu_count": int(os.environ.get("SAIL_VCPU", "2")),
           "memory_limit_gib": int(os.environ.get("SAIL_MEMORY_GIB", "8")),
           "disk_limit_gib": int(os.environ.get("SAIL_DISK_GIB", "32"))}
# ponytail: the grader builds its own Environment; patch its module global so grading uses the same size.
grader.Environment = functools.partial(Environment, **SANDBOX)


# ---- harness folders: {relative path: text} ----

def load_harness(root: Path) -> dict[str, str]:
    files = {p.relative_to(root).as_posix(): p.read_text() for p in sorted(root.rglob("*")) if p.is_file()}
    json.loads(files["harness.json"])
    assert "task.md" in files, f"{root} has no task.md"
    return files


def save_harness(files: dict[str, str], root: Path) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)


def _fill(text: str, **values: str) -> str:
    # str.replace, not .format: prompts contain literal braces (JSON, code).
    for k, v in values.items():
        text = text.replace("{" + k + "}", str(v))
    return text


# ---- one episode ----

def load_instances(split: str, ids: list[str] | None = None) -> list[Instance]:
    tasks = load_tasks(Path(__file__).parent.parent / f"data/swebench_{split}.jsonl")
    if ids is not None:
        tasks = [t for t in tasks if t.id in set(ids)]
    return [Instance(instance_id=t.id, problem_statement=t.goal, **t.info) for t in tasks]


def extract_diff(text: str) -> str:
    """The patch in a model reply: a ```diff/```patch block, else everything from the first diff header."""
    m = re.search(r"```(?:diff|patch)\s*\n(.*?)```", text, re.S)
    if m:
        return m.group(1)
    m = re.search(r"^(diff --git |--- a/)", text, re.M)
    return text[m.start():] if m else ""


def _single_call(h: dict, inst: Instance, traj: Path) -> tuple[str, int]:
    client = OpenAI(max_retries=int(os.environ.get("OPENAI_MAX_RETRIES", "5")))
    system = _fill(h["files"].get("system.md", ""), machine="unknown", release="unknown", system="unknown", version="unknown")
    messages = [m for m in ({"role": "system", "content": system.strip()},
                            {"role": "user", "content": _fill(h["files"]["task.md"], problem_statement=inst.problem_statement)})
                if m["content"]]
    resp = client.chat.completions.create(model=os.environ["OPENAI_MODEL"], messages=messages, max_completion_tokens=8192)
    traj.write_text(json.dumps({"prompts": [messages], "responses": [resp.model_dump(mode="json")]}, indent=2))
    return extract_diff(resp.choices[0].message.content or ""), 1


def _react(h: dict, inst: Instance, traj: Path) -> tuple[str, int]:
    skills = h["root"] / "skills"
    with Environment(image=inst.image, cwd="/testbed", conda_env="testbed", **SANDBOX) as env:
        agent = CodeAgent(
            task=inst.problem_statement, environment=env, logs_save_path=str(traj),
            step_limit=h["config"].get("step_limit", 30), auto_stop_environment=False,
            compact_threshold_tokens=h["config"].get("compact_threshold_tokens"),
            skills_path=str(skills) if any(skills.glob("*/SKILL.md")) else None,
        )
        system = _fill(h["files"].get("system.md", ""), machine=env.machine, release=env.release,
                       system=env.system, version=env.version)
        if agent.skills:  # same catalog wording as Assignment 1's CodeAgent
            catalog = "\n".join(s["metadata"] for s in agent.skills.values())
            system += ("\nReusable skills are available. Call `invoke_skill` with a skill's name to load its "
                       f"instructions.\n\n<skills>\n{catalog}\n</skills>\n")
        agent.system_prompt = system
        agent.task_prompt = _fill(h["files"]["task.md"], problem_statement=inst.problem_statement)
        step_limited = False
        try:
            agent.run()
        except StepLimitError:
            step_limited = True
        # The agent submits patch.txt; fall back to the working-tree diff (untracked patch.txt excluded).
        out = env.execute("cat patch.txt 2>/dev/null")
        patch = out["output"] if out["returncode"] == 0 and out["output"].strip() else \
            env.execute("git -c core.pager=cat diff")["output"]
        if step_limited and not patch.strip():
            raise StepLimitError(agent.steps_taken)
        return patch, agent.steps_taken


def _capacity_retry(fn, *args):
    """Run fn, waiting out Sail capacity refusals (account vCPU cap) instead of recording them as failures.
    They happen at sandbox creation, before any work, so a retry loses nothing."""
    for attempt in range(60):
        try:
            return fn(*args)
        except Exception as exc:
            if type(exc).__name__ != "SailboxCreationError" or "limit" not in str(exc) or attempt == 59:
                raise
            time.sleep(30)


def run_episode(h: dict, inst: Instance, out_dir: Path) -> dict:
    traj = out_dir / "trajectories" / f"{inst.instance_id}.json"
    row = {"instance_id": inst.instance_id, "resolved": 0, "f2p_passed": 0, "f2p_total": len(inst.fail_to_pass),
           "p2p_broken": 0, "steps": 0, "patch_lines": 0, "error": "", "trajectory": str(traj)}
    t0 = time.time()

    def done(outcome: str, **kw) -> dict:
        row.update(outcome=outcome, seconds=round(time.time() - t0), **kw)
        return row

    try:
        graph = _single_call if h["config"]["graph"] == "single_call" else _react
        patch, row["steps"] = _capacity_retry(graph, h, inst, traj)
    except StepLimitError as exc:
        return done("step_limit", steps=exc.args[0] if exc.args else 0)
    except Exception as exc:
        traj.with_suffix(".err").write_text(traceback.format_exc())
        return done("agent_error", error=f"{type(exc).__name__}: {exc}"[:500])
    row["patch_lines"] = len(patch.splitlines())
    (out_dir / "patches" / f"{inst.instance_id}.diff").write_text(patch)
    if not patch.strip():
        return done("empty_patch")
    try:
        rep = _capacity_retry(evaluate, inst, patch if patch.endswith("\n") else patch + "\n")
    except Exception as exc:
        return done("grading_error", error=f"{type(exc).__name__}: {exc}"[:500])
    row["f2p_passed"] = sum(s is TestStatus.PASSED for s in rep.fail_to_pass.values())
    row["p2p_broken"] = sum(s is not TestStatus.PASSED for s in rep.pass_to_pass.values())
    if rep.resolved:
        outcome = "resolved"
    elif not rep.patch_applied:
        outcome = "patch_did_not_apply"
    elif rep.error:
        outcome = "grading_error"
    elif row["f2p_passed"] < row["f2p_total"]:
        outcome = "tests_still_fail"
    else:
        outcome = "broke_existing_tests"
    return done(outcome, resolved=int(rep.resolved), error=rep.error[:500])


def run_batch(files: dict[str, str], instances: list[Instance], out_dir: Path, workers: int = 8) -> list[dict]:
    """Snapshot the harness into out_dir/harness, run every instance, write out_dir/results.csv."""
    root = out_dir / "harness"
    save_harness(files, root)
    for d in ("trajectories", "patches"):
        (out_dir / d).mkdir(parents=True, exist_ok=True)
    h = {"root": root, "files": files, "config": json.loads(files["harness.json"])}
    # ponytail: the compaction prompt is a module global in harness.agent.base, so batches run one at a time.
    agent_base.COMPACTION_SYSTEM_PROMPT = files.get("compaction.md") or DEFAULT_COMPACTION_PROMPT
    with ThreadPoolExecutor(workers) as pool:
        rows = list(pool.map(lambda i: run_episode(h, i, out_dir), instances))
    with open(out_dir / "results.csv", "w", newline="") as f:
        w = csv.DictWriter(f, FIELDS)
        w.writeheader()
        w.writerows(rows)
    return rows


def resolve_rate(rows: list[dict]) -> float:
    return sum(r["resolved"] for r in rows) / max(1, len(rows))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("harness", type=Path, help="harness folder")
    p.add_argument("--split", choices=["train", "test"], default="test")
    p.add_argument("--ids", nargs="*", help="only these instance ids")
    p.add_argument("--limit", type=int)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    instances = load_instances(args.split, args.ids)[: args.limit]
    rows = run_batch(load_harness(args.harness), instances, args.out, args.workers)
    print(f"resolved {sum(r['resolved'] for r in rows)}/{len(rows)} ({resolve_rate(rows):.1%}) -> {args.out}/results.csv")


if __name__ == "__main__":
    main()
