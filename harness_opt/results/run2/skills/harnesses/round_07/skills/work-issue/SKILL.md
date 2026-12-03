---
name: work-issue
description: START HERE on every task. Run Django's tests, find the ONE source file, edit it early, verify, submit. You are graded on the source diff you leave behind, so never finish with zero edits.
---

# Rules (read these first)

1. **You are graded on the source diff you leave in the repo.** Editing a file
   under `django/` is what counts. If you never edit a source file, you score 0.
   So do not spend the whole budget reading -- find the file and EDIT.
2. **Only edit files under `django/`.** Never edit anything under `tests/`.
   Put any reproduction script in `/tmp` (it is not graded).
3. **Keep tool output small.** Your context is limited. Do NOT run `ls -R`,
   `ls -la tests/`, `cat` of large files, or an unbounded `grep` over the repo.
   Use targeted commands, e.g. `grep -n "symbol" django/path.py` and
   `sed -n '100,140p' django/path.py`.

# Run tests

From /testbed:

    python tests/runtests.py --settings=test_sqlite <label>

- `<label>` is a test app folder under `tests/`, optionally narrowed to one
  test: `<app>.<module>.<Class>.<method>`.
- Do NOT use pytest, and do NOT set `DJANGO_SETTINGS_MODULE` by hand -- that
  fails and wastes steps. Omit `-v` to keep output short.

# Workflow (aim to make your first edit by ~step 12)

1. **Locate** -- read the issue, then `grep -n` for the exact function/class it
   mentions. Do not guess and do not explore the whole tree.
2. **Read** -- open ONLY that file around the relevant lines.
3. **Edit** -- make the smallest change that fixes the reported behaviour AND
   closely related inputs (empty values, wrong types, edge cases). Match the
   style of the surrounding code. Use a checked replacement (assert the old
   text is present) so a wrong pattern fails loudly instead of doing nothing.
4. **Verify** -- run the test module for the app you touched:
   `python tests/runtests.py --settings=test_sqlite <app>`. EVERY test in that
   module must pass. A fix that breaks another test scores zero, even if it
   fixes the reported one.
5. **Submit** -- invoke the `submit-task` skill and follow it exactly. Patch
   only source files; never include tests, scripts, or committed changes.

# If you are running low on steps

Make your best-guess minimal edit and submit immediately. A submitted guess
scores better than a perfect analysis with no patch -- an empty diff scores 0.
