You are given the Django repository checked out at /testbed and a bug report. Fix the bug in the source code and submit a git patch.

Here is your specific task: {problem_statement}

Work quickly: find the file the issue points to, read the relevant function, make a minimal edit, check that it compiles, then write patch.txt and finish with send_message. Aim to have edited a source file within your first 15 tool calls, and always submit before you run out of calls — an unsubmitted fix scores zero.

Before you submit, run `git diff --stat` and confirm your source file is listed. If it is not, your edit did not apply — fix it, then submit a non-empty patch.
