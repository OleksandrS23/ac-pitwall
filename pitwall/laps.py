"""The best lap of each driver, point by point, to see where on the track the time goes.

drivers.py follows the cars and hands over every whole lap (drove). Whether it counts is only known from the statistics of the server,
which diary.py reads (counted, check). Kept for each driver and car are the best lap and the last one that counted.

The laps of today are in Pitwall's own state folder (laps.json). Once a day they go to one file for each track, in the folder of the
past races when that one is on another disk (/archive), so that a disk that sleeps is not woken up for every lap.
"""
import bisect
import gzip
import hashlib
import json
import math
import re
import shutil
import threading
import time
import zlib

from .archive import shape
from .drivers import MARKS, alias
from .web import save_private

WAIT = 300              # seconds a lap waits for the statistics to say that it counts
HOLE = 2500             # ms without news of the car: such a lap cannot be compared
EVERY = 10              # metres between two points
FEWEST, MOST = 100, 1500
CORNER = 15             # km/h that a car has to lose and win again until it is a corner
FLAT = 3                # km/h below the top speed: from there on it is slowing down
NAME = re.compile(r"[0-9a-f]{16}")


def ways(length):
    """How many steps a lap is cut into. The same for every lap of a track."""
    return max(FEWEST, min(MOST, round(length / EVERY))) if length else 400


def trace(samples, ms, length):
    """A lap at even steps along the track, or None when too much of it is missing.
    samples: [(part of the lap 0-1, server ms, x, z, km/h, gear, throttle 0-1 or None, brake or None)], from one line to the next."""
    s = []
    for p in samples:
        if not s or p[0] > s[-1][0] and p[1] > s[-1][1]:
            s.append(p)
    if len(s) < 20 or s[0][0] or s[-1][0] != 1 or any(b[1] - a[1] > HOLE or b[0] - a[0] > .1 for a, b in zip(s, s[1:])):
        return None
    n, at, zero, scale = ways(length), [p[0] for p in s], s[0][1], ms / (s[-1][1] - s[0][1])

    def slope(i, k):
        a, b = s[max(0, i - 1)], s[min(len(s) - 1, i + 1)]
        return (b[k] - a[k]) / (b[0] - a[0])
    out = {"n": n, "t": [], "x": [], "z": [], "v": [], "g": [], "thr": [], "brk": []}
    for k in range(n + 1):
        i = min(max(0, bisect.bisect_right(at, k / n) - 1), len(s) - 2)
        a, b = s[i], s[i + 1]
        h = b[0] - a[0]
        u = (k / n - a[0]) / h
        near = a if u < .5 else b
        out["t"].append(round((a[1] + (b[1] - a[1]) * u - zero) * scale))
        for name, c in (("x", 2), ("z", 3)):  # a smooth line, since the points are far from each other at speed
            out[name].append(round((2 * u**3 - 3 * u**2 + 1) * a[c] + (u**3 - 2 * u**2 + u) * h * slope(i, c) + (3 * u**2 - 2 * u**3) * b[c] + (u**3 - u**2) * h * slope(i + 1, c), 1))
        out["v"].append(round((a[4] or 0) + ((b[4] or 0) - (a[4] or 0)) * u))
        out["g"].append(near[5])
        out["thr"].append(None if a[6] is None or b[6] is None else round((a[6] + (b[6] - a[6]) * u) * 100))
        out["brk"].append(None if near[7] is None else int(near[7] > .02))
    for name in ("thr", "brk"):  # the normal and the original server do not tell the pedals
        if None in out[name]:
            out[name] = None
    return out


# ---------------------------------------------------------------- two laps next to each other

def turns(v):
    """[(where the speed is highest before it, where it is lowest)] of each corner, from the speed along a lap."""
    out, high, low, down = [], 0, 0, False
    for i, x in enumerate(v):
        if down:
            if x < v[low]:
                low = i
            elif x > v[low] + CORNER:
                out.append((high, low))
                high, down = i, False
        elif x >= v[high]:
            high = i
        elif x < v[high] - CORNER:
            low, down = i, True
    # one that goes on after the line is the first of the next lap, and shows up there
    return out + ([(high, low)] if down and low < len(v) - 1 else [])


def fit(lap, n):
    """The same lap with another number of steps: the length of the track may have been told differently."""
    if lap["n"] == n:
        return lap
    out = {"n": n}
    for k, line in lap.items():
        if isinstance(line, list):
            at = [i * lap["n"] / n for i in range(n + 1)]
            out[k] = [line[round(p)] if k in ("g", "brk") else line[int(p)] + (line[min(lap["n"], int(p) + 1)] - line[int(p)]) * (p % 1) for p in at]
        elif k != "n":
            out[k] = line
    return out


def compare(a, b, length, marks=()):
    """Where a loses time to b. gap: ms behind (+) or ahead (-) at every step. parts: what happened from one braking point to the next."""
    b = fit(b, a["n"])
    n, gap = a["n"], [x - y for x, y in zip(a["t"], b["t"])]
    metres = lambda steps: round(steps / n * length)  # noqa: E731
    named = []
    for m in marks or ():
        if m.get("kind") == "section" and m.get("name"):
            named.append((min(range(n + 1), key=lambda i: math.hypot(b["x"][i] - m["x"], b["z"][i] - m["z"])), m["name"]))

    def slows(lap, first, low):
        """Where a driver stops going faster before a corner: the last point near the top speed."""
        top = max(lap["v"][first:low + 1])
        return max(i for i in range(first, low + 1) if lap["v"][i] >= top - FLAT)

    def brakes(lap, first, low):
        """Where the brake is pressed for that corner. Without the pedals, or without braking, there is nothing to say."""
        i = low
        while i > first and not lap["brk"][i]:
            i -= 1
        while i > first and lap["brk"][i - 1]:
            i -= 1
        return i if lap["brk"][i] and i > first else None

    def full(lap, low, last):
        return next((i for i in range(low, last + 1) if lap["thr"][i] >= 95), None)
    found, starts, before = turns(b["v"]), [], 0
    for high, low in found:
        starts.append((min(slows(a, before, low), slows(b, before, low)), low, before))
        before = low
    parts = [{"kind": "straight", "from": 0, "to": starts[0][0] if starts else n}] if not starts or starts[0][0] else []
    for i, (start, low, before) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else n
        own = min((m for m in named if start <= m[0] <= end), key=lambda m: abs(m[0] - low), default=None)
        p = {"kind": "corner", "no": i + 1, "name": own and own[1], "from": start, "to": end, "low": low, "slowest": [round(min(x["v"][start:end + 1])) for x in (a, b)]}
        if a.get("brk") and b.get("brk"):
            x, y = brakes(a, before, low), brakes(b, before, low)
            p["brake"] = None if x is None or y is None else metres(x - y)  # less than 0: earlier
        else:
            p["brake"] = metres(slows(a, before, low) - slows(b, before, low))
        if a.get("thr") and b.get("thr"):
            x, y = full(a, low, end), full(b, low, end)
            p["throttle"] = None if x is None or y is None else metres(x - y)
        parts.append(p)
    for p in parts:
        p["ms"] = gap[p["to"]] - gap[p["from"]]
        if p["kind"] == "corner":
            p["out"] = gap[p["to"]] - gap[p["low"]]  # how much of it after the slowest point
    return {"gap": gap, "parts": parts}


# ---------------------------------------------------------------- keeping them

class Laps:
    def __init__(self, app, state, folder=None):
        self.app, self.file, self.lock = app, state / "laps.json", threading.RLock()
        self.own, self.apart = state / "laps", bool(folder and folder.is_dir())
        self.folder = folder / "laps" if self.apart else self.own
        self.marked = {}            # for marks()
        self.waiting = []           # whole laps that nobody confirmed yet
        self.new = self.index = None  # the tracks of today, and [ms, when] of every lap that is kept

    def _path(self, track):
        return self.folder / f"{hashlib.sha256(track.encode()).hexdigest()[:16]}.json.gz"

    def _open(self, path):
        try:
            d = json.loads(gzip.decompress(path.read_bytes()))
            if isinstance(d["laps"], dict) and isinstance(d["track"], str):
                return d
        except FileNotFoundError:
            return None
        except (EOFError, ValueError, LookupError, TypeError, gzip.BadGzipFile, zlib.error):
            pass
        path.replace(path.with_suffix(".broken"))  # not ours to throw away
        return None

    @staticmethod
    def _brief(laps):
        return {who: {"name": x["name"], **{k: [x[k]["ms"], x[k]["at"]] for k in ("best", "last") if x.get(k)}} for who, x in laps.items()}

    def load(self):
        """What is kept, once. The laps themselves stay on the disk."""
        if self.index is not None:
            return
        try:
            new = json.loads(self.file.read_text("utf-8"))
            index = {t: self._brief(d["laps"]) for t, d in new.items()}
        except FileNotFoundError:
            new, index = {}, {}
        except (ValueError, LookupError, TypeError, AttributeError):
            self.file.replace(self.file.with_suffix(".broken"))
            new, index = {}, {}
        old, files = {}, {p.name[:16] for p in self.folder.glob("*.json.gz") if NAME.fullmatch(p.name[:-8])} if self.folder.is_dir() else set()
        try:
            old = json.loads((self.folder / "list.json").read_text("utf-8"))
        except (OSError, ValueError):
            pass
        if not isinstance(old, dict) or {self._path(t).name[:16] for t in old} != files:
            old = {d["track"]: self._brief(d["laps"]) for f in files if (d := self._open(self.folder / f"{f}.json.gz"))}
        for track, laps in index.items():
            old[track] = self._merge(old.get(track, {}), laps, lambda x: x[0])
        self.new, self.index = new, old

    @staticmethod
    def _merge(old, new, ms):
        """Newer laps over the ones that are there. The best one only when it is faster."""
        out = {k: dict(x) for k, x in old.items()}
        for who, x in new.items():
            was = out.setdefault(who, {})
            best = min((y["best"] for y in (x, was) if y.get("best")), key=ms, default=None)
            was |= x
            if best:
                was["best"] = best
        return out

    # ------------------------------------------------------------ writing down

    def drove(self, who, lap, samples, length, outline):
        """A whole lap of a person, from drivers.py."""
        outline = shape(outline)
        t = None if lap["pit"] or not outline else trace(samples, lap["ms"], length)
        if t:
            with self.lock:
                self.waiting = [w for w in self.waiting if time.monotonic() - w["since"] < WAIT][-60:] + [{"since": time.monotonic(), "name": who[0], "model": who[1], "ms": lap["ms"], "lap": t, "length": length, "map": outline}]

    def counted(self, account, name, key, ms, now):
        """The statistics say that this lap had no cuts. key: track|car, like there."""
        track, _, model = key.partition("|")
        with self.lock:
            w = next((w for w in self.waiting if w["name"] == name and w["model"] == model and abs(w["ms"] - ms) <= 1), None)
            if w:
                self.waiting.remove(w)
                self.keep(track, account, model, name, w["ms"], w["lap"], w["length"], w["map"], now)

    def check(self, data, now):
        """Best laps are in the statistics with their time, also when it is not clear which laps of a race had cuts."""
        with self.lock:
            names, models = {w["name"] for w in self.waiting}, {w["model"] for w in self.waiting}
        for account, p in data.items() if names else ():
            for key, t in (p.get("Tracks") or {}).items() if p.get("Name") in names else ():
                best = (t.get("Best") or {}).get("Ms")
                if best and key.partition("|")[2] in models:
                    self.counted(account, p["Name"], key, best, now)

    def keep(self, track, account, model, name, ms, lap, length, outline, now):
        with self.lock:
            self.load()
            who, one = f"{account}|{model}", {"ms": ms, "at": round(now), **lap}
            t = self.new.setdefault(track, {"track": track, "laps": {}})
            t |= {"length": length, "map": outline}
            x = t["laps"].setdefault(who, {})
            x |= {"name": name, "last": one}
            best = (self.index.get(track, {}).get(who) or {}).get("best")
            if not best or ms < best[0]:
                x["best"] = one
            self.index[track] = self._merge(self.index.get(track, {}), self._brief({who: x}), lambda y: y[0])
            save_private(self.file, self.new)

    def flush(self):
        """The laps so far go to the file of their track."""
        with self.lock:
            self.load()
            if self.apart and self.own.is_dir():  # from before there was a folder apart
                self.folder.mkdir(mode=0o700, exist_ok=True)
                for p in self.own.glob("*.json.gz"):
                    if not (self.folder / p.name).exists():
                        shutil.move(p, self.folder / p.name)
                shutil.rmtree(self.own, ignore_errors=True)
                self.index = None
                self.load()
            if not self.new:
                return
            self.folder.mkdir(mode=0o700, exist_ok=True)
            for track, d in self.new.items():
                path, d = self._path(track), self._whole(track)
                tmp = path.with_suffix(".tmp")
                tmp.write_bytes(gzip.compress(json.dumps(d, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace"), 6))
                tmp.chmod(0o600)
                tmp.replace(path)
            save_private(self.folder / "list.json", self.index)
            self.new = {}
            save_private(self.file, self.new)

    # ------------------------------------------------------------ for the friends' page

    def _whole(self, track):
        """Everything about one track: what is on the disk with the laps of today over it."""
        old, new = self._open(self._path(track)) or {"laps": {}}, self.new.get(track)
        return {**old, **new, "laps": self._merge(old["laps"], new["laps"], lambda x: x["ms"])} if new else old

    def _each(self, secret):
        """(id, track, account|car, "best" or "last", [ms, when], name) of every lap that is kept. The last one only when it is not the best."""
        for track, laps in self.index.items():
            for who, x in laps.items():
                for kind in ("best", "last"):
                    if x.get(kind) and not (kind == "last" and x["last"] == x.get("best")):
                        yield alias(secret, f"{track}|{who}|{kind}"), track, who, kind, x[kind], x["name"]

    def list(self, secret, tracks, cars):
        """Every track with laps on it, and the laps, the fastest first. Never the account itself."""
        with self.lock:
            self.load()
            out = {}
            for ident, track, who, kind, (ms, at), name in self._each(secret):
                account, _, model = who.partition("|")
                out.setdefault(track, []).append({"id": ident, "who": alias(secret, account), "name": name, "car": cars.get(model, model), "kind": kind, "ms": ms, "at": at})
        return [{"key": t, "track": tracks.get(t, t), "laps": sorted(laps, key=lambda x: x["ms"])} for t, laps in sorted(out.items(), key=lambda x: tracks.get(x[0], x[0]).lower())]

    def marks(self, track, account, model):
        """(the best lap of this driver in this car, the fastest one of anybody else), as {name, ms, t: when it was at each mark of drivers.py}, or None."""
        with self.lock:
            self.load()
            laps, me = {k: x for k, x in self.index.get(track, {}).items() if x.get("best")}, f"{account}|{model}"
            fastest = min((k for k in laps if k.partition("|")[0] != str(account)), key=lambda k: laps[k]["best"][0], default=None)
            want = [k and (track, k, *laps[k]["best"]) for k in (me if me in laps else None, fastest)]
            if any(w and w not in self.marked for w in want):  # only then the disk is needed
                kept = self._whole(track)["laps"]
                for w in filter(None, want):
                    lap = (kept.get(w[1]) or {}).get("best")
                    self.marked[w] = lap and {"name": laps[w[1]]["name"], "ms": lap["ms"], "t": fit(lap, MARKS)["t"]}
                self.marked = dict(list(self.marked.items())[-100:])
            return tuple(w and self.marked[w] for w in want)

    def two(self, secret, one, other):
        """Two laps of the same track next to each other, or None."""
        with self.lock:
            self.load()
            found = {x[0]: x for x in self._each(secret) if x[0] in (one, other)}
            if one == other or len(found) < 2 or found[one][1] != found[other][1]:
                return None
            d = self._whole(found[one][1])
        a, b = ((d["laps"].get(found[i][2]) or {}).get(found[i][3]) for i in (one, other))
        if not a or not b:
            return None
        b = fit(b, a["n"])
        return {"length": d["length"], "map": d["map"], "laps": [a, b], **compare(a, b, d["length"], (d["map"] or {}).get("marks"))}
