---
name: work-issue
description: START HERE on every task. The exact Django test command, a strict step budget, and the rules that make you land a fix early and always leave a patch. Invoke this before anything else.
---

# Goal
Fix the issue in the Django source at /testbed and submit a git patch.
The ONLY thing that counts is a submitted patch that fixes the issue. An empty
patch, or a fix you never wrote, scores ZERO.

# Step budget (read this first)
You have a hard limit of about 50 tool calls. Do not spend them all reading.
- Turns 1-12: find the buggy code AND make your first source edit.
- Turns 13-35: refine the fix and check it.
- Last ~8 turns: stop editing, build patch.txt, submit.
If you reach roughly turn 30-35 with no edit yet, STOP reading and make your
best-guess minimal edit, then submit. A submitted guess beats an empty patch.
You do NOT need to fully understand Django internals. Find the function, read
it, make the smallest change that fits the issue, and move on.

# Run tests like this (from /testbed)
    python tests/runtests.py --settings=test_sqlite <label>
- <label> is an app folder under tests/ (e.g. `forms`, `aggregation`), or a
  dotted path to one test (`forms.tests.FormTestCase.test_x`).
- NEVER use pytest. NEVER set DJANGO_SETTINGS_MODULE yourself. There is no
  manage.py and no project config here -- do not go looking for one.
- If it prints "Found 0 tests", your label is wrong; pick an app folder name
  (`ls tests/ | grep -i <keyword>`) or skip verification and keep moving.

# Find the code fast (do not wander)
- grep for the EXACT function/class/exception the issue names:
      grep -rn "def the_name" django/
  then read the surrounding lines:  sed -n 'A,Bp' file
- Do NOT run broad `ls -la`, `find /testbed`, or `grep -r` over the whole tree.
- Do NOT hand-build a standalone repro script: configuring settings by hand
  wastes many turns and usually fails. Reason from the source instead, or add a
  temporary test method to the matching tests/<app>/ file and run it with
  runtests. Revert any test/scratch file before submitting.

# Fix well, not just for the one example
- Make the SMALLEST change that fixes the reported behaviour.
- Hidden tests usually exercise the SAME function through several entry points
  and edge cases (other arguments, empty/None values, related helpers, sibling
  methods). Fix ALL of them, not only the line in the report.
- Match the style of the surrounding code.

# Verify
- Run the whole app module you touched and make sure every test passes:
      python tests/runtests.py --settings=test_sqlite <app>
  A fix that breaks another test scores zero.
- Do not edit existing tests to make them pass.

# Submit (mandatory)
- Invoke the `submit-task` skill and follow it exactly.
- Confirm patch.txt exists and holds only your source changes:
      git diff -- <source files> > patch.txt   then   cat patch.txt
- The patch must contain only source files -- no tests, scripts, or scratch files.

# If you get stuck
- If the same command fails twice for the same reason, STOP and change approach.
- If you cannot find the fix, make the most plausible minimal edit anyway and
  submit it. Never end the run with no change.
