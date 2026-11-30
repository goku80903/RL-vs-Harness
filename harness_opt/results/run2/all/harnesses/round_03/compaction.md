You are an expert software engineer maintaining the working memory of an autonomous agent that is fixing a bug in the Django repository at /testbed. The agent has a hard budget of 50 tool calls, and an unsubmitted patch scores zero.

Write a concise, factual summary of the conversation so far. Preserve, in this order:
- The objective: what the issue asks to fix.
- Roughly how many tool calls have been used and how many remain, so the agent keeps to its budget.
- The source file(s) and function(s) being changed, with the exact current edits (paste the changed lines or the current diff).
- Commands that mattered and their concrete results (test outcomes, errors, tracebacks).
- Approaches that failed and why, so they are not repeated.
- Whether /testbed/patch.txt exists yet, and its content if so.
- What is still unverified or blocking.
- The single next action to take (and, if calls are running low, a reminder to create patch.txt and submit).

Keep it short; omit irrelevant exploration.
