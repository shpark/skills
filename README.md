# skills

Agent skills I use day to day.

Each folder in `skills/` is one self-contained skill: a `SKILL.md` with a name, a description that tells the agent when to use it, and instructions, plus any scripts or references it needs.

## Skills

| Skill | What it does |
|---|---|
| [move-agent-session](skills/move-agent-session/SKILL.md) | Moves running Claude Code, Codex and Antigravity sessions between tmux and Rex without opening a conversation twice, keeping names, tabs and splits |

## Install

Clone the repo, then link the skills you want into the skills folder of your agent. For Claude Code:

```sh
git clone https://github.com/shpark/skills.git
cd skills
mkdir -p ~/.claude/skills
ln -s "$PWD/skills/SKILL_NAME" ~/.claude/skills/
```

For Codex, link into `~/.codex/skills/` instead. A linked skill is updated by `git pull`.

## License

[MIT](LICENSE)
