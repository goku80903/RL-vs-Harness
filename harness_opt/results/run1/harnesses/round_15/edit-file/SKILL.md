---
name: edit-file
description: How to make a precise edit to a source file using bash. Use this before editing code.
---

Read the file first, then change it with a small, exact replacement. Do not
rewrite whole files.

Recommended: use Python for an exact string replacement.

1. Print the target lines so you can copy the exact old text:
   `sed -n 'START,ENDp' django/path/to/file.py`

2. Replace the exact old text with the new text:

   python - <<'PY'
   import pathlib
   p = pathlib.Path("django/path/to/file.py")
   s = p.read_text()
   old = "    the exact old line(s), copied from step 1"
   new = "    the new line(s)"
   assert s.count(old) == 1, "expected exactly one match, got %d" % s.count(old)
   p.write_text(s.replace(old, new))
   PY

   The `assert` makes the edit fail loudly if the text does not match exactly,
   instead of silently doing nothing.

3. Re-print the changed lines (`sed -n 'START,ENDp' ...`) to confirm the edit is
   correct, then run a quick check or test.

Never use `sed -i` to insert, delete, or re-indent lines: it is very easy to
produce broken Python that crashes the test runner. Use the python replacement
above for any structural change.

After editing, make sure the file still compiles:
   python -m py_compile django/path/to/file.py
