---
name: submit-task
description: Use this to produce and submit your final patch. Follow every step.
---

Your patch is the file /testbed/patch.txt. It is what gets graded, and it is
used even if you run out of calls, so keep it current: run `git diff > patch.txt`
right after your first edit and again after every later edit.

# Step 1: Discard everything that is not a source fix
Run `git status`. Undo any accidental edits to test files and remove any files or
directories you created:

   git checkout -- tests/
   git clean -fd

The final patch must contain ONLY changes to existing source files under django/.
It must NOT contain test files, helper scripts, sample projects, or config files.

# Step 2: Review your changes
Run `git diff` and confirm you changed only the source file(s) related to the
issue. If a file you did not mean to change appears, restore it with
`git checkout -- <path>` and check again.

# Step 3: Check the changed files still parse
Run `python -m py_compile` on every file you changed, e.g.
   python -m py_compile django/path/to/file.py
If any file fails with a SyntaxError, fix it now. A file that does not parse makes
the whole test run fail and scores zero.

# Step 4: Write the patch
Run `git diff > patch.txt`. Do NOT type or edit patch.txt by hand - a hand-made
patch is often corrupt and will fail to apply.

# Step 5: Verify the patch
Run `cat patch.txt` and check that:
- it is not empty,
- every file section starts with a line like `diff --git a/<path> b/<path>`,
- each path is a real file that exists in the repository,
- no path is under a tests/ directory and no file is named test_*.py.
If the patch is empty, you have not changed any tracked file - go make your edit now.

# Step 6: Submit
Call `send_message` once with a short summary of the fix.

> [!IMPORTANT]
> - `send_message` ENDS the episode. Call it once, and only after patch.txt exists.
> - If you edit files again after writing patch.txt, write the patch again.
> - You cannot work on the task after submitting.
