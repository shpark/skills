"""The invariant catalog: one JSON line per item. Every write goes through edit_catalog()."""
import contextlib
import copy
import fcntl
import json
import math
import os
import re
import tempfile
from collections import Counter

from . import github
from .core import Stop, home, lock_path

GRADES = ("Critical", "Major", "Minor")
IMPACTS = {"hardware-damage": "Critical", "wrong-data": "Critical", "crosses-users": "Critical", "system-down": "Critical",
           "stuck-until-restart": "Major", "lost-trace": "Major", "feature-broken": "Major",
           "slow": "Minor", "stale-value": "Minor", "display": "Minor"}
CHOICES = {"recovery": ("automatic", "restart", "manual", "heavy"),      # heavy raises the grade by one
           "detection": ("build", "test", "runtime", "silent"),
           "status": ("holds", "violated", "pending", "candidate", "retired")}
VIOLATION = ("open", "in-pr", "fixed", "unknown")
NEEDED = ("key", "statement", "domain", "impact", "recovery", "detection", "impact_why", "broken_by", "evidence", "check")
OPTIONAL = {"also": [], "scope": "", "status": "holds", "violations": [], "depends_on": []}
REWORD = ("strengthen", "weaken", "scope", "clarify")
PROPOSE = REWORD + ("retire", "merge", "split")
MAX_NEW = 3


def folder():
    return home() / "inv"


def load_domains():
    path = folder() / "domains.json"
    try:
        given = json.loads(path.read_text())
    except FileNotFoundError:
        raise Stop(f"no catalog: copy domains.example.json to {path} and fill it in") from None
    except ValueError as e:
        raise Stop(f"cannot read {path}: {e}") from None
    domains, impacts = given.get("domains") or {}, {**IMPACTS, **given.get("impacts", {})}
    codes = [d.get("code", "") for d in domains.values()]
    if not domains or len(set(codes)) != len(codes) or not all(re.fullmatch(r"[A-Z][A-Z0-9]{1,7}", c) for c in codes):
        raise Stop(f"{path}: every domain needs its own code of 2 to 8 capital letters")
    if set(impacts.values()) - set(GRADES):
        raise Stop(f"{path}: impacts must map to {', '.join(GRADES)}")
    return {"domains": domains, "impacts": impacts}


def read_lines(path):
    try:
        text = path.read_text()
    except FileNotFoundError:
        return []
    try:
        return [json.loads(x) for x in text.splitlines() if x.strip()]
    except ValueError as e:
        raise Stop(f"{path} is damaged, not touching it: {e}") from None


def read_catalog():
    items = read_lines(folder() / "catalog.jsonl")
    try:
        redirects = json.loads((folder() / "redirects.json").read_text())
    except FileNotFoundError:
        redirects = {}
    return items, redirects


def replace_file(path, text):
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=".new-")
    with os.fdopen(fd, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(temp, path)


@contextlib.contextmanager
def edit_catalog(domains):
    """Lock, read, let the caller change the lists, check everything, replace. Nothing changed: nothing written."""
    with open(lock_path("catalog"), "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for left in folder().glob(".new-*"):       # of a writer that was killed; the lock is ours
            left.unlink(missing_ok=True)
        items, redirects = read_catalog()
        before = copy.deepcopy((items, redirects))
        yield items, redirects
        problems = [p for i in items for p in check_item(i, domains)] + check_links(items, redirects)
        if problems:
            raise Stop("nothing written:\n- " + "\n- ".join(problems))
        # Redirects first: killed in between, the old item is still there, and it wins over its redirect.
        if redirects != before[1]:
            replace_file(folder() / "redirects.json", json.dumps(redirects, indent=1, sort_keys=True) + "\n")
        if items != before[0]:
            items.sort(key=lambda i: i["id"])
            replace_file(folder() / "catalog.jsonl", "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items))


def grade(item, domains):
    at = GRADES.index(domains["impacts"][item["impact"]])
    return GRADES[max(0, at - (item["recovery"] == "heavy"))]


def find_item(items, redirects, ref):
    """By id, by an old id, or by key."""
    for i in items:
        if ref in (i["id"], i["key"]):
            return i
    if ref in redirects:
        return find_item(items, {k: v for k, v in redirects.items() if k != ref}, redirects[ref])
    return None


# --- checks

NOT_IN_TEXT = {
    r"#\d+|\bPR[ -]?\d+|\bpull/\d+": "a PR number",
    r"\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b": "a commit id",
    r"\w\.\w+:\d+|\blines? \d+|\d+\s*(?:번째 )?줄": "a line number",
    r"\b[Tt]his (?:PR|change|patch|commit)\b|이 (?:PR|변경|커밋|패치)": "\"this PR\"",
    r"\b(?:now|currently|at the moment)\b|(?<!\w)(?:지금|현재)": "\"now\""}


def check_statement(text, where):
    if not isinstance(text, str) or not text.strip():
        return [f"{where}: the statement is empty"]
    out = [f"{where}: the statement has {what}" for rule, what in NOT_IN_TEXT.items() if re.search(rule, text)]
    if len(text) > 300 or "\n" in text or re.search(r"[.!?]\s+\S", re.sub(r"\b(?:e\.g|i\.e|etc|vs)\.", "", text)):
        out.append(f"{where}: the statement must be one sentence of at most 300 characters")
    return out


def check_item(item, domains):
    where = item.get("id") or f"new {item.get('key', '?')!r}"
    out = [f"{where}: {f} is missing" for f in NEEDED if not item.get(f)]
    if out:
        return out
    known = set(NEEDED) | set(OPTIONAL) | {"id", "sources", "proposals", "changes"}
    out += [f"{where}: unknown field {f!r}" for f in sorted(set(item) - known)]
    out += [f"{where}: {f} must be text" for f in ("key", "scope", "impact_why", "broken_by", "check") if not isinstance(item.get(f, ""), str)]
    out += [f"{where}: {f} must be a list" for f in ("also", "evidence", "violations", "depends_on") if not isinstance(item.get(f, []), list)]
    if out:
        return out
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)+", item["key"]):
        out.append(f"{where}: key must be some lower-case English words joined by -")
    out += check_statement(item["statement"], where)
    for d in [item["domain"], *item.get("also", [])]:
        if d not in domains["domains"]:
            out.append(f"{where}: unknown domain {d!r}, known: {', '.join(domains['domains'])}")
    if item["impact"] not in domains["impacts"]:
        out.append(f"{where}: unknown impact {item['impact']!r}, known: {', '.join(domains['impacts'])}")
    for field, known in CHOICES.items():
        if item.get(field, OPTIONAL.get(field)) not in known:
            out.append(f"{where}: {field} must be one of {', '.join(known)}")
    for v in item.get("violations", []):
        if not isinstance(v, dict) or not v.get("what") or v.get("state") not in VIOLATION:
            out.append(f"{where}: a violation needs what, and state as one of {', '.join(VIOLATION)}")
        elif v["state"] == "fixed" and not v.get("fixed_by"):
            out.append(f"{where}: a fixed violation needs fixed_by, the merged PR")
    for d in item.get("depends_on", []):
        if not isinstance(d, dict) or not d.get("key") or not d.get("why"):
            out.append(f"{where}: depends_on needs key and why")
    return out


def check_links(items, redirects):
    out, keys = [], {i.get("key") for i in items}
    for name in ("id", "key"):
        out += [f"{name} {v!r} is used twice" for v, n in Counter(i.get(name) for i in items).items() if n > 1]
    out += [f"{i['id']}: depends_on names no item: {d['key']!r}" for i in items for d in i.get("depends_on", [])
            if isinstance(d, dict) and d.get("key") not in keys]
    return out + [f"redirect {a} leads nowhere" for a in redirects if not find_item(items, redirects, a)]


def untidy(item):
    """Status and violations that do not fit together."""
    is_open = any(v["state"] == "open" for v in item.get("violations", []))
    if item["status"] == "violated" and not is_open:
        return "violated, but no violation is open"
    if item["status"] == "holds" and is_open:
        return "holds, but a violation is open"
    return None


# --- search

def tokens(text):
    for w in re.findall(r"[a-z0-9]+|[가-힣]+", re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text).lower()):
        yield w
        if w[0] >= "가" and len(w) > 2:
            yield w[:2]                            # finds a word with another particle at its end


def words(item):
    return list(tokens(" ".join([item["key"].replace("-", " "), item["statement"], item.get("scope", ""), item.get("broken_by", "")])))


def similar(text, items, count=8):
    """[(score, item)] by BM25, best first. The score says nothing by itself."""
    docs = [(i, Counter(words(i))) for i in items if i.get("status") != "retired"]
    if not docs:
        return []
    mean = sum(sum(c.values()) for _, c in docs) / len(docs)
    seen = Counter(w for _, c in docs for w in c)
    out = []
    for item, c in docs:
        size = 1.2 * (0.25 + 0.75 * sum(c.values()) / mean)
        score = sum(math.log(1 + (len(docs) - seen[w] + 0.5) / (seen[w] + 0.5)) * c[w] * 2.2 / (c[w] + size)
                    for w in set(tokens(text)) if w in c)
        if score > 0:
            out.append((score, item))
    return sorted(out, key=lambda x: (-x[0], x[1].get("id", "")))[:count]


SKIP_FILE = re.compile(r"(^|/)(tests?|testing|docs?|documentation)/|(^|/)(test_[^/]*|[^/]*_test\.\w+|[^/]*\.(md|rst|txt|adoc))$", re.I)
NAME = re.compile(r"[A-Za-z_]\w{3,}")


def changed(diff):
    """({file names}, {identifiers}, number of files) of a diff. Tests and documents are left out."""
    files, names, count, path, old = set(), set(), 0, None, 0
    left = [0, 0]                                  # lines of the hunk still to come: old, new
    for line in diff.splitlines():
        if left[0] > 0 or left[1] > 0:
            kind = line[:1]
            left[0] -= kind in (" ", "-", "")
            left[1] -= kind in (" ", "+", "")
            if path and kind in "+-" and kind:
                names |= set(NAME.findall(line[1:]))
            continue
        m = re.match(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@(.*)", line)
        if m:
            left = [int(m[1] or 1), int(m[2] or 1)]
            if path:
                names |= set(NAME.findall(m[3]))
        elif line.startswith("diff --git "):
            count += 1
            path = line.rsplit(" b/", 1)[-1]
            path = None if SKIP_FILE.search(path) else path
            if path:
                files.add(path.rsplit("/", 1)[-1])
        elif line.startswith("rename from ") and path:
            files.add(line[12:].rsplit("/", 1)[-1])
    return files, names, count


def touched(diff, items, domains, limit=40):
    """Lines for the items that a diff may touch. Hints only, and nothing about known violations."""
    files, names, count = changed(diff)
    if not count:
        raise Stop("the diff is empty: check both refs")
    items = [i for i in items if i["status"] != "retired"]
    own = {i["id"]: (set(re.findall(r"[\w.+-]+\.\w+", " ".join(x.replace("/", " ") for x in i["evidence"]))),
                     set(NAME.findall(re.sub(r"\S*/\S*|\S+\.\w+\b(?!\()", " ", " ".join(i["evidence"])))) |
                     {n for n in NAME.findall(i["statement"] + " " + i["broken_by"] + " " + i.get("scope", "")) if "_" in n})
           for i in items}
    often = Counter(n for _, ids in own.values() for n in ids)
    common = {n for n, k in often.items() if k > max(4, len(items) // 20)}
    hits = []
    for i in items:
        by_name = sorted((own[i["id"]][1] & names) - common)
        by_file = sorted(own[i["id"]][0] & files)
        if by_name or by_file:
            g = grade(i, domains)
            mark = " (candidate: ask, do not apply it as a rule)" if i["status"] == "candidate" else ""
            hits.append(((not by_name, GRADES.index(g), i["id"]),
                         f"{i['id']} {g} {i['statement']}{mark} [{', '.join((by_name + by_file)[:5])}]"))
    hits.sort()
    out = [line for _, line in hits[:limit]]
    if len(hits) > limit:
        out.append(f"... {len(hits) - limit} more, not shown")
    return out


def without(item, pr):
    """The item as if the reviews of this PR had not been recorded, so that it does not lead the next one."""
    item = copy.deepcopy(item)
    for f in ("sources", "violations", "proposals", "changes"):
        item[f] = [x for x in item[f] if x.get("pr") != pr]
    return item


# --- what a review gives back

def read_source(config, data):
    """Ask GitHub about the address in a record file. Returns (source, PR facts). Only posted reviews pass."""
    problems = [f"{f} is missing" for f in ("pr", "head", "url") if not isinstance(data.get(f), str) or not data.get(f)]
    unknown = set(data) - {"pr", "head", "url", "new", "changed", "checked", "more_why"}
    problems += [f"unknown field {u!r}" for u in sorted(unknown)]
    if problems:
        raise Stop("nothing written:\n- " + "\n- ".join(problems))
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*#\d+", data["pr"]) or not re.fullmatch(r"[0-9a-f]{7,40}", data["head"]):
        raise Stop("nothing written:\n- pr must look like app#12, and head must be a commit id")
    repo, number = data["pr"].split("#")
    path = "/".join(github.owner_name(config, repo))
    pr = pr_facts(config, data["pr"])
    m = re.fullmatch(rf"https://github\.com/{re.escape(path)}/pull/{number}(?:#pullrequestreview-(\d+)|#discussion_r(\d+))?", data["url"], re.I)
    if not m:
        raise Stop(f"nothing written:\n- url must be a review of {path}/pull/{number}, or an answer in one of its threads")
    at, review_id = pr["created"], m[1]
    if m[2]:                                       # GitHub files each answer under a review of its own
        c = json.loads(github.gh("api", f"repos/{path}/pulls/comments/{m[2]}"))
        if c["user"]["login"].lower() != config["account"].lower() or github.bot_role(c["body"]) != "reviewer":
            raise Stop("nothing written:\n- the answer is not one of the reviewer side")
        review_id = c["pull_request_review_id"]
    if review_id:
        review = json.loads(github.gh("api", f"repos/{path}/pulls/{number}/reviews/{review_id}"))
        if review["state"] == "PENDING" or not review.get("submitted_at"):
            raise Stop("nothing written:\n- the review is not posted yet (pending)")
        if not review["commit_id"].startswith(data["head"]):
            raise Stop(f"nothing written:\n- the review is about {review['commit_id'][:10]}, not {data['head'][:10]}")
        at = review["submitted_at"]
    elif pr["author"].lower() != config["account"].lower():
        raise Stop("nothing written:\n- for a PR of someone else, url must be the address of the posted review")
    return dict(pr=data["pr"], head=data["head"], url=data["url"], at=at), pr


def pr_facts(config, key):
    repo, number = key.split("#")
    d = json.loads(github.gh("api", f"repos/{'/'.join(github.owner_name(config, repo))}/pulls/{number}"))
    return dict(author=d["user"]["login"], created=d["created_at"], merged=d.get("merged_at"), closed=d.get("closed_at"),
                state=d["state"], base=d["base"]["ref"], default=d["base"]["repo"]["default_branch"], title=d["title"], url=d["html_url"])


def check_fixed(config, violations, where):
    """A fix counts only when it is in the default branch."""
    out = []
    for v in violations or []:
        if isinstance(v, dict) and v.get("state") == "fixed" and v.get("fixed_by"):
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*#\d+", v["fixed_by"]):
                out.append(f"{where}: fixed_by must look like app#12")
                continue
            pr = pr_facts(config, v["fixed_by"])
            if not pr["merged"] or pr["base"] != pr["default"]:
                out.append(f"{where}: {v['fixed_by']} is not merged into {pr['default']}, so the violation is not fixed")
    return out


def next_id(items, redirects, domains, domain):
    code = domains["domains"][domain]["code"]
    used = [int(m[1]) for x in [*redirects, *redirects.values(), *(i["id"] for i in items)]
            if (m := re.fullmatch(rf"INV-{code}-(\d+)", x))]
    return f"INV-{code}-{max(used, default=0) + 1:04}"


def new_item(given, item_id, source):
    item = {"id": item_id, **{f: given[f] for f in NEEDED}, **{f: given.get(f, copy.copy(d)) for f, d in OPTIONAL.items()}}
    return {**item, "sources": [source] if source else [], "proposals": [], "changes": []}


def near_problems(given, items):
    near, text = given.get("near") or {}, " ".join(map(str, (given["key"].replace("-", " "), given["statement"], given.get("scope", ""))))
    return [f"new {given['key']!r}: near must say how it differs from {i['id']} ({i['statement']})"
            for _, i in similar(text, items, 2) if not (near.get(i["id"]) or near.get(i["key"]))]


def same_review(x, source):
    return x.get("pr") == source["pr"] and x.get("url") == source["url"]


def record(config, data, dry=False):
    """Put the findings of one posted review in. All or nothing, and the same file twice changes nothing."""
    domains = load_domains()
    if not isinstance(data, dict):
        raise Stop("the file must hold a JSON object")
    source, _ = read_source(config, data)
    groups = {g: data.get(g) or [] for g in ("new", "changed", "checked")}
    if not all(isinstance(g, list) and all(isinstance(x, dict) for x in g) for g in groups.values()):
        raise Stop("new, changed and checked must be lists of objects")
    problems, said = [], []
    for g in groups["new"]:
        bad = check_item({k: v for k, v in g.items() if k != "near"}, domains)
        bad += [f"new {g.get('key')!r}: {f} is given by the catalog" for f in ("id", "sources", "proposals", "changes") if f in g]
        if g.get("status") == "retired":
            bad.append(f"new {g.get('key')!r}: cannot start as retired")
        problems += bad or check_fixed(config, g.get("violations"), f"new {g['key']!r}")
    for c in groups["changed"]:
        where = f"changed {c.get('id', '?')}"
        if c.get("change") not in REWORD:
            problems.append(f"{where}: change must be one of {', '.join(REWORD)}")
        if not c.get("why"):
            problems.append(f"{where}: why is missing")
        problems += check_statement(c.get("to"), where)
    for c in groups["checked"]:
        if c.get("result") not in ("holds", "broken") or (c.get("result") == "broken" and not c.get("what")):
            problems.append(f"checked {c.get('id', '?')}: result must be holds, or broken with what")
    if len(groups["new"]) > MAX_NEW and not data.get("more_why"):
        problems.append(f"{len(groups['new'])} new items: more than {MAX_NEW} need more_why")
    try:
        with edit_catalog(domains) as (items, redirects):
            for g in groups["new"]:
                if not all(isinstance(g.get(f), str) and g[f] for f in ("key", "statement")):
                    continue                       # told above
                have = next((i for i in items if i["key"] == g["key"]), None)
                if have and any(same_review(s, source) for s in have["sources"]):
                    said.append(f"{have['id']} was recorded before")
                elif have:
                    problems.append(f"new {g['key']!r}: the key belongs to {have['id']}. Use changed or checked, or another key")
                else:
                    problems += near_problems(g, items)
                    if problems:                   # only so that the next one is compared with it
                        items.append({"id": g["key"], "key": g["key"], "statement": g["statement"], "status": "holds"})
                        continue
                    items.append(new_item(g, next_id(items, redirects, domains, g["domain"]), source))
                    said.append(f"{items[-1]['id']} new: {g['statement']}")
            for group in ("changed", "checked"):
                for c in groups[group]:
                    item = find_item(items, redirects, c.get("id", ""))
                    if not item or item.get("status") == "retired":
                        problems.append(f"{group}: no item {c.get('id')!r} in use")
                    elif not problems:
                        said.append((take_change if group == "changed" else take_result)(item, c, source))
            if problems:
                raise Stop("nothing written:\n- " + "\n- ".join(problems))
            if dry:
                raise DryRun
    except DryRun:
        said.append("dry run: nothing written")
    return said


class DryRun(Exception):
    pass


def take_change(item, c, source):
    """A review can only propose. The statement stays."""
    if any(same_review(x, source) and x.get("to") == c["to"] for x in item["changes"]):
        return f"{item['id']}: this proposal was decided before"
    new = dict(change=c["change"], to=c["to"], why=c["why"], pr=source["pr"], url=source["url"], at=source["at"])
    old = next((p for p in item["proposals"] if p.get("pr") == source["pr"]), None)
    if old and {k: old.get(k) for k in new} == new:
        return f"{item['id']}: proposed before"
    if old and old["at"] > new["at"]:
        return f"{item['id']}: a later review of this PR has proposed something else"
    item["proposals"] = [p for p in item["proposals"] if p is not old] + [new]
    return f"{item['id']}: {c['change']} proposed, the statement stays"


def take_result(item, c, source):
    if any(same_review(s, source) for s in item["sources"]):
        return f"{item['id']}: this review is in its history"
    item["sources"].append({**source, "result": c["result"]})
    rest = [v for v in item["violations"] if not (v.get("pr") == source["pr"] and v["state"] == "in-pr")]
    item["violations"] = rest + ([{"pr": source["pr"], "state": "in-pr", "what": c["what"]}] if c["result"] == "broken" else [])
    return f"{item['id']}: {c['result']} in {source['pr']}"


# --- what the keeper session does

FREE_FIELDS = {"status", "violations", "evidence", "check", "broken_by", "impact_why", "impact", "recovery", "detection",
               "depends_on", "also", "domain"}


def edit(config, data, now, approved=None):
    """One change of one item: {id, do: set | clarify | propose | advise | accept | reject, ...}."""
    domains, do, why = load_domains(), data.get("do"), data.get("why")
    if do not in ("set", "clarify", "propose", "advise", "accept", "reject"):
        raise Stop("do must be set, clarify, propose, advise, accept or reject")
    if do in ("accept", "reject") and not approved:
        raise Stop("the user decides this: show them the proposal, then repeat with --approved \"THEIR WORDS\"")
    if do != "advise" and do != "accept" and not why:
        raise Stop("why is missing")
    fields = data.get("set") or {}
    if do == "set":
        bad = set(fields) - FREE_FIELDS
        if bad or not fields:
            raise Stop(f"set takes {', '.join(sorted(FREE_FIELDS))}; not: {', '.join(sorted(bad)) or 'nothing'}")
        if fields.get("status") == "retired":
            raise Stop("retiring is for the user to decide: propose it")
        problems = check_fixed(config, fields.get("violations"), data.get("id"))
        if problems:
            raise Stop("nothing written:\n- " + "\n- ".join(problems))
    with edit_catalog(domains) as (items, redirects):
        item = find_item(items, redirects, data.get("id", ""))
        if not item:
            raise Stop(f"no item {data.get('id')!r}")
        log = lambda what, **more: item["changes"].append({"at": now, "what": what, "why": why or "", **more})
        if do == "set":
            new = {k: v for k, v in fields.items() if item.get(k) != v}
            if not new:
                return f"{item['id']}: nothing to change"
            before = {k: item.get(k) for k in new if k in ("status", "impact", "recovery", "domain")}
            item.update(new)
            log("set " + ", ".join(f"{k} {before[k]} -> {new[k]}" if k in before else k for k in sorted(new)))
            if untidy(item):
                raise Stop(f"{item['id']}: {untidy(item)}. Change status and violations together")
            return f"{item['id']}: {item['changes'][-1]['what']}"
        if do == "clarify":
            log("clarify", old=item["statement"], to=data.get("to"))
            item["statement"] = data.get("to")
            return f"{item['id']}: reworded"
        if do == "propose":
            item["proposals"].append(proposal(data, item, items, redirects, domains, now))
            return f"{item['id']}: {data['change']} proposed as number {len(item['proposals']) - 1}"
        n = data.get("n", 0)
        if not isinstance(n, int) or not 0 <= n < len(item["proposals"]):
            raise Stop(f"{item['id']} has no proposal {n!r}")
        p = item["proposals"][n]
        if data.get("change") != p["change"] or data.get("to", p.get("to")) != p.get("to"):
            raise Stop(f"{item['id']}: proposal {n} is {p['change']} {p.get('to', '')!r}: name its change, the list may have moved")
        if do == "advise":
            p["advice"] = data.get("advice") or ""
            return f"{item['id']}: advice noted"
        item["proposals"].remove(p)
        origin = {k: p[k] for k in ("pr", "url", "to") if k in p}
        why = why or p["why"]
        if do == "reject":
            log(f"{p['change']} rejected", approved=approved, **origin)
            return f"{item['id']}: {p['change']} rejected"
        log(p["change"], approved=approved, old=item["statement"], **origin)
        return accept(p, item, items, redirects, domains)


def proposal(data, item, items, redirects, domains, now):
    change, out = data.get("change"), {"change": data.get("change"), "why": data["why"], "at": now}
    if change not in PROPOSE:
        raise Stop(f"change must be one of {', '.join(PROPOSE)}")
    if data.get("advice"):
        out["advice"] = data["advice"]
    if change == "merge":
        into = find_item(items, redirects, data.get("to", ""))
        if not into or into is item or into["status"] == "retired":
            raise Stop("to must be another item in use, the one that stays")
        return {**out, "to": into["id"]}
    if change == "retire":
        return out
    problems = check_statement(data.get("to"), item["id"])
    if change == "split":
        part = data.get("part") or {}
        problems += check_item(part, domains) + [f"part: {f} is given by the catalog" for f in ("id", "sources", "proposals", "changes") if f in part]
        out["part"] = part
    if problems:
        raise Stop("nothing written:\n- " + "\n- ".join(problems))
    return {**out, "to": data["to"]}


def accept(p, item, items, redirects, domains):
    if p["change"] == "retire":
        item["status"] = "retired"
        return f"{item['id']}: retired, its page stays"
    if p["change"] != "merge":
        item["statement"] = p["to"]
        if p["change"] != "split":
            return f"{item['id']}: {p['change']}, new statement in use"
        items.append(new_item(p["part"], next_id(items, redirects, domains, p["part"]["domain"]), None))
        items[-1]["sources"] = copy.deepcopy(item["sources"])
        return f"{item['id']}: split, {items[-1]['id']} is new"
    into = find_item(items, redirects, p["to"])
    if not into or into is item:
        raise Stop(f"{p['to']} is not there any more")
    for f in ("sources", "violations", "evidence", "also", "proposals"):
        into[f] += [x for x in item[f] if x not in into[f] and not (f == "also" and x == into["domain"])
                    and not (f == "proposals" and x.get("to") == into["id"])]
    into["depends_on"] += [d for d in item["depends_on"] if d["key"] != into["key"] and d["key"] not in {x["key"] for x in into["depends_on"]}]
    into["changes"] += item["changes"][:-1] + [{**item["changes"][-1], "what": f"merged {item['id']} into this one"}]
    if any(v["state"] == "open" for v in into["violations"]) and into["status"] == "holds":
        into["status"] = "violated"
    for other in items:
        for d in other["depends_on"]:
            if d["key"] == item["key"]:
                d["key"] = into["key"]
        other["depends_on"] = [d for d in other["depends_on"] if d["key"] != other["key"]]
        for q in other["proposals"]:
            if q["change"] == "merge" and q["to"] == item["id"]:
                q["to"] = into["id"]
        other["proposals"] = [q for q in other["proposals"] if not (q["change"] == "merge" and q["to"] == other["id"])]
    items.remove(item)
    redirects[item["id"]] = into["id"]
    return f"{item['id']}: merged into {into['id']}, the old address leads there"
