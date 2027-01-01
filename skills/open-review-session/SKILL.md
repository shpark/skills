---
name: open-review-session
description: Opens the background session that reviews a PR beside the current terminal, so the user can question or correct its findings. Use for "12번 리뷰 세션 열어줘", "이 PR 리뷰에 대해 물어볼래", "open the review session for #12", "let me talk to the reviewer of that PR". For feedback on the user's own PR use open-author-session, for starting the dispatcher use pr-review-manager.
---

Run `python3 "${CLAUDE_SKILL_DIR}/../../pr-kit/kit" open review REPO#NUMBER`. REPO is the short name in the settings: `kit status` and the error message show it.

- If the user gave only a number and several repositories fit, ask which one.
- It prints the command that it ran. Tell the user that the session is open beside this one, and that closing the block does not stop it.
- "no review session": the PR was not reviewed yet. Tell the user to comment `/r` on it. Do not start a session by hand.
- "open_command is empty" or an error from the terminal program: give the user the printed `claude attach` command.
- If `kit status` shows the job as waiting, give its note too.
