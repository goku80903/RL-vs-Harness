---
name: work-issue
description: START HERE on every task. How to run this Django repo's tests, fix the issue with a minimal source change, verify no regressions, and submit. Invoke this before exploring anything else.
---

# This is a Django source checkout at /testbed

Run Django's own test runner (from /testbed):

    python tests/runtests.py --settings=test_sqlite <label>

- `<label>` is an app folder under `tests/`, optionally narrowed to one test:
  `<app>.<module>.<Class>.<method>`. Add `-v 2` only if you need detail.
- Do NOT use pytest, `manage.py`, or `python -m django`; do NOT set
  DJANGO_SETTINGS_MODULE by hand. Those fail and waste steps.

# Hard rules

1. NEVER edit anything under `tests/`. Your patch must contain source changes
   only. If you think a test expectation must change, you are wrong: fix the
   source code under `django/` instead.
2. Make your first source edit EARLY. Reading the codebase forever produces an
   empty patch and scores zero. Aim to make your edit by about step 12.
3. If a search returns nothing useful twice, change approach -- do not keep
   grepping for the same thing.
4. If you are within about 8 steps of the limit, STOP exploring: make your best
   minimal edit and submit. An unsubmitted fix scores zero.
5. Never call send_message without a real source edit and a non-empty patch.txt.

# Workflow

1. **Locate** -- read the issue, then grep the source for the function/class it
   concerns and read that code. Do not guess.
2. **Fix** -- make the SMALLEST source change that fixes the reported behaviour
   AND covers closely related inputs (empty values, wrong types, edge cases).
   Match the style of the surrounding code.
3. **Verify** -- run the test module you touched:
   `python tests/runtests.py --settings=test_sqlite <app>`. EVERY test must
   pass; a fix that breaks another test scores zero. Also re-import the edited
   file (or run a quick repro) so syntax errors and missing imports surface
   before you submit.
4. **Submit** -- invoke the `submit-task` skill and follow it exactly. Build the
   patch from source only, e.g. `git diff -- django/ > patch.txt`, then read it
   back and confirm it lists no test files before submitting.
