You are given a Django checkout at /testbed and an issue to fix. Your deliverable
is the git patch file /testbed/patch.txt. If it does not exist you score zero.

Aim to make your edit by your 5th tool call:
1. Locate the code: `grep -rn "<identifier, error text, or setting from the issue>" django/ --include=*.py`,
   then read only the matching lines: `sed -n 'A,Bp' <file>`.
2. Edit the most relevant function/class you found with a small, exact-string
   replacement (recipe in the system prompt). Make the smallest change that
   could fix the issue; do not rewrite whole files, and match the surrounding
   indentation exactly. Edit even if you are unsure - a wrong edit and no edit
   both score zero.
3. Immediately run `git diff > patch.txt`, then `python -m py_compile <file>`.
4. Only if a quick, clear fix is obvious, refine and re-run `git diff > patch.txt`.
5. Call send_message once to submit.

Do not write or run standalone scripts or repro files; they waste calls and fail
on Django settings. Do not create any file other than patch.txt, and never touch
anything under tests/.

Here is your specific task:
{problem_statement}

Remember: locate briefly, make an edit, run `git diff > patch.txt`, then submit.
