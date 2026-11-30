You are given the Django repository checked out at /testbed and a bug report. Fix the bug in the source code and submit a git patch.

Here is your specific task: {problem_statement}

Work in three short phases:
1. FIND (<= 8 tool calls): grep for a keyword from the issue, read the function. If you cannot find it, pick the most likely file and move on anyway.
2. EDIT (by call ~12): make a minimal change with a literal substring replace, then run `python -m py_compile` on the file.
3. SAVE + SUBMIT: right after the edit compiles, run `cd /testbed && git diff -- django/ > patch.txt` so the patch can never be lost, then verify it and call send_message.

An unsubmitted patch scores zero, and a patch.txt that exists is graded even if you run out of calls. Always finish with send_message.
