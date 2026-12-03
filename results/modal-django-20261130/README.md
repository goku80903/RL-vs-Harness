# Matched Modal evaluation on Django SWE-bench Verified

We evaluated the base and batch-40 RL checkpoints with five harnesses on the
same 100 held-out Django issues, with one attempt per issue and matched seeds.
Both checkpoints used the same vLLM serving and Modal sandbox evaluation code.
The base model was Qwen3.5-4B at revision
`851bf6e806efd8d0a36b00ddf55e13ccb7b8cd0a`. The final RL checkpoint was
`step-40-3281a50f`.

| Harness | Base solved | RL solved | RL gain in points (95% paired CI) |
| --- | ---: | ---: | ---: |
| Starting | 34 | 36 | +2 (−8 to +12) |
| Jointly optimized | 33 | 44 | +11 (+3 to +19) |
| Skills only | 33 | 46 | +13 (+3 to +23) |
| Prompt only | 39 | 41 | +2 (−6 to +10) |
| Memory only | 37 | 37 | 0 (−7 to +7) |

Skills-only resolved ten additional issues over the starting harness with RL
weights (95% paired interval +2 to +19 points). Confidence intervals use
4,000 bootstrap resamples of matched issue IDs with random seed 768. They
measure variation across issues in this evaluation.

The [earlier Fireworks experiment](../../harness_opt/results/README.md)
reported 43.5 solves out of 100 for the joint harness, averaged over two
single-attempt runs with base weights. Its serving and sandbox setup differed.
Use the Modal scores for matched comparisons across checkpoints.

## Files

- [summary.json](summary.json) contains the verified outcome for every issue and
  condition, checkpoint IDs, solve counts, and paired intervals.
- [test-issues.csv](test-issues.csv) contains all 1,000 test grades with issue ID,
  sampling seed, step counts, and token usage.
- [validation-issues.csv](validation-issues.csv) contains the grades for the
  40-issue validation split at batches 20 and 40. Both checkpoints solved 11
  issues with the starting harness.
- [training-batches.csv](training-batches.csv) summarizes 640 rollouts in 40
  batches. Each batch used four issues and four rollouts per issue.

The launch code is in [modal_rl](../../modal_rl). The published archive
contains the evaluation results and identifies the checkpoint used to produce
them. Patch-level episode records were saved locally and the project Modal
volume was deleted at closeout.
