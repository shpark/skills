---
name: move-agent-session
description: Safely move running Claude Code, Codex and Antigravity (agy) sessions between tmux and Rex, view a tmux session in Rex without restarting it, and find conversations that are open twice. Use when the user wants to continue an agent session in the other multiplexer, for example after changing computers, asks where their agent sessions run, or fears that resuming one creates a duplicate.
---

# Move agent sessions between tmux and Rex

A running process cannot be handed from one multiplexer to the other. The conversation is on disk, so a move means: end the old process, check that it is gone, resume the same conversation in the other place. The danger is resuming while the old process still runs. Claude Code and agy then only show a warning, and the two copies do not see each other's work.

`scripts/agent_session.py` does this with the checks. Always use it. Do not type resume commands by hand, and do not use `--continue` or `--last`, which may pick another conversation. It needs Python 3 and must run on the Linux machine that hosts the sessions.

## Choose the way

| Situation | Do |
|---|---|
| Runs in tmux, wanted in Rex ("bring", "move", "open in Rex") | `move --to rex`: restarts it once, as a native Rex block without tmux |
| Runs in tmux, wanted in Rex but must not restart or must stay in tmux | `view`: a Rex block shows the same tmux process. Only if the user asks for that |
| Runs in tmux with a view in Rex, wanted in a local terminal | Nothing to move: `tmux attach -t SESSION` |
| Runs directly in Rex, wanted in tmux | `move --to tmux`: restarts it once |

A request to bring sessions to Rex means `move`. Do not replace it with `view` to avoid the restart: the user then finds tmux inside Rex, with its own keys and size. If a session is not idle, say so and offer `--after-turn` or a view for that one. If the user changes places often, mention that keeping sessions in tmux with a `view` in Rex avoids further restarts, and let them choose.

## Steps

1. List the sessions. This changes nothing.
   ```sh
   python3 scripts/agent_session.py list
   ```
2. Match the user's words to rows by name and folder. If it is not clear which one they mean, ask.
3. Show the plan with `--dry-run`, then run it without:
   ```sh
   python3 scripts/agent_session.py move SESSION --to tmux --session work --dry-run
   python3 scripts/agent_session.py move SESSION --to tmux --session work
   python3 scripts/agent_session.py move SESSION --to rex --session work
   python3 scripts/agent_session.py view SESSION --session work
   ```
   `SESSION` is a pid, a conversation id or an exact name. `--session` is the tmux or Rex session to put it in. A missing one is created.
4. Tell the user where each session is now and the attach command that was printed. Report every refusal with its reason.

To move several, move them one at a time and leave out those that are not idle.

**Moving the session you run in** ends you. Pass `--after-turn`, tell the user where to look and where the log is, and end your turn. A helper moves the session when it is idle.

## What to tell the user before a move

- Text typed but not sent is lost.
- Background commands of a Claude Code or agy session end with it.
- Options such as the model are passed on. A mode changed inside the session, such as the permission mode, may not be: check it afterwards. The dry run lists options that are not passed on.
- The old tmux pane or Rex block may stay open with an empty shell. Do not close it without being asked.
- Each session gets its own Rex window, named after it. When the agent ends, the block stays open with its last output but has no shell.
- After moving sessions that had a view, the old view blocks show only empty shells. Name them and offer to close them.

## When it refuses

- **Not idle:** wait or use `--after-turn`. Use `--force` only if the user accepts losing the running work. State `shell` means that a background command runs, `waiting` that it waits for an answer.
- **DUPLICATE:** each copy may hold messages that the other lacks. Show the user both places and let them choose which to close. Never choose yourself.
- **Conversation id unclear:** happens with Codex when several conversations share a folder. Have the user run `/status` in it, then pass `--id`.
- **Did not end in time:** never use `kill -9`. Have the user look at that terminal.
- **Not confirmed:** the new terminal may be asking something, such as whether to trust the folder. Look at it before trying again: a second try could create the duplicate.

## How the tools differ

| | Which process has the conversation | Opened twice |
|---|---|---|
| Claude Code | `sessions/PID.json` in its config folder, with the state | Warns, both go on separately |
| agy | Holds `presence/ID.lock` open | Warns, both go on separately |
| Codex | A shared background server. Terminals are windows onto it | Both show the same live conversation |
| Codex with `--no-daemon` | The terminal process itself | The second is locked out |

So for Codex with its server, the script opens the new terminal first and then ends the old one, and work goes on during the move. These are internals seen in Claude Code 2.1, Codex 0.180, agy 1.6 and Rex 1.1. If `list` shows `?` or `unknown` after an update, check them again. The idle state of agy is read from its screen.
