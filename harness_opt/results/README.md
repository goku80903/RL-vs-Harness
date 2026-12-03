# Harness optimization results (Qwen3.5-4B, SWE-bench Django)

The model is fixed; an optimizer LLM rewrites the harness. Every score is a graded patch:
FAIL_TO_PASS must pass and PASS_TO_PASS must keep passing.

## Setup
- **Model**: Qwen3.5-4B on a Fireworks on-demand H200. **Optimizer**: `deepseek-v4p1-flash` (Fireworks).
- **Data** (`data/swebench_split.json`, shared split): train = 200 Django tasks from full SWE-bench
  (40 of them held out as val, seed 0, `run2/*/val_ids.json`); test = 100 Django SWE-bench Verified tasks.
- **Starting harness**: `harness_opt/configs/a1_react`. It has the Assignment 1 prompts and `submit-task`
  skill on the react graph, step_limit 50, and compaction at 16k tokens.
- **Loop** (`harness_opt/optimize.py`): each round runs the best harness on 40 fresh train tasks, sends the
  results CSV and 8 failure examples to the optimizer, scores its edit on val, and keeps it if val did not drop.
- **Tracks** (`--edit`): `prompt` (system.md, task.md), `memory` (compaction.md plus the compaction
  threshold), `skills` (skills/*), and `all` (all three). The graph and step limit are fixed.
  `skills/submit-task` is locked in every track. 8 rounds per track.

## Test set (100 Verified tasks, all harnesses on the same tasks)

| Harness | Resolved | vs start | 95% CI (paired bootstrap) |
|---|---|---|---|
| start (`a1_react`), 2 runs: 35, 33 | 34.0% | | |
| memory best (r7) | 33% | -1.0 | [-9.5, +7.5] |
| combined (prompt r1 + memory r7 + skills r8) | 40% | +6.0 | [-1.5, +13.5] |
| prompt best (r1) | 41% | +7.0 | [-1.5, +15.5] |
| skills best (r8) | 43% | +9.0 | [+1.5, +16.5] |
| **all best (r8), 2 runs: 44, 43** | **43.5%** | **+9.5** | **[+3.0, +15.5]** |

Two runs of the same harness agree on only 72-75 of the 100 tasks, so single-run gaps of a few points are noise.

## Findings (base model, before any RL)
1. Joint optimization (`all`) and skills give clear gains. Prompt edits are borderline. Memory edits do
   not help: 6 of 7 memory edits scored below the start on val, and the accepted one is flat on test.
2. **Sub-additive**: the single-track gains sum to +15 points, but combining their best files gives only +6.
   That is below prompt-only or skills-only, probably because the prompt workflow and the `work-issue`
   skill give overlapping, slightly different instructions.
3. Joint optimization (43.5%) beats combining the independently optimized parts (40%), within noise.
4. What worked: a bounded find -> minimal edit + py_compile -> save patch.txt early -> submit workflow,
   and one lean "start here" skill with the exact Django test command. What did not: extra skills, rewritten
   summary templates, threshold changes, and very strict "edit by call N" rules.
5. Selection noise: picking the best of about 8 edits on a 40-task val inflates val scores (winner's curse).
   On fresh train tasks (full SWE-bench) the winners were roughly flat (start 24.1%, all ~27%). On Verified
   test tasks they gained 6-9 points, and the baseline itself is 34% there versus 24% on train. One reading
   is that the harness edits help more when tasks are well specified. This is untested.

Not answered yet: whether RL absorbs these edits, and whether harness optimization and RL combine. That
needs an RL-trained model rerun on these harnesses.

## Files
- `test/<run>/results.csv` and `test/<run>/patches/`: per-task outcome and the submitted patch for each test run.
- `run2/<track>/history.json`: every round's val score, accepted flag, and the optimizer's analysis and changes.
- `run2/<track>/harnesses/round_XX/`: the harness each round produced (round_00 is the start).
  `run2/combined/` is the combined harness.
- `run2/<track>/round_XX/{train,val}/results.csv`: per-task outcomes for each round.
- `run1/`: the earlier single run (all edits allowed, started from the one-call blank graph, train 20 / val 30,
  16 rounds; best val 33%). The run2 rounds that hit Sail's vCPU cap were rolled back and rerun.
- Trajectories are not included (about 7 GB). They stay locally under `artifacts/harness_opt/`.

Reproduce a test run: `uv run python harness_opt/run_eval.py harness_opt/results/run2/all/harnesses/round_08 --split test --out <dir>`
(needs `.env` with Fireworks and Sail keys; `OPENAI_MODEL` must point at a live Qwen3.5-4B deployment).
