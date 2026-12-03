---
name: work-issue
description: START HERE on every task. The one Django test command, how to find the bug with grep, make the minimal fix under django/, verify, and submit. Invoke this before exploring anything else.
---

# You are fixing a Django source checkout at /testbed

## The only test command you need

From /testbed run:

    python tests/runtests.py --settings=test_sqlite <label>

- `<label>` is a folder under `tests/` for the area you changed (e.g. `model_fields`,
  `utils_tests`, `admin_widgets`), optionally narrowed to one test:
  `<app>.<module>.<Class>.<method>`.
- Do NOT use pytest. Do NOT set DJANGO_SETTINGS_MODULE by hand. Do NOT hunt for
  manage.py or config files -- the command above already works.

## Workflow (do these in order; keep every step short)

1. **Locate.** Grep the exact symbol, error text, or behavior from the issue to
   find the source file:

       grep -rn "<exact text>" django/

   Read only a few lines around the match with `sed -n 'START,ENDp' file`.
   Do NOT `cat` whole files, `ls -R`, or `ls -la tests/` -- it wastes your budget.

2. **Fix.** Make the SMALLEST change under `django/` that fixes the reported
   behavior AND obvious neighbors (empty/None, wrong type, length-1, etc.).
   Match the style of the surrounding code. After editing, `grep` for the new
   text to prove the edit actually applied.

3. **Verify.** Run the module's tests (command above). If one fails, read the
   assertion, adjust, and re-run. Do NOT write standalone repro scripts that need
   Django/DB setup -- they fail to import and waste steps. The test runner is the
   source of truth.

4. **Submit.** Invoke the `submit-task` skill and follow it exactly.

## Hard rules

- Edit ONLY files under `django/`. NEVER edit anything under `tests/` -- the
  grader supplies its own tests and any edit there breaks grading.
- Never run `git commit`. The harness reads the working tree / `patch.txt`.
- Budget: make your first source edit early. If you are within ~8 steps of the
  limit, stop exploring, make your best minimal edit, and submit. An unsubmitted
  or empty patch scores zero.
