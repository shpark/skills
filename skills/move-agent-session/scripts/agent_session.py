#!/usr/bin/env python3
"""List coding agent sessions (Claude Code, Codex, Antigravity) and move them
between tmux and Rex without leaving two processes on one conversation.

Python standard library only. Reads /proc, so it runs on the Linux machine that
hosts the sessions, whatever machine or terminal you look at them from.
"""
import argparse
import fcntl
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")

# Options of the old process that the resumed one gets again. Everything else
# (prompts, session choice, unknown options) is dropped and reported.
KEEP_VALUE = {
    "claude": {"--model", "--effort", "--permission-mode", "--settings", "--agent", "--add-dir"},
    "codex": {"-m", "--model", "-p", "--profile", "-s", "--sandbox", "-a", "--ask-for-approval",
              "-c", "--config", "--add-dir", "--enable", "--disable"},
    "agy": {"--model", "--effort", "--mode", "--agent", "--add-dir", "--project", "--settings"},
}
KEEP_FLAG = {
    "claude": {"--dangerously-skip-permissions", "--allow-dangerously-skip-permissions", "--chrome", "--no-chrome"},
    "codex": {"--dangerously-bypass-approvals-and-sandbox", "--search", "--no-daemon"},
    "agy": {"--dangerously-skip-permissions", "--sandbox", "--no-server"},
}
SESSION_OPTIONS = {"-r", "--resume", "-c", "--continue", "--conversation", "--session-id", "--fork-session",
                   "--last", "resume"}
KEEP_ENV = ("PATH", "CLAUDE_CONFIG_DIR", "CODEX_HOME")
NOT_INTERACTIVE = {
    "claude": {"-p", "--print"},
    "codex": {"exec", "e", "review", "app-server", "mcp", "exec-server", "remote-control", "login", "update"},
    "agy": {"-p", "--print", "--prompt", "server", "remote-control", "acp", "conversations", "mcp", "update"},
}


class Stop(Exception):
    """A reason not to go on. Shown to the user as is."""


def run(*cmd, check=True):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    if check and p.returncode:
        raise Stop(f"{' '.join(cmd[:3])} failed: {(p.stderr or p.stdout).strip()}")
    return p.stdout if p.returncode == 0 else ""


# ---- processes ----------------------------------------------------------

def read(pid, name):
    try:
        return Path(f"/proc/{pid}/{name}").read_bytes().decode(errors="replace")
    except OSError:
        return ""


def stat(pid):
    """(state, parent pid, start time) or None when the process is gone."""
    text = read(pid, "stat")
    if not text:
        return None
    f = text.rsplit(")", 1)[1].split()
    return f[0], int(f[1]), f[19]


def alive(pid, start):
    s = stat(pid)
    return bool(s and s[0] != "Z" and s[2] == start)


def link(pid, name):
    try:
        return os.readlink(f"/proc/{pid}/{name}")
    except OSError:
        return ""


def open_files(pid):
    try:
        return {link(pid, f"fd/{n}") for n in os.listdir(f"/proc/{pid}/fd")}
    except OSError:
        return set()


def ancestors(pid):
    out = set()
    while pid > 1 and pid not in out:
        out.add(pid)
        s = stat(pid)
        pid = s[1] if s else 0
    return out


# ---- sessions -----------------------------------------------------------

def claude_details(s):
    home = Path(s["env"].get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        d = json.loads((home / "sessions" / f"{s['pid']}.json").read_text())
    except (OSError, ValueError):
        return
    if str(d.get("procStart")) != s["start"]:
        return
    s.update(id=d.get("sessionId"), name=d.get("name") or "", cwd=d.get("cwd") or s["cwd"],
             state=d.get("status") or "unknown")
    if d.get("kind") != "interactive":
        s["state"] = "background"


def codex_threads(home):
    """Conversations that some Codex process has open now: id -> (pid, rollout file)."""
    out = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        if "codex" not in read(pid, "cmdline"):
            continue
        files = open_files(pid)
        for f in files:
            if f.startswith(str(home / "sessions")) and f.endswith(".jsonl"):
                m = UUID.findall(os.path.basename(f))
                if m:
                    out[m[-1]] = (int(pid), f)
    return out


def codex_busy(rollout):
    state = "idle"
    with open(rollout, errors="replace") as f:
        for line in f:
            if '"task_' in line or '"turn_' in line:
                try:
                    kind = json.loads(line).get("payload", {}).get("type")
                except (ValueError, AttributeError):
                    continue
                if kind in ("task_started", "turn_started"):
                    state = "busy"
                elif kind in ("task_complete", "turn_complete", "turn_aborted"):
                    state = "idle"
    return state


def codex_details(s):
    home = Path(s["env"].get("CODEX_HOME") or Path.home() / ".codex")
    threads = codex_threads(home)
    named = [a for a in s["argv"] if UUID.fullmatch(a)]
    found = []
    for tid, (pid, rollout) in threads.items():
        try:
            with open(rollout) as f:
                cwd = json.loads(f.readline())["payload"].get("cwd")
        except (OSError, ValueError, KeyError):
            continue
        if tid in named or (not named and cwd == s["cwd"]):
            found.append((tid, pid, rollout))
    if len(found) != 1:
        s["note"] = "conversation id unclear: run /status in it and pass --id"
        s["candidates"] = [f[0] for f in found]
        return
    tid, holder, rollout = found[0]
    s.update(id=tid, state=codex_busy(rollout), shared=holder != s["pid"])
    try:
        for line in (home / "session_index.jsonl").read_text().splitlines():
            d = json.loads(line)
            if d.get("id") == tid:
                s["name"] = d.get("thread_name") or ""
    except (OSError, ValueError):
        pass


def agy_details(s):
    files = open_files(s["pid"])
    ids = {UUID.search(f).group() for f in files if "/presence/" in f and UUID.search(f)} or \
          {UUID.search(f).group() for f in files if "/conversations/" in f and UUID.search(f)}
    if len(ids) == 1:
        s["id"] = ids.pop()
    else:
        s["note"] = "conversation id unclear: pass --id"
    # agy does not publish whether it is working, but its screen says so.
    screen = capture(s)
    if screen.strip():
        s["state"] = "busy" if "esc to cancel" in screen else "idle"


def tmux_panes(sockets):
    """tty -> pane, for every tmux server we know a socket of."""
    out = {}
    if not shutil.which("tmux"):
        return out
    for sock in sockets:
        cmd = ["tmux"] + (["-S", sock] if sock else [])
        fmt = "#{pane_tty}\t#{pane_id}\t#{session_name}\t#{window_index}\t#{pane_index}"
        for line in run(*cmd, "list-panes", "-a", "-F", fmt, check=False).splitlines():
            tty, pane, session, window, index = line.split("\t")
            out.setdefault(tty, dict(tmux=cmd, pane=pane, session=session, window=window,
                                     label=f"tmux {session}:{window}.{index}"))
    return out


def capture(s):
    if s["place"] == "tmux":
        return run(*s["at"]["tmux"], "capture-pane", "-p", "-t", s["at"]["pane"], check=False)
    if s["place"] == "rex":
        return run("rex", "--autostart=false", "capture", "-b", s["at"]["block"], check=False)[-20000:]
    return ""


def sessions():
    found = []
    for pid in map(int, filter(str.isdigit, os.listdir("/proc"))):
        argv = [a for a in read(pid, "cmdline").split("\0") if a]
        tool = os.path.basename(argv[0]) if argv else ""
        tty = link(pid, "fd/0")
        if tool not in KEEP_FLAG or not tty.startswith(("/dev/pts/", "/dev/tty")):
            continue
        if NOT_INTERACTIVE[tool] & set(argv[1:] if tool == "claude" else argv[1:2]):
            continue
        st = stat(pid)
        if not st or st[0] == "Z":
            continue
        env = dict(e.split("=", 1) for e in read(pid, "environ").split("\0") if "=" in e)
        found.append(dict(tool=tool, pid=pid, start=st[2], argv=argv, env=env, tty=tty, id=None, name="",
                          cwd=link(pid, "cwd"), state="unknown", shared=False, note="", place="other",
                          at={"label": "another terminal"}))
    # The default server, and the servers that the sessions themselves name.
    socks = [None] + sorted({s["env"]["TMUX"].split(",")[0] for s in found if s["env"].get("TMUX")})
    panes = tmux_panes(socks)
    for s in found:
        if s["tty"] in panes:
            s.update(place="tmux", at=panes[s["tty"]])
        elif s["env"].get("REX_BLOCK"):
            b = s["env"]["REX_BLOCK"]
            s.update(place="rex", at=dict(block=b, label=f"rex block {b[-6:]}"))
        {"claude": claude_details, "codex": codex_details, "agy": agy_details}[s["tool"]](s)
    mine = ancestors(os.getpid())
    for s in found:
        s["self"] = s["pid"] in mine
        twins = [t for t in found if t["id"] and t["id"] == s["id"] and t["tool"] == s["tool"]]
        if len(twins) > 1:
            s["note"] = "open twice, both show the same live conversation" if s["shared"] else "DUPLICATE: open twice"
            s["twins"] = len(twins)
    return sorted(found, key=lambda s: (s["place"], s["at"]["label"], s["pid"]))


def pick(target):
    all_ = sessions()
    hits = [s for s in all_ if target in (str(s["pid"]), s["id"], s["name"])] or \
           [s for s in all_ if len(target) >= 6 and (s["id"] or "").startswith(target)]
    if not hits:
        raise Stop(f"No running session matches {target!r}. Use the list command.")
    if len(hits) > 1:
        raise Stop(f"{target!r} matches {len(hits)} processes: {', '.join(str(h['pid']) for h in hits)}. "
                   "Choose one by pid.")
    return hits[0]


# ---- moving -------------------------------------------------------------

def resume_command(s):
    tool, args = s["tool"], s["argv"][1:]
    kept, dropped, i = [], [], 0
    while i < len(args):
        a = args[i]
        name = a.split("=", 1)[0]
        if tool != "claude" and tool != "agy" and a == "-c":
            name = "--config"
        if name in KEEP_FLAG[tool]:
            kept.append(a)
        elif name in KEEP_VALUE[tool] and "=" in a and a.startswith("--"):
            kept.append(a)
        elif name in KEEP_VALUE[tool]:
            kept.append(a)
            # --add-dir of claude takes several values
            while i + 1 < len(args) and not args[i + 1].startswith("-"):
                i += 1
                kept.append(args[i])
                if name != "--add-dir" or tool != "claude":
                    break
        elif name not in SESSION_OPTIONS and a != s["id"] and not UUID.fullmatch(a):
            dropped.append(a)
        i += 1
    exe = shutil.which(tool, path=s["env"].get("PATH")) or shutil.which(tool)
    if not exe:
        raise Stop(f"{tool} is not on PATH.")
    env = [f"{k}={s['env'][k]}" for k in KEEP_ENV if s["env"].get(k)]
    # The id goes first, so that no option with several values can swallow it.
    choose = {"claude": ["--resume", s["id"]], "codex": ["resume", s["id"]], "agy": ["--conversation", s["id"]]}[tool]
    return ["env", *env, exe, *choose, *kept], [exe, *choose, *kept], dropped


def rex(*args, check=True):
    return run("rex", "--autostart=false", *args, check=check)


def rex_sessions():
    return json.loads(rex("ls", "--json")).get("sessions", [])


def check_destination(to, session):
    """Fail before anything is stopped. Returns the session name to use."""
    if not shutil.which(to):
        raise Stop(f"{to} is not installed here.")
    if to == "tmux":
        if session and re.search(r"[:.]", session):
            raise Stop("A tmux session name cannot contain ':' or '.'.")
        return session or "agents"
    known = rex_sessions()
    if session:
        return session
    if len(known) == 1:
        return known[0]["session_id"]
    raise Stop("Pass --session. Rex sessions: " + (", ".join(k["label"] for k in known) or "none"))


def name_rex_window(session, block, label):
    """Best effort: a missing name must not make a finished move look failed."""
    try:
        blocks = json.loads(rex("block", "ls", "-s", session, "--json"))["blocks"]
        window = next(b["window_id"] for b in blocks if b["block_id"] == block)
        rex("window", "rename", window, label, "-s", session)
        rex("block", "rename", block, label, "-s", session, check=False)
    except (Stop, KeyError, ValueError, StopIteration, subprocess.TimeoutExpired):
        pass


def open_terminal(to, session, label, cwd, command):
    """Run command in a new tmux window or Rex block. Returns where it is."""
    if to == "tmux":
        # A shell stays behind, so that an error message can still be read.
        argv = ["sh", "-c", '"$@"; exec "${SHELL:-sh}"', "sh", *command]
        fmt = "#{session_name}:#{window_index}"
        if run("tmux", "ls", "-F", "#{session_name}", check=False).splitlines().count(session):
            where = run("tmux", "new-window", "-d", "-P", "-F", fmt, "-t", f"={session}:", "-n", label, "-c", cwd, *argv)
        else:
            where = run("tmux", "new-session", "-d", "-P", "-F", fmt, "-s", session, "-n", label, "-c", cwd, *argv)
        return f"tmux {where.strip()}", f"tmux attach -t '{where.strip()}'"
    # No wrapping shell here: Rex apps name a terminal after its program, and would show "sh" or "dash".
    # --keep-open leaves an error message readable instead.
    start = ["--keep-open", "--shell=none", "-c", cwd, "--json", "--", *command]
    known = {k["label"] for k in rex_sessions()} | {k["session_id"] for k in rex_sessions()}
    if session in known:
        block = json.loads(rex("run", "-s", session, "--label", label, "--focus=false", *start))["block_ids"][0]
    else:
        block = json.loads(rex("new", session, *start))["initial_windows"][0]["block_ids"][0]
    name_rex_window(session, block, label)
    return f"rex block {block[-6:]}", f"open that block in a Rex client (full id {block})"


def reset_terminal(tty):
    """Undo what a terminal program could not undo itself when a signal ended it."""
    try:
        with open(tty, "w") as t:
            t.write("\033[?1049l\033[?1000;1002;1003;1006l\033[?2004l\033[?1004l\033[<u\033[?25h\033[0m\r\n")
        subprocess.run(["stty", "-F", tty, "sane"], capture_output=True)
    except OSError:
        pass


def stop(s, timeout=20):
    """Ask the process to end and wait for it. Never forces it."""
    if not alive(s["pid"], s["start"]):
        return
    os.kill(s["pid"], signal.SIGTERM)
    end = time.time() + timeout
    while time.time() < end:
        if not alive(s["pid"], s["start"]):
            if s["tool"] == "codex":
                reset_terminal(s["tty"])
            return
        time.sleep(0.2)
    raise Stop(f"{s['tool']} (pid {s['pid']}) did not end within {timeout} s. Nothing was resumed. "
               "Look at it and close it by hand.")


def owners(s):
    return [t for t in sessions() if t["tool"] == s["tool"] and t["id"] == s["id"]]


def wait_for_new_owner(s, timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        new = [t for t in owners(s) if t["pid"] != s["pid"]]
        if new:
            return new
        time.sleep(1)
    return []


def lock(s):
    path = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / f"agent-session-{os.getuid()}-{s['id']}.lock"
    f = open(path, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Stop("Another move of this session is running.")
    return f


def check_movable(s, force):
    if not s["id"]:
        raise Stop(f"{s['note'] or 'No conversation id found'}. Candidates: {', '.join(s.get('candidates', [])) or 'none'}")
    if s["state"] == "background":
        raise Stop("This is a background session. It has no terminal to move: use claude attach.")
    if s.get("twins") and not s["shared"]:
        raise Stop("This conversation is already open twice. Close one of the two first; "
                   "let the user choose, because each may hold messages the other lacks.")
    # The work of a shared Codex conversation runs outside the terminal and goes on.
    if s["state"] != "idle" and not s["shared"] and not force:
        raise Stop(f"The session is {s['state']}, not idle. Moving it now would cut off its work. "
                   "Wait, or pass --force if the user accepts that.")
    if not os.path.isdir(s["cwd"]):
        raise Stop(f"Its folder {s['cwd']} no longer exists.")


def clean(name):
    """A name both multiplexers accept. tmux expands #{...} and #(...) in names."""
    return re.sub(r"[^\w .-]", "", name or "").strip()[:40]


def own_label(s):
    return clean(s["name"]) or clean(os.path.basename(s["cwd"])) or s["tool"]


def move(s, to, session, force, dry_run, label=None):
    check_movable(s, force)
    if s["place"] == to:
        raise Stop(f"Already in {s['at']['label']}.")
    session = check_destination(to, session)
    command, shown, dropped = resume_command(s)
    label = label or own_label(s)
    print(f"{s['tool']} {s['id']} ({label})\n  from:   {s['at']['label']}, pid {s['pid']}, {s['state']}"
          f"\n  to:     {to}, session {session}\n  folder: {s['cwd']}\n  runs:   {' '.join(shown)}")
    if dropped:
        print(f"  not passed on: {' '.join(dropped)}")
    if dry_run:
        print("Dry run: nothing changed.")
        return
    guard = lock(s)
    try:
        if s["shared"]:
            # The new terminal joins the live conversation, then the old one leaves.
            where, how = open_terminal(to, session, label, s["cwd"], command)
            if not wait_for_new_owner(s):
                raise Stop(f"Could not confirm the session in {where}. The old terminal is still open. Look at the new one.")
            stop(s)
        else:
            stop(s)
            if owners(s):
                raise Stop("Another process has this conversation open. Not resuming it again.")
            try:
                where, how = open_terminal(to, session, label, s["cwd"], command)
            except (Stop, OSError, KeyError, ValueError, subprocess.TimeoutExpired) as e:
                raise Stop(f"The old process has ended, but the new terminal may not have opened: {e}\n"
                           f"Check {to} first. If it is not there: cd '{s['cwd']}' && {' '.join(shown)}")
            if not wait_for_new_owner(s):
                raise Stop(f"Opened {where}, but the session is not confirmed yet. It may be asking a question. Look: {how}")
        now = owners(s)
        if len(now) != 1:
            raise Stop(f"Expected one process on this conversation, found {len(now)}: {[t['pid'] for t in now]}")
        print(f"Moved. One process has it: pid {now[0]['pid']} in {now[0]['at']['label']}.\n  To see it: {how}")
    finally:
        guard.close()


def view(s, session, dry_run):
    """Show a tmux session in Rex. The process stays where it is."""
    if s["place"] != "tmux":
        raise Stop(f"Only a session in tmux can be viewed elsewhere. This one is in {s['at']['label']}.")
    session = check_destination("rex", session)
    at = s["at"]
    # A grouped session has its own current window, and goes away when the view closes.
    command = ["env", "-u", "TMUX", *at["tmux"], "new-session", "-t", at["session"], ";",
               "set-option", "destroy-unattached", "on", ";", "select-window", "-t", f":{at['window']}"]
    print(f"{s['tool']} {s['id']} stays in {at['label']}, pid {s['pid']}. Rex session {session} gets a view of it.")
    if dry_run:
        print("Dry run: nothing changed.")
        return
    label = re.sub(r"[^\w .-]", "", s["name"])[:40] or s["tool"]
    where, how = open_terminal("rex", session, label, s["cwd"], command)
    print(f"Viewing in {where}. {how}\n  To leave, detach (prefix, then d) or close the block. Do not use /exit there: it ends the session.")


# ---- whole sessions: names, tabs and splits ------------------------------
#
# A layout is a tree: {"id": conversation} or {"dir": "h"|"v", "parts": [[share, tree], ...]}.
# "h" is side by side. It is saved before the first move, so that a session that
# was busy can still get its place later.

def saved_layouts():
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "move-agent-session" / "layouts.json"


def load_plans():
    try:
        return json.loads(saved_layouts().read_text())
    except (OSError, ValueError):
        return {}


def save_plans(plans):
    path = saved_layouts()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(plans, indent=1))
    tmp.replace(path)


def tmux_tree(text):
    """Read tmux's window_layout, such as 'ab12,80x24,0,0{40x24,0,0,1,39x24,41,0,2}'."""
    pos = text.index(",") + 1

    def cell():
        nonlocal pos
        m = re.compile(r"(\d+)x(\d+),\d+,\d+").match(text, pos)
        w, h = int(m[1]), int(m[2])
        pos = m.end()
        if text[pos:pos + 1] in ("{", "["):
            direction, parts = ("h" if text[pos] == "{" else "v"), []
            while text[pos] not in "}]":
                pos += 1
                cw, ch, tree = cell()
                parts.append([cw if direction == "h" else ch, tree])
            pos += 1
            return w, h, {"dir": direction, "parts": parts}
        m = re.compile(r",(\d+)").match(text, pos)
        pos = m.end()
        return w, h, {"pane": "%" + m[1]}
    return cell()[2]


def rex_tree(node):
    if "split" not in node:
        return {"pane": node["block_id"]}
    s = node["split"]
    return {"dir": "h" if s["direction"] == "horizontal" else "v",
            "parts": [[s["ratio"], rex_tree(s["before"])], [1 - s["ratio"], rex_tree(s["after"])]]}


def prune(tree, keep):
    """Keep the leaves for which keep(leaf) gives a new leaf. Their neighbours take the space."""
    if "parts" not in tree:
        return keep(tree)
    parts = [[share, new] for share, sub in tree["parts"] if (new := prune(sub, keep))]
    if len(parts) < 2:
        return parts[0][1] if parts else None
    return {"dir": tree["dir"], "parts": parts}


def leaves(tree):
    return [i for _, sub in tree["parts"] for i in leaves(sub)] if "parts" in tree else [tree["id"]]


def snapshot(all_, place):
    """The sessions, tabs and splits in one multiplexer that contain agents."""
    here = {(s["at"]["pane"] if place == "tmux" else s["at"]["block"]): s
            for s in all_ if s["place"] == place and s["id"]}
    raw = []  # (session name, tab name or "", tree)
    if place == "tmux":
        servers = {tuple(s["at"]["tmux"]) for s in here.values()}
        for cmd in sorted(servers):
            seen, rows = set(), []
            # Tabs come last because their names may hold any character.
            fmt = "\t".join("#{%s}" % f for f in ("window_id", "session_group", "session_name", "automatic-rename",
                                                 "window_layout", "window_name"))
            for line in run(*cmd, "list-windows", "-a", "-F", fmt).splitlines():
                rows.append(line.split("\t", 5))
            # A view is a grouped session: prefer the one the group is named after.
            rows.sort(key=lambda r: (r[1] != r[2] and bool(r[1])))
            for wid, _, session, auto, layout, name in rows:
                if wid not in seen:
                    seen.add(wid)
                    raw.append((session, "" if auto == "1" else name, tmux_tree(layout)))
    else:
        for k in rex_sessions():
            d = json.loads(rex("window", "ls", "-s", k["session_id"], "--json"))
            for w in d["windows"]:
                name = "" if re.fullmatch(r"Window [0-9a-f]{8}", w["label"]) else w["label"]
                for layer in w["layers"]:
                    raw.append((k["label"], name, rex_tree(layer["layout"])))
            for b in json.loads(rex("block", "ls", "-s", k["session_id"], "--json"))["blocks"]:
                if not b.get("window_id"):
                    raw.append((k["label"], "", {"pane": b["block_id"]}))
    out, others = {}, {}
    for session, name, tree in raw:
        def agent(leaf):
            s = here.get(leaf["pane"])
            dropped.append(leaf) if not s else None
            return {"id": s["id"], "name": own_label(s)} if s else None
        dropped = []
        tree = prune(tree, agent)
        if not tree:
            continue
        others[session] = others.get(session, 0) + len(dropped)
        first = tree
        while "parts" in first:
            first = first["parts"][0][1]
        out.setdefault(session, []).append(
            {"name": clean(name) or first["name"], "tree": tree})
    return out, others


def make_plans(all_, to, only_sessions=(), only_ids=()):
    """What to move: source session name -> {to, target, tabs}. Reuses a plan that is half done."""
    live, others = snapshot(all_, "tmux" if to == "rex" else "rex")
    there = {s["id"] for s in all_ if s["place"] == to}
    saved, plans = load_plans(), {}
    for session, tabs in live.items():
        ids = {i for t in tabs for i in leaves(t["tree"])}
        if (only_sessions and session not in only_sessions) or (only_ids and not ids & set(only_ids)):
            continue
        old = saved.get(session)
        known = {i for t in old["tabs"] for i in leaves(t["tree"])} if old else set()
        if old and old["to"] == to and ids <= known and known & there:
            plans[session] = old
        else:
            target = session if to == "rex" else re.sub(r"[:.]", "-", session)
            plans[session] = {"to": to, "target": target, "tabs": tabs}
    missing = set(only_sessions) - set(plans)
    if missing:
        raise Stop(f"No agents to move in session {', '.join(sorted(missing))}. Found: {', '.join(live) or 'none'}")
    return plans, sum(others[p] for p in plans)


def arrange(plan, all_=None):
    """Put the agents of a plan that have arrived into its tabs and splits. Restarts nothing."""
    to, target = plan["to"], plan["target"]
    at = {s["id"]: s["at"] for s in all_ or sessions() if s["place"] == to}
    session, previous = target, None
    if to == "rex":
        session = next((k["session_id"] for k in rex_sessions() if target in (k["label"], k["session_id"])), None)
        inside = {b["block_id"] for b in json.loads(rex("block", "ls", "-s", session, "--json"))["blocks"]} if session else set()
        at = {i: a["block"] for i, a in at.items() if a["block"] in inside}
    else:
        at = {i: a["pane"] for i, a in at.items() if a["session"] == target and a["tmux"] == ["tmux"]}
    for tab in plan["tabs"]:
        tree = prune(tab["tree"], lambda leaf: leaf if leaf["id"] in at else None)
        if not tree:
            continue
        ids = leaves(tree)
        first = at[ids[0]]
        if to == "tmux":
            if len(ids) > 1 and not run("tmux", "list-clients", "-t", f"={target}", check=False):
                # Nobody looks at it: make room, or tmux refuses to split small panes.
                run("tmux", "resize-window", "-t", first, "-x", "250", "-y", "100", check=False)
                run("tmux", "set-option", "-wu", "-t", first, "window-size", check=False)
        for i in ids[1:]:
            if to == "rex":
                rex("api", "call", "session.detach_block", json.dumps({"session_id": session, "block_id": at[i]}))
            elif run("tmux", "display-message", "-p", "-t", at[i], "#{window_panes}").strip() != "1":
                run("tmux", "break-pane", "-d", "-s", at[i])

        def place(tree, spot):
            """The block at spot fills the whole area of tree. Split it into the parts."""
            if "parts" not in tree:
                return
            (share, head), *rest = tree["parts"]
            left = sum(p[0] for p in rest)
            tail = rest[0][1] if len(rest) == 1 else {"dir": tree["dir"], "parts": rest}
            other = at[leaves(tail)[0]]
            pct = min(99, max(1, round(100 * left / (share + left))))
            if to == "rex":
                # The move command of the CLI refuses a detached block, the API does not.
                rex("api", "call", "session.move_block", json.dumps({
                    "session_id": session, "block_id": other, "anchor_block_id": spot, "side": "after",
                    "direction": "horizontal" if tree["dir"] == "h" else "vertical", "ratio": 1 - pct / 100}))
            else:
                run("tmux", "join-pane", "-d", "-" + tree["dir"], "-l", f"{pct}%", "-s", other, "-t", spot)
            place(head, spot)
            place(tail, other)
        place(tree, first)

        if to == "rex":
            blocks = json.loads(rex("block", "ls", "-s", session, "--json"))["blocks"]
            window = next(b["window_id"] for b in blocks if b["block_id"] == first)
            rex("window", "rename", window, tab["name"], "-s", session)
            if previous:
                rex("window", "move", window, "--after", previous, "-s", session)
        else:
            window = run("tmux", "display-message", "-p", "-t", first, "#{window_id}").strip()
            run("tmux", "rename-window", "-t", window, tab["name"])
            if previous:
                run("tmux", "move-window", "-d", "-a", "-s", window, "-t", previous)
        previous = window


def close_old(s):
    """Close the place a session has left, if at most an idle shell remains there."""
    time.sleep(0.5)
    left = [int(p) for p in filter(str.isdigit, os.listdir("/proc")) if link(p, "fd/0") == s["tty"]]
    names = [read(p, "comm").strip() for p in left]
    if len(left) > 1 or any(n not in ("sh", "dash", "bash", "zsh", "fish") for n in names):
        print(f"  {s['at']['label']} stays open: {', '.join(names)} still run there.")
    elif s["place"] == "tmux":
        run(*s["at"]["tmux"], "kill-pane", "-t", s["at"]["pane"], check=False)
    else:
        for k in rex_sessions():
            blocks = json.loads(rex("block", "ls", "-s", k["session_id"], "--json"))["blocks"]
            if any(b["block_id"].split(":")[-1] == s["at"]["block"].split(":")[-1] for b in blocks):
                rex("block", "close", s["at"]["block"], "-s", k["session_id"], check=False)


def show_plan(session, plan, all_, ids=()):
    by_id = {s["id"]: s for s in all_}
    print(f"{session} -> {plan['to']} session {plan['target']}")

    def line(tree, depth):
        if "parts" in tree:
            print("  " * depth + ("side by side:" if tree["dir"] == "h" else "one above the other:"))
            for _, sub in tree["parts"]:
                line(sub, depth + 1)
        else:
            s = by_id.get(tree["id"])
            state = "not running" if not s else "already there" if s["place"] == plan["to"] else \
                "stays" if ids and s["id"] not in ids else s["state"]
            print("  " * depth + f"{tree['name']} ({state})")
    for tab in plan["tabs"]:
        print(f"  tab {tab['name']}")
        line(tab["tree"], 2)


def move_all(args):
    all_ = sessions()
    ids = [pick(t)["id"] for t in args.targets]
    plans, others = make_plans(all_, args.to, args.only_session or (), ids)
    if not plans:
        raise Stop(f"No agent sessions to move to {args.to}.")
    for session, plan in plans.items():
        show_plan(session, plan, all_, ids)
    if others:
        print(f"{others} other panes in these tabs, such as shells, will not move. Their neighbours take the space.")
    if args.dry_run:
        print("Dry run: nothing changed.")
        return
    check_destination(args.to, next(iter(plans.values()))["target"])
    save_plans({**load_plans(), **plans})
    todo = [(session, i) for session, plan in plans.items() for tab in plan["tabs"] for i in leaves(tab["tree"])
            if (not ids or i in ids) and any(s["id"] == i and s["place"] not in (args.to, "other") for s in all_)]

    def attempt(session, i, quiet=False):
        """True when done, False when it has to wait."""
        s = next((s for s in sessions() if s["id"] == i and s["place"] != args.to), None)
        if not s:
            return True
        if s["self"] or (s["state"] != "idle" and not s["shared"]):
            if not quiet:
                print(f"Left for now: {own_label(s)} is {'the session that runs this' if s['self'] else s['state']}.")
            return False
        move(s, args.to, plans[session]["target"], False, False)
        if args.close_old:
            close_old(s)
        return True

    waiting = []
    try:
        for session, i in todo:
            if not attempt(session, i):
                waiting.append((session, i))
    finally:
        # Also after a failure: what has moved should be where it belongs.
        for plan in plans.values():
            arrange(plan)
    print(f"{len(todo) - len(waiting)} moved, {len(waiting)} left. Names, tabs and splits are restored.")
    if not waiting:
        return
    if not args.after_turn:
        print("Run the same command again when they are idle, or pass --after-turn. They get their old place.")
        return
    if not in_background(30):
        return

    def wait():
        end, calm = time.time() + 30 * 60, {}
        while waiting and time.time() < end:
            time.sleep(2)
            now = {s["id"]: s for s in sessions() if s["place"] != args.to}
            for session, i in list(waiting):
                s = now.get(i)
                calm[i] = calm.get(i, 0) + 1 if s and s["state"] == "idle" else 0
                if s is None or calm[i] >= 3:
                    waiting.remove((session, i))
                    if s:
                        try:
                            attempt(session, i, quiet=True)
                            arrange(plans[session])
                        except Stop as e:
                            print(f"Not moved: {own_label(s)}: {e}")
                    sys.stdout.flush()
        if waiting:
            raise Stop(f"{len(waiting)} did not become idle in time and were not moved.")
    finish(wait)


def in_background(minutes):
    """Go on in a process of its own, because moving a session ends what runs in it. True in that process."""
    log = Path(tempfile.mkdtemp(prefix="agent-session-")) / "move.log"
    sys.stdout.flush()
    if os.fork():
        print(f"The move starts when the session is idle, within {minutes} minutes. Log: {log}")
        return False
    os.setsid()
    if os.fork():
        os._exit(0)
    out = os.open(log, os.O_WRONLY | os.O_CREAT, 0o600)
    os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
    os.dup2(out, 1)
    os.dup2(out, 2)
    return True


def finish(work):
    code = 1
    try:
        work()
        code = 0
    except Exception as e:  # the log is the only place anyone can see it
        print(f"Not moved: {e}")
    sys.stdout.flush()
    os._exit(code)


def after_turn(args, s, minutes=30):
    if not in_background(minutes):
        return

    def wait():
        nonlocal s
        end, calm = time.time() + minutes * 60, 0
        while calm < 3:
            if time.time() > end:
                raise Stop("The session did not become idle in time. Nothing was moved.")
            time.sleep(2)
            s = pick(str(s["pid"]))
            s["id"] = s["id"] or args.id
            calm = calm + 1 if s["state"] == "idle" else 0
        move(s, args.to, args.session, False, False)
    finish(wait)


def show(all_, as_json):
    if as_json:
        keys = ("tool", "id", "name", "pid", "state", "place", "cwd", "shared", "self", "note")
        print(json.dumps([{**{k: s[k] for k in keys}, "where": s["at"]["label"]} for s in all_], indent=2))
        return
    rows = [("TOOL", "STATE", "WHERE", "PID", "SESSION", "NAME", "FOLDER")]
    rows += [(s["tool"], s["state"], s["at"]["label"], str(s["pid"]), s["id"] or "?",
              s["name"][:32] + (" (this one)" if s["self"] else ""), s["cwd"]) for s in all_]
    widths = [max(len(r[i]) for r in rows) for i in range(6)]
    for i, r in enumerate(rows):
        print("  ".join(c.ljust(w) for c, w in zip(r, widths)) + "  " + r[6])
        if i and all_[i - 1]["note"]:
            print("  ! " + all_[i - 1]["note"])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("list", help="show running sessions, where they are and which are open twice")
    c.add_argument("--json", action="store_true")
    for name, text in (("move", "end the session's process and resume it in the other place"),
                       ("view", "show a session that runs in tmux in a Rex block, without restarting it")):
        c = sub.add_parser(name, help=text)
        c.add_argument("target", help="pid, session id (or its first 6 or more characters) or exact name")
        c.add_argument("--session", help="tmux or Rex session to put it in (tmux default: agents)")
        c.add_argument("--dry-run", action="store_true", help="only show what would happen")
        if name == "move":
            c.add_argument("--to", choices=("tmux", "rex"), required=True)
            c.add_argument("--id", help="conversation id, if the list shows ?")
            c.add_argument("--force", action="store_true", help="move although it is not idle; its running work is lost")
            c.add_argument("--after-turn", action="store_true", help="wait in the background until it is idle, then move")
    c = sub.add_parser("move-all", help="move whole sessions and keep their names, tabs and splits")
    c.add_argument("targets", nargs="*", help="only these agents: pid, id or exact name (default: all)")
    c.add_argument("--to", choices=("tmux", "rex"), required=True)
    c.add_argument("--only-session", action="append", metavar="NAME", help="only this tmux or Rex session (repeatable)")
    c.add_argument("--dry-run", action="store_true", help="only show the layout and what would happen")
    c.add_argument("--after-turn", action="store_true", help="move those that are not idle later, in the background")
    c.add_argument("--close-old", action="store_true", help="close each old pane or block that holds only an idle shell")
    args = p.parse_args()
    if not os.path.isdir("/proc/self/fd"):
        raise Stop("This needs /proc. Run it on the Linux machine where the sessions run.")
    if args.command == "list":
        return show(sessions(), args.json)
    if args.command == "move-all":
        return move_all(args)
    s = pick(args.target)
    if args.command == "view":
        return view(s, args.session, args.dry_run)
    if args.id and not s["id"]:
        if not UUID.fullmatch(args.id):
            raise Stop("--id must be a full conversation id.")
        s["id"] = args.id
        home = Path(s["env"].get("CODEX_HOME") or Path.home() / ".codex")
        held = codex_threads(home).get(args.id) if s["tool"] == "codex" else None
        if held:
            s.update(shared=held[0] != s["pid"], state=codex_busy(held[1]))
    if args.after_turn and not args.dry_run:
        if s["place"] == args.to:
            raise Stop(f"Already in {s['at']['label']}.")
        check_movable(s, True)
        check_destination(args.to, args.session)
        return after_turn(args, s)
    if s["self"] and not args.dry_run:
        raise Stop("This is the session that runs this command. Moving it ends the command half way. Pass --after-turn.")
    move(s, args.to, args.session, args.force, args.dry_run)


if __name__ == "__main__":
    try:
        main()
    except Stop as e:
        sys.exit(f"Stopped: {e}")
    except subprocess.TimeoutExpired as e:
        sys.exit(f"Stopped: {e}")
