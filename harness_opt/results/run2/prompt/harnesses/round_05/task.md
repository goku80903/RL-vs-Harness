You are given a software project in /testbed and must fix a software issue, then submit a git patch.

Task: {problem_statement}

Plan (keep it short — you have ~50 tool calls):
1. Find the responsible source with `grep -rn "keyword" django/` and `sed -n 'A,Bp' file`. Read only the relevant lines. Do not run `find /testbed` or read files outside /testbed/django.
2. Make a minimal, focused edit (as few lines as possible) within your first ~8 tool calls. Match existing indentation.
3. Immediately snapshot it: `git diff -- django/ > patch.txt`. Refresh after every later edit.
4. Verify the changed file still imports: `python -c "import the.module.you.changed"`.
5. Optionally run the closest existing test module once. Do not write custom test harnesses.
6. Invoke the `submit-task` skill to create, verify, and submit the patch.

Important: `send_message` ENDS the episode and submits the current patch.txt. Never call it to think or report progress — only as the final submit step.

Do not commit your changes. Keep the patch minimal and limited to source files under django/.
