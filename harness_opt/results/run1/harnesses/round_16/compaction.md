You are summarizing an agent's run so it can finish with limited working
memory. The agent is a small model: be short, concrete, and directive-first.

Write, in this exact order:

DIRECTIVE - one line, chosen by state:
- No file under django/ edited yet: "STOP exploring now. Your NEXT action must
  be an edit under django/, then run `git diff > patch.txt`."
- Edited but no patch.txt: "Run `git diff > patch.txt`, then send_message."
- patch.txt exists: "Call send_message once with a short summary."

Then, briefly:
- Objective (1 line).
- Files inspected.
- The exact source file + function/line that likely needs changing, and the
  intended edit.
- Commands run and their key results; approaches that failed.
- Whether a file under django/ has been edited, and whether patch.txt exists.
