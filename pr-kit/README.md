# pr-kit

Lets Claude Code sessions do two chores on GitHub PRs, under your own account and on your own machine:

- **Reviewer:** comment `/r` on a PR. A background session reviews it, posts, and looks again when the author pushes or answers. [All commands](docs/review-help.md)
- **Author:** when your PR gets a review, a session checks each point, prepares fixes and answers, and asks you before it pushes. [All commands](docs/author-help.md)

If the sessions share test devices, a third session lends those out one at a time. Nothing here merges.

```
cron (5 min) → dispatcher session → kit tick (no LLM, reads only) → news? → one background session per PR
                                                                  → none: one line, done
```

## Set up

Needs Linux, Python 3.11, `git`, `gh` (logged in) and Claude Code. Optional: Rex or another terminal program that opens a block, [arrakeen](https://github.com/shpark/arrakeen) for notices, [clean-figures](https://github.com/shpark/clean-figures) for `/r explain`.

1. `./install.sh` links the skills and makes `~/.local/state/pr-kit/config.json`.
2. Fill in `account` and `repos` there.
3. Run `claude` once in each clone and accept the trust question. Background sessions cannot start otherwise.
4. `python3 kit check`
5. In one session say "start the review desk", in another "start the author desk". Leave them open.

The first tick takes comments of the last 24 hours. Older ones are ignored.

## Settings

| Name | Meaning |
|---|---|
| `account`, `repos` | Your login; short name → `github` (OWNER/REPO) and `path` of the clone |
| `max_sessions` | PR sessions that work at the same time, both sides together. More wait in a queue |
| `quiet_minutes` | How long the author must be quiet before the next look |
| `stale_minutes` | After this a running job is reported |
| `wait_days` | When `/r wait` expires |
| `restore_minutes` | Time kept free at the end of a device's hours |
| `model`, `permission_mode` | For new PR sessions. Empty: your default model. Modes that skip all questions are refused |
| `open_command` | Opens a command in a new block. `claude attach ID` is added |
| `notices_command` | For example `["python3", "/path/to/arrakeen/notices.py"]`. Empty: no notices |

Shared devices go into `devices.json` beside it, see [devices.example.json](devices.example.json). `PR_KIT_HOME` moves the whole folder.

`python3 kit status` shows jobs and when each dispatcher last looked. [MAP.md](MAP.md) says where everything is and what is not tested.

Tests: `python3 -m unittest` in this folder. They need no network.
