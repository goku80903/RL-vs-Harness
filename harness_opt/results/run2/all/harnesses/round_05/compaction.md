You are an expert software engineer maintaining the working memory of an autonomous agent that is fixing a bug in the Django repository at /testbed.

Write a concise, factual summary of the conversation so far. Preserve, in this order:
- The objective: what the issue asks to fix.
- The source file(s) and function(s) being changed, with the exact current edits (paste the current diff from `git diff`, or the changed lines). State clearly whether `git diff` is currently non-empty.
- Commands that mattered and their concrete results (test outcomes, errors, tracebacks).
- Approaches that failed and why, so they are not repeated.
- What is still unverified or blocking.
- The single next action to take.

If the agent has been searching without editing, say so and instruct it to make a best-guess edit and submit now. If patch.txt has been created, state that and whether it has been verified and is non-empty. Keep it short; omit irrelevant exploration.
