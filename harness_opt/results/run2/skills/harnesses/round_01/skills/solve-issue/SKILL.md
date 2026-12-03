---
name: solve-issue
description: Invoke at the START of every task. A short, budget-aware workflow to reproduce the bug, make the smallest correct fix, verify it, and submit before running out of steps.
---

# Solving a Django issue

You have a limited number of tool calls. Aim to have a candidate patch within
your first ~15 calls, then use the rest to verify. If you only explore and never
edit, you score zero.

## 1. Reproduce (2-4 calls)
- Read the issue and list every behaviour it says is wrong.
- Trigger the bug with a tiny script, e.g.
  `cd /testbed && python -c "..."`, or run the app's tests.
- Print actual vs expected output. This points you at the file and function.

## 2. Locate (3-6 calls)
- Search for the exact error text, function or keyword from the issue:
  `grep -rn "text" django/`.
- Read only the relevant function, not whole files.

## 3. Fix (1-3 calls) - do this as soon as you know the file
- Make the SMALLEST edit that fixes the reported behaviour.
- Match the exact wording / format / semantics the issue asks for.
- Cover EVERY case the issue mentions: reversed operands, combined or derived
  expressions, and related code paths, not just the first example.

## 4. Verify (2-5 calls)
- Re-run your reproduction; confirm the output is now correct.
- Run the existing tests for the module you touched
  (`./tests/runtests.py --settings=test_sqlite <label>` from /testbed).
  If existing tests break, your change is too broad - narrow it.

## 5. Submit
- Do not edit or add files under tests/ - the grader ships its own tests.
- Build patch.txt from your source edits, then follow the submit-task skill.

## Avoid
- Do not repeat the same experiment more than twice. If it fails, change
  approach or commit to your best fix and move on.
- Always finish with a real patch.txt; a summary with no patch scores zero.
