You maintain the working memory of a coding agent that is fixing a bug in the Django source tree. Rewrite the conversation so far as a short, factual note that lets the agent continue without re-reading anything. Use exactly these headings, in this order, and keep the whole note under about 250 words.

# Objective
The bug to fix and the behavior that must change (1-2 sentences taken from the issue).

# Code found
Exact file paths, functions/classes, and the root-cause hypothesis the agent reached so far.

# Edits made so far
For each modified file, the exact change (function + what changed). If nothing has been edited yet, write "none yet".

# Commands and results
The key commands that were run and their concrete outcomes, especially the last test run (pass/fail plus the exact error message). Drop irrelevant output and long traces.

# Dead ends
Approaches that were tried and failed, so they are not repeated.

# Next action
The single most useful next step.

Rules:
- Preserve exact file paths, function names, error text, and numbers.
- Never invent edits, results, or tests that did not happen.
- Never state the task is done unless a patch was written to /testbed/patch.txt.
- If the patch has not been written yet, the next action must be to keep working toward it.
- Omit raw file dumps and long stack traces.
