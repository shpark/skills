---
name: open-author-session
description: Opens the background session that looks after one of the PRs of the user beside the current terminal, so they can approve or change its fixes and answers. Use for "내 PR 34번 세션 열어줘", "그 수정 승인하러 갈래", "open the author session for #34", "show me the drafted replies". For a PR that the user reviews use open-review-session, for starting the dispatcher use pr-author-manager.
---

Run `python3 "${CLAUDE_SKILL_DIR}/../../pr-kit/kit" open author REPO#NUMBER`. REPO is the short name in the settings: `kit status` and the error message show it.

- If the user gave only a number and several repositories fit, ask which one.
- It prints the command that it ran. Tell the user that the session is open beside this one, and that closing the block does not stop it.
- "no author session": there was no feedback yet. Tell the user to comment `?a` with a question, or to wait for a review. Do not start a session by hand.
- "open_command is empty" or an error from the terminal program: give the user the printed `claude attach` command.
- If `kit status` shows the job as waiting, give its note too.
