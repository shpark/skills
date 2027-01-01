#!/usr/bin/env python3
"""Builds ../index.html from page.html and figures.py.

    python3 docs/source/build.py

Needs clean-figures (https://github.com/shpark/clean-figures) as a Claude Code skill, or its folder in CLEAN_FIGURES."""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIT = Path(os.environ.get("CLEAN_FIGURES", Path.home() / ".claude/skills/clean-figures"))
sys.path[:0] = [str(KIT / "scripts"), str(HERE)]
import cleanfig                         # noqa: E402
import figures                          # noqa: E402,F401  registers the figures
from finish import finish               # noqa: E402

BRANCH = "main"                         # the links of the page lead to this branch
REPO = f"https://github.com/shpark/skills/blob/{BRANCH}"
CSS = ("clean-figures.css", "components.css", "catppuccin-fonts.css", "catppuccin.css")

with tempfile.TemporaryDirectory() as tmp:
    sys.argv = [sys.argv[0]]
    cleanfig.main(tmp)
    page = (HERE / "page.html").read_text()
    for f in sorted(Path(tmp).glob("*.html")):
        mark = f"<!-- figure {f.stem} -->"
        assert page.count(mark) == 1, f"{mark} must stand once in page.html"
        page = page.replace(mark, f.read_text())
assert "<!-- figure" not in page, "page.html asks for a figure that does not exist"
page = page.replace("REPO/", REPO + "/")
page = page.replace("/* CSS */", "\n".join((KIT / "assets" / c).read_text() for c in CSS))
(HERE.parent / "index.html").write_text(finish(page))
print("built", HERE.parent / "index.html")
