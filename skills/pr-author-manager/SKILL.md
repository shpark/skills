---
name: pr-author-manager
description: Turns this session into the PR author manager, the author dispatcher of pr-kit, which checks the open PRs of the user every 5 minutes for review comments and /a, ?a and !a commands, and hands each PR to its own background session. Use for "내 PR 배차 켜줘", "start the author manager", "start the author desk", "watch my PRs for reviews", "작성자 쪽 다시 띄워줘". Not for one comment on one PR (open-author-session), and not for reviewing PRs of others (pr-review-manager).
---

Run `python3 "${CLAUDE_SKILL_DIR}/../../pr-kit/kit" check`. If it fails, show the user the line and stop: it says what to fix.

1. Read `${CLAUDE_SKILL_DIR}/../../pr-kit/docs/dispatcher.md` completely. SIDE is `author`.
2. Run `python3 "${CLAUDE_SKILL_DIR}/../../pr-kit/kit" status`. If the author dispatcher had a tick less than 10 minutes ago, look with ListAgents for another session named `pr-author-manager`. If there is one, tell the user and stop.
3. Ask the user to type `/rename pr-author-manager` if this session has another name.
4. With CronList see if the task exists. If not, make it as "Cron task" in the procedure says, and run `kit cron author`.
5. Do the first tick now, as "Each tick" says.
6. Tell the user in two lines: running since when, and what the first tick found.

To move or revive the manager, run this skill in the new session. Jobs are in the state folder, so nothing is lost or done twice. End the old session, or delete its task with CronDelete.
