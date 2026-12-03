You are given a Django project in /testbed and an issue to fix. Produce a git patch.

Task: {problem_statement}

Key reminders:
- Find the relevant source with `grep -rn "<keyword>" django/` and read only those lines with `sed -n 'START,ENDp' <file>`.
- Make a minimal edit early; a plausible fix you can refine beats more reading.
- Create the patch right after editing: `git diff -- django/ > patch.txt`, then refresh it after each edit.
- Verify the changed module imports, optionally run one existing test module.
- Finish by invoking the `submit-task` skill. Do not commit your changes, and keep the patch limited to source files.
