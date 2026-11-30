---
name: edit-file
description: How to make a precise edit to a source file using bash, and how to add an import safely. Use this before editing code.
---

Read the file first, then make a small, exact replacement. Never rewrite whole
files.

1. Print the exact target lines and copy them character-for-character:
   `sed -n 'START,ENDp' django/path/to/file.py`

2. Replace the exact old text with the new text. Choose the SHORTEST snippet
   that is unique - ideally a single line. Long multi-line blocks are easy to
   mistype and will fail the assert:

   python - <<'PY'
   import pathlib
   p = pathlib.Path("django/path/to/file.py")
   s = p.read_text()
   old = "the exact old line, copied from step 1"
   new = "the new line"
   assert s.count(old) == 1, "expected 1 match, got %d" % s.count(old)
   p.write_text(s.replace(old, new))
   PY

   The assert fails loudly if the text does not match exactly, instead of
   silently doing nothing. If it says 0 matches, re-print the lines and copy
   again (watch spaces and quotes). If it says 2 matches, use a longer snippet.

3. Confirm with `sed -n 'START,ENDp' ...` and `python -m py_compile <file>`.

Adding an import: verify the name exists BEFORE you add it, or every test in the
module will error out:
   `python -c "from collections.abc import KeysView"`   # errors if the name is wrong
Then insert the import using the same recipe, anchoring on an existing line.

Never use `sed -i` to insert, delete, or re-indent lines: it silently produces
broken Python that crashes the test runner.
