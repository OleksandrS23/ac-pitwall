"""Everything about one driver: the race of each car, followed from the live data, and what each player did on this server so far.

The server tells where a car is and its last lap, but keeps no list of laps and no sector times. Book follows the cars and writes
those down. profiles() reads the statistics the server keeps (stats/players.json) and leaves out everything that identifies an account.
"""
import hashlib
import hmac
import json
import math
import re
import threading
import time

MARKS = 100            # points around the track where the time is noted, to compare a lap with the best one
SETTLE = 6000          # ms between crossing the line and the lap being counted
WAY = ("x", "z", "speed", "gear", "throttle", "brake")  # what is kept of a car all along a lap
NOW = ("speed", "gear", "rpm", "throttle", "brake", "inPit", "stops", "tyres", "compound", "licence", "finished")


def tidy(frame):
    """One frame of the server's public live timing, with the names and units used here (times in ms, gaps in s)."""
    def gap(v):
        if isinstance(v, str):  # "+1 Rd.": that many laps behind
            n = re.search(r"\d+", v)
            return {"laps": int(n[0])} if n else None
        return {"s": v} if isinstance(v, (int, float)) else None
    names = {"id": "id", "name": "n", "model": "m", "pos": "pos", "x": "x", "z": "z", "ts": "ts", "speed": "v", "gear": "g", "rpm": "rpm", "throttle": "thr", "brake": "brk", "laps": "lap", "at": "lf",
             "sector": "sec", "inPit": "pit", "stops": "stops", "tyres": "tyre", "compound": "tc", "best": "best", "last": "last", "finished": "fin", "licence": "lic"}
    cars = [{**{k: c.get(v) for k, v in names.items()}, "bot": c.get("k") != "player", "gap": gap(c.get("gap")), "int": gap(c.get("int"))} for c in frame.get("cars", [])]
    s = frame.get("session") or {}
    return {"key": f"{frame.get('track')}|{s.get('type')}|{s.get('name')}", "track": frame.get("track") or "", "kind": s.get("type") or "", "race": s.get("type") == "Race", "started": bool(s.get("started")), "left": s.get("timeLeft"), "length": frame.get("length") or 0, "cars": cars}


class Car:
    def __init__(self, who):
        self.who, self.laps, self.before = who, None, None
        self.start = None                       # when the lap now under way began, on the server's clock
        self.splits, self.trace = {}, [None] * (MARKS + 1)
        self.passed = None                      # ms of the lap before, from line to line
        self.done = self.waiting = None         # the lap that crossed the line, and the one that was counted, until both are here
        self.history, self.best, self.best_trace, self.best_splits = [], None, None, {}
        self.top = self.lap_top = self.revs = 0
        self.pitted = False
        self.way = []                           # the lap now under way, point by point, for laps.py


def crossed(a, b, x, z):
    """When a car went past a point between two positions."""
    d, e = math.hypot(a["x"] - x, a["z"] - z), math.hypot(b["x"] - x, b["z"] - z)
    return a["ts"] + (b["ts"] - a["ts"]) * (d / (d + e) if d + e else 1)


def between(a, b, t, at):
    """A point of the way that lies between two others, at the time t."""
    u = (t - a["ts"]) / (b["ts"] - a["ts"])
    return (at, t, *(a[k] + (b[k] - a[k]) * u if k in ("x", "z") else (a if u < .5 else b)[k] for k in WAY))


class Book:
    def __init__(self, drove=None, ended=None, before=None, every=None):
        """before: the key, left and started of the session that went on when Pitwall stopped, from Laps.seen."""
        self.drove, self.ended, self.outline = drove, ended, None  # told about every whole lap of a person, and session end
        self.every, self.people = every, False  # told about every whole lap of anybody, as long as there are people
        self.cars, self.frame = {}, None
        self.key, self.left, self.started = [(before or {}).get(k) for k in ("key", "left", "started")]
        self.fresh = True                       # no session was seen yet
        self.points, self.line = [], None       # where the sectors end, and the start line
        self.lock = threading.Lock()

    def marks(self, outline):
        marks, self.outline = (outline or {}).get("marks") or [], outline
        self.points = [(m["x"], m["z"]) for m in marks if m.get("kind") == "sector"]
        self.line = next(((m["x"], m["z"]) for m in marks if m.get("kind") == "start"), None)

    def clear(self):
        end = False
        with self.lock:
            end = bool(self.key and self.ended)
            self.cars, self.frame, self.key = {}, None, None
        if end:
            self.ended()

    def add(self, f):
        end = False
        with self.lock:
            if self.fresh and self.key and not f["kind"]:  # the normal server needs a moment until it says which session is on
                return
            self.fresh = False
            again = f["key"] != self.key or (f["left"] is not None and self.left is not None and f["left"] > self.left + 5) or (f["started"] and not self.started)
            if again:
                end = bool(self.key is not None and self.ended)
                self.cars = {}
            self.people = any(not c["bot"] for c in f["cars"])
            self.key, self.left, self.started, self.frame = f["key"], f["left"], f["started"], f
            for c in f["cars"]:
                who = (c["name"], c["model"], c["bot"])
                car = self.cars.get(c["id"])
                if not car or car.who != who or (car.laps or 0) > (c["laps"] or 0):
                    car = self.cars[c["id"]] = Car(who)
                self._follow(car, c)
            here = {c["id"] for c in f["cars"]}
            self.cars = {k: v for k, v in self.cars.items() if k in here}
        if end:
            self.ended()

    def _follow(self, car, c):
        a = car.before
        car.top, car.lap_top, car.revs = max(car.top, c["speed"] or 0), max(car.lap_top, c["speed"] or 0), max(car.revs, c["rpm"] or 0)
        car.pitted = car.pitted or bool(c["inPit"])
        if a and c["ts"] > a["ts"]:
            if c["ts"] - a["ts"] > 3000 or math.hypot(c["x"] - a["x"], c["z"] - a["z"]) > 400:  # no data for a while, or put back to the pits
                car.start, car.passed, car.splits, car.trace, car.way = None, None, {}, [None] * (MARKS + 1), []
            elif a["at"] > 0.8 and c["at"] < 0.2:
                t = crossed(a, c, *self.line) if self.line else c["ts"]
                if car.start is not None:
                    car.trace[MARKS] = t - car.start
                    car.done = {"at": t, "splits": car.splits, "trace": car.trace, "way": [*car.way, between(a, c, t, 1)]}
                car.passed = None if car.start is None else round(t - car.start)
                car.start, car.splits, car.trace = t, {}, [None] * (MARKS + 1)
                car.trace[0] = 0
                car.way = [between(a, c, t, 0), (c["at"], c["ts"], *(c[k] for k in WAY))]
                self._marks(car, {"at": 0, "ts": t}, c)
            elif a["at"] < 0.2 and c["at"] > 0.8:  # backwards over the line
                car.start, car.way = None, []
            else:
                if c["sector"] != a["sector"] and c["at"] > a["at"] and self.points and car.start is not None:
                    n = min(range(len(self.points)), key=lambda i: math.hypot(self.points[i][0] - c["x"], self.points[i][1] - c["z"]))
                    car.splits.setdefault(n, crossed(a, c, *self.points[n]) - car.start)
                self._marks(car, a, c)
                if car.start is not None and (not c["bot"] or self.every and self.people):
                    car.way.append((c["at"], c["ts"], *(c[k] for k in WAY)))
        if car.laps is not None and (c["laps"] or 0) == car.laps + 1 and c["last"]:
            lap = {"n": c["laps"], "ms": c["last"], "pos": c["pos"], "gap": c["int"], "top": car.lap_top, "pit": car.pitted}
            car.history = car.history[-199:] + [lap]
            car.waiting = {"at": c["ts"], "lap": lap}
            car.lap_top, car.pitted = 0, bool(c["inPit"])
        car.laps = c["laps"] or 0
        if car.done and car.waiting:
            if abs(car.done["at"] - car.waiting["at"]) < SETTLE:
                self._settle(car, car.waiting["lap"], car.done, c["id"])
                car.done = car.waiting = None
            elif car.done["at"] < car.waiting["at"]:
                car.done = None
            else:
                car.waiting = None
        if not a or c["ts"] > a["ts"]:
            car.before = {k: c[k] for k in ("ts", "at", "sector", *WAY)}

    @staticmethod
    def _marks(car, a, c):
        if car.start is None or c["at"] <= a["at"]:
            return
        for k in range(math.ceil(a["at"] * MARKS), math.floor(c["at"] * MARKS) + 1):
            if car.trace[k] is None:
                car.trace[k] = a["ts"] + (k / MARKS - a["at"]) / (c["at"] - a["at"]) * (c["ts"] - a["ts"]) - car.start

    def _settle(self, car, lap, done, ident):
        ends = [done["splits"].get(i) for i in range(len(self.points))]
        whole = abs(done["trace"][MARKS] - lap["ms"]) < 1500  # a first lap from the grid starts before the line
        if ends and whole and None not in ends and ends == sorted(ends) and ends[-1] < lap["ms"]:
            lap["sectors"] = [round(b - a) for a, b in zip([0, *ends], [*ends, lap["ms"]])]
            for i, ms in enumerate(lap["sectors"]):
                car.best_splits[i] = min(ms, car.best_splits.get(i, ms))
        if whole and (car.best is None or lap["ms"] < car.best):
            car.best, car.best_trace = lap["ms"], done["trace"]
        if whole and self.drove and not car.who[2]:
            self.drove(car.who, lap, done["way"], self.frame["length"], self.outline,
                       {"track": self.frame.get("track") or "", "kind": self.frame.get("kind") or "", "key": self.key, "left": self.left, "started": self.started})
        if whole and self.every and self.people:
            self.every(ident, car.who, lap, done["way"], self.frame["length"], self.outline, {"track": self.frame.get("track") or "", "kind": self.frame.get("kind") or ""})

    @staticmethod
    def _delta(car, c, t):
        """Seconds ahead (-) or behind (+) another lap, at this point of the track. t: when that one was at each mark."""
        k = c["at"] * MARKS
        if not t or car.start is None or c["inPit"]:
            return None
        i = int(k)
        if i >= MARKS or t[i] is None or t[i + 1] is None:
            return None
        return round((c["ts"] - car.start - (t[i] + (t[i + 1] - t[i]) * (k - i))) / 1000, 2)

    def _against(self, car, c, own, best):
        """The lap under way next to the best one of this driver and the fastest one here: lost is ms lost (+) or won (-) from each mark to the next."""
        if car.best_trace and not (own and own["ms"] <= car.best):
            own = {"ms": car.best, "t": car.best_trace}
        out = {"lap": None if car.start is None or c["inPit"] else round(car.start), "before": car.passed}
        for k, lap in (("own", own), ("best", best)):
            if lap:
                t, now = lap["t"], car.trace
                out[k] = {"name": lap.get("name"), "ms": lap["ms"], "delta": self._delta(car, c, t),
                          "lost": [None if None in (now[i], now[i + 1], t[i], t[i + 1]) else round(now[i + 1] - now[i] - t[i + 1] + t[i]) for i in range(MARKS)]}
        return out

    def driver(self, ident, own=None, best=None):
        """own, best: kept laps to measure this one against, from Laps.marks()."""
        with self.lock:
            f = self.frame
            c = next((x for x in f["cars"] if x["id"] == ident), None) if f else None
            if not c or ident not in self.cars:
                return None
            car, order = self.cars[ident], sorted(f["cars"], key=lambda x: x["pos"])
            i = order.index(c)

            def other(k, gap):
                if not 0 <= k < len(order):
                    return None
                o = order[k]
                metres = abs((o["laps"] or 0) + o["at"] - (c["laps"] or 0) - c["at"]) * f["length"]
                return {"id": o["id"], "name": o["name"], "bot": o["bot"], "gap": gap, "last": o["last"], "best": o["best"], "metres": round(metres) if f["race"] and f["length"] else None}
            splits = [car.splits.get(n) for n in range(len(self.points))]
            live = [None if b is None or a is None else round(b - a) for a, b in zip([0, *splits], splits)]
            fastest = {}
            for x in self.cars.values():
                for n, ms in x.best_splits.items():
                    fastest[n] = min(ms, fastest.get(n, ms))
            against = self._against(car, c, own, best)
            mine = [car.best_splits.get(n) for n in range(len(self.points) + 1)] if self.points else []
            return {"id": ident, "name": c["name"], "model": c["model"], "bot": c["bot"], "pos": c["pos"], "of": len(order), "race": f["race"], "laps": c["laps"], "last": c["last"], "best": c["best"],
                    **{k: c[k] for k in NOW}, "at": c["at"], "top": car.top, "revs": car.revs, "gap": c["gap"],
                    "ahead": other(i - 1, c["int"]), "behind": other(i + 1, order[i + 1]["int"] if i + 1 < len(order) else None),
                    "lap": {"ms": round(c["ts"] - car.start) if car.start is not None else None, "delta": (against.get("own") or {}).get("delta"), "sectors": live},
                    "against": against,
                    "sectors": mine, "fastest": [fastest.get(n) for n in range(len(mine))], "ideal": sum(mine) if mine and None not in mine else None,
                    "history": car.history[-60:]}


# ---------------------------------------------------------------- what the players did so far

def safety(p):
    """The server's own rating, 0 to 5, from the incidents of the last few hundred km. None before 20 km."""
    km = p.get("RecentKm") or 0
    if km < 20:
        return None
    n = max(0.0, min(5.0, 5 - (p.get("RecentIncidents") or 0) / km * 8))
    return {"class": "A" if n >= 4 else "B" if n >= 3 else "C" if n >= 2 else "D" if n >= 1 else "R", "points": round(n, 1)}


def alias(secret, account):
    """A name for an account that says nothing about it, and is another one on every server."""
    return hmac.new(secret.encode(), str(account).encode(), hashlib.sha256).hexdigest()[:12]


def profiles(file, secret, tracks, cars):
    """tracks: name of each track by "folder-layout". cars: name of each car by folder."""
    try:
        data = json.loads(file.read_text("utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for account, p in data.items() if isinstance(data, dict) else ():
        if not isinstance(p, dict) or not p.get("Laps"):
            continue
        times = []
        for key, t in (p.get("Tracks") or {}).items():
            track, _, car = key.partition("|")
            times.append({"key": track, "track": tracks.get(track, track), "car": cars.get(car, car), "model": car, "ms": (t.get("Best") or {}).get("Ms"), "at": str((t.get("Best") or {}).get("Date") or "")[:10], "laps": t.get("Laps", 0), "clean": t.get("CleanLaps", 0)})
        out.append({"id": alias(secret, account), "name": p.get("Name") or "?", "km": round(p.get("Km") or 0), "seen": str(p.get("LastSeen") or "")[:10], "safety": safety(p), "times": sorted(times, key=lambda t: -t["laps"]),
                    "known": p["Laps"], **{k: p.get(v, 0) for k, v in (("laps", "Laps"), ("clean", "CleanLaps"), ("races", "Races"), ("finishes", "Finishes"), ("wins", "Wins"), ("podiums", "Podiums"), ("contacts", "CarContacts"), ("walls", "WallContacts"), ("cuts", "Cuts"))}})
    return sorted(out, key=lambda p: (-p["wins"], -p["podiums"], -p["km"]))


class Follower(threading.Thread):
    """Keeps the book while the friends' page is on, so that a lap is there even if nobody was looking."""

    def __init__(self, app, running):
        super().__init__(daemon=True)
        self.app, self.running, self.book = app, running, Book(app.laps.drove, self._ended, app.laps.seen, app.botlaps.drove)
        self.asked, self.known, self.outline, self.accounts, self.silent = -99, None, 0, {}, 0

    def _ended(self):
        self.app.botlaps.end()
        self.app.laps.end_session()

    def look(self):
        """Seconds until the next look."""
        if not self.app.friends.load()["on"] or not self.running():
            self.book.clear()
            self.known, self.silent = None, 0
            return 5
        frame = self.app.try_ask("/api/live/state")
        if not frame:
            if self.book.key:
                self.silent = self.silent or time.monotonic()
                if time.monotonic() - self.silent > 30:
                    self.book.clear()
                    self.known, self.silent = None, 0
            return 3
        self.silent = 0
        f = tidy(frame)
        track = f["key"].split("|")[0]
        if (track != self.known or not self.book.line) and time.monotonic() > self.outline:
            self.outline, self.known = time.monotonic() + 5, track
            self.book.marks(self.app.get_map({}))
        self.book.add(f)
        self.app.botlaps.look(f)
        people = any(not c["bot"] for c in f["cars"])
        return 0.2 if people or time.monotonic() - self.asked < 15 else 3

    def run(self):
        while True:
            try:
                wait = self.look()
            except Exception as e:  # the live timing may be turned off in the server's settings
                print("drivers:", type(e).__name__, e, flush=True)
                wait = 30
            time.sleep(wait)

    def driver(self, ident, own=None, best=None):
        self.asked = time.monotonic()
        return self.book.driver(ident, own, best)
