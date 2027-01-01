---
name: lab-resource-manager
description: Turns this session into the lab resource manager, which lends shared devices, machines or test accounts to other sessions, one holder at a time, with a queue and a ledger. Use for "장비 배정 세션 켜줘", "start the lab resource manager", "start the device desk", "lend out the shared boards", "장비 빌려주는 세션 다시 띄워줘". Not for borrowing a device for a task (docs/borrowing.md in pr-kit), and not for handing out PRs (pr-review-manager, pr-author-manager).
---

Run `echo LIST | python3 "${CLAUDE_SKILL_DIR}/../../pr-kit/kit" desk message` and show the user the ledger.

1. "no devices": show the user the path in the message and `${CLAUDE_SKILL_DIR}/../../pr-kit/devices.example.json`, and stop. They write that file themselves.
2. Read `${CLAUDE_SKILL_DIR}/../../pr-kit/docs/lab-resource-manager.md` completely.
3. Look with ListAgents for another session named `lab-resource-manager`. If there is one, tell the user and stop.
4. If this session has another name, ask the user to type `/rename lab-resource-manager`: others send their requests to that name.
5. Run `kit desk sweep` and do what the guide says for each line. The ledger goes on where it was: never clear it.
6. With CronList see if the task exists. If not, CronCreate with `*/30 * * * *`, repeating, and the prompt: Run `python3 KIT desk sweep`, with the full path of `kit`. If the only line starts with IDLE, answer with that line and stop. Otherwise follow "The sweep" in docs/lab-resource-manager.md, with its full path.
7. Run `kit desk newcomers`. Send each session it names one line, once: `Shared devices are lent by the session lab-resource-manager. Read docs/borrowing.md in pr-kit before you change one.` Give the full path.
8. Tell the user which devices are free, held or `DIRTY`.

Claude Code removes the cron task after 30 days, and it does not run while this session is closed. Run this skill again then: the ledger keeps holders and queues.
