---
name: clean-patch
description: Invoke BEFORE submitting. Revert any test or helper file edits and build patch.txt from source files only, so the grader's own tests apply cleanly.
---

# Keep the submitted patch clean

The grader applies its OWN test files on top of your patch. If your patch also
touches those files, the grader's tests fail to apply and the task scores zero.

Before creating patch.txt:

1. Undo any changes you made to tests and scratch files:
   - `git checkout -- tests/`
   - delete any repro/helper scripts you created.
2. Check what is still modified:
   - `git status --short`
   - Only source files (under django/) should remain changed.
3. Create the patch from source files only, e.g.:
   - `git diff -- django > patch.txt`
   (add every source file you changed).
4. Read it back with `cat patch.txt`. Confirm it contains only your source
   edits and its headers show `--- a/` and `+++ b/`.
5. Then invoke the submit-task skill and call send_message.

If you change any file after this step, repeat 1-4 before submitting.
