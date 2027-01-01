# skills

Agent skills I use day to day.

**[How the agents work together](https://shpark.github.io/skills/)** explains them in figures. In the [demo](https://github.com/shpark/pr-kit-demo/pulls), they review real pull requests.

Each folder in `skills/` is one skill: a `SKILL.md` with a name, a description that tells the agent when to use it, and instructions, plus any scripts or references it needs.

## Skills

| Skill | What it does |
|---|---|
| [move-agent-session](skills/move-agent-session/SKILL.md) | Moves running Claude Code, Codex and Antigravity sessions between tmux and Rex without opening a conversation twice, keeping names, tabs and splits |
| [pr-review-manager](skills/pr-review-manager/SKILL.md) | Watches for your `/r` comments and has background sessions review those PRs. Part of [pr-kit](pr-kit/README.md) |
| [pr-author-manager](skills/pr-author-manager/SKILL.md) | Watches your own PRs and prepares fixes and answers to reviews. Part of pr-kit |
| [open-review-session](skills/open-review-session/SKILL.md), [open-author-session](skills/open-author-session/SKILL.md) | Open the background session of a PR beside your terminal. Part of pr-kit |
| [lab-resource-manager](skills/lab-resource-manager/SKILL.md) | Lends shared devices to one session at a time. Part of pr-kit |
| [invariants-manager](skills/invariants-manager/SKILL.md) | Tends a catalog of what must always hold, fed by your PR reviews. Part of pr-kit |
| [explain-with-figures](skills/explain-with-figures/SKILL.md) | Explains the current work or a PR as a local page. Needs [clean-figures](https://github.com/shpark/clean-figures) |
| [serve-pages](skills/serve-pages/SKILL.md) | Shows local HTML files and folders from one small web server |

## Install

Clone the repo, then link the skills you want into the skills folder of your agent. For Claude Code:

```sh
git clone https://github.com/shpark/skills.git
cd skills
mkdir -p ~/.claude/skills
ln -s "$PWD/skills/SKILL_NAME" ~/.claude/skills/
```

For Codex, link into `~/.codex/skills/` instead. A linked skill is updated by `git pull`.

The skills of pr-kit need the folder `pr-kit/` of this repository and a settings file: run `pr-kit/install.sh`, see [pr-kit](pr-kit/README.md).

## License

[MIT](LICENSE)
