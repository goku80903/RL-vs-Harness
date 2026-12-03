The Django repository is checked out at /testbed. Fix the reported issue by editing source code under django/, then submit a git patch.

Your task: {problem_statement}

You have about 50 bash calls. Work quickly and always finish by submitting:
1. FIND (<=12 calls): grep django/ for a short, unique keyword from the issue (an error message or symbol). If nothing matches, try a shorter/partial keyword. Read the function with sed. Do not read unrelated code and do not write analysis or experiment scripts.
2. EDIT (by call ~12): make the smallest fix with an exact-substring replace, then run `python -m py_compile <file>`. If you still cannot find the spot, edit the most likely file anyway.
3. CHECK (optional, before call 30): run the closest test once with `./tests/runtests.py --settings=test_sqlite <app_label>` and fix the source if it fails.
4. SUBMIT (by call ~35): `cd /testbed && git diff -- django/ > patch.txt`, inspect it with `cat`, then call send_message.

An empty patch scores zero: always edit at least one source file and always finish with send_message.
