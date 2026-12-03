# RL-vs-Harness

Does a better harness still help a coding agent after reinforcement learning?
We fine-tuned Qwen3.5-4B and optimized its harness independently, then crossed
the resulting weights and harnesses on Django issues from SWE-bench Verified.
The harness controls the agent's prompts, skills, and context compaction.

## Matched test results

Both sets of weights used vLLM and Modal sandboxes. Each condition used the
same 100 held-out Django issues, with one attempt per issue and matched seeds.

| Harness | Base solves | After RL | RL gain (95% paired CI, points) |
| --- | ---: | ---: | ---: |
| Starting | 34 | 36 | +2 (−8 to +12) |
| Jointly optimized | 33 | 44 | +11 (+3 to +19) |
| Skills only | 33 | **46** | +13 (+3 to +23) |
| Prompt only | 39 | 41 | +2 (−6 to +10) |
| Memory only | 37 | 37 | 0 (−7 to +7) |

With the RL weights held fixed, the skills-only harness solved 10 more issues
than the starting harness (95% paired CI +2 to +19 points). The intervals
resample matched issue IDs and reflect variability across issues in this
evaluation. See the [run summary and all 1,000 test grades](results/modal-django-20261130/README.md).

In the earlier [Fireworks harness-only experiment](harness_opt/results/README.md),
the starting and joint harnesses averaged 34.0% and 43.5% across two
single-attempt runs each. The matched Modal base comparison was 34% and 33%.
The reported RL gains come from the comparisons within Modal.

## Experiment design

1. **Harness optimization.** With the Qwen weights frozen, DeepSeek proposed
   edits based on agent failures. A held-out set of 40 Django issues guided
   selection for the prompt-only, skills-only, memory-only, and joint variants.
2. **Fine-tuning.** We used on-policy GRPO with the starting harness for one
   pass over 160 training issues. Each of 40 batches contained four issues with
   four sampled attempts per issue. A patch earned a reward of one if it
   passed the required fix and regression tests, and zero otherwise.
3. **Cross-evaluation.** We paired both base and batch-40 weights with each
   harness. This measures the performance of independently developed harness
   changes after training. The test cases come from the committed
   [split manifest](data/swebench_split.json).

## Repository guide

- [`harness/`](harness/) contains the ReAct coding agent and SWE-bench grader.
- [`harness_opt/`](harness_opt/) contains the harness search and the Fireworks
  test outputs.
- [`modal_rl/`](modal_rl/) contains the training and evaluation implementation
  for the final Modal run. The [evaluation plan](docs/POST_VALIDATION_EVALUATION.md)
  records the job layout and scoring procedure.
- [`results/modal-django-20261130/`](results/modal-django-20261130/) contains the
  aggregate results, per-issue grades, and training and validation summaries.
  The project Modal volume was deleted after the results were archived.

## Local checks

With Python 3.11 or newer and [uv](https://docs.astral.sh/uv/), run the focused
offline tests from the repository root.

```sh
uv run --locked --with modal==1.5.5 pytest -q tests/test_evaluation_handoff.py tests/test_remaining_ablations.py tests/test_harness_agent.py tests/test_harness_env.py
```
