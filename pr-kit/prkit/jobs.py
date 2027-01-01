"""From a tick line to a finished job: offer, take, hand over, end. Also the notices for the user."""
import json
import re
import subprocess
import sys
import time

from . import author, github, post, review, sessions
from .core import Stop, edit_table, read_table

SIDES = {"review": review, "author": author}
SESSION_KINDS = {"review", "followup", "question", "feedback", "ask", "order", "explain"}
CRON_DAYS = 27       # Claude Code drops a repeating cron task after 30 days
GRACE = 300          # a session may need this long between the start and its first sign of life
PARKED = 86400       # a job that waits for a device or another session comes back after a day


def fetch(config, side, state):
    """The PRs that can have news. A quiet PR that GitHub did not touch since is not read again."""
    keys = []
    for repo in config["repos"]:
        found = github.list_open(config, repo)
        for key, seen in found.items():
            row = state.get(key, {})
            watched = row.get("review", {}).get("status") in ("active", "waiting")
            if side == "author" and seen["author"] != config["account"]:
                continue
            if side == "author" or watched or row.get("calm") != seen["updated"]:
                keys.append(key)
        keys += [k for k, row in state.items() if k.startswith(f"{repo}#") and k not in found and not row.get("closed")]
    return [github.read_pr(config, k) for k in keys]


def tick(side, config, now=None):
    """All lines of one tick, as text. Reads GitHub, writes only the state folder."""
    now = now or time.time()
    with edit_table("health") as health:
        health.setdefault(side, {})["tried"] = now
    try:
        prs = fetch(config, side, read_table(f"{side}-state"))
        rows = sessions.listing()
    except Stop as e:
        with edit_table("health") as health:
            told, health[side]["failed"] = health[side].get("failed"), str(e)
        return [] if told else [f"TICK_FAILED {side} {e}"]
    lines = []
    with edit_table(f"{side}-state") as state:
        with edit_table("jobs") as jobs:
            offers = {}
            for pr in prs:
                news = list(SIDES[side].tick([pr], state, jobs, config, now))
                if pr["key"] in state:
                    state[pr["key"]]["calm"] = None if news else pr["updated"]
                for name, key, job, details in news:
                    offers[job] = dict(details, pr=key, side=side, line=name, head=pr["head"], title=pr["title"][:100])
                    lines.append(f"{name} {key} job={job}{describe(details)}")
            lines += upkeep(side, config, jobs, rows, now)
    with edit_table("offers") as table:
        table[side] = offers
    with edit_table("health") as health:
        mine = health[side]
        mine.pop("failed", None)
        mine["ok"] = now
        if "cron" in mine and now - mine["cron"] >= CRON_DAYS * 86400 and now - mine.get("cron_told", 0) >= 86400:
            mine["cron_told"] = now
            lines.append(f"CRON_OLD {side} days={int((now - mine['cron']) / 86400)}")
        peer = health.get("author" if side == "review" else "review", {})
        silent = bool(peer.get("ok")) and now - peer["tried"] > 1800
    notices(side, config, prs, rows, silent)
    return lines or [f"IDLE {side}"]


def describe(d):
    parts = []
    if d.get("options"):
        o = d["options"]
        parts += o["words"] + ["+" + v for v in o["plus"]] + ["-" + v for v in o["minus"]] + [f"unknown:{u}" for u in o["unknown"]]
    parts += [f"{k}={d[k]}" for k in ("mode", "who", "url", "checks", "open_threads") if k in d]
    if d.get("items"):
        parts.append(f"items={len(d['items'])}")
    return " " + " ".join(map(str, parts)) if parts else ""


def upkeep(side, config, jobs, rows, now):
    """STALE, SLOT and BLOCKED: things that go wrong or wait after a job was taken."""
    mine = {k: j for k, j in jobs.items() if j["side"] == side}
    running = {j["pr"] for j in jobs.values() if j["state"] == "running"}
    for job_id, j in sorted(mine.items(), key=lambda x: x[1]["at"]):
        name = sessions.name_of(j["pr"], side)
        row = sessions.find(name, rows)
        if j["state"] == "queued" and j["pr"] not in {x["pr"] for x in mine.values() if x["state"] == "running"} \
                and len(running) < config["max_sessions"]:
            running.add(j["pr"])
            yield f"SLOT {j['pr']} job={job_id}"
        if j["state"] == "parked" and now - max(j["ended"], j.get("told", 0)) >= PARKED:
            j["told"] = now
            yield f"STALE {j['pr']} job={job_id} minutes={int((now - j['at']) / 60)} session=parked note={j['note']!r}"
        if j["state"] == "running":
            working = bool(row) and row.get("state") in ("working", "blocked") and row.get("status") != "idle"
            limit = config["stale_minutes"] * 60 if working else GRACE
            if now - max(j["at"], j.get("told", 0)) >= limit:
                j["told"] = now + (0 if working else config["stale_minutes"] * 60 - GRACE)
                yield f"STALE {j['pr']} job={job_id} minutes={int((now - j['at']) / 60)} session={(row or {}).get('state', 'missing')}"
    for name in sorted({sessions.name_of(j["pr"], side) for j in mine.values()}):
        row = sessions.find(name, rows)
        last = [j for j in mine.values() if sessions.name_of(j["pr"], side) == name][-1]
        if sessions.waits_for_user(row):
            if not last.get("blocked"):
                last["blocked"] = True
                yield f"BLOCKED {last['pr']} session={name} waiting={row.get('waitingFor', 'an answer')!r}"
        else:
            last.pop("blocked", None)


def get(job_id):
    job = read_table("jobs").get(job_id)
    if not job:
        raise Stop(f"no taken job {job_id!r}")
    return job


def start(side, job_id, config, now=None):
    """Take a job, then hand it over. The record comes first, so a crash can only leave a STALE job."""
    now = now or time.time()
    with edit_table(f"{side}-state") as state, edit_table("jobs") as jobs:
        job = jobs.get(job_id)
        if job and job["state"] != "queued":
            raise Stop(f"{job_id} is already {job['state']}")
        if not job:
            job = read_table("offers").get(side, {}).get(job_id)
            if not job:
                raise Stop(f"no job {job_id!r}: run the tick again")
            SIDES[side].on_start(state.setdefault(job["pr"], {}), job, now)
            state[job["pr"]]["calm"] = None
            for old in job.get("replaces", []):
                jobs[old] = dict(pr=job["pr"], side=side, kind="replaced", state="done", at=now)
            jobs[job_id] = job
            job.update(state="new", at=now)
        same = any(j["state"] == "running" and j["pr"] == job["pr"] and j["side"] == side for j in jobs.values())
        busy = {(j["pr"], j["side"]) for j in jobs.values() if j["state"] == "running"}
        if job["kind"] not in SESSION_KINDS or (job["kind"] == "review" and "wait" in job["options"]["words"]):
            job.update(state="done", at=now)
        elif same or len(busy) >= config["max_sessions"]:
            job.update(state="queued", at=now)
        else:
            job.update(state="running", at=now)
    if job["state"] == "queued":
        post.eyes(config, job, True)
        return f"QUEUED {job_id}: starts when a session is free"
    if job["kind"] in ("help", "bad"):
        return "ANSWERED " + str(post.comment(config, job_id, {**job, "kind": "help"}, usage(side, job)))
    if job["kind"] == "close":
        return sessions.clean_up(config, job["pr"], side)
    if job["state"] == "done":
        return f"NOTED {job_id}"
    post.eyes(config, job, True)
    return deliver(config, job_id, job)


def usage(side, job):
    text = (sessions.ROOT / f"docs/{side}-help.md").read_text()
    unknown = job.get("unknown") or job.get("options", {}).get("unknown")
    return (f"Not started, unknown: `{' '.join(unknown)}`\n\n" if unknown else
            "Not started: the command needs one word\n\n" if job["kind"] == "bad" else "") + text


def deliver(config, job_id, job, again=False):
    side, key = job["side"], job["pr"]
    name = sessions.name_of(key, side)
    pr = github.read_pr(config, key)
    _, note = sessions.prepare(config, key, name, pr["head"])
    text = (f"pr-kit job {job_id} for {key}. Read {sessions.GUIDE[side]} again, then run: "
            f"python3 {sessions.ROOT / 'kit'} show {job_id}")
    if again:
        text += " . This job was handed over before and did not end. First look on the PR and in the worktree what is already done."
    if note:
        text += f" . Note: {note}"
    how, name = sessions.hand_over(config, key, side, text)
    return f"SEND to={name} message={text}" if how == "send" else f"{how.upper()} {name}"


def again(side, job_id, config, now=None):
    with edit_table("jobs") as jobs:
        job = jobs.get(job_id)
        if not job or job["side"] != side or job["state"] not in ("running", "parked"):
            raise Stop(f"{job_id} is not a running {side} job")
        job.update(state="running", at=now or time.time(), tries=job.get("tries", 1) + 1)
        job.pop("told", None)
        job.pop("note", None)
    return deliver(config, job_id, job, again=True)


def end(job_id, state, note, config, now=None):
    if state in ("waiting", "parked") and not note:
        raise Stop("say in --note what the user has to decide, or what the job waits for")
    with edit_table("jobs") as jobs:
        job = jobs.get(job_id)
        if not job or job["state"] not in ("running", "waiting", "parked"):
            raise Stop(f"{job_id} is not running")
        job.update(state=state, note=note or "", ended=now or time.time())
    if state not in ("waiting", "parked"):
        post.eyes(config, job, False)
    return f"{state.upper()} {job_id}"


def wanted_notices(side, config, prs, rows, silent):
    """{key: (title, body, link)} for everything only the user can do now."""
    out = {}
    jobs = read_table("jobs")
    for job_id, j in jobs.items():
        if j["side"] == side and j["state"] == "waiting":
            name = sessions.name_of(j["pr"], side)
            row = sessions.find(name, rows) or {}
            out[f"wait-{job_id}"] = (f"Decide on {j['pr']}: {j.get('title', '')}",
                                     f"{j.get('note', '')}\nOpen it: claude attach {row.get('id', name)}", None)
    for name in {sessions.name_of(j["pr"], side) for j in jobs.values() if j["side"] == side}:
        row = sessions.find(name, rows)
        if sessions.waits_for_user(row) and not any(sessions.name_of(j["pr"], side) == name and j["state"] == "waiting"
                                                    for j in jobs.values() if j["side"] == side):
            out[f"blocked-{name}"] = (f"{name} waits for you", f"{row.get('waitingFor', 'It asks something')}\n"
                                      f"Open it: claude attach {row['id']}", None)
    if side == "author":
        for pr in prs:
            ok = author.approval(author.only_heard(pr, config)[0]) if pr["state"] == "OPEN" and pr["author"] == config["account"] else None
            if ok and pr["checks"] in ("SUCCESS", None):
                out[f"merge-{pr['key']}"] = (f"Merge {pr['key']}: {pr['title']}", "Approved, no failing checks." if ok == "current"
                                             else "Approved, but commits came after the approval.", pr["url"])
    if silent:
        out[f"silent-{side}"] = ("The other pr-kit dispatcher stopped", "It made no tick for 30 minutes. "
                                 "Open its session or start it again with its skill.", None)
    return out


def notices(side, config, prs, rows, silent):
    """Make the open notices equal to the wanted ones. A failure never stops the tick."""
    command = config["notices_command"]
    if command:
        sync_notices(side, command, wanted_notices(side, config, prs, rows, silent))


def sync_notices(side, command, want):
    """side: the group whose notices are compared, so that groups do not close each other's."""
    with edit_table("notices") as table:
        have = table.setdefault(side, {})
        for key in sorted(set(want) | set(have)):
            name = "pr-kit-" + re.sub(r"[^A-Za-z0-9-]", "-", key)
            if key in want:
                title, body, link = want[key]
                if have.get(key) == [title, body, link]:
                    continue
                args = ["add", "--kind", "todo", "--title", title[:200], "--body", body[:4000], "--key", name, "--source", "pr-kit"]
                args += ["--link", link] if link else []
            else:
                args = ["done", name]
            try:
                p = subprocess.run([*command, *args], capture_output=True, text=True, timeout=10)
                ok = p.returncode == 0 or (args[0] == "done" and p.returncode == 3)
                problem = p.stderr.strip()
            except (OSError, subprocess.TimeoutExpired) as e:
                ok, problem = False, str(e)
            if not ok:
                print(f"note: notice {name}: {problem}", file=sys.stderr)
            elif key in want:
                have[key] = list(want[key])
            else:
                have.pop(key)
