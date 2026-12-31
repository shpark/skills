"""The only code that writes to GitHub. Every text gets the visible mark here."""
import json
import re

from . import github, sessions
from .author import mode
from .review import digest
from .core import Stop, edit_table

DRY = False
FREE = {"ask", "help", "bad", "explain"}     # author jobs whose answers need no approval


def send(method, path, payload):
    if DRY:
        print(f"{method} {path}\n{json.dumps(payload, ensure_ascii=False, indent=1)}")
        return {}
    out = github.gh("api", "-X", method, path, "--input", "-", stdin=json.dumps(payload))
    return json.loads(out) if out.strip() else {}


def once(key, action):
    """Send a thing at most once. An unclear end stays recorded, so nobody repeats it blindly."""
    if DRY:
        return action()
    with edit_table("posts") as table:
        if key in table:
            raise Stop(f"already posted or tried: {key} ({table[key]}). Look at the PR before anything else")
        table[key] = "trying"
    try:
        url = action().get("html_url", "sent")
    except Stop as e:
        if re.search(r"HTTP 4\d\d", str(e)):     # GitHub refused, so nothing was written
            with edit_table("posts") as table:
                table.pop(key, None)
        raise
    with edit_table("posts") as table:
        table[key] = url
    return url


def signed(body, role):
    if not (body or "").strip():
        raise Stop("the text is empty")
    if github.bot_role(body):
        raise Stop("leave the pr-kit line out of the text: it is added here")
    return f"{body.rstrip()}\n\n{github.mark(role)}"


def repo_path(config, key):
    repo, number = key.split("#")
    return "repos/" + "/".join(github.owner_name(config, repo)), number


def allow(config, job, approved, push=False):
    """Stops an author job that may not write. The mode is read from GitHub each time."""
    if job["side"] != "author" or approved or (not push and job["kind"] in FREE | {"order"}):
        return
    if mode(github.read_pr(config, job["pr"]), config["account"]) != "auto":
        raise Stop("this PR is in human mode: show the user the draft. When they agree in this session, "
                   "repeat with --approved \"THEIR WORDS\"")


def role(job):
    return "reviewer" if job["side"] == "review" else "author"


def comment(config, job_id, job, body, approved=None):
    allow(config, job, approved)
    path, number = repo_path(config, job["pr"])
    text = signed(body, role(job))
    return once(f"{job_id} comment", lambda: send("POST", f"{path}/issues/{number}/comments", {"body": text}))


def reply(config, job_id, job, comment_id, body, approved=None):
    allow(config, job, approved)
    path, number = repo_path(config, job["pr"])
    text = signed(body, role(job))
    c = json.loads(github.gh("api", f"{path}/pulls/comments/{int(comment_id)}"))
    if not c["pull_request_url"].endswith(f"/pulls/{number}"):
        raise Stop(f"comment {comment_id} is not on {job['pr']}")
    root = c.get("in_reply_to_id") or c["id"]    # GitHub takes replies only on the first comment
    return once(f"{job_id} reply {root} {digest(text)}",
                lambda: send("POST", f"{path}/pulls/{number}/comments/{root}/replies", {"body": text}))


def diff_lines(files):
    """{(path, side, line)} that can take an inline comment."""
    found = set()
    for f in files:
        old = new = 0
        for line in (f.get("patch") or "").splitlines():
            m = re.match(r"@@ -(\d+)(?:,\d+)? \+(\d+)", line)
            if m:
                old, new = int(m[1]), int(m[2])
            elif line.startswith("+"):
                found.add((f["filename"], "RIGHT", new)); new += 1
            elif line.startswith("-"):
                found.add((f["filename"], "LEFT", old)); old += 1
            elif not line.startswith("\\"):
                found |= {(f["filename"], "RIGHT", new), (f["filename"], "LEFT", old)}
                old += 1; new += 1
    return found


def review(config, job_id, job, data):
    """data: {commit, body, event: COMMENT | APPROVE, comments: [{path, line, body, side?, start_line?}]}"""
    if job["side"] != "review" or job["kind"] not in ("review", "followup"):
        raise Stop(f"{job_id} is not a review job")
    words, event = job["options"]["words"], data.get("event", "COMMENT")
    if event not in ("COMMENT", "APPROVE"):
        raise Stop("event must be COMMENT or APPROVE")
    if event == "APPROVE" and "auto" not in words:
        raise Stop("only /r auto may approve")
    if event == "APPROVE" and any(e in c["body"] for c in data.get("comments", []) for e in "🧨🤨🙋"):
        raise Stop("a review with 🧨, 🤨 or 🙋 must not approve")
    if not re.fullmatch(r"[0-9a-f]{40}", data.get("commit", "")):
        raise Stop("commit must be the full id of the commit you reviewed")
    path, number = repo_path(config, job["pr"])
    found = github.gh("api", "--paginate", f"{path}/pulls/{number}/files?per_page=100", "--jq", ".[] | {filename, patch}")
    lines, comments = diff_lines([json.loads(x) for x in found.splitlines()]), []
    for c in data.get("comments", []):
        side = c.get("side", "RIGHT")
        for n in (c["line"], c.get("start_line", c["line"])):
            if (c["path"], side, n) not in lines:
                raise Stop(f"{c['path']}:{n} ({side}) is not in the diff: put it in the summary")
        out = dict(path=c["path"], line=c["line"], side=side, body=signed(c["body"], "reviewer"))
        if c.get("start_line", c["line"]) != c["line"]:
            out.update(start_line=c["start_line"], start_side=side)
        comments.append(out)
    payload = dict(commit_id=data["commit"], body=signed(data.get("body"), "reviewer"), comments=comments)
    if "draft" not in words:
        payload["event"] = event                 # without an event GitHub keeps the review pending
    return once(f"{job_id} review", lambda: send("POST", f"{path}/pulls/{number}/reviews", payload))


RESOLVE = "mutation($id:ID!){resolveReviewThread(input:{threadId:$id}){thread{id}}}"


def resolve(config, job_id, job, thread_id):
    pr = github.read_pr(config, job["pr"])
    t = next((t for t in pr["threads"] if t["id"] == thread_id), None)
    if job["side"] != "review" or not t or github.bot_role(t["comments"][0]["body"]) != "reviewer" \
            or t["comments"][0]["author"] != config["account"]:
        raise Stop("only the reviewer side may resolve, and only threads it opened on this PR")
    if DRY:
        print(f"GRAPHQL resolveReviewThread {thread_id}")
    else:
        github.graphql(RESOLVE, id=thread_id)
    return "resolved"


def reaction_targets(job):
    if job.get("comment"):
        yield "pulls" if job.get("thread") else "issues", job["comment"]
    for item in job.get("items", []):
        if item[0] in "ct":
            yield "issues" if item[0] == "c" else "pulls", int(item[1:])


def eyes(config, job, on):
    """The 👀 that shows that a comment was taken. Never stops the work."""
    path, _ = repo_path(config, job["pr"])
    for kind, number in reaction_targets(job):
        where = f"{path}/{kind}/comments/{number}/reactions"
        try:
            if on:
                send("POST", where, {"content": "eyes"})
            else:
                for r in json.loads(github.gh("api", f"{where}?content=eyes&per_page=100")):
                    if r["user"]["login"] == config["account"]:
                        send("DELETE", f"{where}/{r['id']}", {})
        except Stop as e:
            print(f"note: 👀 on {number}: {e}")


def push(config, job_id, job, approved=None, rewrite=False):
    if job["side"] != "author":
        raise Stop("only the author side may push")
    allow(config, job, approved, push=True)
    name = sessions.name_of(job["pr"], "author")
    tree, pr = sessions.worktree(name), github.read_pr(config, job["pr"])
    if pr["author"] != config["account"] or pr["state"] != "OPEN" or not pr["head_repo"]:
        raise Stop(f"{job['pr']} is not an open PR of {config['account']}")
    git = lambda *a, **k: sessions.run("git", *a, cwd=tree, **k)
    if git("status", "--porcelain").stdout.strip():
        raise Stop(f"{tree} has uncommitted files")
    base, head = (git("rev-parse", r).stdout.strip() for r in (sessions.base_ref(name), "HEAD"))
    repo = config["repos"][job["pr"].split("#")[0]]["github"]
    remote = "origin" if pr["head_repo"].lower() == repo.lower() else f"https://github.com/{pr['head_repo']}.git"
    ref = f"refs/heads/{pr['branch']}"
    there = git("ls-remote", remote, ref).stdout.split("\t")[0]
    if there != base:
        raise Stop(f"the branch moved: expected {base[:10]}, found {there[:10] or 'nothing'}. Not pushed; tell the user")
    if head == base:
        raise Stop("nothing to push")
    forward = git("merge-base", "--is-ancestor", base, head, check=False).returncode == 0
    if not forward and not rewrite:
        raise Stop("this rewrites history: use --rewrite if that is meant")
    command = ["push", f"--force-with-lease={ref}:{base}", remote, f"{head}:{ref}"]
    if DRY:
        print("git " + " ".join(command))
        return "not pushed"
    git(*command)
    git("update-ref", sessions.base_ref(name), head)
    return f"pushed {base[:10]}..{head[:10]} to {pr['branch']}"
