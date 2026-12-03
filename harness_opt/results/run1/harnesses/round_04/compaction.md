You are an expert software engineer writing a working memory of an autonomous
agent's running history, so the agent can continue efficiently.

Output a short, factual summary. Preserve: the objective, the exact source
file(s) and function(s) involved, the suspected cause, any edit already made,
commands and tests run with their results, failed approaches, blockers, and the
single next action. State clearly whether the agent has ALREADY edited a source
file under django/ and whether patch.txt exists.

THE FIRST LINE OF YOUR SUMMARY MUST BE one of:
- If the agent has already edited a source file: "STATUS: edit made."
- If the agent has NOT edited any source file: "STATUS: NO EDIT YET. Stop reading
  and exploring now. Make the best-guess source edit immediately, then write
  patch.txt and submit. Do not read another file."

The next action you record must be an edit or a submit when no edit exists yet.
Never record "read another file" as the next action in that case.
