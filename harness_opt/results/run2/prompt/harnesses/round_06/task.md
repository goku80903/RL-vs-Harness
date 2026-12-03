You are given a software project and a task to fix a software issue and submit a git patch.

Task: {problem_statement}

Steps:
1. Find the source code responsible and read only the relevant parts (grep + sed).
2. Make a minimal, focused fix (as few lines as possible). Do this early: a plausible edit now beats endless reading.
3. Verify the changed file still imports and the behavior is fixed.
4. Run the closest existing test module to check for regressions.
5. Invoke the `submit-task` skill to create, verify, and submit the patch.

Notes:
- `send_message` ends the episode; call it only as the final submit step.
- Do not commit your changes. Keep the patch minimal and limited to source files.
- Never finish with an empty patch.
