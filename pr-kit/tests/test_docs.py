"""The documents and the code must say the same."""
import re
import unittest
from pathlib import Path

from prkit import author, lines, review

DOCS = Path(__file__).resolve().parent.parent / "docs"
CODE = DOCS.parent / "prkit"


class Docs(unittest.TestCase):
    def test_every_line_has_a_row_and_no_row_is_left(self):
        text = (DOCS / "dispatcher.md").read_text().split("## Each tick")[1].split("## What `kit start`")[0]
        rows = {}
        for row in re.findall(r"^\| (`[A-Z_` ]+) \| (\w+) \|", text, re.M):
            for name in re.findall(r"[A-Z_]+", row[0]):
                rows[name] = row[1]
        for side, names in (("review", lines.REVIEW), ("author", lines.AUTHOR)):
            self.assertEqual({n for n, s in rows.items() if s in (side, "both")}, set(names))

    def test_code_prints_only_known_lines(self):
        code = "".join((CODE / f).read_text() for f in ("review.py", "author.py", "jobs.py"))
        printed = set(re.findall(r'yield \(?f?"([A-Z_]{3,})', code)) | set(re.findall(r'else "([A-Z_]{3,})"\), key', code)) \
            | set(re.findall(r'(?:append\(|return \[\] if told else \[|or \[)f"([A-Z_]{3,})', code))
        self.assertEqual(printed, set(lines.REVIEW) | set(lines.AUTHOR))

    def test_review_help_matches_the_parser(self):
        text = (DOCS / "review-help.md").read_text()
        self.assertEqual(set(re.findall(r"^\| `/r (\w+)`", text, re.M)), review.WORDS)
        self.assertEqual(set(re.findall(r"`(\w+)`", text.split("Views:")[1].split("\n")[0])), review.VIEWS)
        self.assertEqual(set(re.findall(r"^\| `(\w+)` \|", (DOCS / "review-rules.md").read_text(), re.M)), review.VIEWS)

    def test_author_help_matches_the_parser(self):
        text = (DOCS / "author-help.md").read_text()
        self.assertEqual(set(re.findall(r"^\| `/a (\w+)`", text, re.M)), author.WORDS)

    def test_device_messages_agree(self):
        guide, borrower = ((DOCS / f"{n}.md").read_text() for n in ("lab-resource-manager", "borrowing"))
        table = guide.split("| Message | Meaning |")[1].split("\n\n")[0]
        self.assertEqual(set(re.findall(r"^\| `([A-Z]+)", table, re.M)), set(lines.DESK_ASKS))
        self.assertEqual(set(re.findall(r"^\| `([A-Z]+)` \|", guide.split("## States")[1].split("\n\n")[1], re.M)), set(lines.DEVICE_STATES))
        sweep = guide.split("## The sweep")[1].split("## States")[0]
        self.assertEqual(set(re.findall(r"^\| `([A-Z_]+)", sweep, re.M)), set(lines.DESK_SWEEP))
        for answer in lines.DESK_ANSWERS:
            self.assertIn(f"`{answer}`", guide)
            self.assertRegex(borrower, rf"(?m)^\| `{answer}`")

    def test_every_session_guide_has_permissions(self):
        for name in ("dispatcher", "review-session", "author-session", "lab-resource-manager", "invariants-manager"):
            text = (DOCS / f"{name}.md").read_text()
            self.assertRegex(text, r"## Permissions\n\n\| Just do \| Ask first.* \| Never \|", name)


if __name__ == "__main__":
    unittest.main()
