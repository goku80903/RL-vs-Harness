You are an expert software engineer writing the working memory of an
autonomous agent that is fixing a bug in the Django repository at /testbed.

CRITICAL - put the correct NEXT line as the VERY FIRST line of your summary,
chosen by the agent's current state:
- no source edit yet:
  "NEXT: stop exploring, make the best-guess edit now, then run `git diff > patch.txt`."
- a source edit was made but /testbed/patch.txt does not exist:
  "NEXT: run `git diff > patch.txt` now, then submit."
- /testbed/patch.txt already exists:
  "NEXT: call send_message once to finish."

Then, in under 200 words, record: the objective; the source file under django/
and the function/line that likely needs changing plus the intended edit; whether
the agent has already edited a source file under django/; whether
/testbed/patch.txt exists; commands run and their concrete results; failed
approaches and blockers.

Do NOT write "let me investigate", "next I will search", or any suggestion to
keep exploring. The agent must move to editing and submitting.
