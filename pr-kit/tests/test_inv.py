"""The catalog, with a fake gh in PATH. The numbers are those of the checks in the specification."""
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from prkit import audit, catalog, core, draw
from tests.test_flow import git

INV = Path(__file__).resolve().parent.parent / "inv"
SHA = "a" * 40
FAKE_GH = '''#!/usr/bin/env python3
import json, os, sys
from pathlib import Path
w = json.loads((Path(os.environ["WORLD"]) / "gh.json").read_text())
p = sys.argv[2].split("?")[0]
if p == "graphql": p = "graphql/" + next(x for x in sys.argv if x.startswith("number=")).split("=")[1]
if p not in w: sys.exit("gh: HTTP 404 " + p)
print(json.dumps(w[p]))
'''
DOMAINS = {"domains": {"lending": {"code": "LEND", "title": "Lending"}, "shelf": {"code": "SHELF"}}}


def item(key="copy-lent-to-one-reader", statement="A copy of a book is lent to at most one reader at a time.", **more):
    return {"key": key, "statement": statement, "domain": "lending", "impact": "wrong-data", "recovery": "manual", "detection": "silent",
            "impact_why": "Two readers wait for the same book.", "broken_by": "A step between looking up a copy and marking it.",
            "evidence": ["lending/loan.py lend_copy()"], "check": "Send two loans at once.", **more}


def url(n, review=None):
    return f"https://github.com/me/app/pull/{n}" + (f"#pullrequestreview-{review}" if review else "")


class Inv(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.w = Path(folder.name)
        (self.w / "bin").mkdir()
        (self.w / "bin/gh").write_text(FAKE_GH)
        (self.w / "bin/gh").chmod(0o755)
        patch = mock.patch.dict(os.environ, WORLD=str(self.w), PR_KIT_HOME=str(self.w / "state"), PATH=f"{self.w / 'bin'}:{os.environ['PATH']}")
        patch.start()
        self.addCleanup(patch.stop)
        git("init", "-q", "--bare", "-b", "main", "remote", cwd=self.w)
        git("clone", "-q", "remote", "clone", cwd=self.w)
        clone = self.w / "clone"
        (clone / "lending").mkdir()
        (clone / "lending/loan.py").write_text("def lend_copy(): pass\n")
        git("add", ".", cwd=clone)
        git("commit", "-qm", "x", cwd=clone)
        git("push", "-q", "origin", "HEAD:refs/heads/main", cwd=clone)
        self.config = {**core.DEFAULTS, "account": "me", "repos": {"app": {"github": "me/app", "path": str(clone)}}}
        (self.w / "state/inv").mkdir(parents=True)
        (self.w / "state/config.json").write_text(json.dumps(self.config))
        self.domains(DOMAINS)
        self.gh = {"repos/me/app": {"default_branch": "main"}, "repos/me/app/pulls": []}
        self.pr(1)

    def domains(self, d):
        (catalog.folder() / "domains.json").write_text(json.dumps(d))

    def pr(self, n, author="you", reviews=((10, "COMMENTED"),), merged=None, base="main", state=None, body="text"):
        at = "2030-01-05T02:10:00Z"
        self.gh[f"repos/me/app/pulls/{n}"] = {
            "user": {"login": author}, "created_at": at, "merged_at": merged, "closed_at": merged, "state": state or ("closed" if merged else "open"),
            "base": {"ref": base, "repo": {"default_branch": "main"}}, "title": "T", "html_url": url(n)}
        for r, s in reviews:
            self.gh[f"repos/me/app/pulls/{n}/reviews/{n * 10 + r - 10}"] = {
                "state": s, "submitted_at": None if s == "PENDING" else at, "commit_id": SHA}
        (self.w / "gh.json").write_text(json.dumps(self.gh))

    def data(self, n=1, **more):
        return {"pr": f"app#{n}", "head": SHA, "url": url(n, n * 10), **more}

    def put(self, n=1, **more):
        return catalog.record(self.config, self.data(n, **more))

    def refuse(self, *words, n=1, **more):
        before = self.raw()
        with self.assertRaises(core.Stop) as e:
            self.put(n, **more)
        for w in words:
            self.assertIn(w, str(e.exception))
        self.assertEqual(before, self.raw())
        return str(e.exception)

    def raw(self):
        f = catalog.folder() / "catalog.jsonl"
        return f.read_bytes() if f.exists() else None

    def items(self):
        return {i["id"]: i for i in catalog.read_catalog()[0]}

    def run_inv(self, *args, stdin=""):
        return subprocess.run([sys.executable, INV, *args], input=stdin, capture_output=True, text=True)

    def test_1_same_file_twice(self):
        data = dict(new=[item()])
        self.put(**data)
        data.update(changed=[dict(id="INV-LEND-0001", change="scope", to="A copy of a book is lent to one reader only.", why="w")],
                    checked=[dict(id="INV-LEND-0001", result="holds")])
        self.put(**data)
        before, stat = self.raw(), (catalog.folder() / "catalog.jsonl").stat().st_mtime_ns
        self.put(**data)
        self.assertEqual((before, stat), (self.raw(), (catalog.folder() / "catalog.jsonl").stat().st_mtime_ns))

    def test_2_two_records_at_once(self):
        for turn in range(3):
            for f in catalog.folder().glob("catalog*"):
                f.unlink()
            different = [item(), item("shelf-count-matches-copies", "Shelf counts equal the copies on them.", impact="slow", broken_by="Rounding.")]
            alike = [item(), item("copy-has-one-reader", "A copy of a book has at most one reader at a time.")]
            for pair, good in ((different, 2), (alike, 1)):
                for f in catalog.folder().glob("catalog*"):
                    f.unlink()
                files = []
                for n, x in enumerate(pair):
                    files.append(self.w / f"{n}.json")
                    files[-1].write_text(json.dumps(self.data(new=[x])))
                runs = [subprocess.Popen([sys.executable, INV, "record", f], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for f in files]
                texts = [p.communicate()[1] for p in runs]
                self.assertEqual(sum(p.returncode == 0 for p in runs), good, texts)
                self.assertEqual(len(self.items()), good)
                if good == 1:
                    self.assertIn("near must say how it differs from INV-LEND-0001", "".join(texts))

    def test_3_all_reasons_at_once(self):
        bad = item()
        del bad["check"]
        other = item("copy-has-one-reader", "A copy of a book has at most one reader at a time.", domain="moon")
        text = self.refuse("check is missing", "changed INV-LEND-0099: why", "no item 'INV-LEND-0099'", "unknown domain 'moon'", "near must say", new=[bad, other],
                           changed=[dict(id="INV-LEND-0099", change="clarify", to="Fine text.")])
        self.assertIn("PR number", self.refuse("PR number", new=[item(statement="Since PR 12 loans are fine.")]))
        for statement, what in (("Loans of #12 hold.", "PR number"), ("Fixed since 3fa91c2 for all.", "commit id"), ("See loan.py:12 for it.", "line number"),
                                ("In this PR loans hold.", "this PR"), ("이 PR에서 대출은 맞다.", "this PR"), ("지금 대출은 맞다.", "now"),
                                ("One holds. Two holds.", "one sentence"), ("", "missing")):
            self.refuse(what, new=[item(statement=statement)])
        for field, value in (("domain", "moon"), ("impact", "bad"), ("recovery", "luck"), ("status", "ok"), ("also", "shelf"), ("extra", 1),
                             ("violations", [{"state": "open"}]), ("depends_on", [{"key": "nothing-there", "why": "w"}])):
            self.refuse(new=[item(**{field: value})])

    def test_statements_that_are_fine(self):
        for text in ("책 한 권은 한 번에 한 사람에게만 대출된다.", "A reader, e.g. an interrupt, sees the whole value or none of it.",
                     "Version 1.2 clients can read what newer ones wrote.", "Every feedback is added to defaced pages of the facade."):
            self.assertEqual(catalog.check_statement(text, "x"), [])

    def test_4_only_posted_reviews(self):
        self.pr(2, reviews=((10, "PENDING"),))
        self.refuse("pending", n=2, new=[item()])
        self.refuse("address of the posted review", new=[item()], url=url(1))
        self.refuse("HTTP 404", new=[item()], url=url(1, 999))
        self.refuse("url must be a review", new=[item()], url=url(3, 10))
        self.refuse("the review is about", new=[item()], head="b" * 40)
        self.pr(3, author="me")
        self.assertIn("INV-LEND-0001 new", self.put(3, new=[item()], url=url(3))[0])

    def test_answer_after_a_second_look(self):
        """The fix was confirmed in a thread, without a new review."""
        self.put(new=[item(violations=[{"pr": "app#1", "state": "in-pr", "what": "w"}])])
        page = lambda: (catalog.folder() / "pages/index.html").read_text()
        self.run_inv("draw")
        self.assertIn("no known violation in the default branch, broken in app#1", page())
        self.pr(1, reviews=((10, "COMMENTED"), (15, "COMMENTED")))
        answer = lambda who="me", role="reviewer", review=15: self.gh.update({"repos/me/app/pulls/comments/77": {
            "user": {"login": who}, "body": f"Confirmed.\n\n🤖 **pr-kit** · {role}", "pull_request_review_id": review}}) or self.pr(1, reviews=())
        again = dict(url=url(1) + "#discussion_r77", checked=[dict(id="INV-LEND-0001", result="holds")])
        for wrong in (dict(who="eve"), dict(role="author")):
            answer(**wrong)
            self.refuse("not one of the reviewer side", **again)
        answer(review=999)
        self.refuse("HTTP 404", **again)
        answer()
        self.refuse("the review is about", **again, head="b" * 40)
        self.put(**again)
        self.assertEqual(self.items()["INV-LEND-0001"]["violations"], [])
        before = self.raw()
        self.put(**again)
        self.assertEqual(before, self.raw())
        self.run_inv("draw")
        self.assertNotIn("broken in", page())

    def test_5_four_new_items(self):
        four = [item(f"thing-number-{w}", f"{w.title()} {w}ly stays {w}.", broken_by=w, check=w) for w in ("red", "green", "blue", "pink")]
        near = {f"thing-number-{w}": "another colour" for w in ("red", "green", "blue", "pink")}
        four = [{**f, "near": near} for f in four]
        self.refuse("more_why", new=four)
        self.assertEqual(len(self.put(new=four, more_why="a new subsystem")), 4)

    def test_6_weaken_is_only_proposed(self):
        self.put(new=[item()])
        self.put(changed=[dict(id="INV-LEND-0001", change="weaken", to="Loans are mostly fine.", why="w")])
        i = self.items()["INV-LEND-0001"]
        self.assertEqual((i["statement"], i["proposals"][0]["change"]), (item()["statement"], "weaken"))
        self.pr(1, reviews=((10, "COMMENTED"), (15, "COMMENTED")))
        self.put(url=url(1, 15), changed=[dict(id="INV-LEND-0001", change="scope", to="Loans are fine.", why="w")])
        self.assertEqual([p["change"] for p in self.items()["INV-LEND-0001"]["proposals"]], ["scope"])

    def test_7_killed_while_writing(self):
        self.put(new=[item()])
        code = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom prkit import catalog\nd = catalog.load_domains()\nn = 0\nprint('go', flush=True)\n"
                "while 1:\n n += 1\n with catalog.edit_catalog(d) as (items, r): items[0]['check'] = str(n) * 2000\n")
        for turn in range(20):
            p = subprocess.Popen([sys.executable, "-c", code, str(INV.parent)], stdout=subprocess.PIPE)
            p.stdout.readline()
            time.sleep(0.01 + turn * 0.003)
            p.send_signal(signal.SIGKILL)
            p.communicate()
            self.assertEqual(list(self.items()), ["INV-LEND-0001"])
        self.put(checked=[dict(id="INV-LEND-0001", result="holds")])
        self.assertEqual(list(catalog.folder().glob(".new-*")), [])

    DIFF = ("diff --git a/lending/other.py b/lending/other.py\n--- a/lending/other.py\n+++ b/lending/other.py\n"
            "@@ -1,2 +1,2 @@ def other():\n context_name\n-    old_call()\n+    lend_copy()\n")

    def test_8_for(self):
        self.put(new=[item(violations=[{"pr": "app#1", "state": "in-pr", "what": "SECRET"}])])
        empty = self.run_inv("for", "-")
        self.assertEqual((empty.returncode, "empty" in empty.stderr), (1, True))
        by_name = self.run_inv("for", "-", stdin=self.DIFF)
        self.assertEqual(by_name.stdout, "INV-LEND-0001 Critical " + item()["statement"] + " [lend_copy]\n")
        self.assertNotIn("SECRET", by_name.stdout)
        by_file = self.DIFF.replace("other.py", "loan.py").replace("lend_copy", "nothing_known")
        self.assertIn("[loan.py]", self.run_inv("for", "-", stdin=by_file).stdout)
        tests = self.DIFF.replace("lending/other.py", "tests/test_loan.py")
        self.assertIn("nothing", self.run_inv("for", "-", stdin=tests).stdout)
        self.assertIn("nothing", self.run_inv("for", "-", stdin=self.DIFF.replace("lend_copy", "--- a/loan.py")).stdout)

    def test_9_links_and_old_addresses(self):
        self.put(new=[item(also=["shelf"]), item("shelf-count-matches-copies", "Shelf counts equal the copies on them.", domain="shelf", impact="slow", broken_by="Rounding.",
                                                 depends_on=[{"key": "copy-lent-to-one-reader", "why": "<b>first</b>"}])])
        say = lambda approved=None, **d: catalog.edit(self.config, d, "2030-02-01T00:00:00Z", approved)
        say(id="INV-LEND-0001", do="propose", change="merge", to="INV-SHELF-0001", why="same")
        with self.assertRaisesRegex(core.Stop, "user decides"):
            say(id="INV-LEND-0001", do="accept", change="merge")
        say("yes merge", id="INV-LEND-0001", do="accept", change="merge")
        self.assertEqual(catalog.read_catalog()[1], {"INV-LEND-0001": "INV-SHELF-0001"})
        self.assertEqual(self.items()["INV-SHELF-0001"]["depends_on"], [])
        out = self.run_inv("draw")
        self.assertEqual((out.returncode, out.stderr), (0, ""))
        self.assertIn("url=INV-SHELF-0001.html", (catalog.folder() / "pages/INV-LEND-0001.html").read_text())
        self.assertEqual(json.loads(self.run_inv("show", "INV-LEND-0001").stdout)["id"], "INV-SHELF-0001")
        (catalog.folder() / "pages/index.html").write_text('<a href="INV-X-1.html">')
        self.assertIn("index.html: INV-X-1.html", draw.broken_links())
        self.put(new=[item("fine-is-counted-in-cents", "Money is an integer.", near={"INV-SHELF-0001": "units"})])
        self.assertIn("INV-LEND-0002", self.items())         # the merged number is not used again

    def test_look_of_clean_figures(self):
        """With the skill its files come beside the pages. Without it, or with half of it, the pages need nothing."""
        self.put(new=[item()])
        assets, pages = self.w / ".claude/skills/clean-figures/assets", catalog.folder() / "pages"
        names = (*draw.STYLES, draw.LICENCE)

        def drawn():
            out = self.run_inv("draw")
            self.assertEqual((out.returncode, out.stderr), (0, ""))
            return [(pages / f).read_text() for f in ("index.html", "INV-LEND-0001.html")]
        with mock.patch.dict(os.environ, HOME=str(self.w)):
            for text in drawn():
                self.assertNotIn("stylesheet", text)
            assets.mkdir(parents=True)
            for name in names:
                (assets / name).write_text(f"/* {name} */")
            for text in drawn():
                self.assertIn('data-theme="catppuccin-latte"', text)
                self.assertEqual([n for n in draw.STYLES if f'href="{n}"' in text], list(draw.STYLES))
            self.assertEqual([(pages / n).read_text() for n in names], [f"/* {n} */" for n in names])
            (assets / draw.STYLES[0]).unlink()
            for text in drawn():
                self.assertNotIn("stylesheet", text)
            self.assertFalse([n for n in names if (pages / n).exists()])

    def test_11_tidy_repeats_until_done(self):
        self.put(new=[item()])
        self.pr(1, merged="2030-01-06T00:00:00Z", base="release")
        now = audit.seconds("2030-01-07T00:00:00Z")
        first = audit.tidy(self.config, now)
        self.assertEqual(first, ["MERGED app#1 into=release (NOT the default branch) items=INV-LEND-0001", "NEW INV-LEND-0001 similar=none"])
        self.assertEqual(audit.tidy(self.config, now), first)
        (catalog.folder() / "copies").mkdir()
        (catalog.folder() / "copies/catalog-2029-12-01.jsonl").write_text("")
        audit.done(now)
        self.assertEqual([p.name for p in (catalog.folder() / "copies").iterdir()], ["catalog-2030-01-07.jsonl"])
        self.assertEqual(audit.tidy(self.config, now), ["IDLE inv"])

    def test_tidy_finds_what_is_off(self):
        self.put(new=[item(evidence=["lending/gone.py f()"], status="violated")])
        catalog.edit(self.config, dict(id="INV-LEND-0001", do="propose", change="retire", why="w", advice="yes"), "2030-01-01T00:00:00Z")
        body = "x\n| I2 🆕 | text | ok | |\n\n🤖 **pr-kit** · reviewer"
        review = lambda i, body, state="COMMENTED": dict(databaseId=i, author={"login": "me", "__typename": "User"}, body=body, state=state,
                                                         submittedAt=None if state == "PENDING" else "2030-01-05T00:00:00Z", url=url(7, i), commit={"oid": SHA})
        self.gh["repos/me/app/pulls"] = [{"number": 7, "updated_at": "2030-01-05T00:00:00Z"}]
        self.gh["graphql/7"] = {"data": {"repository": {"pullRequest": dict(
            number=7, title="t", body="", url=url(7), state="OPEN", isDraft=False, author={"login": "you"}, headRefOid=SHA, headRefName="b",
            headRepository=None, baseRefName="main", baseRefOid=SHA, updatedAt="x", reviewDecision=None, comments={"nodes": []}, reviewThreads={"nodes": []},
            commits={"nodes": []}, reviews={"nodes": [review(70, body), review(71, body, "PENDING"), review(72, body.replace(" 🆕", "") + "")]})}}}
        self.pr(1)
        now = audit.seconds("2030-01-07T00:00:00Z")
        self.assertEqual(audit.tidy(self.config, now), [
            f"UNRECORDED app#7 {url(7, 70)}", "NEW INV-LEND-0001 similar=none", "PROPOSAL INV-LEND-0001 n=0 retire advice=yes",
            "ODD INV-LEND-0001: violated, but no violation is open", "ODD INV-LEND-0001: lending/gone.py is not in the default branch", "DECIDE INV-LEND-0001 n=0"])
        audit.done(now)
        self.assertNotIn("DECIDE", "".join(audit.tidy(self.config, now + 86400)))
        self.assertIn("DECIDE", "".join(audit.tidy(self.config, now + 8 * 86400)))

    def test_fixed_only_when_merged_into_the_default_branch(self):
        fixed = lambda: [{"pr": "app#1", "state": "fixed", "what": "w", "fixed_by": "app#2"}]
        for facts in ({}, {"merged": "2030-01-06T00:00:00Z", "base": "release"}):
            self.pr(2, **facts)
            self.refuse("is not merged into main", new=[item(violations=fixed())])
        self.pr(2, merged="2030-01-06T00:00:00Z")
        self.put(new=[item(violations=fixed())])

    def test_keeper_edits(self):
        self.put(new=[item()])
        say = lambda approved=None, **d: catalog.edit(self.config, {"id": "INV-LEND-0001", **d}, "2030-02-01T00:00:00Z", approved)
        for bad in (dict(do="set", set={"statement": "x"}, why="w"), dict(do="set", set={"status": "retired"}, why="w"), dict(do="set", set={"check": "x"}),
                    dict(do="set", set={"status": "violated"}, why="w"), dict(do="clarify", to="See PR 12.", why="w")):
            with self.assertRaises(core.Stop):
                say(**bad)
        say(do="set", set={"status": "violated", "violations": [{"pr": "app#1", "state": "open", "what": "retry path"}]}, why="seen in main")
        say(do="propose", change="split", to="Loans add up.", why="two things", part=item("loan-needs-a-copy", "A loan has a copy."))
        say("split it", do="accept", change="split")
        self.assertEqual(sorted(self.items()), ["INV-LEND-0001", "INV-LEND-0002"])
        say(do="propose", change="retire", why="gone")
        with self.assertRaisesRegex(core.Stop, "name its change"):
            say("yes", do="accept", change="weaken")
        say("yes", do="accept", change="retire")
        i = self.items()["INV-LEND-0001"]
        self.assertEqual((i["status"], i["changes"][1]["old"]), ("retired", item()["statement"]))

    def test_grades_and_find(self):
        d = {**DOMAINS, "impacts": {"wrong-data": "Major"}}
        self.domains(d)
        got = catalog.load_domains()
        self.assertEqual([catalog.grade(item(recovery=r), got) for r in ("manual", "heavy")], ["Major", "Critical"])
        self.put(new=[item(statement="책 한 권은 한 번에 한 사람에게만 대출된다.")])
        self.assertIn("INV-LEND-0001", self.run_inv("find", "대출을 두 번").stdout)

    def test_without_hides_the_own_review(self):
        self.put(new=[item()])
        self.pr(2)
        self.put(2, checked=[dict(id="INV-LEND-0001", result="broken", what="SECRET")])
        self.assertIn("SECRET", self.run_inv("show", "INV-LEND-0001").stdout)
        self.assertNotIn("app#2", self.run_inv("show", "INV-LEND-0001", "--without", "app#2").stdout)
        self.assertEqual(self.items()["INV-LEND-0001"]["status"], "holds")


class Guide(unittest.TestCase):
    """The examples in the guides must pass the checks of the code."""
    DOCS = INV.parent / "docs"

    def test_record_example(self):
        text = (self.DOCS / "invariants.md").read_text().split("```json")[1].split("```")[0]
        data = json.loads(text)
        new = {k: v for k, v in data["new"][0].items() if k != "near"}
        self.assertEqual(catalog.check_item(new, {**DOMAINS, "impacts": catalog.IMPACTS}), [])
        self.assertEqual(set(new), set(catalog.NEEDED) | set(catalog.OPTIONAL))

    def test_edit_examples(self):
        text = (self.DOCS / "invariants-manager.md").read_text().split("```json")[1].split("```")[0]
        self.assertEqual({json.loads(x)["do"] for x in text.strip().splitlines()}, {"set", "clarify", "propose", "advise", "accept"})

    def test_every_line_has_a_row(self):
        text = (self.DOCS / "invariants-manager.md").read_text()
        code = (INV.parent / "prkit/audit.py").read_text()
        printed = set(audit.re.findall(r'f"([A-Z]{3,}) \{', code)) | {"MERGED", "CLOSED"}
        self.assertEqual(set(audit.re.findall(r"^\| `([A-Z]+)", text, audit.re.M)), printed)


if __name__ == "__main__":
    unittest.main()
