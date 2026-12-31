---
name: serve-pages
description: Shows existing HTML files or folders in the browser of this machine, all from one small web server with a name for each page. Use for "이 html 띄워줘", "로컬에서 페이지 보여줘", "serve this folder locally", "which pages are up?", "그 페이지 내려줘". Not for making a page (explain-with-figures), and not for other devices on the tailnet (host-html).
---

Run `python3 "${CLAUDE_SKILL_DIR}/scripts/pages.py" add NAME PATH`. NAME is short, a-z, 0-9 and `-`. It prints the address: give it to the user in the first line.

| Want | Command |
|---|---|
| See all pages | `pages.py list` |
| Take one down | `pages.py remove NAME` |
| Stop the server | `pages.py stop` |

- One server on 127.0.0.1:8791 shows all pages. Changed files show after a reload.
- Files and folders that start with a dot, and links that lead outside, are not served.
- `--host ADDRESS` opens it to others. Use it only if the user asks for that, and tell them who can then see the pages.
- "could not listen": another program has the port. Set `SERVE_PAGES_PORT` to a free one. 8787 belongs to Arrakeen.
