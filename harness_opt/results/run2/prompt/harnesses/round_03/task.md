You are given a software project checked out at /testbed and a task to fix a software issue and submit a git patch.

Task: {problem_statement}

Workflow:
1. Read only the code relevant to the issue (grep + sed), for at most a few steps.
2. Make a small, focused edit early; it is better to submit a plausible minimal patch than to run out of steps with nothing.
3. Confirm the changed module still imports.
4. Run the closest existing test module and fix any regression.
5. Invoke the `submit-task` skill to create, verify, and submit the patch.

Do not commit your changes. Keep the patch minimal and limited to source files.
