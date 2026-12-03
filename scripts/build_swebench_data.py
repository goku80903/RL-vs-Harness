"""Write data/swebench_{train,test}.jsonl (scottyrl Task format) and data/swebench_split.json.

Split (all django/django, so train and test share one codebase, test runner and image family):
  test  = SWE-bench Verified, minus the "1-4 hours" difficulty bucket
  train = full SWE-bench test split minus every Verified instance (no overlap by construction)
Both are filtered the same way (Django 3.0-5.0, gold patch touches <=2 files and <=40 lines),
then sampled per stratum (version x gold-patch size) so train mirrors test's mix.

Each line: {"goal": problem statement, "id": instance_id, "max_steps": N, "info": {...}}.
`info` holds every other `harness.eval.instances.Instance` field, so
`Instance(instance_id=t.id, problem_statement=t.goal, **t.info)` gives an `evaluate`-ready spec.
Gold patches are left out on purpose; fetch them from the pinned dataset revisions if needed.

    uv run python scripts/build_swebench_data.py [--n-train 200 --n-test 100 --seed 0]
"""

from __future__ import annotations

import argparse
import json
import random
import re
from collections import defaultdict
from pathlib import Path

import pyarrow.parquet as pq
from huggingface_hub import hf_hub_download

from scottyrl.types import Task, save_tasks

FULL = ("princeton-nlp/SWE-bench", "e48e2bd1e9fecd5bbd641e9414ac59da9f2e69f6")
VERIFIED = ("princeton-nlp/SWE-bench_Verified", "c104f840cc67f8b6eec6f759ebc8b2693d585d4a")
VERSIONS = {"3.0", "3.1", "3.2", "4.0", "4.1", "4.2", "5.0"}
MAX_FILES, MAX_LINES = 2, 40
LINE_BUCKETS = ((1, 5), (6, 15), (16, MAX_LINES))
# SWE-bench's own Django command (harness/constants/python.py, all versions >= 2.0).
# Its eval_commands export a UTF-8 locale; C.UTF-8 needs no locale-gen on Ubuntu.
TEST_CMD = "LANG=C.UTF-8 LC_ALL=C.UTF-8 PYTHONIOENCODING=utf8 {python} ./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1"
NON_TEST_EXTS = (".json", ".png", "csv", ".txt", ".md", ".jpg", ".jpeg", ".pkl", ".yml", ".yaml", ".toml")


def load(repo_rev: tuple[str, str]) -> list[dict]:
    repo, rev = repo_rev
    path = hf_hub_download(repo, "data/test-00000-of-00001.parquet", repo_type="dataset", revision=rev)
    return pq.read_table(path).to_pylist()


def patch_size(patch: str) -> tuple[int, int]:
    files = len(re.findall(r"^diff --git", patch, re.M))
    lines = sum(1 for l in patch.splitlines() if l[:1] in "+-" and not l.startswith(("+++", "---")))
    return files, lines


def test_directives(test_patch: str) -> list[str]:
    """Django test labels from the test patch, as SWE-bench's get_test_directives builds them."""
    out = []
    for d in re.findall(r"diff --git a/.* b/(.*)", test_patch):
        if d.endswith(NON_TEST_EXTS):
            continue
        d = d.removesuffix(".py").removeprefix("tests/").replace("/", ".")
        out.append(d)
    return out


def stratum(row: dict) -> tuple[str, int]:
    _, lines = patch_size(row["patch"])
    return row["version"], next(i for i, (lo, hi) in enumerate(LINE_BUCKETS) if lo <= lines <= hi)


def eligible(row: dict) -> bool:
    files, lines = patch_size(row["patch"])
    return (
        row["repo"] == "django/django"
        and row["version"] in VERSIONS
        and files <= MAX_FILES
        and 1 <= lines <= MAX_LINES
        and json.loads(row["FAIL_TO_PASS"])
        and test_directives(row["test_patch"])
    )


def stratified(rows: list[dict], n: int, target: dict, rng: random.Random) -> list[dict]:
    """Sample n rows so each stratum's share matches `target` (stratum -> fraction), largest remainder."""
    groups = defaultdict(list)
    for r in rows:
        groups[stratum(r)].append(r)
    for g in groups.values():
        rng.shuffle(g)
    exact = {s: n * p for s, p in target.items()}
    quota = {s: min(int(q), len(groups[s])) for s, q in exact.items()}
    for s in sorted(exact, key=lambda s: exact[s] - int(exact[s]), reverse=True):
        if sum(quota.values()) >= n:
            break
        if quota[s] < len(groups[s]):
            quota[s] += 1
    picked = [r for s, q in quota.items() for r in groups[s][:q]]
    # A short stratum leaves a gap: fill it at random from what is left.
    leftover = [r for s, g in groups.items() for r in g[quota.get(s, 0):]]
    rng.shuffle(leftover)
    picked += leftover[: n - len(picked)]
    if len(picked) < n:
        raise ValueError(f"only {len(picked)} eligible rows for n={n}")
    return sorted(picked, key=lambda r: r["instance_id"])


def to_task(row: dict, max_steps: int) -> Task:
    image = f"swebench/sweb.eval.x86_64.{row['instance_id']}:latest".replace("__", "_1776_").lower()
    info = {
        "repo": row["repo"],
        "version": row["version"],
        "base_commit": row["base_commit"],
        "image": image,
        "framework": "django",
        "test_cmd": f"{TEST_CMD} {' '.join(test_directives(row['test_patch']))}",
        "test_patch": row["test_patch"],
        "fail_to_pass": json.loads(row["FAIL_TO_PASS"]),
        "pass_to_pass": json.loads(row["PASS_TO_PASS"]),
        "cwd": "/testbed",
    }
    return Task(goal=row["problem_statement"], id=row["instance_id"], max_steps=max_steps, info=info)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--n-train", type=int, default=200)
    p.add_argument("--n-test", type=int, default=100)
    p.add_argument("--max-steps", type=int, default=40)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", default="data")
    args = p.parse_args()
    rng = random.Random(args.seed)

    verified = load(VERIFIED)
    verified_ids = {r["instance_id"] for r in verified}
    test_pool = [r for r in verified if eligible(r) and r["difficulty"] != "1-4 hours"]
    train_pool = [r for r in load(FULL) if eligible(r) and r["instance_id"] not in verified_ids]

    share = defaultdict(float)
    for r in test_pool:
        share[stratum(r)] += 1 / len(test_pool)
    test = stratified(test_pool, args.n_test, share, rng)
    train = stratified(train_pool, args.n_train, share, rng)
    assert not {r["instance_id"] for r in train} & {r["instance_id"] for r in test}

    out = Path(args.out)
    save_tasks([to_task(r, args.max_steps) for r in train], out / "swebench_train.jsonl")
    save_tasks([to_task(r, args.max_steps) for r in test], out / "swebench_test.jsonl")
    manifest = {
        "sources": {"train": f"{FULL[0]}@{FULL[1]} (test split) minus Verified", "test": f"{VERIFIED[0]}@{VERIFIED[1]}"},
        "filters": {"repo": "django/django", "versions": sorted(VERSIONS), "max_files": MAX_FILES,
                    "max_lines": MAX_LINES, "test_excludes_difficulty": ["1-4 hours"]},
        "strata": "version x gold-patch changed lines " + str(LINE_BUCKETS),
        "seed": args.seed,
        "pool_sizes": {"train": len(train_pool), "test": len(test_pool)},
        "train": [r["instance_id"] for r in train],
        "test": [r["instance_id"] for r in test],
        "test_difficulty": {r["instance_id"]: r["difficulty"] for r in test},
    }
    (out / "swebench_split.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"train {len(train)}/{len(train_pool)}  test {len(test)}/{len(test_pool)}  -> {out}/")


if __name__ == "__main__":
    main()
