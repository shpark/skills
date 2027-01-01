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
| 6 devices | `prkit/desk.py`, `docs/lab-resource-manager.md`, `docs/borrowing.md` | `tests.test_desk` |
| 7 skills | `../skills/`: pr-review-manager, pr-author-manager, open-review-session, open-author-session, explain-with-figures, serve-pages, lab-resource-manager, invariants-manager | `tests.test_pages` for the page server |
| 7 invariant catalog (own document) | `inv`, `prkit/catalog.py`, `prkit/audit.py`, `prkit/draw.py`, `docs/invariants.md`, `docs/invariants-manager.md` | `tests.test_inv`: the numbers in the test names are those of its checks |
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
- Starting author work for a comment by someone who has no role in the repository and is not in `trusted`. It is reported as `STRANGER`. Their approval does not count either.
- Closing threads that the reviewer side did not open.
- `gh pr merge`, `close`, `review`, `comment`, `edit` and `git push` in PR sessions, by `permissions.deny`.
- Invariants: a review cannot change a sentence, record an unposted review, or call a violation fixed before the fix is in the default branch.
- Lending a device twice, returns and extensions by others, loans outside the hours.

## Prevented only by the guides

- `--approved` holds what the session writes there. `kit` cannot know if the user said it. Author sessions may run `kit push`, `reply` and `comment` without a question from Claude Code, since auto mode otherwise refuses the push also after `/a auto`. So in mode `human` only the guide keeps a session from claiming an approval. The same goes for `inv edit --approved`.
- PR sessions can still read comments of strangers through `kit show` and `gh`. That they do not follow them depends on the guide.
- `permissions.deny` compares text. `gh api`, another shell form or a script can still merge or push. A branch protection rule on GitHub is the real limit.
- A 🧨, 🤨 or 🙋 that stands only in the text of an approving review is not detected.
- `kit desk --from` and `kit desk free` believe the session that calls them.
- Whether a device was really restored.

## Run for real

In a private test repository on GitHub, 2026-12-31 and 2027-01-01, with Claude Code 2.1.358. PR sessions and dispatchers were background sessions.

- Both dispatchers with their own cron task: a tick every 5 minutes, jobs taken and handed over, one line when nothing is new.
- **The whole loop without a person, mode `auto`:** `/r lab` on a PR with a planted bug. The reviewer found it and posted steps that show it. The author session fixed it, pushed and answered. At a later tick the reviewer checked the fix, answered and closed its thread.
- Mode `human`: pushing and answering refused without `--approved`. Here the building session typed the commands.
- A message to a live session, and a second start for a job that did not end.
- A review with the catalog: table with 🆕 in the posted text, recorded afterwards, shown on the pages. The first try posted but could not record, which led to `inv names` and to all refusals at once. `inv tidy` then reported that review as unrecorded.
- The daily check of the keeper, once, by a fresh session on a copy: it recorded the missing review, proposed a merge and did not do it, and marked a wrong sentence as violated and left it as it was.
- Pages of the catalog in Chromium, 1280 and 390 pixels wide: grade buttons, reload, link to a hidden item, old addresses, no script, no sideways scrolling.

- In a public demo repository, 2027-01-01, by another session and with a state folder of its own: both managers as background sessions under their present names, three reviews at once into one catalog without duplicates, and the whole loop in mode `auto`. It showed that a second look did not tell the catalog that a violation was gone, and that the pages called such an item free of violations.

What these runs changed: sessions did not get `PR_KIT_HOME`; the guides did not say that the deny rules come from pr-kit, so a session refused to use `kit push`; auto mode refused `kit push`; a note claimed that an unchanged PR had moved; refusals of `inv record` came one after the other.

## Not run

- Reviving a dispatcher, two dispatchers for one side, stopping a PR session in the middle, 30 days of cron.
- Two real sessions that share a device. The manager was run only by its command and with guides read by fresh sessions.
- The user approving in a PR session in mode `human`.
- The keeper of the catalog as an open session with its cron task. Filling a catalog from past reviews.
- `STRANGER` with a real stranger.
- `kit open` with a terminal program, notices with the real arrakeen, explain-with-figures from start to end.
- Whether each skill is called for the right requests and only those.
- `/r draft` and `/r auto` with approval on GitHub, PRs from forks, PRs with more than 100 comments (only the last 100 are read).
- The situations in `tests/scenarios.md` were asked once each, not three times. B2, B4 to B6, B10 to B12, B14, C2, C4 and G8 of the verification were not asked.

## Different from the specification

- It is a folder in an existing repository, not a repository of its own. This file is therefore not at the top.
- Usage text, wrong words and 👀 are handled by `kit start`, not by a session: they need no judgment.
- `STALE` also comes 5 minutes after a session ended without closing its job, not only after a long time.
- A job can be `parked`: it waits for a device or another session, not for the user, so it makes no notice.
- The manager has commands beside the messages: `before` (note the measured state), `skip` (a `GRANT` did not arrive), `free`, `newcomers`. A `GRANT` can have `missing="..."`.
- A request for longer than a device's hours is shortened, not refused. An extension beyond them is refused.
- Commands from more than 24 hours before the first tick are ignored.
- Only people with a role in the repository, and the list `trusted`, start author work.
- The catalog lives in the state folder, and `inv` uses the repositories of `config.json`. `record` also takes `checked`: whether known items hold in this PR. `inv names`, `edit` and `draw` are extra commands.
