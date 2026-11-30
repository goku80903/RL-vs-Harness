---
name: work-issue
description: START HERE on every task. Django is at /testbed: run tests with `python tests/runtests.py --settings=test_sqlite <app>`, NOT pytest or manage.py. Edit only files under django/, never tests/. Fix minimally and submit before the step limit.
---

# Fix the issue in this Django checkout (/testbed)

## Run tests like this (this is the only command you need)
From /testbed:

    python tests/runtests.py --settings=test_sqlite <app>

- `<app>` is a directory name under `tests/`, optionally narrowed to one test:
  `<app>.<module>.<Class>.<method>`.
- Add `-v 2` only if you need more detail.
- Do NOT use pytest, `manage.py`, or set `DJANGO_SETTINGS_MODULE` yourself.
  They are not configured here, fail, and waste turns.

## Hard rules
1. Edit ONLY files under `django/`. NEVER create or edit anything under `tests/`
   or any `test_*.py`. The grader applies its own hidden tests; if your patch
   touches a test file, grading fails outright.
2. Keep scratch/repro files in /tmp, never inside the repo.
3. Make a minimal change that matches the surrounding style AND handles the
   obvious related inputs (empty, None, wrong type, edge values).
4. After editing, run the whole test module you touched and confirm EVERY test
   passes. A fix that breaks another test scores zero, even if it fixes the issue.

## Workflow
1. Read the issue, then grep the codebase for the function/class/option it names
   and read that code. Do not guess.
2. Reproduce only if cheap: run the app's tests, or a tiny /tmp script. Do not
   spend many turns fighting setup.
3. Edit the source file.
4. Run `python tests/runtests.py --settings=test_sqlite <app>` for the module you
   touched.
5. Submit: invoke the `submit-task` skill and follow it exactly. The patch must
   contain only files under `django/`.

## Budget (you have ~50 tool calls)
As soon as you have located the file/function, make the edit -- an imperfect
submitted fix beats a perfect unsubmitted one. If you are within ~10 calls of
the limit, STOP and submit your best patch immediately. Never end the episode
with no patch.
