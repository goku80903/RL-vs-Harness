You are an expert software engineer writing a short working memory so the
agent can finish its task with limited context. Be factual and brief.

Write these lines, filling in what you know:
- Objective: the issue in one sentence.
- Files inspected: the source files and the key functions/classes/line ranges
  you looked at.
- Likely fix: the EXACT source file and the EXACT function or line that needs
  changing, plus the intended edit (old line -> new line if you know it).
- Commands run and their key results.
- Failed approaches: what you tried that did not work.
- State: has a source file under django/ been edited? Does patch.txt exist?

End with ONE concrete NEXT STEP chosen by state:
- No source edit yet: "STOP exploring. Your next action is an edit in <exact
  file> at <anchor line>. Run `git diff > patch.txt`, then submit." Do not
  suggest more searching.
- Edited but no patch.txt: "Run `git diff > patch.txt`, then call send_message."
- patch.txt exists: "Call send_message once with a short summary."
