"""Reviewer side: commands, and what is new on a PR. No network here: input is PR dicts, state and time."""
import hashlib
import re
from datetime import datetime

from .github import bot_role

WORDS = {"draft", "lab", "auto", "explain", "full", "wait", "once", "help"}
NOT_CARRIED = {"full", "wait", "help", "explain"}
VIEWS = {"inv", "perf", "irq_lock_safety", "sync", "failsafe", "hardware", "reset", "iso", "style", "policy"}


def parse(body):
    """{'words', 'plus', 'minus', 'unknown'} for a /r comment, else None. Only the first line counts."""
    first = (body or "").split("\n", 1)[0].split()
    if not first or first[0] != "/r":
        return None
    out = dict(words=set(), plus=set(), minus=set(), unknown=[])
    for w in first[1:]:
        if w in WORDS:
            out["words"].add(w)
        elif w[0] in "+-" and w[1:] in VIEWS:
            out["plus" if w[0] == "+" else "minus"].add(w[1:])
        else:
            out["unknown"].append(w)
    both = out["plus"] & out["minus"]
    out["unknown"] += [f"+{v} and -{v}" for v in sorted(both)]
    return {k: sorted(v) if isinstance(v, set) else v for k, v in out.items()}


def is_question(body):
    return bool(re.match(r"\s*\?r(\s|$)", body or ""))


def seconds(stamp):
    return datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def digest(*parts):
    return hashlib.sha256("\0".join(map(str, parts)).encode()).hexdigest()[:10]


def all_comments(pr):
    for c in pr["comments"]:
        yield None, c
    for t in pr["threads"]:
        for c in t["comments"]:
            yield t, c


def author_activity(pr):
    """Changes exactly when the author pushes, edits the text, or writes. The reviewer's own posts and
    the user's commands do not count, also when the user is the author."""
    said = [(c["id"], digest(c["body"])) for _, c in all_comments(pr)
            if c["author"] == pr["author"] and bot_role(c["body"]) != "reviewer"
            and not re.match(r"\s*([/?!][ra])(\s|$)", c["body"])]
    return digest(pr["head"], pr["body"], sorted(said))


def tick(prs, state, jobs, config, now):
    """Yields (line name, PR key, job id, details) and updates `state` (observations, one row per PR).

    state[key] = {activity, since, review: {...} or absent}. `review` is written when a job starts:
    {options, status: active | waiting | ended, activity, at}. jobs = {job id: row}."""
    me, quiet = config["account"], config["quiet_minutes"] * 60
    start = state.setdefault("_start", {"at": now - 86400})["at"]
    for pr in prs:
        key = pr["key"]
        if pr["state"] != "OPEN":
            row = state.get(key)
            if row and not row.get("closed"):
                job = f"close-{key}"
                if job not in jobs:
                    yield "CLOSED", key, job, {"kind": "close"}
            continue
        row = state.setdefault(key, {})
        activity = author_activity(pr)
        if row.get("activity") != activity:
            row.update(activity=activity, since=now)
        live = any(j["pr"] == key and j["side"] == "review" and j["state"] in ("queued", "running", "parked")
                   for j in jobs.values())
        commands = []
        for thread, c in all_comments(pr):
            if c["author"] != me or bot_role(c["body"]):
                continue
            if is_question(c["body"]):
                if f"q-{c['id']}" not in jobs and seconds(c["created"]) >= start:
                    yield "QUESTION", key, f"q-{c['id']}", {
                        "kind": "question", "comment": c["id"], "url": c["url"],
                        "thread": thread and thread["id"],
                        "ours": bool(thread) and bot_role(thread["comments"][0]["body"]) == "reviewer"}
            elif thread is None and (f"r-{c['id']}" in jobs or parse(c["body"])):
                commands.append(c)
        fresh = []
        for c in commands:
            job, known = f"r-{c['id']}", jobs.get(f"r-{c['id']}")
            if not known:
                if seconds(c["created"]) >= start:
                    fresh.append(c)
            elif known.get("text") not in (None, digest(c["body"])):
                edit = f"e-{c['id']}-{digest(c['body'])}"
                if edit not in jobs:
                    yield "EDITED", key, edit, {"kind": "edited", "url": c["url"], "first": c["body"].split("\n")[0][:200]}
        # Only the newest command counts. A review that runs is not disturbed: the command waits for its end.
        if fresh:
            c = max(fresh, key=lambda c: (c["created"], c["id"]))
            want = parse(c["body"])
            details = {"kind": "review", "options": want, "comment": c["id"], "url": c["url"], "text": digest(c["body"]),
                       "activity": activity, "replaces": [f"r-{x['id']}" for x in fresh if x is not c]}
            if want["unknown"]:
                yield "BAD_COMMAND", key, f"r-{c['id']}", {**details, "kind": "bad"}
            elif "help" in want["words"]:
                yield "HELP", key, f"r-{c['id']}", {**details, "kind": "help"}
            elif not live:
                yield "REVIEW", key, f"r-{c['id']}", details
            continue
        review = row.get("review")
        if not review or live or review["status"] == "ended":
            continue
        changed = review["activity"] != activity
        if changed and now - row["since"] >= quiet:
            first = review["status"] == "waiting"
            yield ("REVIEW" if first else "FOLLOWUP"), key, f"f-{key}-{activity}-{int(row['since'])}", {
                "kind": "review" if first else "followup", "options": carried(review["options"]), "activity": activity}
        elif not changed and review["status"] == "waiting" and now - review["at"] >= config["wait_days"] * 86400:
            job = f"x-{key}-{int(review['at'])}"
            if job not in jobs:
                yield "EXPIRED", key, job, {"kind": "expired"}


def carried(options):
    return {**options, "words": [w for w in options["words"] if w not in NOT_CARRIED]}


def on_start(row, job, now):
    """What the PR row remembers when a job is taken. Done before the job is handed over."""
    if job["kind"] == "review" or job["kind"] == "followup":
        words = job["options"]["words"]
        status = "waiting" if "wait" in words else "ended" if "once" in words else "active"
        if words and "explain" in words:
            return
        row["review"] = dict(options=job["options"], status=status, activity=job["activity"], at=now)
    elif job["kind"] == "expired":
        row["review"]["status"] = "ended"
    elif job["kind"] == "close":
        row["closed"] = True
