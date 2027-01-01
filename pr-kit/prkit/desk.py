"""The ledger of shared devices. The rules are kept here, not by the judgment of a session.
Every function takes the time and the session list, so it can be tested without devices or sessions."""
import json
import shlex
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .core import Stop, edit_table, home, read_table
from .lines import DESK_ASKS, DEVICE_STATES

FREE, HELD, DIRTY = DEVICE_STATES
FIELDS = {"REQUEST": {"until", "need", "task"}, "EXTEND": {"until"}, "RETURN": {"restored", "state"}, "LIST": set()}
MUST = {"REQUEST": {"until", "task"}, "EXTEND": {"until"}, "RETURN": {"restored"}, "LIST": set()}
NO_STATE_AFTER = 15 * 60       # a holder should have noted the state by then
ANSWER_WITHIN = 30 * 60        # after this the user is told about an overdue device


def load_devices():
    """devices.json belongs to the user. Sessions only read it."""
    path = home() / "devices.json"
    try:
        devices = json.loads(path.read_text())
    except FileNotFoundError:
        raise Stop(f"no devices: write {path}, see devices.example.json") from None
    except ValueError as e:
        raise Stop(f"cannot read {path}: {e}") from None
    for name, d in devices.items():
        if name == "any" or not name or any(c.isspace() for c in name):
            raise Stop(f"{path}: {name!r} cannot be a device name")
        try:
            zone(d)
            for w in d.get("hours", []):
                window_times(w)
        except (ValueError, ZoneInfoNotFoundError) as e:
            raise Stop(f"{path}: {name}: {e}") from None
    return devices


def zone(device):
    return ZoneInfo(device["timezone"]) if device.get("timezone") else datetime.now().astimezone().tzinfo


def window_times(text):
    a, b = (datetime.strptime(x, "%H:%M").time() for x in text.split("-"))
    return a, b


def windows(device, now):
    """[(start, end)] in seconds that end after now, for the next week. A window may cross midnight."""
    if not device.get("hours"):
        return [(0, float("inf"))]
    z, out = zone(device), []
    today = datetime.fromtimestamp(now, z).date()
    for day in range(-1, 8):
        for text in device["hours"]:
            a, b = window_times(text)
            date = today + timedelta(days=day)
            start = datetime.combine(date, a, z)
            end = datetime.combine(date + timedelta(days=b <= a), b, z)
            if end.timestamp() > now:
                out.append((start.timestamp(), end.timestamp()))
    return sorted(out)


def limit(device, now, spare):
    """(latest end of a loan that starts now or None, start of the next window or None)"""
    latest = max((e - spare for s, e in windows(device, now) if s <= now and e - spare > now), default=None)
    return latest, next((s for s, e in windows(device, now) if s > now), None)


def stamp(t, device):
    return datetime.fromtimestamp(t, zone(device)).isoformat(timespec="minutes") if t else "none"


def moment(text, now):
    try:
        t = datetime.fromisoformat(text)
    except ValueError:
        raise Stop(f"until={text!r} is not a time like 2030-01-31T18:00+09:00") from None
    if t.tzinfo is None:
        raise Stop(f"until={text!r} has no time zone, write it like 2030-01-31T18:00+09:00")
    if t.timestamp() <= now:
        raise Stop(f"until={text!r} is in the past")
    return t.timestamp()


def parse(text):
    """'REQUEST dummy-1 until=... task="..."' as (kind, device, fields)."""
    try:
        words = shlex.split(text.strip())
    except ValueError as e:
        raise Stop(f"cannot read the message: {e}") from None
    if "\n" in text.strip() or not words or words[0] not in DESK_ASKS:
        raise Stop(f"a message is one line and starts with {', '.join(DESK_ASKS)}")
    kind, device, rest = words[0], None, words[1:]
    if kind != "LIST":
        if not rest or "=" in rest[0]:
            raise Stop(f"{kind} needs a device")
        device, rest = rest[0], rest[1:]
    fields = {}
    for w in rest:
        k, eq, v = w.partition("=")
        if not eq or k not in FIELDS[kind] or k in fields:
            raise Stop(f"{kind} does not know {w!r}")
        fields[k] = " ".join(v.split())
    missing = sorted(k for k in MUST[kind] if not fields.get(k))
    if missing:
        raise Stop(f"{kind} needs {', '.join(m + '=' for m in missing)}")
    if kind == "RETURN" and (fields["restored"] not in ("yes", "no") or fields["restored"] == "no" and not fields.get("state")):
        raise Stop('RETURN needs restored=yes, or restored=no state="WHAT IS LEFT"')
    return kind, device, fields


def session(rows, name):
    """The listed session with this name, the newest if there are several."""
    return max((r for r in rows if r.get("name") == name), key=lambda r: r.get("startedAt", 0), default=None)


def gone(rows, who):
    """Not listed, failed or stopped. A session without a process but with state done only rests."""
    row = next((r for r in rows if who.get("id") and r.get("sessionId") == who["id"]), None) \
        or (None if who.get("id") else session(rows, who["name"]))
    return row is None or row.get("state") in ("failed", "stopped")


class Desk:
    """One change of the ledger, under its lock. Lines for others are collected in self.out."""

    def __init__(self, table, devices, rows, now, spare):
        self.table, self.devices, self.rows, self.now, self.spare, self.out, self.log = table, devices, rows, now, spare, [], []

    def row(self, name):
        if name not in self.devices:
            raise Stop(f"unknown device {name!r}, known: {', '.join(sorted(self.devices)) or 'none'}")
        return self.table.setdefault(name, {"state": FREE, "holder": None, "last": "unknown", "queue": []})

    def note(self, name, what, who=None, **more):
        self.log.append(dict(at=stamp(self.now, self.devices[name]), device=name, what=what, who=who, **more))

    def lend(self, name, ask):
        """Give the device to a request. Its length counts from now, not from the time it was asked."""
        row, latest = self.row(name), limit(self.devices[name], self.now, self.spare)[0]
        until = min(self.now + ask["seconds"], latest)
        row.update(state=HELD, holder=dict(name=ask["name"], id=ask["id"], task=ask["task"], start=self.now, until=until, before=None))
        self.note(name, "GRANT", ask["name"], until=stamp(until, self.devices[name]), task=ask["task"])
        lacks = lacking(self.devices[name], ask["need"])
        return f"GRANT {name} until={stamp(until, self.devices[name])} last={json.dumps(row['last'], ensure_ascii=False)}" + \
            (f" missing={json.dumps(', '.join(lacks), ensure_ascii=False)}" if lacks else "")

    def next(self, name):
        """Lend a free device to the first in the queue that still exists."""
        row = self.row(name)
        while row["state"] == FREE and row["queue"] and limit(self.devices[name], self.now, self.spare)[0]:
            ask = row["queue"].pop(0)
            if gone(self.rows, ask):
                self.note(name, "LEFT_QUEUE", ask["name"], reason="session is gone")
            else:
                self.out.append(f"TO {ask['name']} {self.lend(name, ask)}")

    def request(self, name, fields, who, direct):
        need = [n.strip() for n in fields.get("need", "").split(",") if n.strip() and n.strip() != "none"]
        until = moment(fields["until"], self.now)
        ask = dict(who, need=need, task=fields["task"], seconds=until - self.now)
        names = sorted(self.devices) if name == "any" else [name]
        for n in names:
            holder = self.row(n)["holder"]
            if holder and holder["name"] == who["name"]:
                raise Stop(f"{who['name']} has {n} already: use EXTEND or RETURN")
            if any(q["name"] == who["name"] for q in self.row(n)["queue"]):
                raise Stop(f"{who['name']} waits for {n} already: the GRANT comes by itself")
        refused, open_ = [], []
        for n in names:
            d, row = self.devices[n], self.row(n)
            latest, later = limit(d, self.now, self.spare)
            never = [x for x in need if x in d.get("cannot", [])]
            if never:
                refused.append((n, f"cannot do {', '.join(never)}", None))
            elif row["state"] == DIRTY:
                refused.append((n, f"DIRTY: {row['last']}", None))
            elif not latest:
                refused.append((n, "outside its hours", later))
            else:
                open_.append(n)
        free = [n for n in open_ if self.row(n)["state"] == FREE and not self.row(n)["queue"]]
        if free:
            return self.lend(min(free, key=lambda n: len(lacking(self.devices[n], need))), ask)
        if open_ and direct:
            refused, open_ = [(n, "in use or waited for, and the manager is off", None) for n in open_], []
        if not open_:
            nexts = [t for _, _, t in refused if t]
            reason = "; ".join(r if len(refused) == 1 else f"{n}: {r}" for n, r, _ in refused)
            soon = min(((t, n) for n, _, t in refused if t), default=(None, names[0] if names else None))
            return f"REFUSE {name} reason={json.dumps(reason or 'no devices', ensure_ascii=False)} next=" + \
                (stamp(min(nexts), self.devices[soon[1]]) if nexts else "none")
        n = min(open_, key=lambda n: self.expected(n))
        when = self.expected(n)
        self.row(n)["queue"].append(ask)
        self.note(n, "WAIT", who["name"], task=ask["task"])
        return f"WAIT {n} position={len(self.row(n)['queue'])} expected={stamp(when, self.devices[n])}"

    def expected(self, name):
        row = self.row(name)
        return max(self.now, (row["holder"] or {}).get("until", self.now)) + sum(q["seconds"] for q in row["queue"])

    def held_by(self, name, who):
        row = self.row(name)
        if row["state"] != HELD or row["holder"]["name"] != who["name"] or \
                (row["holder"]["id"] and who.get("id") and row["holder"]["id"] != who["id"]):
            raise Stop(f"{who['name']} does not have {name}")
        return row

    def extend(self, name, fields, who):
        row, until = self.held_by(name, who), moment(fields["until"], self.now)
        latest = limit(self.devices[name], self.now, self.spare)[0]
        reason = f"{row['queue'][0]['name']} waits for it" if row["queue"] else \
            "that is outside its hours" if not latest or until > latest else None
        if reason:
            return f"REFUSE {name} reason={json.dumps(reason)} next=none"
        row["holder"].update(until=until)
        row["holder"].pop("asked", None), row["holder"].pop("told", None)
        self.note(name, "EXTEND", who["name"], until=stamp(until, self.devices[name]))
        return f"GRANT {name} until={stamp(until, self.devices[name])} last={json.dumps(row['holder']['before'] or row['last'], ensure_ascii=False)}"

    def give_back(self, name, fields, who):
        row = self.held_by(name, who)
        before = row["holder"]["before"]
        if fields["restored"] == "yes":
            row.update(state=FREE, holder=None, last=before or row["last"])
        else:
            row.update(state=DIRTY, holder=None, last=fields["state"])
        self.note(name, "RETURN", who["name"], restored=fields["restored"], last=row["last"])
        self.next(name)
        return f"{row['state'] if row['state'] == DIRTY else FREE} {name}"

    def listing(self):
        out = []
        for name in sorted(self.devices):
            row, d = self.row(name), self.devices[name]
            h = row["holder"]
            text = f"{name} {row['state']} last={json.dumps(row['last'], ensure_ascii=False)}"
            if h:
                text += f" holder={h['name']} until={stamp(h['until'], d)} task={json.dumps(h['task'], ensure_ascii=False)}"
            if row["queue"]:
                text += " queue=" + ",".join(q["name"] for q in row["queue"])
            out.append(text)
        return "\n".join(out) or "no devices"

    def sweep(self):
        """What the manager must look at. Nothing is taken from a holder that still exists."""
        for name in sorted(self.devices):
            row, d = self.row(name), self.devices[name]
            h = row["holder"]
            if h and gone(self.rows, h):
                row.update(state=DIRTY, holder=None, last=f"left by {h['name']}, which is gone; before: {h['before'] or 'not noted'}")
                self.note(name, "GONE", h["name"], last=row["last"])
                self.out.append(f"GONE {name} holder={h['name']}")
            elif h and self.now > h["until"] and not h.get("asked"):
                h["asked"] = self.now
                self.out.append(f"OVERDUE {name} holder={h['name']} until={stamp(h['until'], d)}")
            elif h and h.get("asked") and self.now - h["asked"] >= ANSWER_WITHIN and not h.get("told"):
                h["told"] = True
                self.out.append(f"UNANSWERED {name} holder={h['name']} until={stamp(h['until'], d)}")
            elif h and not h["before"] and self.now - h["start"] >= NO_STATE_AFTER and not h.get("reminded"):
                h["reminded"] = True
                self.out.append(f"NO_STATE {name} holder={h['name']}")
            self.next(name)


def lacking(device, need):
    """Things the borrower has to bring. They never prevent a loan."""
    return [n for n in need if n not in device.get("has", [])]


def change(devices, rows, now, spare, action):
    """Run action(desk) on the ledger. Returns its answer, then the lines for others."""
    with edit_table("ledger") as table:
        desk = Desk(table, devices, rows, now, spare)
        answer = action(desk)
    if desk.log:
        with open(home() / "ledger-history.jsonl", "a") as f:
            f.write("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in desk.log))
    return "\n".join(filter(None, [answer, *desk.out]))


def person(rows, name):
    row = session(rows, name)
    if not row:
        raise Stop(f"no session is named {name!r}: give the name that claude agents shows")
    return dict(name=name, id=row.get("sessionId"))


def message(devices, rows, now, spare, sender, text, direct=False):
    """Handle one message. The first line is the answer to the sender, TO lines go to others."""
    kind, name, fields = parse(text)
    if kind == "LIST":
        return change(devices, rows, now, spare, lambda d: d.listing())
    who = person(rows, sender)
    return change(devices, rows, now, spare, lambda d: {
        "REQUEST": lambda: d.request(name, fields, who, direct),
        "EXTEND": lambda: d.extend(name, fields, who),
        "RETURN": lambda: d.give_back(name, fields, who)}[kind]())


def before(devices, rows, now, spare, sender, name, state):
    """Note the state that the holder measured before its first change. The first note stays."""
    def do(d):
        row = d.held_by(name, person(rows, sender))
        if not state.strip():
            raise Stop("the state is empty")
        if row["holder"]["before"]:
            raise Stop(f"the state was noted already: {row['holder']['before']}")
        row["holder"]["before"] = " ".join(state.split())
        d.note(name, "STATE", sender, state=row["holder"]["before"])
        differs = row["last"] not in ("unknown", row["holder"]["before"])
        return f"NOTED {name}" + (f" differs from last={json.dumps(row['last'], ensure_ascii=False)}: "
                                  "tell the manager before you change anything" if differs else "")
    return change(devices, rows, now, spare, do)


def free(devices, rows, now, spare, name, state):
    """Only when the user said so to the manager itself."""
    def do(d):
        row = d.row(name)
        if row["state"] != DIRTY:
            raise Stop(f"{name} is {row['state']}, not DIRTY")
        row.update(state=FREE, last=" ".join(state.split()) or "freed by the user")
        d.note(name, "FREED", "user", last=row["last"])
        d.next(name)
        return f"FREE {name}"
    return change(devices, rows, now, spare, do)


def skip(devices, rows, now, spare, name, sender):
    """The GRANT did not reach the next session, which has not touched the device: go on with the one after."""
    def do(d):
        row = d.row(name)
        if row["state"] != HELD or row["holder"]["name"] != sender or row["holder"]["before"]:
            raise Stop(f"{sender} does not hold {name}, or has begun already")
        row.update(state=FREE, holder=None)
        d.note(name, "SKIPPED", sender)
        d.next(name)
        return f"SKIPPED {name}"
    return change(devices, rows, now, spare, do)


def sweep(devices, rows, now, spare):
    if not rows:
        raise Stop("the session list is empty, which cannot be right: nothing changed")
    return change(devices, rows, now, spare, lambda d: d.sweep()) or "IDLE desk"


def newcomers(rows, ours):
    """Live sessions that the kit did not start and that were not told about the manager yet. Told once."""
    with edit_table("told") as told:
        new = [r for r in rows if r.get("pid") and r.get("name") and r.get("sessionId")
               and r["name"] not in ours and r["sessionId"] not in told]
        told.update({r["sessionId"]: True for r in new})
    return "\n".join(r["name"] for r in new) or "IDLE nobody new"


def wanted_notices():
    out = {}
    for name, row in read_table("ledger").items():
        if row["state"] == DIRTY:
            out[f"dirty-{name}"] = (f"Check and free {name}", f"State: {row['last']}\nWaiting: {len(row['queue'])}\n"
                                    "When it is fine again, say so in the session lab-resource-manager.", None)
        elif (row["holder"] or {}).get("told"):
            out[f"overdue-{name}"] = (f"{name} is overdue", f"{row['holder']['name']} has it and does not answer.", None)
    return out
