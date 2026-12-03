---
name: submit-task
description: Use this to submit your final patch once the fix is complete. Follow every step.
---

Submit your change as a git patch. Do these steps in order.

# Step 1: Review your changes
Run `git status` and `git diff` to see what you changed. Confirm you only
modified source files related to the issue. If you created temporary files or
test scripts, remove them with `rm <file>`.

# Step 2: Write the patch
Run `git diff > patch.txt`.
The patch must contain only changes to the source files you edited. It must NOT
contain test files, helper scripts, or configuration/build files.

# Step 3: Verify the patch
Run `cat patch.txt` and check that:
- it is not empty,
- every file section starts with a line like `diff --git a/<path> b/<path>`,
- each path is a real file that exists in the repository.
If the patch is empty, you have not yet changed any tracked file.

# Step 4: Submit
Call `send_message` with a short summary of the fix.

> [!IMPORTANT]
> - Writing the patch, verifying it, and submitting are separate steps.
> - If you edit files again after writing patch.txt, write the patch again.
> - You cannot work on the task after submitting.
