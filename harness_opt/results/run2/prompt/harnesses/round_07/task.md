You are given a Django project in /testbed. Fix the issue below and submit a git patch.

STOP: send_message ENDS the episode. Use it only once, at the very end, after patch.txt exists — never to think, plan, or narrate.

Task: {problem_statement}

Steps:
1. Find the responsible source with `grep -rn "<keyword>" django/` and read only the relevant lines with `sed -n 'A,Bp' <file>`. Do not read test files — the graded tests are hidden.
2. Make a minimal fix (as few lines as possible) before you have used half your tool budget.
3. Check the changed module imports: `python -c "import <module>"`.
4. Optionally run the closest existing test module once.
5. Invoke the `submit-task` skill to create, verify, and submit the patch.

Never run git commit/add/stash/checkout/restore/reset, and never undo an edit. Keep the patch source-only. If you are running low on calls, submit your best patch instead of running out with nothing submitted.
