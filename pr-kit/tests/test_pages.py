import http.client
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PAGES = Path(__file__).resolve().parents[2] / "skills/serve-pages/scripts/pages.py"


class Pages(unittest.TestCase):
    def test_everything(self):
        with tempfile.TemporaryDirectory() as t, socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
            s.close()
            t = Path(t)
            (t / "site").mkdir()
            for name, text in (("site/index.html", "home"), ("site/a.css", "css"), ("site/.env", "secret"), ("out", "secret")):
                (t / name).write_text(text)
            (t / "site/link").symlink_to(t / "out")
            env = {**os.environ, "SERVE_PAGES_HOME": str(t / "state"), "SERVE_PAGES_PORT": str(port)}
            do = lambda *a: subprocess.run([sys.executable, PAGES, *a], env=env, capture_output=True, text=True)

            def get(path):
                c = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
                c.request("GET", path)
                r = c.getresponse()
                return r.status, r.read().decode()
            try:
                self.assertEqual(do("add", "one", str(t / "site")).stdout.strip(), f"http://127.0.0.1:{port}/one/")
                do("add", "two", str(t / "site/index.html"))
                self.assertEqual(get("/one/"), (200, "home"))
                self.assertEqual(get("/one")[0], 301)
                self.assertEqual(get("/one/a.css"), (200, "css"))
                self.assertEqual(get("/two"), (200, "home"))
                for bad in ("/one/.env", "/one/%2eenv", "/one/../../out", "/one/%2e%2e/out", "/one/link", "/nope", "/two/a.css"):
                    self.assertEqual(get(bad)[0], 404, bad)
                self.assertNotEqual(do("add", "one", str(t)).returncode, 0)
            finally:
                self.assertEqual(do("stop").stdout.strip(), "stopped")
            with self.assertRaises(OSError):
                get("/one/")


if __name__ == "__main__":
    unittest.main()
