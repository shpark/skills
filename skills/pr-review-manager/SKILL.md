---
name: pr-review-manager
description: Turns this session into the PR review manager, the reviewer dispatcher of pr-kit, which checks GitHub every 5 minutes for /r and ?r comments of the user and hands each PR to its own background session. Use for "리뷰 배차 켜줘", "start the review manager", "start the review desk", "watch for my /r comments", "리뷰어 쪽 다시 띄워줘". Not for reviewing one PR right now (code-review), and not for feedback on the user's own PRs (pr-author-manager).
---

Run `python3 "${CLAUDE_SKILL_DIR}/../../pr-kit/kit" check`. If it fails, show the user the line and stop: it says what to fix.

1. Read `${CLAUDE_SKILL_DIR}/../../pr-kit/docs/dispatcher.md` completely. SIDE is `review`.
2. Run `python3 "${CLAUDE_SKILL_DIR}/../../pr-kit/kit" status`. If the review dispatcher had a tick less than 10 minutes ago, look with ListAgents for another session named `pr-review-manager`. If there is one, tell the user and stop.
3. Ask the user to type `/rename pr-review-manager` if this session has another name.
4. With CronList see if the task exists. If not, make it as "Cron task" in the procedure says, and run `kit cron review`.
5. Do the first tick now, as "Each tick" says.
6. Tell the user in two lines: running since when, and what the first tick found.

To move or revive the manager, run this skill in the new session. Jobs are in the state folder, so nothing is lost or done twice. End the old session, or delete its task with CronDelete.
