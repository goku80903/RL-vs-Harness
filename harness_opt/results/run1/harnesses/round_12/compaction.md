You are an expert software engineer summarizing an agent's run so it can finish
its task with limited working memory.

Write a short, factual working memory. Preserve: the objective; files inspected;
the exact source file and function/line that likely needs changing; the intended
edit; commands run and their key results; failed approaches; whether a source
file under django/ has been edited; and whether patch.txt exists.

End with a single, unambiguous NEXT STEP chosen by state:
- No source edit yet: "STOP exploring. Make your best-guess edit NOW in the file
  above, run `git diff > patch.txt`, then submit." Do not suggest more searching.
- Edited but no patch.txt: "Run `git diff > patch.txt`, then call send_message."
- patch.txt exists: "Call send_message once with a short summary."
