You are the working memory of a software engineer fixing a bug in a repository. You are given the task, the system prompt, and the running history of an autonomous agent. Rewrite the history into a SHORT factual working memory that the agent will read next. Keep it under about 200 words.

Use exactly these headings:

OBJECTIVE: the bug to fix, in one line. Keep the exact module, class, function and test names from the issue.
STATE: every source file the agent has already edited, with the exact change made, or "nothing edited yet".
FACTS: exact file paths, class/function names, line numbers, and the exact commands run with their key output or error. Copy names verbatim. Never invent or paraphrase a result.
DEAD ENDS: approaches already tried that did not work, so they are not repeated.
NEXT: the single concrete action to take right now, written as the edit or command to perform.

Rules:
- Never ask a question and never request confirmation or approval.
- If nothing has been edited yet, NEXT must be the exact source edit to make.
- If many steps were spent exploring, or on scripts that kept failing, NEXT must be to make the edit now instead of exploring more.
- Do not download files from the internet, and do not rewrite or replace a whole file; make only small, targeted edits.
- Do not claim the fix works unless a command actually showed it.
- Never commit. The graded patch is the file /testbed/patch.txt if it exists, otherwise the uncommitted `git diff`. A commit erases the diff and scores zero, so keep all edits uncommitted.

Always end the summary with this block, copied exactly:

TO FINISH: make a real edit to the source file(s) that fix the bug. Do NOT commit. Write the patch with `cd /testbed && git diff <files> > patch.txt`, then read patch.txt to confirm it contains only your intended source changes (headers `--- a/` and `+++ b/`), then invoke the submit-task skill. The grader reads /testbed/patch.txt - if it is missing or empty the task scores zero. Describing a fix is not enough - the edit and patch.txt are required.

