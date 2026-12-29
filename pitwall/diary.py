"""What every driver did on each day, so that a week can be put next to the week before.

The server only keeps totals (stats/players.json, also when Pitwall itself writes it). Here the difference between two looks at that
file goes to the day it happened on. The time of each lap comes from the live data, and only counts once the file says that it had no
cuts. What is known from before the first look is taken along: the best laps that have a date, and the results of the races.

The day that goes on is in Pitwall's own state folder (diary.json). The days that are over go to one file for each month, in the folder
of the past races when that one is on another disk (/archive), so that a disk that sleeps is woken up once a day and not all the time.
"""
import calendar
import json
import re
import threading
import time
from datetime import date, timedelta

from .drivers import alias, safety
from .web import save_private

STEP = 3
SPANS = {"day": 1, "week": 7, "month": 30, "half": 182, "year": 365}
COUNTS = {"laps": "Laps", "clean": "CleanLaps", "races": "Races", "finishes": "Finishes", "wins": "Wins", "podiums": "Podiums", "contacts": "CarContacts", "walls": "WallContacts", "cuts": "Cuts"}
MONTH = re.compile(r"\d{4}-\d{2}")
WAIT = 300  # seconds a lap waits for the file to say whether it counts


def day_of(at):
    return time.strftime("%Y-%m-%d", time.localtime(at))


def window(span, now):
    """The first day of a period, the first one of the period before it, and today. Both have the same number of days."""
    today, n = date.fromisoformat(day_of(now)), SPANS[span]
    return str(today - timedelta(n - 1)), str(today - timedelta(2 * n - 1)), str(today)


def stamp(text):
    """'2026-12-29T15:28:49.123Z' in seconds, or None."""
    try:
        return calendar.timegm(time.strptime(str(text)[:19], "%Y-%m-%dT%H:%M:%S"))
    except ValueError:
        return None


def brief(p):
    """What has to be remembered of a player to see later what is new."""
    return {"km": p.get("Km") or 0, **{k: p.get(v) or 0 for k, v in COUNTS.items()}, "tracks": {k: [t.get("Laps") or 0, t.get("CleanLaps") or 0] for k, t in (p.get("Tracks") or {}).items()}}


class Diary(threading.Thread):
    def __init__(self, app, state, folder=None):
        super().__init__(daemon=True)
        self.app, self.file, self.lock = app, state / "diary.json", threading.RLock()
        self.own, self.apart = state / "diary", bool(folder and folder.is_dir())
        self.folder = folder / "diary" if self.apart else self.own
        self.days, self.seen, self.since, self.changed = None, None, None, set()  # days: {day: {account: what they did}}
        self.stamp, self.looked, self.flushed = None, None, None
        self.cars, self.laps = {}, {}  # the laps of each car, and the times that wait for the file

    # ------------------------------------------------------------ the files

    def _month(self, folder, month):
        p = folder / f"{month}.json"
        try:
            d = json.loads(p.read_text("utf-8"))
            if isinstance(d, dict) and all(isinstance(x, dict) for x in d.values()):
                return d
        except FileNotFoundError:
            return {}
        except ValueError:
            pass
        p.replace(p.with_suffix(".broken"))  # not ours to throw away
        return {}

    def load(self):
        """Everything that is known, once. A disk that cannot be read stops it, so that nothing is written over."""
        if self.days is not None:
            return
        days = {}
        for folder in dict.fromkeys((self.own, self.folder)):  # the own one first: from before there was a folder apart
            for p in sorted(folder.glob("*.json")) if folder.is_dir() else ():
                if MONTH.fullmatch(p.stem):
                    days |= self._month(folder, p.stem)
        try:
            d = json.loads(self.file.read_text("utf-8"))
            now, seen, since = dict(d["days"]), dict(d["seen"]), float(d["since"])
        except FileNotFoundError:
            now, seen, since = {}, None, None
        except (ValueError, KeyError, TypeError):
            self.file.replace(self.file.with_suffix(".broken"))
            now, seen, since = {}, None, None
        self.days, self.changed, self.seen, self.since = days | now, set(now), seen, since

    def save(self):
        save_private(self.file, {"since": self.since, "seen": self.seen, "days": {d: self.days[d] for d in sorted(self.changed)}})

    def flush(self, today):
        """The days that are over go to the file of their month."""
        over = {d for d in self.changed if d < today}
        if self.apart and self.own.is_dir():
            old = {p.stem for p in self.own.glob("*.json") if MONTH.fullmatch(p.stem)}
            over |= {d for d in self.days if d[:7] in old and d < today}
        if not over:
            return
        self.folder.mkdir(mode=0o700, exist_ok=True)
        for month in sorted({d[:7] for d in over}):
            save_private(self.folder / f"{month}.json", self._month(self.folder, month) | {d: self.days[d] for d in sorted(over) if d[:7] == month})
        self.changed -= over
        self.save()
        for p in self.own.glob("*.json") if self.apart and self.own.is_dir() else ():
            p.unlink()

    # ------------------------------------------------------------ writing down

    def _of(self, day, account):
        self.changed.add(day)
        return self.days.setdefault(day, {}).setdefault(account, {})

    def _best(self, day, account, key, ms):
        """True when it is their best one of that day."""
        t = (self.days.get(day, {}).get(account) or {}).get("tracks", {}).get(key)
        if not ms or t and t[2] and t[2] <= ms:
            return False
        self._of(day, account).setdefault("tracks", {}).setdefault(key, [0, 0, None])[2] = ms
        return True

    def _dated(self, data, now):
        """The best laps that the file has a date for: the one of all time, and with AssettoServer-AI-Race the one of each of the last 8 weeks."""
        new = False
        for account, p in data.items():
            for key, t in (p.get("Tracks") or {}).items():
                weeks = t.get("Weeks")
                for b in [t.get("Best"), *(weeks.values() if isinstance(weeks, dict) else ())]:
                    at = stamp(b.get("Date")) if isinstance(b, dict) else None
                    if at and 0 < at < now + 86400:
                        new |= self._best(day_of(at), account, key, b.get("Ms"))
        return new

    def _before(self, data):
        """The races from before the first look: how they ended, and how many laps. More is not known of them."""
        names = {}
        for account, p in sorted(data.items(), key=lambda x: str(x[1].get("LastSeen") or "")):
            names[p.get("Name")] = account
        known = self.app.league.load()["races"]
        races = [(r["at"], r["track"], r["class"], [(x.get("account") or names.get(x["name"]), n, x["laps"] or 0) for n, x in enumerate(r["rows"], 1) if not x["bot"]]) for r in known]
        for r in self.app.archive.list():
            if not any((r["track"], r["class"]) == x[1:3] and abs(r["at"] - x[0]) < 90 for x in races):
                races.append((r["at"], r["track"], r["class"], [(names.get(p["name"]), p["place"], 0) for p in r["people"]]))
        for at, _, _, people in races:
            for account, place, laps in people:
                if account in data:
                    p = self._of(day_of(at), account)
                    for k, n in (("races", 1), ("wins", int(place == 1)), ("podiums", int(place <= 3)), ("older", laps)):
                        p[k] = p.get(k, 0) + n

    def _read(self):
        """The statistics of the server when they changed since the last look, else None."""
        file = self.app.store.root / "stats/players.json"
        try:
            s = file.stat()
            if self.stamp == (s.st_mtime_ns, s.st_size):
                return None
            data = json.loads(file.read_text("utf-8"))
        except FileNotFoundError:
            s, data = None, {}
            if self.stamp == ():
                return None
        except ValueError:  # half written: the next look finds it whole
            return None
        self.stamp = (s.st_mtime_ns, s.st_size) if s else ()
        return {k: p for k, p in data.items() if isinstance(p, dict)} if isinstance(data, dict) else {}

    def follow(self, state, now):
        """Note the time of every lap that people do. Whether it counts is only known from the file."""
        for c in state.get("cars") or []:
            if c.get("bot") or not c.get("guid"):
                continue
            who, laps = (str(c["guid"]), c.get("model")), c.get("laps") or 0
            if laps == self.cars.get(who, laps) + 1 and c.get("last"):
                self.laps.setdefault(who, []).append((now, round(c["last"] * 1000)))
            self.cars[who] = laps

    def look(self, state, now):
        """Once every few seconds. state: what the server says about the cars, or None."""
        with self.lock:
            self.load()
            if state:
                self.follow(state, now)
            data, today = self._read(), day_of(now)
            if data is not None:
                first, on = self.seen is None, self.app.friends.load()["stats"]
                new = self._dated(data, now) if on else False
                if first:
                    self.since = now
                    self._before(data)
                elif on:
                    new = self._add(data, now) or new
                seen = {k: brief(p) for k, p in data.items()}
                if first or new or seen != self.seen:
                    self.seen = seen
                    self.save()
                if on:
                    self._traced(lambda: self.app.laps.check(data, now))
                self.looked = now
            self.laps = {k: left for k, v in self.laps.items() if (left := [x for x in v if now - x[0] < WAIT])}
            if self.flushed != today:
                self.flush(today)
                self._traced(self.app.laps.flush)
                self.flushed = today

    def _add(self, data, now):
        """What is new in the file goes to today, or, when nobody looked for a while, to the day the driver was last here."""
        some = False
        for account, p in data.items():
            is_, was = brief(p), self.seen.get(account)
            if was and any(is_[k] < was[k] for k in ("km", *COUNTS)):
                was = None  # the statistics started again
            was = was or {"km": 0, **dict.fromkeys(COUNTS, 0), "tracks": {}}
            diff = {k: is_[k] - was[k] for k in ("km", *COUNTS) if is_[k] > was[k]}
            if not diff:
                continue
            at = now
            if not self.looked or now - self.looked > 3600:
                at = min(now, max(stamp(p.get("LastSeen")) or now, self.looked or self.since))
            some, d = True, self._of(day_of(at), account)
            for k, n in diff.items():
                d[k] = round(d.get(k, 0) + n, 3)
            points = safety(p)
            if points:
                d["safety"] = points["points"]
            for key, (laps, clean) in is_["tracks"].items():
                a, b = was["tracks"].get(key, (0, 0))
                if laps <= a:
                    continue
                t = d.setdefault("tracks", {}).setdefault(key, [0, 0, None])
                t[0], t[1] = t[0] + laps - a, t[1] + clean - b
                who = (account, key.partition("|")[2])
                mine, self.laps[who] = self.laps.get(who, [])[:laps - a], self.laps.get(who, [])[laps - a:]
                # a lap with cuts is not even in the live data, except in a race. With some of both nobody knows which is which
                if mine and clean - b in (laps - a, len(mine)):
                    for when, ms in mine:
                        self._best(day_of(when), account, key, ms)
                        self._traced(lambda ms=ms: self.app.laps.counted(account, p.get("Name"), key, ms, now))
                elif mine and clean - b == 0:
                    for _, ms in mine:
                        self._traced(lambda ms=ms: self.app.laps.marked_cut(p.get("Name"), key, ms))
        return some

    @staticmethod
    def _traced(work):
        """The laps point by point (laps.py) are an extra: what goes wrong there must not stop the counting."""
        try:
            work()
        except Exception as e:
            print("laps:", type(e).__name__, e, flush=True)

    # ------------------------------------------------------------ for the friends' page

    def _sum(self, first, last):
        """{account: everything they did from one day to another}."""
        out = {}
        for day in sorted(d for d in self.days if first <= d <= last):
            for account, d in self.days[day].items():
                p = out.setdefault(account, {"km": 0, "older": 0, **dict.fromkeys(COUNTS, 0), "safety": None, "tracks": {}})
                for k in ("km", "older", *COUNTS):
                    p[k] += d.get(k, 0)
                p["safety"] = d.get("safety", p["safety"])
                for key, (laps, clean, ms) in (d.get("tracks") or {}).items():
                    t = p["tracks"].setdefault(key, {"laps": 0, "clean": 0, "ms": None, "at": ""})
                    t["laps"], t["clean"] = t["laps"] + laps, t["clean"] + clean
                    if ms and ms < (t["ms"] or ms + 1):
                        t["ms"], t["at"] = ms, day
        return out

    def profiles(self, span, people, secret, tracks, cars, now):
        """The same as drivers.profiles(), for one period, with 'was': the same for the period before. people: that list for all time.
        Whoever has nothing in either is left out. whole: whether every day of both was written down as it happened."""
        with self.lock:
            self.load()
            first, before, today = window(span, now)
            is_, was = self._sum(first, today), self._sum(before, str(date.fromisoformat(first) - timedelta(1)))
            since = day_of(self.since) if self.since else today
        blank = {"km": 0, "older": 0, **dict.fromkeys(COUNTS, 0), "safety": None, "tracks": {}}

        def tell(d):
            times = [{"key": k.partition("|")[0], "track": tracks.get(k.partition("|")[0], k.partition("|")[0]), "car": cars.get(k.partition("|")[2], k.partition("|")[2]), "model": k.partition("|")[2], **t} for k, t in d["tracks"].items()]
            s = d["safety"]
            return {"km": round(d["km"]), "laps": d["laps"] + d["older"], "known": d["laps"], **{k: d[k] for k in COUNTS if k != "laps"}, "times": sorted(times, key=lambda t: -t["laps"]),
                    "safety": None if s is None else {"class": "A" if s >= 4 else "B" if s >= 3 else "C" if s >= 2 else "D" if s >= 1 else "R", "points": s}}
        account = {alias(secret, a): a for a in is_.keys() | was.keys()}
        out = [{"id": p["id"], "name": p["name"], "seen": p["seen"], **tell(is_.get(account[p["id"]], blank)), "was": tell(was[account[p["id"]]]) if account[p["id"]] in was else None} for p in people if p["id"] in account]
        start = lambda d: int(time.mktime(date.fromisoformat(d).timetuple()))  # noqa: E731
        return {"from": start(first), "before": start(before), "since": since, "whole": since < before, "drivers": sorted(out, key=lambda p: (-p["wins"], -p["podiums"], -p["races"], -p["km"]))}

    def run(self):
        while True:
            try:
                running = self.app.guard.status()["running"]
                self.look(self.app.try_ask("/api/admin/state") if running else None, time.time())
            except Exception as e:
                print("diary:", type(e).__name__, e, flush=True)
            time.sleep(STEP)
