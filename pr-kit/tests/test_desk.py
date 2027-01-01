import json
import multiprocessing
import os
import signal
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from prkit import core, desk, lines
from tests.test_core import Base

Z = ZoneInfo("Asia/Seoul")
NOON = datetime(2030, 1, 10, 12, tzinfo=Z).timestamp()
ROWS = [dict(name=n, sessionId=f"id-{n}", state="working", status="busy", pid=1) for n in [*"abcd", *(f"s{i}" for i in range(10))]]
DEVICES = {"dummy-1": {"timezone": "Asia/Seoul", "cannot": ["cellular"]}, "dummy-2": {"timezone": "Asia/Seoul", "has": ["usb"]}}


def at(t):
    return datetime.fromtimestamp(t, Z).isoformat(timespec="minutes")


def ask_at_once(i):
    return desk.message(DEVICES, ROWS, NOON, 600, f"s{i}", f"REQUEST dummy-1 until={at(NOON + 3600)} task=x")


def write_forever():
    for i in range(10**6):
        for text in (f"REQUEST dummy-1 until={at(NOON + 3600)} task=x", "RETURN dummy-1 restored=yes"):
            try:
                desk.message(DEVICES, ROWS, NOON, 600, "a", text)
            except core.Stop:
                pass


class Desk(Base):
    devices = DEVICES

    def say(self, who, text, now=NOON, rows=ROWS, **k):
        return desk.message(self.devices, rows, now, 600, who, text, **k)

    def ask(self, who, device="dummy-1", minutes=60, extra="", now=NOON, **k):
        return self.say(who, f'REQUEST {device} until={at(now + minutes * 60)} {extra} task="flash and test"', now, **k)

    def sweep(self, now=NOON, rows=ROWS):
        return desk.sweep(self.devices, rows, now, 600)

    def state(self, device="dummy-1"):
        return core.read_table("ledger")[device]["state"]

    def refuses(self, pattern, who, text, **k):
        old = core.read_table("ledger")
        with self.assertRaisesRegex(core.Stop, pattern):
            self.say(who, text, **k)
        self.assertEqual(core.read_table("ledger"), old)

    def test_one_grant_for_ten_at_once(self):
        for _ in range(5):
            (self.home / "ledger.json").unlink(missing_ok=True)
            with multiprocessing.Pool(10) as pool:
                got = pool.map(ask_at_once, range(10), chunksize=1)
            self.assertEqual(sum(g.startswith("GRANT") for g in got), 1)
            self.assertEqual(sorted(g.split()[2] for g in got if g.startswith("WAIT")), [f"position={i}" for i in range(1, 10)])

    def test_not_restored(self):
        self.ask("a"), self.ask("b")
        self.assertEqual(self.say("a", 'RETURN dummy-1 restored=no state="does not boot"'), "DIRTY dummy-1")
        self.assertRegex(self.ask("c"), 'REFUSE dummy-1 reason="DIRTY: does not boot" next=none')
        self.assertIn("queue=b", self.say("c", "LIST"))
        self.assertIn("dirty-dummy-1", desk.wanted_notices())
        self.assertEqual(self.sweep(), "IDLE desk")
        got = desk.free(self.devices, ROWS, NOON, 600, "dummy-1", "boots again")
        self.assertRegex(got, 'FREE dummy-1\nTO b GRANT dummy-1 .*last="boots again"')
        self.assertEqual(desk.wanted_notices(), {})

    def test_only_the_holder(self):
        self.ask("a")
        self.refuses("does not have", "b", "RETURN dummy-1 restored=yes")
        self.refuses("does not have", "b", f"EXTEND dummy-1 until={at(NOON + 9000)}")

    def test_extend(self):
        self.devices = {"dummy-1": {"timezone": "Asia/Seoul", "hours": ["09:00-18:00"]}}
        self.ask("a")
        self.assertIn(f"until={at(NOON + 7200)}", self.say("a", f"EXTEND dummy-1 until={at(NOON + 7200)}"))
        self.assertIn("REFUSE", self.say("a", f"EXTEND dummy-1 until={at(NOON + 6 * 3600)}"))
        self.ask("b")
        self.assertIn("b waits", self.say("a", f"EXTEND dummy-1 until={at(NOON + 7800)}"))

    def test_hours(self):
        self.devices = {"dummy-1": {"timezone": "Asia/Seoul", "hours": ["22:00-06:00"]}}
        self.assertIn("next=2030-01-10T22:00+09:00", self.ask("a"))
        for hours in (11, 14):               # 23:00, and 02:00 on the next day
            (self.home / "ledger.json").unlink(missing_ok=True)
            self.assertIn("until=2030-01-11T05:50+09:00", self.ask("a", minutes=600, now=NOON + hours * 3600))
        self.assertIn("REFUSE", self.ask("b", now=NOON + 17.9 * 3600))

    def test_gone_sessions(self):
        rest = [r for r in ROWS if r["name"] != "a"]
        for row, state in ((None, "DIRTY"), (dict(ROWS[0], state="stopped"), "DIRTY"), (dict(ROWS[0], state="failed"), "DIRTY"),
                           (dict(ROWS[0], state="done", pid=None), "HELD")):
            (self.home / "ledger.json").unlink(missing_ok=True)
            self.ask("a")
            self.sweep(rows=rest + [row] if row else rest)
            self.assertEqual(self.state(), state)
        with self.assertRaises(core.Stop):
            self.sweep(rows=[])

    def test_overdue_is_said_once_and_nothing_is_taken(self):
        self.ask("a"), self.ask("b")
        desk.before(self.devices, ROWS, NOON, 600, "a", "dummy-1", "v1")
        late = NOON + 3700
        self.assertRegex(self.sweep(late), "^OVERDUE dummy-1 holder=a")
        self.assertEqual([self.sweep(late + 60), self.sweep(late + 120)], ["IDLE desk"] * 2)
        self.assertRegex(self.sweep(late + 1800), "^UNANSWERED")
        self.assertEqual(self.sweep(late + 9000), "IDLE desk")
        self.assertEqual(self.state(), "HELD")
        self.assertIn("overdue-dummy-1", desk.wanted_notices())

    def test_next_in_line_is_gone_or_not_reached(self):
        self.ask("a"), self.ask("b"), self.ask("c"), self.ask("d")
        got = self.say("a", "RETURN dummy-1 restored=yes", rows=[r for r in ROWS if r["name"] != "b"])
        self.assertRegex(got, "^FREE dummy-1\nTO c GRANT")
        self.assertRegex(desk.skip(self.devices, ROWS, NOON, 600, "dummy-1", "c"), "TO d GRANT")
        desk.before(self.devices, ROWS, NOON, 600, "d", "dummy-1", "v1")
        with self.assertRaises(core.Stop):
            desk.skip(self.devices, ROWS, NOON, 600, "dummy-1", "d")

    def test_any(self):
        self.assertIn("GRANT dummy-2", self.ask("a", "any", extra="need=usb"))
        self.assertRegex(self.ask("b", "any", extra="need=usb"), 'GRANT dummy-1 .*missing="usb"')
        self.assertIn("WAIT dummy-2", self.ask("c", "any", extra="need=cellular"))
        self.devices = {"dummy-1": DEVICES["dummy-1"]}
        self.assertRegex(self.ask("d", "any", extra="need=cellular"), 'REFUSE any reason="cannot do cellular" next=none')

    def test_bad_messages(self):
        soon = at(NOON + 60)
        for text in ("REQUEST nope until=%s task=x" % soon, "REQUEST dummy-1 task=x", "REQUEST dummy-1 until=%s" % soon,
                     "REQUEST dummy-1 until=%s task=x" % at(NOON - 60), "REQUEST dummy-1 until=tomorrow task=x",
                     "REQUEST dummy-1 until=2030-01-10T18:00 task=x", "REQUEST dummy-1 until=%s task=x color=red" % soon,
                     "RETURN dummy-1 restored=no", "RETURN dummy-1 restored=maybe", "hello", "", 'REQUEST dummy-1 task="x',
                     "LIST\nLIST"):
            self.refuses(".", "a", text)
        self.refuses("no session", "nobody", f"REQUEST dummy-1 until={soon} task=x")

    def test_without_the_desk(self):
        self.assertIn("GRANT", self.ask("a", direct=True))
        self.assertRegex(self.ask("b", direct=True), "REFUSE dummy-1 .*manager is off")
        self.assertNotIn("queue", self.say("b", "LIST"))
        self.devices = {"dummy-1": {"timezone": "Asia/Seoul", "hours": ["09:00-18:00"]}}
        self.ask("b")                        # waits; then the device is returned when it is closed
        self.say("a", "RETURN dummy-1 restored=yes", now=NOON + 7 * 3600)
        self.assertEqual(self.state(), "FREE")
        self.assertIn("REFUSE", self.ask("c", now=NOON + 22 * 3600, direct=True))
        self.assertIn("TO b GRANT", self.sweep(NOON + 22 * 3600))

    def test_state_before(self):
        self.ask("a")
        self.assertRegex(self.sweep(NOON + 1000), "^NO_STATE dummy-1 holder=a")
        note = lambda who, text: desk.before(self.devices, ROWS, NOON, 600, who, "dummy-1", text)
        self.assertEqual(note("a", "v1"), "NOTED dummy-1")
        with self.assertRaisesRegex(core.Stop, "already"):
            note("a", "v2")
        self.say("a", "RETURN dummy-1 restored=yes")
        self.assertIn('last="v1"', self.ask("b"))
        self.assertIn("differs", note("b", "v2"))

    def test_killed_writer(self):
        for i in range(20):
            p = multiprocessing.Process(target=write_forever)
            p.start()
            time.sleep(0.03 + i * 0.002)
            os.kill(p.pid, signal.SIGKILL)
            p.join()
            row = core.read_table("ledger").get("dummy-1", {"state": "FREE", "holder": None})
            self.assertEqual(row["state"] == "HELD", bool(row["holder"]))
        self.ask("b")
        self.assertEqual(list(self.home.glob(".ledger-*")), [])

    def test_history_is_kept(self):
        self.ask("a"), self.say("a", "RETURN dummy-1 restored=yes")
        rows = [json.loads(x) for x in (self.home / "ledger-history.jsonl").read_text().splitlines()]
        self.assertEqual([r["what"] for r in rows], ["GRANT", "RETURN"])

    def test_newcomers_once(self):
        self.assertIn("b", desk.newcomers(ROWS, {"a"}).split("\n"))
        self.assertEqual(desk.newcomers(ROWS, {"a"}), "IDLE nobody new")

    def test_names_come_from_one_place(self):
        self.assertEqual(set(desk.FIELDS), set(lines.DESK_ASKS))
