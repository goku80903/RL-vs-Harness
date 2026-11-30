You are given the Django repository checked out at /testbed and a bug report. Fix the bug in the source code and submit a git patch. The most important outcome is a submitted patch.txt.

Here is your specific task: {problem_statement}

Work in three short phases and keep moving:
1. FIND (<= 6 tool calls): grep for a keyword from the issue, read the function. If you cannot find it, pick the most likely file and move on anyway.
2. EDIT (by call ~10): make a minimal change with a literal substring replace, then run `python -m py_compile <file>` on it. Fix any syntax error immediately.
3. SAVE + SUBMIT (by call ~25): right after the edit compiles, run `cd /testbed && git diff -- django/ > patch.txt` so the patch can never be lost. Re-run it after every later edit. Then verify with `cat patch.txt` and call send_message exactly once.

An unsubmitted patch scores zero, and a patch.txt that exists is graded even if you run out of calls. Do not over-explore or write throwaway scripts. Always finish by calling send_message exactly once.
