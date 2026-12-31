import copy
import unittest
from datetime import datetime, timezone

from prkit import github, review

NOW = 1_800_000_000
CONFIG = dict(account="me", quiet_minutes=10, wait_days=7)


def stamp(t):
    return datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def comment(id, author, body, at=NOW - 60):
    return dict(id=id, author=author, body=body, created=stamp(at), updated=stamp(at), url=f"https://x/{id}")


def pull(**change):
    return {**dict(repo="app", number=3, key="app#3", title="t", body="text", url="https://x", state="OPEN",
                   draft=False, author="ann", head="a" * 40, comments=[], reviews=[], threads=[]), **change}


class World:
    """Keeps state between ticks and takes jobs the way the real start command does."""

    def __init__(self):
        self.state, self.jobs = {}, {}

    def tick(self, pr, now=NOW):
        return list(review.tick([copy.deepcopy(pr)], self.state, self.jobs, CONFIG, now))

    def names(self, pr, now=NOW):
        return [x[0] for x in self.tick(pr, now)]

    def take(self, pr, now=NOW, end=True):
        for _, key, job, details in self.tick(pr, now):
            self.jobs[job] = dict(details, pr=key, side="review", state="done" if end else "running")
            review.on_start(self.state[key], self.jobs[job], now)


class Parse(unittest.TestCase):
    def test_order_and_space_do_not_matter(self):
        want = dict(words=["lab"], plus=["inv"], minus=["style"], unknown=[])
        for text in ("/r lab +inv -style", "/r -style lab +inv", "  /r lab +inv -style\nmore"):
            self.assertEqual(review.parse(text), want)

    def test_not_a_command(self):
        for text in ("", "hello\n/r", "/review", "/rlab", "see /r"):
            self.assertIsNone(review.parse(text))

    def test_unknown_is_reported(self):
        self.assertEqual(review.parse("/r drfat +nope")["unknown"], ["drfat", "+nope"])
        self.assertTrue(review.parse("/r +inv -inv")["unknown"])


class Commands(unittest.TestCase):
    def test_taken_once(self):
        w, pr = World(), pull(comments=[comment(1, "me", "/r")])
        self.assertEqual(w.names(pr), ["REVIEW"])
        w.take(pr)
        self.assertEqual(w.names(pr), [])

    def test_only_the_user_and_not_the_bot(self):
        bot = "/r\n\n" + github.mark("reviewer")
        for c in (comment(1, "ann", "/r"), comment(1, "me", bot)):
            self.assertEqual(World().names(pull(comments=[c])), [])

    def test_quoted_mark_is_a_person(self):
        c = comment(1, "me", "/r\n> " + github.mark("reviewer"))
        self.assertEqual(World().names(pull(comments=[c])), ["REVIEW"])

    def test_newest_command_wins(self):
        got = World().tick(pull(comments=[comment(1, "me", "/r", NOW - 90), comment(2, "me", "/r draft")]))
        self.assertEqual([x[2] for x in got], ["r-2"])
        self.assertEqual(got[0][3]["replaces"], ["r-1"])

    def test_old_command_from_before_the_first_tick(self):
        self.assertEqual(World().names(pull(comments=[comment(1, "me", "/r", NOW - 90000)])), [])

    def test_edited(self):
        w = World()
        w.take(pull(comments=[comment(1, "me", "/r")]))
        for text in ("/r draft", "never mind"):
            self.assertEqual(w.names(pull(comments=[comment(1, "me", text)])), ["EDITED"])

    def test_help_and_bad(self):
        self.assertEqual(World().names(pull(comments=[comment(1, "me", "/r help")])), ["HELP"])
        self.assertEqual(World().names(pull(comments=[comment(1, "me", "/r fast")])), ["BAD_COMMAND"])

    def test_question(self):
        ours = comment(5, "me", "bug\n\n" + github.mark("reviewer"))
        thread = dict(id="T", resolved=False, comments=[ours, comment(6, "me", "?r why")])
        (name, _, job, details), = World().tick(pull(threads=[thread]))
        self.assertEqual((name, job, details["ours"]), ("QUESTION", "q-6", True))


class Followup(unittest.TestCase):
    def reviewed(self, text="/r"):
        w, pr = World(), pull(comments=[comment(1, "me", text)])
        w.take(pr)
        return w, pr

    def test_waits_for_quiet(self):
        w, pr = self.reviewed()
        pr["head"] = "b" * 40
        self.assertEqual(w.names(pr, NOW + 60), [])
        self.assertEqual(w.names(pr, NOW + 60 + 120), [])
        self.assertEqual(w.names(pr, NOW + 60 + 900), ["FOLLOWUP"])
        w.take(pr, NOW + 60 + 900)
        self.assertEqual(w.names(pr, NOW + 5000), [])

    def test_pushes_in_a_row(self):
        w, pr = self.reviewed()
        for i in range(1, 6):
            pr["head"] = str(i) * 40
            self.assertEqual(w.names(pr, NOW + i * 300), [])
        self.assertEqual(w.names(pr, NOW + 5 * 300 + 600), ["FOLLOWUP"])

    def test_answer_counts_but_not_the_reviewer(self):
        w, pr = self.reviewed()
        pr["comments"].append(comment(2, "me", "found\n\n" + github.mark("reviewer")))
        w.names(pr, NOW + 60)
        self.assertEqual(w.names(pr, NOW + 9000), [])
        pr["comments"].append(comment(3, "ann", "fixed"))
        w.names(pr, NOW + 9060)
        self.assertEqual(w.names(pr, NOW + 9700), ["FOLLOWUP"])

    def test_once(self):
        w, pr = self.reviewed("/r once")
        pr["head"] = "b" * 40
        w.names(pr, NOW + 60)
        self.assertEqual(w.names(pr, NOW + 9000), [])

    def test_words_are_carried(self):
        w, pr = self.reviewed("/r full lab +inv")
        pr["head"] = "b" * 40
        w.names(pr, NOW + 60)
        options = w.tick(pr, NOW + 9000)[0][3]["options"]
        self.assertEqual((options["words"], options["plus"]), (["lab"], ["inv"]))

    def test_not_while_a_review_runs(self):
        w, pr = World(), pull(comments=[comment(1, "me", "/r")])
        w.take(pr, end=False)
        pr["head"] = "b" * 40
        w.names(pr, NOW + 60)
        self.assertEqual(w.names(pr, NOW + 9000), [])


class Wait(unittest.TestCase):
    def test_change_starts_it(self):
        w, pr = World(), pull(comments=[comment(1, "me", "/r wait lab")])
        w.take(pr)
        self.assertEqual(w.names(pr, NOW + 9000), [])
        pr["head"] = "b" * 40
        w.names(pr, NOW + 9060)
        (name, _, _, details), = w.tick(pr, NOW + 10000)
        self.assertEqual((name, details["options"]["words"]), ("REVIEW", ["lab"]))

    def test_expires_once(self):
        w, pr = World(), pull(comments=[comment(1, "me", "/r wait")])
        w.take(pr)
        self.assertEqual(w.names(pr, NOW + 7 * 86400), ["EXPIRED"])
        w.take(pr, NOW + 7 * 86400)
        self.assertEqual(w.names(pr, NOW + 8 * 86400), [])


class Closed(unittest.TestCase):
    def test_cleaned_up_once(self):
        w, pr = World(), pull(comments=[comment(1, "me", "/r")])
        w.take(pr)
        pr["state"] = "MERGED"
        self.assertEqual(w.names(pr), ["CLOSED"])
        w.take(pr)
        self.assertEqual(w.names(pr), [])


if __name__ == "__main__":
    unittest.main()
