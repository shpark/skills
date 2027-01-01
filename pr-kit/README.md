# pr-kit

Lets Claude Code sessions do two chores on GitHub PRs, under your own account and on your own machine:

- **Reviewer:** comment `/r` on a PR. A background session reviews it, posts, and looks again when the author pushes or answers. [All commands](docs/review-help.md)
- **Author:** when your PR gets a review, a session checks each point, prepares fixes and answers, and asks you before it pushes. After `/a auto` on that PR it pushes without asking. [All commands](docs/author-help.md)

Reviews can also keep a **catalog of invariants**: what must hold however the code changes. Each review checks the PR against it and adds what it found. A session tends it once a day, and you decide every change of meaning. It is off until you write `inv/domains.json` in the state folder, see [domains.example.json](domains.example.json). Say "start the invariants manager" for help.

If the sessions share test devices, a third session lends those out one at a time. Nothing here merges.

```
cron (5 min) → dispatcher session → kit tick (no LLM, reads only) → news? → one background session per PR
                                                                  → none: one line, done
```

## Set up

Needs Linux, Python 3.11, `git`, `gh` (logged in) and Claude Code. Optional: Rex or another terminal program that opens a block, [arrakeen](https://github.com/shpark/arrakeen) for notices, [clean-figures](https://github.com/shpark/clean-figures) for `/r explain` and the look of the catalog pages.

1. `./install.sh` links the skills and makes `~/.local/state/pr-kit/config.json`.
2. Fill in `account` and `repos` there.
3. Run `claude` once in each clone and accept the trust question. Background sessions cannot start otherwise.
4. `python3 kit check`
5. In one session say "start the review manager", in another "start the author manager". Leave them open.

The first tick takes comments of the last 24 hours. Older ones are ignored.

## Settings

| Name | Meaning |
|---|---|
| `account`, `repos` | Your login; short name → `github` (OWNER/REPO) and `path` of the clone |
| `max_sessions` | PR sessions that work at the same time, both sides together. More wait in a queue |
| `quiet_minutes` | How long the author must be quiet before the next look |
| `stale_minutes` | After this a running job is reported |
| `wait_days` | When `/r wait` expires |
| `trusted` | Logins whose comments may start an author session although they have no role in the repository, for example review bots. Comments of other strangers are only reported to you |
| `restore_minutes` | Time kept free at the end of a device's hours |
| `model`, `permission_mode` | For new PR sessions. Empty: your default model. Modes that skip all questions are refused |
| `open_command` | Opens a command in a new block. `claude attach ID` is added |
| `notices_command` | For example `["python3", "/path/to/arrakeen/notices.py"]`. Empty: no notices |

Shared devices go into `devices.json` beside it, see [devices.example.json](devices.example.json). `PR_KIT_HOME` moves the whole folder. For a second set of managers, export it before you start `claude` for each of them, and give the repositories other short names: PR sessions are found by name.

`python3 kit status` shows jobs and when each dispatcher last looked. [MAP.md](MAP.md) says where everything is and what is not tested.

Tests: `python3 -m unittest` in this folder. They need no network.
