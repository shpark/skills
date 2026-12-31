---
name: explain-with-figures
description: Explains the work of this session or a PR as a local page with clean-figures drawings, and marks what was checked and what is a guess. Use for "지금 하는 작업 그림으로 설명해줘", "이 PR이 뭘 하는지 페이지로 보여줘", "explain this change with figures", "make me a visual walkthrough". Not for a single figure (clean-figures), and not for showing a page that exists (serve-pages).
---

Load the skill clean-figures first. If it is missing, tell the user to install it from https://github.com/shpark/clean-figures and stop.

1. Name the reader's question in one sentence, for example "Why could the buffer be freed twice, and what stops it now?" The page answers that.
2. Collect the facts from code, diff and test output. Note for each if you **checked** it (command or file and line) or if it is a **guess**.
3. Make a new folder `~/.local/state/explain-pages/NAME` with one `index.html`:
   - first the answer, in two or three sentences
   - one to four figures, each with one point: what was, what is, what happens when
   - a table of statements: Checked, with the evidence, or Guess, with what would settle it
   - what is still open
4. Draw with real names and numbers from the code. Illustrative values are labelled so.
5. Run `check_figures.py` of clean-figures, and look at its pictures.
6. Run `python3 "${CLAUDE_SKILL_DIR}/../serve-pages/scripts/pages.py" add NAME ~/.local/state/explain-pages/NAME` and give the user the address in the first line.

The address works only on this machine: never post it on a PR. Write in the language that the user speaks. If a step fails, say which one, and give the path of the file.
