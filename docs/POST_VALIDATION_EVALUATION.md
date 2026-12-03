# Post-validation evaluation plan for the December 2 poster

**Completed run.** All five harnesses were evaluated with both base and final
RL weights on 100 matched test issues. See the
[archived evaluation results](../results/modal-django-20261130/README.md).
The last coordinator in `modal_rl/remaining_ablations.py` used the approved
$650 project cap and resumed the missing prompt grades before running memory.

**December 2 ablation update.** The user lifted the noon deadline for skills, prompt and memory after the final core grade. The replacement coordinator uses `ablation-schedule.json` and starts each pair subject to the $500 project cap. It reserves eight slots at $9 per hour, retains a $15 buffer, and accounts for each shard through its recorded completion plus one minute. The first budget anchor includes $8 above the billed total to cover the single recovery shard and coordinator. The original noon rules below describe the earlier core run.

## Question and checkpoint

Does the jointly optimized harness still improve the Django solve rate after one pass of GRPO with the starting harness? Evaluate the base Qwen3.5-4B revision and the weights used for the batch-40 validation. Record the midpoint/final validation winner separately. Keep the endpoint definition fixed even if the midpoint wins validation or batch 40 produces no gradient.

## Automatic handoff

A detached CPU function in `cmu-swebench-poster-test` polls the shared Modal Volume every 45 seconds. It checks that the trainer has completed all 40 batches, marked batch 40 validated, and settled its last training budget reservation. Before admitting test work it checks that the final model exists and that all 40 expected validation records have the correct issue ID, seed and binary reward. Preflight and the validation smoke have separate modes. The production trigger is a one-time call, with no dependency on the laptop and no recurring schedule.

## Order and parallelism

1. **Core interaction.** Run base/starting, base/joint, RL/starting and RL/joint on the same 100 held-out Django SWE-bench Verified issues. Assign two shards of 50 issues to each condition. Each of the eight H200 workers serves one model/harness combination and runs up to eight independent episodes at a time. Actual concurrency depends on workspace capacity.
2. **Skills.** If time and project funds permit, compare base/skills with RL/skills on all 100 issues. Use four shards of 25 per condition. Reuse the two starting-harness results from the core comparison.
3. **Prompt, then memory.** Apply the same paired design and admission check to each category in turn. Each completed pair adds 200 attempts. The core requires 400 attempts, and all four stages together require 1,000.
4. **Separate future experiment.** Training with the optimized harness and evaluating the resulting checkpoint with and without its edits requires a second fine-tune. These scheduled jobs cover cross-evaluation of the existing training run.

## Pairing, scoring and output

Pin the model revision, harness definitions and checkpoint. Every issue gets seed 33000 plus its index in the sorted full 100-issue panel, independent of shard, harness and retry. The existing evaluator uses temperature 1, one attempt, the project's SWE-bench patch grader and eight concurrent episodes per worker. Completed episode files include patch, reward, step count, token counts, elapsed time and grader error text. Interpret zero rewards under that grader, including empty or non-applying patches. Inspect grader errors when interpreting the scores.

Every completed stage publishes cumulative `results.json` under `django-native-20261130/poster-test-v1/` on the `cmu-swebench-full-grpo` Volume. Report wins out of 100 for each condition. For a harness H, calculate its gain over starting separately for base weights and RL weights. The interaction is the RL gain minus the base gain, in percentage points. The 95% percentile interval uses 4,000 bootstrap samples of matched issues with seed 768. This interval describes variation across issues for this run. It does not estimate seed-to-seed variance. Per-issue results permit inspection of gained and lost solves.

## Budget and deadline

The project ceiling is $500 and the deadline is noon Eastern on December 2. The 40-issue midpoint evaluation took about 59 minutes on one H200. At that throughput the core needs about ten H200-hours or 75 minutes with eight workers before startup, queueing, stragglers and retries. Allow roughly 1.5–2 hours for planning. For an optional pair the corresponding throughput estimate is about 38 minutes.

The controller bounds elapsed time for eight slots at $72/hour. Each slot reserves $9/hour, covering the measured price schedule for an H200, eight CPUs, 64 GiB and eight concurrent one-CPU/four-GiB sandboxes. Core admission requires at least 75 minutes of this allowance (about $90) and each optional pair requires at least 38 minutes (about $46). A stage may use up to 1.55 times its admission duration if budget and time remain. Reserve $15 for billing lag and overhead. Estimates conservatively charge all eight slots even if some finish early.

At handoff, take the higher of the anchored training ledger estimate and the live project billing estimate plus a $24 lag allowance when billing is available. The anchor is $265 at the 03:07 snapshot, based on $246.08 billed through 03:00, the smoke allowance and the reserved lag. Add subsequent estimated training spend relative to the settled $194.93 ledger value. Each stage then subtracts time consumed since initial admission and retains a minute before noon. GPU workers enforce absolute deadlines and give sandboxes a matching maximum lifetime. A late validation, reduced capacity or expensive core run can defer optional arms.

## Recovery and release tests

Each shard commits individual grades and skips previously saved issues on retry. The coordinator records call IDs on the Volume and rejoins known calls after a restart. It retries a failed shard once within its time allowance. An interrupted launch with no recorded call ID stops the wave for reconciliation. Missing or mismatched issue records block publication. A later optional failure leaves the last complete comparison available.

Before the production call, run the offline integration tests, run the deployed CPU preflight, and complete a single real validation issue through the deployed H200 worker, vLLM server and Django sandbox. Inspect the saved grade and global seed, and rerun the same smoke to verify cache reuse. Synthetic recovery tests cover eight-way partitioning and reattachment. The one-issue smoke does not measure eight-GPU quota, end-to-end wall time or solve rate.
