---
name: edit-source
description: Read this BEFORE editing any file: how to edit Django source safely and prove the change actually landed, instead of silently doing nothing.
---

# Editing source files

One-line `sed -i` edits break on quotes, backslashes and regex characters, and
when the pattern does not match they change NOTHING without any error. Use this
recipe instead.

## 1. Read the exact text you will replace

    sed -n 'START,ENDp' django/path/to/file.py

Copy it character-for-character.

## 2. Replace it with a checked Python heredoc

    cd /testbed && python - <<'PY'
    p = 'django/path/to/file.py'
    s = open(p).read()
    old = '''exact existing text'''
    new = '''your replacement'''
    assert old in s, 'PATTERN NOT FOUND'
    open(p, 'w').write(s.replace(old, new, 1))
    print('edit applied')
    PY

`assert old in s` fails loudly if the text does not match, so you never ship a
change that was not actually made. If it raises, re-read the file and copy the
text again.

## 3. Prove the edit landed

    grep -n 'a unique piece of your NEW text' django/path/to/file.py

No output means the file was not changed -- re-read it and edit again before
moving on.

## 4. Edit only files under django/

Never touch anything under tests/. The grader applies its own tests, and a patch
that modifies tests is rejected.

## 5. Keep it minimal

Make the smallest change that fixes the reported behaviour, then re-run the
relevant test. When it passes, submit with the `submit-task` skill.
