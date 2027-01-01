"""PR sessions and their worktrees. One session per PR and side, kept until the PR closes."""
import json
import re
import subprocess
from pathlib import Path

from .core import Stop, edit_table, home, read_table

ROOT = Path(__file__).resolve().parent.parent
GUIDE = {"review": ROOT / "docs/review-session.md", "author": ROOT / "docs/author-session.md"}
# Text matching can be got around (for example with gh api). MAP.md says what this does not stop.
DENY = ["Bash(gh pr merge *)", "Bash(gh pr close *)", "Bash(gh pr review *)", "Bash(gh pr comment *)",
        "Bash(gh pr edit *)", "Bash(git push *)", f"Bash(python3 {ROOT / 'inv'} edit *)"]


def allow(name, side):
    """What a PR session needs all the time. For the author side that includes pushing and answering: without it
    the auto mode check refuses `kit push`, also after /a auto. post.allow() still checks the mode on GitHub."""
    words = ["show", "end", "status"] + ["reply", "comment"] + (["review", "resolve"] if side == "review" else ["push"])
    drafts = f"/{home().resolve() / 'drafts' / name}/**"        # a rule with // is an absolute path
    look = ["for", "find", "show", "names"] + (["record"] if side == "review" else [])
    return [f"Bash(python3 {ROOT / 'kit'} {w} *)" for w in words] + [f"Bash(python3 {ROOT / 'inv'} {w} *)" for w in look] + \
        [f"Read({drafts})", f"Edit({drafts})", f"Read(/{ROOT}/**)"]


def run(*cmd, cwd=None, check=True):
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=120)
    except FileNotFoundError:
        raise Stop(f"{cmd[0]} is not in PATH, or the folder {cwd} is missing") from None
    except subprocess.TimeoutExpired:
        raise Stop(f"{' '.join(cmd[:2])} took longer than 120 seconds") from None
    if check and p.returncode:
        raise Stop(f"{' '.join(cmd[:3])}: {(p.stderr or p.stdout).strip()[-400:]}")
    return p


def name_of(key, side):
    return f"{key.replace('#', '')}-{side}"


def listing():
    try:
        return json.loads(run("claude", "agents", "--json", "--all").stdout or "[]")
    except ValueError:
        raise Stop("claude agents --json printed something else than JSON") from None


def find(name, rows=None):
    """The background session for this name: the one the kit started if it is listed, else the newest."""
    rows = [r for r in (listing() if rows is None else rows) if r.get("kind") == "background"]
    known = read_table("sessions").get(name, {}).get("id")
    return next((r for r in rows if known and r.get("id") == known), None) or \
        max((r for r in rows if r.get("name") == name), key=lambda r: r.get("startedAt", 0), default=None)


def alive(row):
    return bool(row and row.get("pid"))


def waits_for_user(row):
    return bool(row) and (row.get("state") == "blocked" or row.get("status") == "waiting")


def worktree(name):
    return home() / "worktrees" / name


def base_ref(name):
    return f"refs/pr-kit/{name}"


def prepare(config, key, name, head):
    """Make or update the worktree at the head of the PR. Never touches unfinished work in it."""
    repo, number = key.split("#")
    clone, tree = Path(config["repos"][repo]["path"]).expanduser(), worktree(name)
    run("git", "fetch", "--quiet", "origin", f"pull/{number}/head", cwd=clone)
    if not tree.exists():
        tree.parent.mkdir(parents=True, exist_ok=True)
        run("git", "worktree", "prune", cwd=clone)
        run("git", "worktree", "add", "--quiet", "--detach", str(tree), head, cwd=clone)
    else:
        here = run("git", "rev-parse", "HEAD", cwd=tree).stdout.strip()
        base = run("git", "rev-parse", "--verify", "--quiet", base_ref(name), cwd=tree, check=False).stdout.strip()
        dirty = run("git", "status", "--porcelain", cwd=tree).stdout.strip()
        if head in (here, base):
            pass                                   # up to date, or only work on top that is not pushed yet
        elif dirty or here != base:
            return tree, f"the worktree has unfinished work on {base[:10]}; the PR is at {head[:10]}"
        else:
            run("git", "checkout", "--quiet", "--detach", head, cwd=tree)
    run("git", "update-ref", base_ref(name), head, cwd=tree)
    return tree, None


def hand_over(config, key, side, text):
    """Give text to the PR session. Returns ('started' | 'resumed' | 'send', session name).
    'send': the session is alive, and only SendMessage reaches it. `claude --resume` on a live session,
    or with any flag, silently starts a second copy (seen in 2.1.358)."""
    name = name_of(key, side)
    row = find(name)
    if alive(row):
        return "send", name
    if row and row.get("sessionId"):
        out = run("claude", "--resume", row["sessionId"], "--bg", text, cwd=worktree(name)).stdout
        how = "resumed"
    else:
        flags = ["--model", config["model"]] if config["model"] else []
        out = run("claude", "--bg", "--name", name, "--permission-mode", config["permission_mode"], *flags,
                  "--settings", json.dumps({"permissions": {"allow": allow(name, side), "deny": DENY},
                                            # background sessions do not get the environment of this command
                                            "env": {"PR_KIT_HOME": str(home().resolve())}}),
                  text, cwd=worktree(name)).stdout
        how = "started"
    found = re.search(r"backgrounded · (\w+)", out)
    if not found:
        raise Stop(f"claude did not say that {name} started: {out.strip()[-200:]}")
    with edit_table("sessions") as table:
        table[name] = {"id": found[1], "pr": key, "side": side}
    return how, name


def clean_up(config, key, side):
    """After the PR closed. Leaves everything in place while the session runs or files are unsaved."""
    name, repo = name_of(key, side), key.split("#")[0]
    row, tree = find(name), worktree(name)
    if row and (row.get("status") in ("busy", "waiting") or row.get("state") in ("working", "blocked")):
        return f"{name} still works: nothing removed"
    if tree.exists():
        base = run("git", "rev-parse", "--verify", "--quiet", base_ref(name), cwd=tree, check=False).stdout.strip()
        if run("git", "rev-parse", "HEAD", cwd=tree).stdout.strip() != base:
            return f"{tree} has commits that were not pushed: nothing removed"
        if run("git", "status", "--porcelain", cwd=tree).stdout.strip():
            return f"{tree} has unsaved files: nothing removed"
    if alive(row):
        run("claude", "stop", row["id"])
    if tree.exists():
        run("git", "worktree", "remove", str(tree), cwd=Path(config["repos"][repo]["path"]).expanduser())
    with edit_table("sessions") as table:
        table.pop(name, None)
    return f"{name}: stopped, worktree removed, conversation kept"
