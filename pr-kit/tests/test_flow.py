"""Whole commands against a fake gh and claude in PATH and a real local git remote. No network."""
import io
import json
import os
import subprocess
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from prkit import core, github, jobs, post, sessions
from tests.test_review import stamp

FAKE_GH = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
a, w = sys.argv[1:], Path(os.environ["WORLD"])
d = json.loads((w / "gh.json").read_text())
if d.get("fail"): sys.exit("HTTP 502 simulated")
def out(x): print(json.dumps(x)); sys.exit()
if a[:2] == ["api", "graphql"]:
    q = " ".join(a)
    if "mutation" in q:
        (w / "writes").open("a").write("GRAPHQL\\n"); out({"data": {}})
    if "pullRequests(" in q:
        out({"data": {"repository": {"pullRequests": {"nodes": [
            {k: p[k] for k in ("number", "updatedAt", "author")} for p in d["prs"] if p["state"] == "OPEN"]}}}})
    n = int(next(x for x in a if x.startswith("number=")).split("=")[1])
    out({"data": {"repository": {"pullRequest": next(p for p in d["prs"] if p["number"] == n)}}})
if "-X" in a:
    if d.get("refuse"): sys.exit("HTTP 422 simulated")
    (w / "writes").open("a").write(json.dumps([a[a.index("-X") + 1], a[a.index("-X") + 2], json.load(sys.stdin)]) + "\\n")
    out({"html_url": "https://x/new"})
if "/files" in " ".join(a): [print(json.dumps(f)) for f in d["files"]]; sys.exit()
if "/reactions" in " ".join(a): out([])
if "/pulls/comments/" in a[1]: out(d["comment"])
sys.exit("fake gh: " + " ".join(a))
'''
FAKE_CLAUDE = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
a, w = sys.argv[1:], Path(os.environ["WORLD"])
if a[0] == "agents": print((w / "sessions.json").read_text()); sys.exit()
(w / "claude").open("a").write(json.dumps(a) + "\\n")
if "--bg" in a: print("backgrounded · 0000fake")
'''


def git(*a, cwd):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


class Flow(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.w = Path(folder.name)
        (self.w / "bin").mkdir()
        for name, text in (("gh", FAKE_GH), ("claude", FAKE_CLAUDE)):
            (self.w / "bin" / name).write_text(text)
            (self.w / "bin" / name).chmod(0o755)
        patch = mock.patch.dict(os.environ, WORLD=str(self.w), PR_KIT_HOME=str(self.w / "state"),
                                PATH=f"{self.w / 'bin'}:{os.environ['PATH']}")
        patch.start()
        self.addCleanup(patch.stop)
        self.addCleanup(setattr, post, "DRY", False)
        git("init", "-q", "--bare", "remote", cwd=self.w)
        git("clone", "-q", "remote", "clone", cwd=self.w)
        self.head = self.commit("one", "refs/heads/topic")
        self.config = {**core.DEFAULTS, "account": "me", "max_sessions": 1,
                       "repos": {"app": {"github": "me/app", "path": str(self.w / "clone")}}}
        self.set(sessions=[])

    def commit(self, text, *refs):
        c = self.w / "clone"
        (c / "f").write_text(text)
        git("add", "f", cwd=c)
        git("commit", "-qm", text, cwd=c)
        git("push", "-qf", "origin", *(f"HEAD:{r}" for r in (*refs, "refs/pull/3/head", "refs/pull/4/head")), cwd=c)
        return git("rev-parse", "HEAD", cwd=c)

    def pr(self, number=3, author="ann", comments=(), state="OPEN"):
        at = stamp(time.time() - 60)
        nodes = [dict(databaseId=i, author={"login": who, "__typename": "User"}, body=body, authorAssociation="NONE" if who == "eve" else "MEMBER", createdAt=at, updatedAt=at,
                      url=f"https://x/{i}") for i, who, body in comments]
        return dict(number=number, title="t", body="b", url="https://x/pr", state=state, isDraft=False,
                    author={"login": author}, headRefOid=self.head, headRefName="topic", baseRefName="main",
                    headRepository={"nameWithOwner": "me/app"}, baseRefOid=self.head, updatedAt=at, reviewDecision=None,
                    comments={"nodes": nodes}, reviews={"nodes": []}, reviewThreads={"nodes": []},
                    commits={"nodes": [{"commit": {"oid": self.head, "statusCheckRollup": None}}]})

    def set(self, sessions=None, **gh):
        if gh:
            (self.w / "gh.json").write_text(json.dumps(gh))
        if sessions is not None:
            (self.w / "sessions.json").write_text(json.dumps(sessions))

    def log(self, name):
        path = self.w / name
        return [json.loads(x) for x in path.read_text().splitlines()] if path.exists() else []

    def session(self, name="app3-review", **change):
        return {**dict(id="0000fake", sessionId="0000fake-0", name=name, kind="background", state="done", startedAt=1), **change}

    def names(self, side="review"):
        return [x.split()[0] for x in jobs.tick(side, self.config)]

    def begin(self, comments=((1, "me", "/r"),), job="r-1"):
        self.set(prs=[self.pr(comments=comments)])
        jobs.tick("review", self.config)
        return jobs.start("review", job, self.config)

    # ticks
    def test_idle_writes_nothing(self):
        self.set(prs=[self.pr()])
        self.assertEqual([self.names(), self.names()], [["IDLE"], ["IDLE"]])
        self.assertEqual(self.log("writes"), [])

    def test_failure_is_told_once(self):
        self.set(prs=[], fail=True)
        self.assertEqual([self.names() for _ in range(3)], [["TICK_FAILED"], [], []])
        self.set(prs=[])
        self.assertEqual(self.names(), ["IDLE"])
        self.set(prs=[], fail=True)
        self.assertEqual(self.names(), ["TICK_FAILED"])

    # sessions
    def test_new_session(self):
        self.assertEqual(self.begin(), "STARTED app3-review")
        args = self.log("claude")[0]
        self.assertEqual(args[args.index("--name") + 1], "app3-review")
        self.assertEqual(args[args.index("--permission-mode") + 1], "auto")
        self.assertIn("gh pr merge", " ".join(args))
        self.assertNotIn("skip-permissions", " ".join(args))
        self.assertIn("review-session.md", args[-1])
        self.assertEqual(self.names(), ["IDLE"])
        with self.assertRaisesRegex(core.Stop, "already running"):
            jobs.start("review", "r-1", self.config)

    def test_live_session_gets_a_message(self):
        self.set(sessions=[self.session(pid=1, status="idle")])
        self.assertTrue(self.begin().startswith("SEND to=app3-review message="))
        self.assertEqual(self.log("claude"), [])

    def test_stopped_session_is_resumed_without_flags(self):
        self.set(sessions=[self.session()])
        self.assertEqual(self.begin(), "RESUMED app3-review")
        args = self.log("claude")[0]
        self.assertEqual(args[:3], ["--resume", "0000fake-0", "--bg"])
        self.assertEqual(len(args), 4)

    def test_queue(self):
        self.begin()
        self.set(sessions=[self.session(pid=1, status="busy", state="working")],
                 prs=[self.pr(comments=[(1, "me", "/r")]), self.pr(4, comments=[(2, "me", "/r")])])
        self.assertEqual(self.names(), ["REVIEW"])
        self.assertTrue(jobs.start("review", "r-2", self.config).startswith("QUEUED"))
        self.assertEqual(self.names(), ["IDLE"])
        jobs.end("r-1", "done", "", self.config)
        self.assertEqual(self.names(), ["SLOT"])
        self.assertEqual(jobs.start("review", "r-2", self.config), "STARTED app4-review")

    def test_blocked_once(self):
        self.begin()
        self.set(sessions=[self.session(pid=1, status="waiting", state="blocked", waitingFor="permission prompt")])
        self.assertEqual([self.names(), self.names()], [["BLOCKED"], ["IDLE"]])

    def test_dead_session_comes_back(self):
        self.begin()
        self.set(sessions=[self.session(state="stopped")])
        self.assertEqual(self.names(), ["IDLE"])
        late = time.time() + 400
        self.assertTrue(jobs.tick("review", self.config, late)[0].startswith("STALE app#3 job=r-1"))
        self.assertEqual(jobs.tick("review", self.config, late + 60), ["IDLE review"])
        self.assertEqual(jobs.again("review", "r-1", self.config), "RESUMED app3-review")
        self.assertIn("already done", self.log("claude")[-1][-1])

    def test_parked_job_is_no_notice_and_comes_back(self):
        self.begin()
        jobs.end("r-1", "parked", "waits for a device", self.config)
        self.assertEqual(jobs.wanted_notices("review", self.config, [], [], False), {})
        self.assertEqual(self.names(), ["IDLE"])
        self.assertTrue(jobs.tick("review", self.config, time.time() + 86500)[0].startswith("STALE"))
        self.assertEqual(jobs.again("review", "r-1", self.config), "STARTED app3-review")

    def test_long_running_job_comes_back(self):
        self.begin()
        self.set(sessions=[self.session(pid=1, status="busy", state="working")])
        self.assertEqual(jobs.tick("review", self.config, time.time() + 1800), ["IDLE review"])
        self.assertTrue(jobs.tick("review", self.config, time.time() + 3700)[0].startswith("STALE"))

    def test_help_and_bad(self):
        self.begin([(1, "me", "/r help")])
        self.begin([(1, "me", "/r help"), (2, "me", "/r fast")], "r-2")
        texts = [x[2]["body"] for x in self.log("writes")]
        self.assertTrue(texts[0].startswith("**Reviewer commands**"))
        self.assertIn("unknown: `fast`", texts[1])

    def test_closed_keeps_unsaved_work(self):
        self.begin()
        jobs.end("r-1", "done", "", self.config)
        tree = sessions.worktree("app3-review")
        (tree / "new").write_text("x")
        self.set(prs=[self.pr(state="MERGED")])
        self.assertEqual(self.names(), ["CLOSED"])
        self.assertIn("unsaved", jobs.start("review", "close-app#3", self.config))
        self.assertTrue(tree.exists())
        (tree / "new").unlink()
        self.assertIn("worktree removed", sessions.clean_up(self.config, "app#3", "review"))
        self.assertFalse(tree.exists())

    # writing
    def running(self, side="review", kind="review", words=()):
        return dict(pr="app#3", side=side, kind=kind, state="running", at=1, options=dict(words=list(words)))

    def test_mark_empty_and_foreign(self):
        self.set(prs=[self.pr()], comment={"id": 5, "pull_request_url": "https://x/pulls/9"})
        for body in ("", "  \n"):
            with self.assertRaisesRegex(core.Stop, "empty"):
                post.comment(self.config, "j", self.running(), body)
        with self.assertRaisesRegex(core.Stop, "not on"):
            post.reply(self.config, "j", self.running(), 5, "x")
        post.comment(self.config, "j", self.running(), "hello")
        self.assertEqual(github.bot_role(self.log("writes")[0][2]["body"]), "reviewer")
        with self.assertRaisesRegex(core.Stop, "already posted"):
            post.comment(self.config, "j", self.running(), "hello")

    def test_reply_goes_to_the_first_comment(self):
        self.set(prs=[], comment={"id": 5, "in_reply_to_id": 4, "pull_request_url": "https://x/pulls/3"})
        post.reply(self.config, "j", self.running(), 5, "x")
        self.assertTrue(self.log("writes")[0][1].endswith("/pulls/3/comments/4/replies"))

    def test_refused_may_be_repeated_but_unclear_may_not(self):
        self.set(prs=[], refuse=True)
        for _ in range(2):
            with self.assertRaisesRegex(core.Stop, "422"):
                post.comment(self.config, "j", self.running(), "x")
        self.set(prs=[], fail=True)
        with self.assertRaisesRegex(core.Stop, "502"):
            post.comment(self.config, "j", self.running(), "x")
        with self.assertRaisesRegex(core.Stop, "already posted or tried"):
            post.comment(self.config, "j", self.running(), "x")

    def test_review(self):
        self.set(prs=[self.pr()], files=[{"filename": "f", "patch": "@@ -1,2 +1,2 @@\n a\n-b\n+c"}])
        data = dict(commit="a" * 40, body="sum", comments=[dict(path="f", line=2, body="☕ x")])
        with self.assertRaisesRegex(core.Stop, "not in the diff"):
            post.review(self.config, "j", self.running(), {**data, "comments": [dict(path="f", line=3, body="x")]})
        with self.assertRaisesRegex(core.Stop, "only /r auto"):
            post.review(self.config, "j", self.running(), {**data, "event": "APPROVE"})
        with self.assertRaisesRegex(core.Stop, "must not approve"):
            post.review(self.config, "j", self.running(words=["auto"]),
                        {**data, "event": "APPROVE", "comments": [dict(path="f", line=2, body="🙋 x")]})
        post.review(self.config, "a", self.running(), data)
        post.review(self.config, "b", self.running(words=["draft"]), data)
        first, second = (x[2] for x in self.log("writes"))
        self.assertEqual(first["event"], "COMMENT")
        self.assertNotIn("event", second)
        self.assertEqual(github.bot_role(first["comments"][0]["body"]), "reviewer")

    def test_dry_run(self):
        self.set(prs=[self.pr()])
        post.DRY = True
        out = io.StringIO()
        with redirect_stdout(out):
            post.comment(self.config, "j", self.running(), "hello")
        self.assertIn("repos/me/app/issues/3/comments", out.getvalue())
        self.assertIn(github.MARK, out.getvalue())
        self.assertEqual((self.log("writes"), core.read_table("posts")), ([], {}))

    # the author side
    def author_tree(self, comments=()):
        self.set(prs=[self.pr(author="me", comments=comments)])
        tree, _ = sessions.prepare(self.config, "app#3", "app3-author", self.head)
        (tree / "f").write_text("fixed")
        git("commit", "-qam", "fix", cwd=tree)
        return tree

    def test_human_mode_needs_approval(self):
        self.author_tree()
        job = self.running("author", "feedback")
        for write in (lambda: post.push(self.config, "j", job), lambda: post.comment(self.config, "j", job, "x")):
            with self.assertRaisesRegex(core.Stop, "human mode"):
                write()
        post.comment(self.config, "k", self.running("author", "ask"), "answer")
        with self.assertRaisesRegex(core.Stop, "human mode"):
            post.push(self.config, "k", self.running("author", "order"))
        self.assertIn("pushed", post.push(self.config, "j", job, approved="go"))

    def test_auto_mode_pushes(self):
        tree = self.author_tree([(1, "me", "/a auto")])
        self.assertIn("pushed", post.push(self.config, "j", self.running("author", "feedback")))
        self.assertEqual(git("rev-parse", "topic", cwd=self.w / "remote"), git("rev-parse", "HEAD", cwd=tree))

    def test_moved_branch_is_not_overwritten(self):
        self.author_tree([(1, "me", "/a auto")])
        other = self.commit("other", "refs/heads/topic")
        with self.assertRaisesRegex(core.Stop, "moved"):
            post.push(self.config, "j", self.running("author", "feedback"), rewrite=True)
        self.assertEqual(git("rev-parse", "topic", cwd=self.w / "remote"), other)

    def test_rewrite_must_be_asked_for(self):
        tree = self.author_tree([(1, "me", "/a auto")])
        git("commit", "-q", "--amend", "-m", "new root", cwd=tree)
        git("update-ref", sessions.base_ref("app3-author"), self.head, cwd=tree)
        tip = git("commit-tree", "HEAD^{tree}", "-m", "alone", cwd=tree)
        git("checkout", "-q", "--detach", tip, cwd=tree)
        job = self.running("author", "feedback")
        with self.assertRaisesRegex(core.Stop, "rewrites history"):
            post.push(self.config, "j", job)
        self.assertIn("pushed", post.push(self.config, "j", job, rewrite=True))

    def test_what_each_side_may_do_without_a_question(self):
        for side, may, may_not in (("author", {"push", "reply", "comment"}, {"review", "resolve", "record"}),
                                   ("review", {"review", "reply", "comment", "resolve", "record"}, {"push"})):
            rules = " ".join(sessions.allow("app3-" + side, side))
            for w in may:
                self.assertIn(f" {w} *)", rules)
            for w in may_not:
                self.assertNotIn(f" {w} *)", rules)
            self.assertNotIn(" edit *)", rules)

    def test_work_on_top_of_an_unchanged_pr_is_no_surprise(self):
        sessions.prepare(self.config, "app#3", "app3-author", self.head)
        tree = sessions.worktree("app3-author")
        (tree / "f").write_text("fixed")
        git("commit", "-qam", "fix", cwd=tree)
        mine = git("rev-parse", "HEAD", cwd=tree)
        self.assertIsNone(sessions.prepare(self.config, "app#3", "app3-author", self.head)[1])
        self.assertEqual(git("rev-parse", "HEAD", cwd=tree), mine)

    def test_new_head_does_not_touch_unfinished_work(self):
        tree = self.author_tree()
        self.head = self.commit("two", "refs/heads/topic")
        _, note = sessions.prepare(self.config, "app#3", "app3-author", self.head)
        self.assertIn("unfinished", note)
        self.assertEqual((tree / "f").read_text(), "fixed")

    # notices
    def test_notices_open_and_close(self):
        tool = self.w / "bin" / "notice"
        tool.write_text('#!/usr/bin/env python3\nimport json,os,sys\nopen(os.environ["WORLD"]+"/notices","a").write(json.dumps(sys.argv[1:])+"\\n")\n')
        tool.chmod(0o755)
        self.config["notices_command"] = [str(tool)]
        self.begin()
        jobs.end("r-1", "waiting", "pick a or b", self.config)
        self.names(), self.names()
        jobs.end("r-1", "done", "", self.config)
        self.names()
        self.assertEqual([x[0] for x in self.log("notices")], ["add", "done"])
        self.config["notices_command"] = ["/missing"]
        jobs_table = core.read_table("jobs")
        self.assertEqual(jobs_table["r-1"]["state"], "done")
        with redirect_stderr(io.StringIO()):
            self.assertEqual(self.names(), ["IDLE"])


if __name__ == "__main__":
    unittest.main()
