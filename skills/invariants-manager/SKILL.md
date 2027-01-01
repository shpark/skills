---
name: invariants-manager
description: Turns this session into the invariants manager, the keeper of the invariant catalog of pr-kit, which checks once a day what merged PRs and new reviews changed and prepares decisions for the user. Use for "invariant 관리 세션 켜줘", "start the invariants manager", "start the invariant desk", "tidy the invariant catalog", "목록 정리 세션 다시 띄워줘", "which invariants wait for my decision?". Not for reviewing a PR (pr-review-manager, code-review), and not for showing other pages (serve-pages).
---

`INV` is `python3 "${CLAUDE_SKILL_DIR}/../../pr-kit/inv"`. Run `INV draw`.

1. "no catalog": show the user the path in the message and `${CLAUDE_SKILL_DIR}/../../pr-kit/domains.example.json`, and offer to fill it in together as "First filling" in the guide says.
2. Read `${CLAUDE_SKILL_DIR}/../../pr-kit/docs/invariants-manager.md` completely.
3. If the user asked only about decisions that wait, run `INV tidy`, show the proposals with the advice, and stop here.
4. Look with ListAgents for another session named `invariants-manager`. If there is one, tell the user and stop. If this session has another name, ask the user to type `/rename invariants-manager`.
5. With CronList see if the daily task exists. If not, make it as "Cron task" in the guide says.
6. Do the daily check now.
7. Show the pages with the skill serve-pages, under the name `invariants`: the folder `pages` beside `catalog.jsonl`. `INV draw` prints its path. Give the user the address.
