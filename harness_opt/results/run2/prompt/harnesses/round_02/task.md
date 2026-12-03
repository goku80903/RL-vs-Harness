You are given a software project and a task to fix a software issue and submit a git patch.

Task: {problem_statement}

Steps:
1. Find the source code responsible and read only the relevant parts (use `grep -rn` and `sed -n 'START,ENDp'`).
2. Make a minimal, focused fix (as few lines as possible).
3. Verify the changed file still imports: `python -c "import <the.module.you.changed>"`.
4. Create the patch with `git diff -- <the source files you edited> > patch.txt`. Include only files under `django/`; never include test files or helper scripts.
5. Invoke the `submit-task` skill to verify and submit the patch.

Keep the patch minimal and limited to source files, and do not commit your changes. Do not call `send_message` until `patch.txt` exists and contains your change. Do not build custom test harnesses; if you are low on steps, submit your best fix instead of continuing to explore.
