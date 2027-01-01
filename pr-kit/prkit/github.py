"""Reading GitHub through gh. Nothing here writes. Results are plain dicts, so tests can make them."""
import json
import subprocess

from .core import Stop

MARK = "🤖 **pr-kit**"   # starts the visible line under everything a session writes


def gh(*args, stdin=None):
    try:
        p = subprocess.run(["gh", *args], input=stdin, capture_output=True, text=True, timeout=60)
    except FileNotFoundError:
        raise Stop("gh is not installed or not in PATH") from None
    except subprocess.TimeoutExpired:
        raise Stop(f"gh {args[0]} did not answer in 60 seconds") from None
    if p.returncode:
        text = (p.stderr or p.stdout).strip().splitlines()
        raise Stop(f"gh {' '.join(args[:2])}: {text[-1] if text else 'failed'}")
    return p.stdout


def graphql(query, **variables):
    args = ["api", "graphql", "-f", f"query={query}"]
    for k, v in variables.items():
        args += ["-F" if isinstance(v, int) else "-f", f"{k}={v}"]
    return json.loads(gh(*args))["data"]


def mark(role):
    return f"{MARK} · {role}"


def bot_role(body):
    """'reviewer' or 'author' if a session wrote this text, else None. A quoted mark does not count."""
    for line in (body or "").splitlines():
        if line.startswith(MARK):
            return line[len(MARK):].strip(" ·") or "unknown"
    return None


LIST = """query($owner:String!,$name:String!){repository(owner:$owner,name:$name){
 pullRequests(states:OPEN,first:100,orderBy:{field:UPDATED_AT,direction:DESC}){nodes{number updatedAt author{login}}}}}"""

COMMENT = "databaseId author{login __typename} authorAssociation body createdAt updatedAt url"
DETAIL = """query($owner:String!,$name:String!,$number:Int!){repository(owner:$owner,name:$name){pullRequest(number:$number){
 number title body url state isDraft author{login} headRefOid headRefName headRepository{nameWithOwner} baseRefName baseRefOid updatedAt reviewDecision
 comments(last:100){nodes{%s}}
 reviews(last:100){nodes{databaseId author{login __typename} authorAssociation body state submittedAt url commit{oid}}}
 reviewThreads(last:100){nodes{id isResolved isOutdated path line comments(first:100){nodes{%s}}}}
 commits(last:1){nodes{commit{oid statusCheckRollup{state}}}}}}}""" % (COMMENT, COMMENT)


def login(node):
    return (node.get("author") or {}).get("login") or "ghost"


def is_app(node):
    return (node.get("author") or {}).get("__typename") == "Bot"


def is_member(node):
    """Has a role in the repository. On a public one everybody can comment."""
    return node.get("authorAssociation") in ("OWNER", "MEMBER", "COLLABORATOR")


def plain_comment(c):
    return dict(id=c["databaseId"], author=login(c), app=is_app(c), member=is_member(c), body=c["body"] or "", created=c["createdAt"],
                updated=c["updatedAt"], url=c["url"])


def plain(repo, d):
    """The GraphQL answer for one PR as the dict that the tick functions take."""
    commit = (d["commits"]["nodes"] or [{"commit": {}}])[-1]["commit"]
    return dict(
        repo=repo, number=d["number"], key=f"{repo}#{d['number']}", title=d["title"], body=d["body"] or "",
        url=d["url"], state=d["state"], draft=d["isDraft"], author=login(d), head=d["headRefOid"],
        branch=d["headRefName"], head_repo=(d["headRepository"] or {}).get("nameWithOwner"), base=d["baseRefName"], base_oid=d["baseRefOid"], updated=d["updatedAt"],
        decision=d["reviewDecision"], checks=(commit.get("statusCheckRollup") or {}).get("state"),
        comments=[plain_comment(c) for c in d["comments"]["nodes"]],
        reviews=[dict(id=r["databaseId"], author=login(r), app=is_app(r), member=is_member(r), body=r["body"] or "", state=r["state"],
                      created=r["submittedAt"], url=r["url"], commit=(r["commit"] or {}).get("oid"))
                 for r in d["reviews"]["nodes"]],
        threads=[dict(id=t["id"], resolved=t["isResolved"], outdated=t["isOutdated"], path=t["path"], line=t["line"],
                      comments=[plain_comment(c) for c in t["comments"]["nodes"]])
                 for t in d["reviewThreads"]["nodes"]])


def owner_name(config, repo):
    if repo not in config["repos"]:
        raise Stop(f"unknown repository {repo!r}: add it to config.json")
    return config["repos"][repo]["github"].split("/")


def list_open(config, repo):
    owner, name = owner_name(config, repo)
    found = graphql(LIST, owner=owner, name=name)["repository"]
    return {f"{repo}#{n['number']}": dict(updated=n["updatedAt"], author=login(n)) for n in found["pullRequests"]["nodes"]}


def read_pr(config, key):
    repo, number = key.split("#")
    owner, name = owner_name(config, repo)
    return plain(repo, graphql(DETAIL, owner=owner, name=name, number=int(number))["repository"]["pullRequest"])
