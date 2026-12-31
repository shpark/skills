import json
import multiprocessing
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from prkit import core


def add_row(i):
    core.claim("jobs", f"row-{i}", {"n": i})


def same_row(i):
    return core.claim("jobs", "only-one", {"n": i})


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        patch = mock.patch.dict(os.environ, PR_KIT_HOME=folder.name)
        patch.start()
        self.addCleanup(patch.stop)


class State(Base):
    def test_twenty_processes_lose_nothing(self):
        for _ in range(3):
            (self.home / "jobs.json").unlink(missing_ok=True)
            with multiprocessing.Pool(20) as pool:
                pool.map(add_row, range(20), chunksize=1)
            self.assertEqual(len(json.loads((self.home / "jobs.json").read_text())), 20)

    def test_only_one_process_gets_a_job(self):
        with multiprocessing.Pool(20) as pool:
            self.assertEqual(sum(pool.map(same_row, range(20), chunksize=1)), 1)

    def test_error_inside_edit_changes_nothing(self):
        core.claim("jobs", "a", {})
        with self.assertRaises(ZeroDivisionError), core.edit_table("jobs") as data:
            data["b"] = {}
            1 / 0
        self.assertEqual(core.read_table("jobs"), {"a": {}})

    def test_damaged_file_is_kept(self):
        (self.home / "jobs.json").write_text("{oops")
        with self.assertRaises(core.Stop):
            core.claim("jobs", "a", {})
        self.assertEqual((self.home / "jobs.json").read_text(), "{oops")

    def test_lock_is_not_in_state_folder(self):
        self.assertNotIn(self.home, core.lock_path("jobs").parents)


class Config(Base):
    good = {"account": "me", "repos": {"app": {"github": "me/app", "path": "/x"}}}

    def load(self, **change):
        (self.home / "config.json").write_text(json.dumps({**self.good, **change}))
        return core.load_config()

    def test_missing_file_says_what_to_do(self):
        with self.assertRaisesRegex(core.Stop, "config.example.json"):
            core.load_config()

    def test_defaults(self):
        self.assertEqual(self.load()["max_sessions"], 3)

    def test_bad_values(self):
        for change in ({"account": ""}, {"repos": {}}, {"repos": {"app": {"github": "app", "path": "/x"}}},
                       {"max_sessions": 0}, {"quiet_minutes": "10"}, {"permission_mode": "bypassPermissions"}):
            with self.subTest(change), self.assertRaises(core.Stop):
                self.load(**change)


if __name__ == "__main__":
    unittest.main()
