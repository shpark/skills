#!/bin/sh
# Link the skills of this repository into Claude Code and make the settings file. Changes nothing that exists.
set -eu
here=$(cd "$(dirname "$0")" && pwd)
skills=${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills
state=${PR_KIT_HOME:-${XDG_STATE_HOME:-$HOME/.local/state}/pr-kit}
mkdir -p "$skills" "$state"
for name in pr-review-manager pr-author-manager open-review-session open-author-session explain-with-figures serve-pages lab-resource-manager invariants-manager; do
    target=$skills/$name
    if [ -e "$target" ] || [ -L "$target" ]; then
        echo "kept    $target"
    else
        ln -s "$here/../skills/$name" "$target"
        echo "linked  $target"
    fi
done
if [ -e "$state/config.json" ]; then
    echo "kept    $state/config.json"
else
    cp "$here/config.example.json" "$state/config.json"
    echo "made    $state/config.json: fill in account and repos, then run: python3 $here/kit check"
fi
