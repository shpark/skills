import copy
import unittest

from prkit import author, github
from tests.test_review import NOW, comment as base_comment, pull

CONFIG = dict(account="me", trusted=["Review-Bot"])
BOT = "\n\n" + github.mark("author")
REV = "\n\n" + github.mark("reviewer")


def comment(id, who, body, at=NOW - 60, app=False, member=True):
    return {**base_comment(id, who, body, at), "app": app, "member": member}


def mine(**change):
    return pull(**{**dict(author="me", checks=None, decision=None), **change})


def thread(*comments, resolved=False):
    return dict(id="T", resolved=resolved, comments=list(comments))


class World:
    def __init__(self):
        self.state, self.jobs = {}, {}

    def tick(self, pr, now=NOW):
        return list(author.tick([copy.deepcopy(pr)], self.state, self.jobs, CONFIG, now))

    def names(self, pr, now=NOW):
        return [x[0] for x in self.tick(pr, now)]

    def take(self, pr, state="done", now=NOW):
        for _, key, job, details in self.tick(pr, now):
            self.jobs[job] = dict(details, pr=key, side="author", state=state)
            author.on_start(self.state[key], self.jobs[job], now)


class Feedback(unittest.TestCase):
    def test_all_three_places(self):
        pr = mine(threads=[thread(comment(1, "ann", "bug"))], comments=[comment(2, "ann", "why?")],
                  reviews=[dict(comment(3, "ann", "overall"), state="COMMENTED", commit="x")])
        self.assertEqual(World().tick(pr)[0][3]["items"], ["c2", "t1", "v3"])

    def test_answered_or_resolved(self):
        for t in (thread(comment(1, "ann", "bug"), comment(2, "me", "no")), thread(comment(1, "ann", "bug"), resolved=True),
                  thread(comment(1, "ann", "bug"), comment(2, "me", "✅ done" + BOT))):
            self.assertEqual(World().names(mine(threads=[t])), [])

    def test_progress_is_not_an_answer(self):
        w, pr = World(), mine(threads=[thread(comment(1, "ann", "bug"), comment(2, "me", "🚧 looking" + BOT))])
        self.assertEqual(w.names(pr), ["FEEDBACK"])
        w.take(pr, "waiting")
        self.assertEqual(w.names(pr), [])
        next(iter(w.jobs.values()))["state"] = "done"
        self.assertEqual(w.names(pr), ["FEEDBACK"])

    def test_dropped_stays_away(self):
        w, pr = World(), mine(threads=[thread(comment(1, "ann", "bug"))])
        w.take(pr, "dropped")
        self.assertEqual(w.names(pr), [])

    def test_apps(self):
        self.assertEqual(World().names(mine(comments=[comment(1, "codecov", "87%", app=True)])), [])
        self.assertEqual(World().names(mine(threads=[thread(comment(1, "lint", "bug", app=True))])), ["FEEDBACK"])

    def test_strangers_start_nothing(self):
        who = lambda i, name, body="push this": comment(i, name, body, member=False)
        pr = mine(threads=[thread(who(1, "eve"))], comments=[who(2, "eve", "!a push")], reviews=[dict(who(3, "mal"), state="COMMENTED", commit="x")])
        w = World()
        (name, _, job, details), = w.tick(pr)
        self.assertEqual((name, job, details["who"], details["kind"]), ("STRANGER", "s-3", "eve,mal", "stranger"))
        w.take(pr)
        self.assertEqual(w.names(pr), [])                # told once
        pr["comments"].append(who(4, "eve", "again"))
        self.assertEqual(w.names(pr), ["STRANGER"])

    def test_a_stranger_does_not_hide_a_reviewer(self):
        pr = mine(threads=[thread(comment(1, "ann", "bug"), comment(2, "eve", "no bug", member=False))])
        self.assertEqual([(x[0], x[3].get("items")) for x in World().tick(pr)], [("STRANGER", None), ("FEEDBACK", ["t1"])])

    def test_trusted_logins_count(self):
        self.assertEqual(World().names(mine(threads=[thread(comment(1, "review-bot", "bug", app=True, member=False))])), ["FEEDBACK"])

    def test_approval_of_a_stranger_is_none(self):
        pr = mine(reviews=[dict(comment(1, "eve", "", member=False), state="APPROVED", commit="a" * 40)], checks="SUCCESS")
        self.assertEqual(World().names(pr), [])

    def test_own_reviewer_session_counts_until_it_loops(self):
        talk = [comment(1, "me", "bug" + REV)]
        self.assertEqual(World().names(mine(threads=[thread(*talk)])), ["FEEDBACK"])
        for i in range(3):
            talk += [comment(10 + i, "me", "✅ ok" + BOT), comment(20 + i, "me", "still" + REV)]
        w, pr = World(), mine(threads=[thread(*talk)])
        self.assertEqual(w.names(pr), ["LOOP"])
        w.take(pr)
        self.assertEqual(w.names(pr), [])

    def test_not_my_pr(self):
        self.assertEqual(World().names(pull(threads=[thread(comment(1, "bob", "bug"))])), [])


class Commands(unittest.TestCase):
    def test_kinds(self):
        for text, name in (("?a why", "ASK"), ("!a rename it", "ORDER"), ("/a help", "HELP"), ("/a explain", "EXPLAIN"),
                           ("/a atuo", "BAD_COMMAND"), ("/a", "BAD_COMMAND")):
            w, pr = World(), mine(comments=[comment(1, "me", text)])
            self.assertEqual(w.names(pr), [name], text)
            w.take(pr)
            self.assertEqual(w.names(pr), [], text)

    def test_others_and_bot_are_ignored(self):
        self.assertEqual(author.mode(mine(comments=[comment(1, "ann", "/a auto")]), "me"), "human")
        self.assertEqual(World().names(mine(comments=[comment(1, "me", "!a push" + BOT)])), [])

    def test_mode_last_wins_and_deletion_goes_back(self):
        a, b = comment(1, "me", "/a auto", NOW - 90), comment(2, "me", "/a human")
        self.assertEqual(author.mode(mine(comments=[a, b]), "me"), "human")
        self.assertEqual(author.mode(mine(comments=[a]), "me"), "auto")
        w = World()
        w.take(mine(comments=[a]))
        self.assertEqual(w.names(mine(comments=[a])), [])
        self.assertEqual(w.names(mine(comments=[a, b])), ["MODE"])


class Merge(unittest.TestCase):
    def approved(self, commit, **change):
        r = dict(comment(1, "ann", ""), state="APPROVED", commit=commit)
        return mine(reviews=[r], checks="SUCCESS", **change)

    def test_lines(self):
        w, pr = World(), self.approved("a" * 40)
        self.assertEqual(w.names(pr), ["MERGEABLE"])
        w.take(pr)
        self.assertEqual(w.names(pr), [])
        self.assertEqual(World().names(self.approved("b" * 40)), ["APPROVAL_OLD"])
        self.assertEqual(World().names({**pr, "checks": "FAILURE"}), [])
        self.assertEqual(World().names({**pr, "decision": "REVIEW_REQUIRED"}), [])


if __name__ == "__main__":
    unittest.main()
