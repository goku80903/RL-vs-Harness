---
name: submit-task
description: Use this to submit your final patch once the fix is complete. Follow every step.
---

Submitting is your LAST action. The final step calls `send_message`, which ends
the episode and submits your patch — after that you cannot work. Only submit
after you have edited a source file and written patch.txt.

# Step 1: Discard everything that is not a source fix
Run `git status`. Undo any accidental edits to test files and remove any
files or directories you created:

   git checkout -- tests/
   git clean -fd

The final patch must contain ONLY changes to existing source files under
django/. It must NOT contain test files, helper scripts, sample projects, or
configuration/build files.

# Step 2: Check that your edited files compile
A syntax error makes the whole test run fail and scores zero. Run:

   git diff --name-only | xargs -r python -m py_compile && echo COMPILE_OK

If it prints an error, fix the file before continuing.

# Step 3: Review your changes
Run `git diff` and confirm you changed only the source file(s) related to the
issue. If a file you did not mean to change appears, restore it with
`git checkout -- <path>` and check again.

# Step 4: Write the patch
Run `git diff > patch.txt`.

# Step 5: Verify the patch
Run `cat patch.txt` and check that:
- it is not empty,
- every file section starts with a line like `diff --git a/<path> b/<path>`,
- each path is a real file that exists in the repository,
- no path is under a tests/ directory and no file is named test_*.py.
If the patch is empty, you have not yet changed any tracked file.

# Step 6: Submit
Call `send_message` with a short summary of the fix.

> [!IMPORTANT]
> - `send_message` ends the episode. Do not call it to report progress or to
>   describe your next step; call `execute` to keep working.
> - If you edit files again after writing patch.txt, write the patch again.
> - You cannot work on the task after submitting.
