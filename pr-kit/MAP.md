# Map

Sections are those of the specification that this was built from. Tests run with `python3 -m unittest TEST` in this folder.

| Specification | Where | Check |
|---|---|---|
| 3 tick, no LLM, one line when quiet | `prkit/jobs.py` `tick()`, `docs/dispatcher.md` | `tests.test_flow.Flow.test_idle_writes_nothing` |
| 3 state, locks on the local disk | `prkit/core.py` `edit_table()`, `lock_path()` | `tests.test_core.State` |
| 3 taken before handed over, never twice | `prkit/jobs.py` `start()` | `tests.test_flow.Flow.test_new_session` |
| 3 visible mark, own account only | `prkit/github.py` `bot_role()`, `prkit/post.py` `signed()` | `tests.test_review.Commands`, `tests.test_flow.Flow.test_mark_empty_and_foreign` |
| 3 a failing tick is told once | `prkit/jobs.py` `tick()` | `tests.test_flow.Flow.test_failure_is_told_once` |
| 3 stuck jobs come back | `prkit/jobs.py` `upkeep()` | `tests.test_flow.Flow.test_dead_session_comes_back`, `test_long_running_job_comes_back` |
| 3 one session per PR, limit, queue | `prkit/sessions.py` `hand_over()`, `prkit/jobs.py` `start()` | `tests.test_flow.Flow.test_queue`, `test_live_session_gets_a_message`, `test_stopped_session_is_resumed_without_flags` |
| 4 `/r` words, `?r` | `prkit/review.py` `parse()`, `docs/review-help.md` | `tests.test_review.Parse`, `Commands`, `tests.test_docs` |
| 4 looking again, `/r once`, `/r wait` | `prkit/review.py` `tick()` | `tests.test_review.Followup`, `Wait` |
| 4 method, views, grades | `docs/review-rules.md`, `docs/review-session.md` | `tests/scenarios.md` |
| 5 `/a`, `?a`, `!a` | `prkit/author.py`, `docs/author-help.md` | `tests.test_author.Commands`, `tests.test_docs` |
| 5 unanswered reviews, ready to merge | `prkit/author.py` `tick()` | `tests.test_author.Feedback`, `Merge` |
| 5 approval, moved branch, lease | `prkit/post.py` `allow()`, `push()` | `tests.test_flow.Flow.test_human_mode_needs_approval`, `test_moved_branch_is_not_overwritten`, `test_rewrite_must_be_asked_for` |
| 6 devices | `prkit/desk.py`, `docs/device-desk.md`, `docs/borrowing.md` | `tests.test_desk` |
| 7 skills | `../skills/`: pr-review-desk, pr-author-desk, open-review-session, open-author-session, explain-with-figures, serve-pages, device-desk | `tests.test_pages` for the page server |
| 8 notices | `prkit/jobs.py` `wanted_notices()`, `sync_notices()` | `tests.test_flow.Flow.test_notices_open_and_close` |
| 9 GitHub details | `prkit/post.py` | `tests.test_flow.Flow.test_reply_goes_to_the_first_comment`, `test_review` |

- **State folder:** `PR_KIT_HOME`, else `~/.local/state/pr-kit`. The page server uses `SERVE_PAGES_HOME` and `SERVE_PAGES_PORT`.
- **Offline tests:** `python3 -m unittest`. They use a fake `gh` and `claude` from `PATH` and a local git remote.
- **Names of all lines and messages:** `prkit/lines.py`.
- **Writes to GitHub:** only `prkit/post.py`, called by `kit review`, `reply`, `comment`, `resolve`, `push` (all with `--dry-run`), and by `kit start` and `kit end` for the usage text and 👀. `prkit/github.py` sends what `post.py` gives it.

## Prevented by code

- The mark is always added. Empty text, a comment of another PR, and a second post for the same job are refused.
- APPROVE without `/r auto`, or with a 🧨, 🤨 or 🙋 in an inline comment.
- Pushing and answering reviews in mode `human` without `--approved`. The mode is read from GitHub each time.
- Pushing over a branch that moved. Rewriting history without `--rewrite`.
- Closing threads that the reviewer side did not open.
- `gh pr merge`, `close`, `review`, `comment`, `edit` and `git push` in PR sessions, by `permissions.deny`.
- Lending a device twice, returns and extensions by others, loans outside the hours.

## Prevented only by the guides

- `--approved` holds what the session writes there. `kit` cannot know if the user said it.
- `permissions.deny` compares text. `gh api`, another shell form or a script can still merge or push. A branch protection rule on GitHub is the real limit.
- A 🧨, 🤨 or 🙋 that stands only in the text of an approving review is not detected.
- `kit desk --from` and `kit desk free` believe the session that calls them.
- Whether a device was really restored.

## Not run

- **PR sessions for real.** Claude Code refused to start one, since the test clone was not trusted yet. So the parts that need a session were not run: starting, `SEND`, a session that reviews or fixes by itself, stopping one in the middle.
- Dispatcher and device desk as open sessions: the cron task, two dispatchers at once, reviving, two sessions that share a device.
- `kit open` with a terminal program, notices with the real arrakeen, explain-with-figures from start to end.
- Whether each skill is called for the right requests and only those.
- `/r draft` and `/r auto` with approval on GitHub, PRs from forks, PRs with more than 100 comments (only the last 100 are read).
- The situations in `tests/scenarios.md` were asked once each, not three times. B2, B4 to B6, B10 to B12, B14, C2, C4 and G8 of the verification were not asked.

Run on GitHub, in a private test repository on 2026-12-31, with the building session typing the commands that a PR session would run: check, ticks, `/r`, `/a help`, review, answer in a thread, closing it, refusing a second post, refusing to push in mode `human`, push and answer after `/a auto`.

## Different from the specification

- It is a folder in an existing repository, not a repository of its own. This file is therefore not at the top.
- Usage text, wrong words and 👀 are handled by `kit start`, not by a session: they need no judgment.
- `STALE` also comes 5 minutes after a session ended without closing its job, not only after a long time.
- A job can be `parked`: it waits for a device or another session, not for the user, so it makes no notice.
- The desk has commands beside the messages: `before` (note the measured state), `skip` (a `GRANT` did not arrive), `free`, `newcomers`. A `GRANT` can have `missing="..."`.
- A request for longer than a device's hours is shortened, not refused. An extension beyond them is refused.
- Commands from more than 24 hours before the first tick are ignored.
