#!/usr/bin/env python3
"""One local web server that shows several folders or HTML files, each under its own name.

pages.py add NAME PATH | list | remove NAME | stop
Only this machine can open the pages (127.0.0.1), unless --host says otherwise.
"""
import argparse
import http.server
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

HOME = Path(os.environ.get("SERVE_PAGES_HOME") or "~/.local/state/serve-pages").expanduser()
PORT = int(os.environ.get("SERVE_PAGES_PORT") or 8791)


def load(name, default):
    try:
        return json.loads((HOME / name).read_text())
    except FileNotFoundError:
        return default


def save(name, value):
    HOME.mkdir(parents=True, exist_ok=True)
    temp = HOME / f".{name}.{os.getpid()}"
    temp.write_text(json.dumps(value, indent=1))
    temp.replace(HOME / name)


def resolve(pages, url):
    """The file for a URL path, or None. Hidden files and everything outside the folder are None."""
    parts = [p for p in urllib.parse.unquote(urllib.parse.urlsplit(url).path).split("/") if p]
    if not parts or parts[0] not in pages or any(p.startswith(".") or "\\" in p or "\0" in p for p in parts):
        return None
    root = Path(pages[parts[0]]).resolve()
    if root.is_file():
        return root if len(parts) == 1 or parts[1:] == [root.name] else None
    file = root.joinpath(*parts[1:])
    file = (file / "index.html" if file.is_dir() else file).resolve()
    if not file.is_relative_to(root) or any(p.startswith(".") for p in file.relative_to(root).parts):
        return None
    return file if file.is_file() else None


class Handler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        pages, path = load("pages.json", {}), self.path.split("?")[0]
        if path == "/_alive":
            return self.text(200, "serve-pages")
        if path == "/":
            return self.text(200, "\n".join(sorted(pages)) or "no pages")
        file = resolve(pages, self.path)
        if not file:
            return self.text(404, "not found")
        if path.count("/") == 1 and Path(pages[path[1:]]).is_dir():
            self.send_response(301)
            self.send_header("Location", path + "/")
            self.end_headers()
            return None
        self.file = str(file)
        self.path = "/" + urllib.parse.quote(file.name)
        return super().send_head()

    def translate_path(self, path):
        return self.file

    def text(self, code, text):
        data = text.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def log_message(self, *a):
        pass


def alive(server):
    host = "127.0.0.1" if server.get("host") in (None, "0.0.0.0") else server["host"]
    try:
        with urllib.request.urlopen(f"http://{host}:{server.get('port', PORT)}/_alive", timeout=2) as r:
            return r.read() == b"serve-pages"
    except OSError:
        return False


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    p = sub.add_parser("add"); p.add_argument("name"); p.add_argument("path"); p.add_argument("--host", default="127.0.0.1")
    sub.add_parser("list")
    p = sub.add_parser("remove"); p.add_argument("name")
    sub.add_parser("stop")
    p = sub.add_parser("_serve"); p.add_argument("host")
    o = ap.parse_args()
    pages, server = load("pages.json", {}), load("server.json", {})
    if o.do == "_serve":
        http.server.ThreadingHTTPServer((o.host, PORT), Handler).serve_forever()
    elif o.do == "add":
        path = Path(o.path).expanduser().resolve()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", o.name):
            sys.exit("serve-pages: a name may only have a-z, 0-9 and -")
        if not path.exists():
            sys.exit(f"serve-pages: not found: {path}")
        if path in (Path.home(), *Path.home().parents):
            sys.exit("serve-pages: this would show the whole home folder")
        if pages.get(o.name, str(path)) != str(path):
            sys.exit(f"serve-pages: {o.name} already shows {pages[o.name]}: remove it first or take another name")
        save("pages.json", {**pages, o.name: str(path)})
        if not alive(server):
            p = subprocess.Popen([sys.executable, "-I", str(Path(__file__).resolve()), "_serve", o.host], start_new_session=True,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd="/")
            server = dict(pid=p.pid, host=o.host, port=PORT)
            for _ in range(30):
                if alive(server) or p.poll() is not None:
                    break
                time.sleep(0.1)
            if p.poll() is not None or not alive(server):
                sys.exit(f"serve-pages: could not listen on {o.host}:{PORT}: is the port in use?")
            save("server.json", server)
        elif server["host"] != o.host:
            sys.exit(f"serve-pages: the server already listens on {server['host']}: stop it first")
        print(f"http://{server['host']}:{server['port']}/{o.name}{'/' if path.is_dir() else ''}")
    elif o.do == "list":
        print("server runs" if alive(server) else "server is off")
        for name, path in sorted(pages.items()):
            print(f"http://{server.get('host', '127.0.0.1')}:{server.get('port', PORT)}/{name}  {path}")
    elif o.do == "remove":
        if pages.pop(o.name, None) is None:
            sys.exit(f"serve-pages: no page {o.name!r}")
        save("pages.json", pages)
        print(f"removed {o.name}")
    elif o.do == "stop":
        if not alive(server):
            print("server is off")
            return
        # The pid may belong to another program after a reboot: look before the signal.
        if b"pages.py" not in Path(f"/proc/{server['pid']}/cmdline").read_bytes():
            sys.exit("serve-pages: the recorded process is another program: not stopped")
        os.kill(server["pid"], signal.SIGTERM)
        for _ in range(30):
            if not alive(server):
                print("stopped")
                return
            time.sleep(0.1)
        sys.exit("serve-pages: it still answers")


if __name__ == "__main__":
    main()
