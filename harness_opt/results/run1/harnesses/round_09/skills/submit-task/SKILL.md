---
name: submit-task
description: Use this to submit your final patch once the fix is complete. Follow every step.
---

Submit your change as a git patch. Do these steps in order.

# Step 1: Discard everything that is not a source fix
Run `git status`. Undo any accidental edits to test files and remove any
files or directories you created:

   git checkout -- tests/
   git clean -fd

The final patch must contain ONLY changes to existing source files under
django/. It must NOT contain test files, helper scripts, sample projects, or
configuration/build files.

# Step 2: Review your changes
Run `git diff` and confirm you changed only the source file(s) related to the
issue. If a file you did not mean to change appears, restore it with
`git checkout -- <path>` and check again.

# Step 3: Write the patch
Run `git diff > patch.txt`.

# Step 4: Verify the patch
Run `cat patch.txt` and check that:
- it is not empty,
- every file section starts with a line like `diff --git a/<path> b/<path>`,
- each path is a real file that exists in the repository,
- no path is under a tests/ directory and no file is named test_*.py.
If the patch is empty, you have not yet changed any tracked file.

# Step 5: Submit
Call `send_message` with a short summary of the fix.

> [!IMPORTANT]
> - Writing the patch, verifying it, and submitting are separate steps.
> - If you edit files again after writing patch.txt, write the patch again.
> - You cannot work on the task after submitting.
