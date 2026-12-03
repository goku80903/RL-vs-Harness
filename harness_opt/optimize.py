"""SWE-bench harness optimization: Qwen3.5-4B stays fixed, an optimizer LLM (Kimi K3 Pro) edits the harness folder.

Round 0 scores the starting harness (default: configs/blank, the Assignment 1 prompts) on val. Each round:
  1. run the best harness so far on a fresh batch of SWE-bench train tasks -> round_XX/train/results.csv
  2. send the optimizer the harness files, the history, that CSV and 5-10 failures across failure modes
     (prompts/optimizer_system.md + prompts/optimizer_user.md)
  3. apply the files it returns (or stop if it says stop) and score the new harness on val
  4. save it to harnesses/round_XX (kept even if rejected); keep it if val did not drop, else revert to the best (the optimizer sees the rejection next round)
Stops after --rounds or when the optimizer says stop. Val is carved out of data/swebench_train.jsonl with
a fixed seed (saved to val_ids.json); the shared test split is never touched.

    uv run python harness_opt/optimize.py --out artifacts/harness_opt/run1
Env: OPENAI_BASE_URL/OPENAI_API_KEY/OPENAI_MODEL (Qwen), OPTIMIZER_MODEL (+ optional
OPTIMIZER_BASE_URL/OPTIMIZER_API_KEY; default Fireworks with FIREWORKS_API_KEY), SAIL_API_KEY.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import os
import random
import re
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path

from openai import OpenAI

from run_eval import FIELDS, load_harness, load_instances, resolve_rate, run_batch, save_harness

HERE = Path(__file__).parent
PROMPTS = HERE / "prompts"
HARNESS_FILES = {"harness.json", "system.md", "task.md", "compaction.md"}
# What each --edit group lets the optimizer change: whole files and harness.json keys.
EDIT_GROUPS = {
    "prompt": {"files": {"system.md", "task.md"}, "keys": set()},
    "memory": {"files": {"compaction.md"}, "keys": {"compact_threshold_tokens"}},
    "skills": {"files": set(), "keys": set()},  # skills/<name>/SKILL.md, see apply_edits
    "control": {"files": set(), "keys": {"graph", "step_limit"}},
}
LOCKED = {"skills/submit-task/SKILL.md"}  # the submission procedure is fixed in every run


def describe_editable(groups: list[str]) -> str:
    files = sorted(set().union(*(EDIT_GROUPS[g]["files"] for g in groups)))
    keys = sorted(set().union(*(EDIT_GROUPS[g]["keys"] for g in groups)))
    lines = [f"Edit groups enabled in this run: {', '.join(groups)}."]
    lines.append(f"- Files you may rewrite: {', '.join(files) or 'none'}")
    lines.append(f"- harness.json keys you may change: {', '.join(keys) or 'none (do not touch harness.json)'}")
    lines.append("- Skills: you may add, rewrite or delete skills/<name>/SKILL.md" if "skills" in groups
                 else "- Skills: you may not add, change or delete skills")
    lines.append(f"- Always fixed, never edit: {', '.join(sorted(LOCKED))}")
    lines.append("Edits outside these are rejected, so spend your changes on what is enabled.")
    return "\n".join(lines)


def failure_examples(rows: list[dict], k: int, rng: random.Random) -> list[dict]:
    """Up to k failures, round-robin across outcomes so every failure mode is represented."""
    by = defaultdict(list)
    for r in rows:
        if not r["resolved"]:
            by[r["outcome"]].append(r)
    for g in by.values():
        rng.shuffle(g)
    picked = []
    while len(picked) < k and any(by.values()):
        for g in by.values():
            if g and len(picked) < k:
                picked.append(g.pop())
    return picked


def _clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n // 2] + f"\n[... {len(s) - n} chars cut ...]\n" + s[-n // 2:]


def render_example(row: dict, problem: str) -> str:
    traj_path = Path(row["trajectory"])
    traj = json.loads(traj_path.read_text()) if traj_path.exists() else {}
    tail = []
    if traj.get("prompts"):
        tail = traj["prompts"][-1][-6:]
        if traj.get("responses"):
            tail.append(traj["responses"][-1]["choices"][0]["message"])
    patch_path = traj_path.parent.parent / "patches" / f"{row['instance_id']}.diff"
    patch = patch_path.read_text() if patch_path.exists() else ""
    def turn(m: dict) -> str:
        calls = " ".join(f"<call {c['function']['name']}({c['function'].get('arguments', '')})>"
                         for c in m.get("tool_calls") or [])
        return f"[{m.get('role')}] {_clip(str(m.get('content') or ''), 1500)} {_clip(calls, 1000)}".rstrip()

    tail_txt = "\n".join(turn(m) for m in tail if m.get("role") != "system")
    return (f"### {row['instance_id']} -> {row['outcome']}\n"
            f"Issue (truncated):\n{_clip(problem, 1500)}\n\n"
            f"Submitted patch:\n{_clip(patch, 2000) or '(none)'}\n\n"
            f"Grader: FAIL_TO_PASS {row['f2p_passed']}/{row['f2p_total']}, PASS_TO_PASS broken {row['p2p_broken']}, "
            f"error: {_clip(row['error'], 600) or '-'}\n\n"
            f"Last turns of the episode:\n{_clip(tail_txt, 5000)}")


def render_harness(files: dict[str, str]) -> str:
    return "\n\n".join(f"### {rel}{' (fixed, do not edit)' if rel in LOCKED else ''}\n```\n{text}\n```"
                       for rel, text in files.items())


def apply_edits(files: dict[str, str], edits: dict, groups: list[str] = list(EDIT_GROUPS)) -> dict[str, str]:
    """New harness files after the optimizer's edits, limited to the enabled edit groups;
    validated by a save/load round trip."""
    allowed_files = set().union(*(EDIT_GROUPS[g]["files"] for g in groups))
    allowed_keys = set().union(*(EDIT_GROUPS[g]["keys"] for g in groups))
    new = dict(files)
    for rel, text in edits.items():
        if rel not in HARNESS_FILES and not re.fullmatch(r"skills/[\w-]+/SKILL\.md", rel):
            raise ValueError(f"unknown harness path {rel!r}: use one of {sorted(HARNESS_FILES)} "
                             "or skills/<name>/SKILL.md")
        if rel in LOCKED:
            raise ValueError(f"{rel} is fixed and cannot be edited or deleted")
        if rel.startswith("skills/") and "skills" not in groups:
            raise ValueError(f"skills are not editable in this run ({rel})")
        if rel in {"system.md", "task.md", "compaction.md"} and rel not in allowed_files:
            raise ValueError(f"{rel} is not editable in this run")
        if text is None:
            new.pop(rel, None)
        else:
            new[rel] = text
    cfg = json.loads(new["harness.json"])
    old = json.loads(files["harness.json"])
    if changed := {k for k in old.keys() | cfg.keys() if old.get(k) != cfg.get(k)} - allowed_keys:
        raise ValueError(f"harness.json keys not editable in this run: {sorted(changed)}")
    if cfg.get("graph") not in ("single_call", "react"):
        raise ValueError('harness.json "graph" must be "single_call" or "react"')
    cfg["step_limit"] = min(int(cfg.get("step_limit", 30)), 50)
    new["harness.json"] = json.dumps(cfg, indent=2) + "\n"
    for rel in new:
        if rel.startswith("skills/") and not re.search(r"^---\n.*^name:.*^---", new[rel], re.S | re.M):
            raise ValueError(f"{rel} needs YAML frontmatter with name: and description:")
    with tempfile.TemporaryDirectory() as d:
        save_harness(new, Path(d))
        return load_harness(Path(d))


def ask_optimizer(client: OpenAI, model: str, files: dict[str, str], user: str, out: Path,
                  groups: list[str]) -> tuple[dict, dict]:
    messages = [{"role": "system", "content": (PROMPTS / "optimizer_system.md").read_text()},
                {"role": "user", "content": user}]
    for attempt in range(3):
        resp = client.chat.completions.create(model=model, messages=messages, max_completion_tokens=16000)
        text = resp.choices[0].message.content or ""
        (out / f"optimizer_response_{attempt}.txt").write_text(text)
        try:
            reply = json.loads(re.search(r"\{.*\}", text, re.S).group(0))
            return reply, (files if reply.get("stop") else apply_edits(files, reply.get("files") or {}, groups))
        except Exception as exc:
            messages += [{"role": "assistant", "content": text},
                         {"role": "user", "content": f"Invalid reply ({exc}). Reply with only the JSON object."}]
    raise RuntimeError("optimizer gave no valid reply in 3 attempts")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--start", type=Path, default=HERE / "configs" / "a1_react")
    p.add_argument("--edit", default="prompt,memory,skills,control",
                   help=f"comma-separated edit groups the optimizer may use: {', '.join(EDIT_GROUPS)}")
    p.add_argument("--rounds", type=int, default=20)
    p.add_argument("--n-train", type=int, default=20)
    p.add_argument("--n-val", type=int, default=30)
    p.add_argument("--n-examples", type=int, default=8)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--resume", action="store_true",
                   help="continue a stopped run in --out from its last finished round (same val set)")
    args = p.parse_args()
    groups = [g.strip() for g in args.edit.split(",") if g.strip()]
    if bad := set(groups) - EDIT_GROUPS.keys():
        p.error(f"unknown --edit groups {sorted(bad)}")

    rng = random.Random(args.seed)
    train_all = load_instances("train")
    val = rng.sample(train_all, args.n_val)
    val_ids = {i.instance_id for i in val}
    pool = [i for i in train_all if i.instance_id not in val_ids]
    problems = {i.instance_id: i.problem_statement for i in train_all}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "val_ids.json").write_text(json.dumps(sorted(val_ids), indent=2))
    (args.out / "run_args.json").write_text(json.dumps({**vars(args), "start": str(args.start), "out": str(args.out),
                                                        "edit_groups": groups}, indent=2))

    client = OpenAI(base_url=os.environ.get("OPTIMIZER_BASE_URL", "https://api.fireworks.ai/inference/v1"),
                    api_key=os.environ.get("OPTIMIZER_API_KEY") or os.environ["FIREWORKS_API_KEY"])
    model = os.environ["OPTIMIZER_MODEL"]
    user_tmpl = (PROMPTS / "optimizer_user.md").read_text()

    if args.resume and (args.out / "history.json").exists():
        history = json.loads((args.out / "history.json").read_text())
        best = load_harness(args.out / "best_harness")
        best_val = [h for h in history if h["accepted"]][-1]["val"]
        first = history[-1]["round"] + 1
        for d in (args.out / f"round_{first:02d}", args.out / "harnesses" / f"round_{first:02d}"):
            shutil.rmtree(d, ignore_errors=True)  # the round that was interrupted
        rng.seed(f"{args.seed}-resume-{first}")  # fresh train batches; val stays the same
        print(f"resuming at round {first}, best val {best_val:.1%}", flush=True)
    else:
        first = 1
        best = load_harness(args.start)
        save_harness(best, args.out / "harnesses" / "round_00")
        best_val = resolve_rate(run_batch(best, val, args.out / "round_00" / "val", args.workers))
        history = [{"round": 0, "val": best_val, "accepted": True, "harness": "harnesses/round_00",
                    "changes": f"starting harness {args.start}"}]
        print(f"round 0 val {best_val:.1%}", flush=True)

    def save_state() -> None:
        shutil.rmtree(args.out / "best_harness", ignore_errors=True)
        save_harness(best, args.out / "best_harness")
        (args.out / "history.json").write_text(json.dumps(history, indent=2))

    save_state()
    for k in range(first, args.rounds + 1):
        rd = args.out / f"round_{k:02d}"
        train_rows = run_batch(best, rng.sample(pool, args.n_train), rd / "train", args.workers)
        buf = io.StringIO()
        w = csv.DictWriter(buf, [f for f in FIELDS if f != "trajectory"], extrasaction="ignore")
        w.writeheader()
        w.writerows(train_rows)
        examples = failure_examples(train_rows, args.n_examples, rng)
        user = user_tmpl
        for key, value in {
            "val_rate": f"{best_val:.1%}",
            "editable": describe_editable(groups),
            "harness_files": render_harness(best),
            "history": "\n".join(f"- round {h['round']}: val {h['val']:.1%} "
                                 f"{'accepted' if h['accepted'] else 'REJECTED'}: {h['changes'][:400]}" for h in history),
            "n_train": str(len(train_rows)),
            "train_rate": f"{resolve_rate(train_rows):.1%}",
            "results_csv": buf.getvalue().strip(),
            "examples": "\n\n".join(render_example(r, problems[r["instance_id"]]) for r in examples) or "(none)",
        }.items():
            user = user.replace("{" + key + "}", value)
        (rd / "optimizer_prompt.md").write_text(user)
        reply, cand = ask_optimizer(client, model, best, user, rd, groups)
        if reply.get("stop"):
            print(f"round {k}: optimizer stopped: {str(reply.get('analysis', ''))[:300]}", flush=True)
            break
        save_harness(cand, args.out / "harnesses" / f"round_{k:02d}")
        cand_val = resolve_rate(run_batch(cand, val, rd / "val", args.workers))
        accepted = cand_val >= best_val
        history.append({"round": k, "val": cand_val, "accepted": accepted, "harness": f"harnesses/round_{k:02d}",
                        "analysis": str(reply.get("analysis", "")), "changes": str(reply.get("changes", ""))})
        if accepted:
            best, best_val = cand, cand_val
        save_state()
        print(f"round {k}: train {resolve_rate(train_rows):.1%}, val {cand_val:.1%} "
              f"({'accepted' if accepted else 'rejected'}), best {best_val:.1%}", flush=True)

    save_state()
    print(f"best val {best_val:.1%} -> {args.out}/best_harness")


if __name__ == "__main__":
    main()
