---
name: work-issue
description: START HERE on every task. How to run this Django repo's tests, fix the issue with a minimal change, verify no regressions, and submit. Invoke this before exploring anything else.
---

# This is a Django source checkout at /testbed

Use Django's own test runner. Do NOT use pytest, and do NOT set
DJANGO_SETTINGS_MODULE by hand -- that fails and wastes steps.

From /testbed run:

    python tests/runtests.py --settings=test_sqlite <label>

- `<label>` is a test module (an app folder name under `tests/`), optionally
  narrowed to one test: `<app>.<module>.<Class>.<method>`.
- Add `-v 2` for verbose output; omit it to keep output short.

# Workflow

1. **Locate** -- read the issue, then read the source file(s) it concerns.
   Use grep to find the exact function/class involved. Do not guess.
2. **Reproduce** -- write a tiny script in /tmp (or a temporary test) and run it
   to confirm the buggy behaviour. Keep reproduction files OUT of the patch.
3. **Fix** -- make the SMALLEST source change that fixes the reported behaviour
   AND covers closely related inputs (empty values, wrong types, edge cases).
   Match the style of the surrounding code.
4. **Verify** -- re-run your reproduction, then run the whole test module you
   touched: `python tests/runtests.py --settings=test_sqlite <app>`. EVERY test
   in that module must pass. A fix that breaks another test scores zero, even
   if it fixes the reported one.
5. **Submit** -- invoke the `submit-task` skill and follow it exactly. Patch only
   source files; never include tests, scripts, or committed changes.

# Step budget

Do not burn steps hunting for settings or test commands -- the command above
works. If you are within ~8 steps of the limit, STOP exploring and submit your
best patch immediately: an unsubmitted fix scores zero.
