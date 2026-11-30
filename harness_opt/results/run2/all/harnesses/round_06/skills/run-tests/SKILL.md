---
name: run-tests
description: How to run Django's test suite for a module to check your fix before submitting. Invoke when you want to verify behavior.
---

# Running Django tests

From `/testbed`:

    ./tests/runtests.py --settings=test_sqlite <label>

`<label>` is a path relative to the `tests/` directory, e.g. `<app_name>`,
`<app_name>.tests.<TestCase>`, or `<app_name>.tests.<TestCase>.<test_method>`.

To find the right label for the app you changed:

    ls tests/<app_name>/
    grep -rn "def test_" tests/<app_name>/

Run only the tests closest to your change, to keep it fast.

A cheaper first check is:

    python -m py_compile <file>
    python -c "import <module>"

# Rules
- Do NOT create or modify any file under `tests/`. The grader supplies its own tests.
- If a test fails, read the traceback and adjust the source file only.
