"""The daily check of the catalog. No LLM: it reports, the keeper session decides."""
import json
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from . import catalog, github, sessions
from .core import Stop, edit_table, read_table
from .review import seconds

MARKS = re.compile(r"^\s*\|.*(?:🆕|✏️?)", re.M)
WEEK, KEEP, MAX_ASK, FIRST_LOOK = 7 * 86400, 14 * 86400, 7, 30 * 86400


def stamp(now):
    return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def tidy(config, now=None):
    """All lines of one check. What it saw is noted, and counts as handled only after done()."""
    now = now or time.time()
    domains = catalog.load_domains()
    items, _ = catalog.read_catalog()
    state = read_table("inv-check")
    since = state.get("done", now - FIRST_LOOK)
    lines, closed = [], {}

    names = {x["pr"] for i in items for f in ("sources", "violations") for x in i[f] if x.get("pr")}
    for key in sorted(names - set(state.get("closed", {}))):
        if key.split("#")[0] not in config["repos"]:
            lines.append(f"ODD {key}: this repository is not in config.json")
            continue
        pr = catalog.pr_facts(config, key)
        if pr["state"] == "open":
            continue
        what = "MERGED" if pr["merged"] else "CLOSED"
        closed[key] = what
        where = f" into={pr['base']}" + ("" if pr["base"] == pr["default"] else " (NOT the default branch)") if pr["merged"] else ""
        ids = [i["id"] for i in items if any(x.get("pr") == key for f in ("sources", "violations") for x in i[f])]
        lines.append(f"{what} {key}{where} items={','.join(ids)}")

    known = {x.get("url") for i in items for f in ("sources", "proposals", "changes") for x in i[f]}
    for repo in config["repos"]:
        for key in recent(config, repo, since):
            for r in github.read_pr(config, key)["reviews"]:
                if r["author"] == config["account"] and r["state"] != "PENDING" and r["created"] and seconds(r["created"]) > since \
                        and github.bot_role(r["body"]) == "reviewer" and MARKS.search(r["body"]) and r["url"] not in known:
                    lines.append(f"UNRECORDED {key} {r['url']}")

    seen = set(state.get("items", []))
    for i in items:
        if i["status"] == "retired":
            continue
        if i["id"] not in seen:
            near = [x["id"] for _, x in catalog.similar(i["statement"], [x for x in items if x is not i], 3)]
            lines.append(f"NEW {i['id']} similar={','.join(near) or 'none'}")
        for n, p in enumerate(i["proposals"]):
            lines.append(f"PROPOSAL {i['id']} n={n} {p['change']} advice={'yes' if p.get('advice') else 'missing'}")
        if catalog.untidy(i):
            lines.append(f"ODD {i['id']}: {catalog.untidy(i)}")
        figure = catalog.folder() / "figures" / f"{i['id']}.svg"
        reworded = [seconds(c["at"]) for c in i["changes"] if c.get("old")]
        if figure.exists() and reworded and figure.stat().st_mtime < max(reworded):
            lines.append(f"ODD {i['id']}: the figure is older than the statement")
    lines += missing_files(config, items)

    waiting = [(catalog.GRADES.index(catalog.grade(i, domains)), i["id"], n) for i in items for n, p in enumerate(i["proposals"]) if p.get("advice")]
    asked = bool(waiting) and now - state.get("asked", 0) >= WEEK
    if asked:
        lines += [f"DECIDE {item} n={n}" for _, item, n in sorted(waiting)[:MAX_ASK]]
    with edit_table("inv-check") as table:
        table["shown"] = dict(at=now, closed=closed, items=[i["id"] for i in items], asked=asked)
    return lines or ["IDLE inv"]


def recent(config, repo, since):
    """PRs that changed since then, newest first."""
    path, page = "/".join(github.owner_name(config, repo)), 1
    while True:
        rows = json.loads(github.gh("api", f"repos/{path}/pulls?state=all&sort=updated&direction=desc&per_page=100&page={page}"))
        for r in rows:
            if seconds(r["updated_at"]) <= since:
                return
            yield f"{repo}#{r['number']}"
        if len(rows) < 100:
            return
        page += 1


def missing_files(config, items):
    """Evidence that names a file which is not in the default branch."""
    trees, out = {}, []
    for i in items:
        if i["status"] in ("retired", "pending"):
            continue
        repos = {s["pr"].split("#")[0] for s in i["sources"]} & set(config["repos"])
        for repo in repos - set(trees):
            clone = Path(config["repos"][repo]["path"]).expanduser()
            branch = json.loads(github.gh("api", f"repos/{config['repos'][repo]['github']}"))["default_branch"]
            sessions.run("git", "fetch", "--quiet", "origin", branch, cwd=clone)
            trees[repo] = set(sessions.run("git", "ls-tree", "-r", "--name-only", "FETCH_HEAD", cwd=clone).stdout.splitlines())
        for e in i["evidence"]:
            path = e.split()[0]
            if repos and re.search(r"\.\w+$", path) and not any(t == path or t.endswith("/" + path) for r in repos for t in trees[r]):
                out.append(f"ODD {i['id']}: {path} is not in the default branch")
    return out


def done(now=None):
    """The lines of the last check were handled. Keeps a copy of the catalog for 14 days."""
    now = now or time.time()
    with edit_table("inv-check") as table:
        shown = table.pop("shown", None)
        if not shown:
            raise Stop("run inv tidy first")
        table.setdefault("closed", {}).update(shown["closed"])
        table.update(done=shown["at"], items=shown["items"])
        if shown["asked"]:
            table["asked"] = now
    copies = catalog.folder() / "copies"
    copies.mkdir(exist_ok=True)
    source = catalog.folder() / "catalog.jsonl"
    if source.exists():
        shutil.copyfile(source, copies / f"catalog-{stamp(now)[:10]}.jsonl")
    for old in copies.glob("catalog-????-??-??.jsonl"):
        if now - datetime.fromisoformat(old.stem[8:] + "T00:00:00+00:00").timestamp() > KEEP:
            old.unlink()
    return "DONE"
