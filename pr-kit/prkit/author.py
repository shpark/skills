"""Author side: what is new on the user's own PRs. No network here: input is PR dicts, state and time."""
import re

from .github import bot_role
from .review import all_comments, digest, seconds

MODES = {"auto", "human"}
WORDS = MODES | {"explain", "help"}
DONE = ("✅", "⚓", "💬")          # a reply that starts with one of these ends the matter
OPEN = ("🚧", "⏳", "🧭")          # these do not
MAX_BOT_ROUNDS = 3


def parse(body):
    """(sign, words) for a comment whose first line starts with /a, ?a or !a, else None."""
    m = re.match(r"\s*([/?!])a(?:\s+|$)", body or "")
    return (m[1], body.split("\n", 1)[0].split()[1:]) if m else None


def mode(pr, me):
    """auto or human. The last /a auto or /a human of the user wins; a deleted one no longer counts."""
    said = [c for t, c in all_comments(pr) if t is None and c["author"] == me and not bot_role(c["body"])
            and (parse(c["body"]) or ("", []))[0] == "/" and parse(c["body"])[1][:1]
            and parse(c["body"])[1][0] in MODES and len(parse(c["body"])[1]) == 1]
    return parse(max(said, key=lambda c: (c["created"], c["id"]))["body"])[1][0] if said else "human"


def heard(c, config):
    """Whose words may start work: the user, people with a role in the repository, and the list "trusted"."""
    return c["author"] == config["account"] or c["member"] or c["author"].lower() in {t.lower() for t in config["trusted"]}


def only_heard(pr, config):
    """(the PR without the words of strangers, those words)"""
    keep = lambda found: [c for c in found if heard(c, config)]
    threads = [{**t, "comments": keep(t["comments"])} for t in pr["threads"]]
    strange = [c for c in pr["comments"] if not c["app"]] + [r for r in pr["reviews"] if r["body"].strip()] + \
        [c for t in pr["threads"] if not t["resolved"] for c in t["comments"]]
    return {**pr, "comments": keep(pr["comments"]), "reviews": keep(pr["reviews"]), "threads": threads}, \
        [c for c in strange if not heard(c, config) and c["created"]]


def from_reviewer(c, me):
    """Someone else, or the reviewer session that posts under the user's account."""
    return c["author"] != me or bot_role(c["body"]) == "reviewer"


def is_progress(body):
    return bot_role(body) == "author" and body.lstrip().startswith(OPEN)


def thread_item(t, me):
    """The last word of a thread if the reviewer has it, as (item id, comment, number of bot rounds)."""
    talk = [c for c in t["comments"] if not is_progress(c["body"]) and not (c["author"] == me and parse(c["body"]))]
    if t["resolved"] or not talk or not from_reviewer(talk[-1], me):
        return None
    rounds = sum(bot_role(c["body"]) == "author" for c in talk)
    return f"t{talk[-1]['id']}", talk[-1], rounds if bot_role(talk[-1]["body"]) == "reviewer" else 0


def loose_items(pr, me):
    """Conversation comments and review texts. They have no thread, so a later word of the user answers
    all before it. Conversation comments of apps (coverage, CI) are noise; their reviews are not."""
    own = max([c["created"] for c in pr["comments"] if c["author"] == me and not bot_role(c["body"])
               and not parse(c["body"])], default="")
    for prefix, found in (("c", [c for c in pr["comments"] if not c["app"]]), ("v", pr["reviews"])):
        for c in found:
            if c["body"].strip() and c["created"] and c["created"] > own and from_reviewer(c, me) \
                    and not re.match(r"\s*[/?]r(\s|$)", c["body"]) and c.get("state") != "PENDING":
                yield f"{prefix}{c['id']}", c


def approval(pr):
    """None, 'current' or 'old'. reviewDecision is empty without branch protection, so count the reviews."""
    last = {}
    for r in pr["reviews"]:
        if r["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            last[r["author"]] = r
    states = [r["state"] for r in last.values()]
    if "APPROVED" not in states or "CHANGES_REQUESTED" in states or pr["decision"] in ("CHANGES_REQUESTED", "REVIEW_REQUIRED"):
        return None
    return "current" if any(r["state"] == "APPROVED" and r["commit"] == pr["head"] for r in last.values()) else "old"


def tick(prs, state, jobs, config, now):
    """Yields (line name, PR key, job id, details). Same contract as review.tick."""
    me = config["account"]
    start = state.setdefault("_start", {"at": now - 86400})["at"]
    mine = [j for j in jobs.values() if j["side"] == "author"]
    for pr in prs:
        key = pr["key"]
        row = state.get(key)
        if pr["state"] != "OPEN":
            if row and not row.get("closed") and f"close-{key}-author" not in jobs:
                yield "CLOSED", key, f"close-{key}-author", {"kind": "close"}
            continue
        if pr["author"] != me:
            continue
        row = state.setdefault(key, {"mode": "human"})
        pr, strange = only_heard(pr, config)
        told = {i for j in mine if j["pr"] == key for i in j.get("strange", [])}
        strange = [c for c in strange if c["id"] not in told and seconds(c["created"]) >= start]
        if strange:
            last = max(strange, key=lambda c: (c["created"], c["id"]))
            yield "STRANGER", key, f"s-{last['id']}", {"kind": "stranger", "strange": [c["id"] for c in strange],
                                                       "who": ",".join(sorted({c["author"] for c in strange})), "url": last["url"]}
        current = mode(pr, me)
        if current != row["mode"]:
            yield "MODE", key, f"m-{key}-{current}-{int(now)}", {"kind": "mode", "mode": current}
        for thread, c in all_comments(pr):
            said = parse(c["body"])
            if c["author"] != me or bot_role(c["body"]) or not said or seconds(c["created"]) < start:
                continue
            sign, words = said
            job, details = f"a-{c['id']}", {"comment": c["id"], "url": c["url"], "thread": thread and thread["id"]}
            if job in jobs:
                continue
            if sign == "?":
                yield "ASK", key, job, {**details, "kind": "ask"}
            elif sign == "!":
                yield "ORDER", key, job, {**details, "kind": "order"}
            elif words == ["help"]:
                yield "HELP", key, job, {**details, "kind": "help"}
            elif words == ["explain"]:
                yield "EXPLAIN", key, job, {**details, "kind": "explain"}
            elif len(words) != 1 or words[0] not in MODES or thread:
                yield "BAD_COMMAND", key, job, {**details, "kind": "bad", "unknown": words}
        here = [j for j in mine if j["pr"] == key]
        busy = {i for j in here if j["state"] in ("queued", "running", "waiting", "parked", "dropped") for i in j.get("items", [])}
        ever = {i for j in here for i in j.get("items", [])}
        items = [i for i, _ in loose_items(pr, me) if i not in ever and seconds(_["created"]) >= start]
        for t in pr["threads"]:
            found = thread_item(t, me)
            if not found or found[0] in busy:
                continue
            item, c, rounds = found
            if rounds >= MAX_BOT_ROUNDS:
                if f"loop-{item}" not in jobs:
                    yield "LOOP", key, f"loop-{item}", {"kind": "loop", "url": c["url"]}
            else:
                items.append(item)
        if items:
            tries = sum(bool(set(items) & set(j.get("items", []))) for j in here)
            yield "FEEDBACK", key, f"fb-{key}-{digest(sorted(items), tries)}", {"kind": "feedback", "items": sorted(items)}
        ok = approval(pr)
        if ok and pr["checks"] in ("SUCCESS", None):
            job = f"ok-{key}-{ok}-{pr['head'][:10]}"
            if job not in jobs:
                yield ("MERGEABLE" if ok == "current" else "APPROVAL_OLD"), key, job, {
                    "kind": "merge", "url": pr["url"], "checks": pr["checks"] or "none",
                    "open_threads": sum(not t["resolved"] for t in pr["threads"])}


def on_start(row, job, now):
    if job["kind"] == "mode":
        row["mode"] = job["mode"]
    elif job["kind"] == "close":
        row["closed"] = True
