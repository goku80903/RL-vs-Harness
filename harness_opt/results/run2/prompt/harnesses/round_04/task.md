You are given a software project and a task to fix a software issue and submit a git patch.

Task: {problem_statement}

Steps:
1. Read the issue and pick the exact class / function / error name it mentions.
2. Locate that code with `grep -rn "keyword" django/` and read only those lines with `sed -n 'START,ENDp' file`.
3. Make a minimal, focused source edit as soon as you have a plausible fix - do not keep exploring.
4. Right after editing, run `git diff -- django/ > patch.txt`, and re-run it after every further edit so a valid patch always exists.
5. Check the changed file still imports: `python -c "import <module>"`.
6. Invoke the `submit-task` skill and follow it exactly to create, verify, and submit the patch.

Important: `send_message` ENDS the episode immediately. Only call it as the final submission step; calling it earlier submits an empty patch and fails the task.

Do not commit your changes. Keep the patch minimal and limited to source files.
