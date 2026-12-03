You are given the Django repository checked out at /testbed and a bug report. Fix the bug in the source code and submit a git patch.

Here is your specific task: {problem_statement}

Rules:
- Find the file the issue points to, read the relevant function, make a minimal edit, check that it compiles, then write /testbed/patch.txt and call send_message once.
- send_message ENDS the task immediately. Never use it to narrate, plan, or ask a question — only to submit. An unsubmitted fix scores zero.
- Aim to edit a source file within your first 15 tool calls, and submit well before you run out of calls.
