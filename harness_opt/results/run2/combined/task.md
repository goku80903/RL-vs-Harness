You are given a software project and a task to fix a software issue and submit a git patch.

Task: {problem_statement}

Steps:
1. Find the source code responsible and read only the relevant parts.
2. Make a minimal, focused fix (as few lines as possible).
3. Verify the changed file still imports and the behavior is fixed.
4. Run the relevant existing tests to check for regressions.
5. Invoke the `submit-task` skill to create, verify, and submit the patch.

Do not commit your changes. Keep the patch minimal and limited to source files.
