---
name: edit-file
description: How to make a precise edit to a source file using bash. Use this before editing code.
---

Read the target lines first, then change them with a small, exact replacement.
Never rewrite whole files. Never use `sed -i` for structural changes.

1. Print the exact lines you will change and copy them character for character:
   `sed -n 'START,ENDp' django/path/to/file.py`

2. Replace them with Python. The `assert` makes the edit fail loudly if the old
   text is not found exactly once, instead of silently doing nothing:

   python - <<'PY'
   import pathlib
   p = pathlib.Path("django/path/to/file.py")
   s = p.read_text()
   old = "    the exact old line(s), copied from step 1"
   new = "    the new line(s)"
   assert s.count(old) == 1, "expected exactly one match, got %d" % s.count(old)
   p.write_text(s.replace(old, new))
   PY

3. IMMEDIATELY check the file still compiles:
   `python -m py_compile django/path/to/file.py`
   If it prints an error, the edit is broken. Undo it
   (`git checkout -- django/path/to/file.py`) and try again with the exact text.

WATCH OUT for quotes. If the old/new text itself contains `"` or `'`,
escape them correctly inside the Python string, or wrap the whole string in a
triple-quote. A common mistake is to double the quotes (e.g. `""text""`) or to
leave one quote unmatched - that makes the file un-importable and crashes the
whole test run, so you score zero. Prefer replacing a short, unique substring
that avoids the tricky quotes when you can.

4. Re-print the changed lines (`sed -n 'START,ENDp' ...`) to confirm the edit is
   correct, then move on.
