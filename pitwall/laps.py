"""The best lap of each driver, point by point, to see where on the track the time goes.

drivers.py follows the cars and hands over every whole lap (drove). Whether it counts is only known from the statistics of the server,
which diary.py reads (counted, check). Kept for each driver and car are the best lap and the last one that counted.

The laps of today are in Pitwall's own state folder (laps.json). Once a day they go to one file for each track, in the folder of the
past races when that one is on another disk (/archive), so that a disk that sleeps is not woken up for every lap.

The session that goes on is in the state folder too (session.jsonl.gz), with a line more for every lap, so that Pitwall can start again
in the middle of it. Once it is over it becomes one file with the others, and that one goes.
"""
import bisect
import gzip
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import threading
import time
import zlib

from .archive import shape
from .drivers import MARKS, alias
from .web import save_private

WAIT = 300              # seconds a lap waits for the statistics to say that it counts
AGAIN = 6 * 3600        # seconds after the last lap: from there on it is another session
HOLE = 2500             # ms without news of the car: such a lap cannot be compared
EVERY = 10              # metres between two points
FEWEST, MOST = 100, 1500
CORNER = 15             # km/h that a car has to lose and win again until it is a corner
FLAT = 3                # km/h below the top speed: from there on it is slowing down
NAME = re.compile(r"[0-9a-f]{16}")
SID = re.compile(r"[0-9a-f]{8}")
LAP_ID = re.compile(r"^([0-9a-f]{8})-(\d{1,4})$")
KIND_ORDER = {"Practice": 0, "Qualifying": 1, "Race": 2}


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
        self.sessions_own = state / "sessions"
        self.sessions_dir = folder / "sessions" if self.apart else self.sessions_own
        self.marked = {}            # for marks()
        self.waiting = []           # whole laps that nobody confirmed yet
        self.new = self.index = None  # the tracks of today, and [ms, when] of every lap that is kept
        self.current = None         # the active session in memory
        self.under_way = state / "session.jsonl.gz"  # and on the disk
        self.seen = None            # what the live timing said when the last lap was written there, for Book in drivers.py
        self.brought = False        # the session is from before Pitwall started, and nobody drove in it since
        self.recent = []            # recently saved sessions for late clean/cut marks
        self.slist = None           # cached list of session briefs
        try:
            self._resume(time.time())
        except Exception as e:  # nothing in there is worth not starting
            print("laps:", type(e).__name__, e, flush=True)
            self.current, self.seen, self.brought = None, None, False

    def _path(self, track):
        return self.folder / f"{hashlib.sha256(track.encode()).hexdigest()[:16]}.json.gz"

    def _session_path(self, sid):
        return self.sessions_dir / f"{sid}.json.gz" if SID.fullmatch(sid) else None

    @staticmethod
    def _write_gz(path, doc):
        path.parent.mkdir(mode=0o700, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(gzip.compress(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace"), 6))
        tmp.chmod(0o600)
        tmp.replace(path)
        return path.stat().st_size

    @property
    def _sessions_writable(self):
        return not self.apart or os.access(self.sessions_dir if self.sessions_dir.exists() else self.sessions_dir.parent, os.W_OK)

    @staticmethod
    def _kind(raw):
        return "Qualifying" if raw == "Qualify" else raw or "Practice"

    @staticmethod
    def _session_brief(sid, doc, size=0):
        people, laps = {}, doc.get("laps") or []
        fastest = min(range(len(laps)), key=lambda i: (laps[i].get("mark") != "clean", laps[i]["ms"]), default=None)
        for i, l in enumerate(laps):
            p = people.setdefault(l["name"], {"name": l["name"], "laps": 0, "best": None, "bestId": None, "clean": False})
            p["laps"] += 1
            is_clean = l.get("mark") == "clean"
            if p["best"] is None or (is_clean and not p["clean"]) or (is_clean == p["clean"] and l["ms"] < p["best"]):
                p["best"], p["bestId"], p["clean"] = l["ms"], f"{sid}-{i}", is_clean
        return {"id": sid, "at": doc["at"], "track": doc["track"], "class": doc.get("class") or "", "kind": doc["kind"], "race": doc.get("race"),
                "count": len(laps), "size": size, "fastest": None if fastest is None else f"{sid}-{fastest}",
                "people": [{k: p[k] for k in ("name", "laps", "best", "bestId")} for p in people.values()]}

    def _open_session(self, sid):
        path = self._session_path(sid)
        if not path:
            return None
        try:
            d = json.loads(gzip.decompress(path.read_bytes()))
            if isinstance(d.get("laps"), list) and isinstance(d.get("track"), str):
                return d
        except FileNotFoundError:
            return None
        except (EOFError, ValueError, LookupError, TypeError, AttributeError, gzip.BadGzipFile, zlib.error):
            if self._sessions_writable:
                path.replace(path.with_suffix(".broken"))
        except OSError as e:
            print("laps:", e, flush=True)
        return None

    def _load_sessions(self):
        if self.slist is not None:
            return self.slist
        files = {p.name[:8]: p.stat().st_size for p in self.sessions_dir.glob("*.json.gz") if SID.fullmatch(p.name[:-8])} if self.sessions_dir.is_dir() else {}
        try:
            known = {r["id"]: r for r in json.loads((self.sessions_dir / "list.json").read_text("utf-8"))}
        except (OSError, ValueError, TypeError, KeyError):
            known = {}
        new = {sid for sid in files if "fastest" not in known.get(sid, {})}  # also those in a list from an older version
        if new or files.keys() != known.keys():
            for sid in new:
                d = self._open_session(sid)
                if d:
                    known[sid] = self._session_brief(sid, d, files[sid])
                else:
                    known.pop(sid, None)
            known = {k: r for k, r in known.items() if k in files}
            if self._sessions_writable and self.sessions_dir.is_dir():
                save_private(self.sessions_dir / "list.json", list(known.values()))
        self.slist = [{**r, "size": files[k]} for k, r in known.items() if k in files]
        return self.slist

    def _save_slist(self):
        if self.slist is not None and self._sessions_writable and self.sessions_dir.is_dir():
            save_private(self.sessions_dir / "list.json", self.slist)

    def sessions_list(self):
        with self.lock:
            return sorted(self._load_sessions(), key=lambda s: -s["at"])

    def bring_sessions(self):
        """Move session files created before /archive was mounted."""
        with self.lock:
            if not self.apart or not self.sessions_own.is_dir() or not self._sessions_writable:
                return
            self.sessions_dir.mkdir(mode=0o700, exist_ok=True)
            moved = False
            for p in self.sessions_own.glob("*.json.gz"):
                dest = self.sessions_dir / p.name
                if not dest.exists():
                    shutil.move(p, dest)
                    moved = True
            shutil.rmtree(self.sessions_own, ignore_errors=True)
            if moved:
                self.slist = None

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

    # ------------------------------------------------------------ the session that goes on

    def _note(self, *lines, new=False):
        """Add to the file of the session. Each time is a gzip of its own: put one after the other they can be read as one."""
        try:
            fd = os.open(self.under_way, os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if new else os.O_APPEND), 0o600)
            with os.fdopen(fd, "wb") as f:
                f.write(gzip.compress("".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) + "\n" for x in lines).encode("utf-8", "replace"), 6))
        except OSError as e:  # it still is in memory
            print("laps:", e, flush=True)

    def _resume(self, now):
        """The session that went on when Pitwall stopped."""
        try:
            data = self.under_way.read_bytes()
        except FileNotFoundError:
            return
        cur, seen, rest = None, None, data
        while rest:
            z = zlib.decompressobj(31)
            try:
                lines = [json.loads(x) for x in z.decompress(rest).splitlines()]
            except (zlib.error, ValueError):
                break
            if not z.eof:  # cut short
                break
            for x in lines:
                if "session" in x:
                    cur = {**x["session"], "laps": []}
                elif "lap" in x:
                    cur["laps"].append(x["lap"])
                    seen = x["seen"]
                elif "mark" in x:
                    cur["laps"][x["mark"][0]]["mark"] = x["mark"][1]
            rest = z.unused_data
        if not cur or not cur["laps"] or self._session_path(cur["id"]).exists():  # or it was written down already
            self.under_way.unlink()
            return
        if rest:
            os.truncate(self.under_way, len(data) - len(rest))
        self.current, self.seen, self.brought = cur, seen, True
        for l in cur["laps"]:  # the statistics may still say that these count
            if l["mark"] == "unknown" and now - l["at"] < WAIT:
                self.waiting.append({"since": time.monotonic() - (now - l["at"]), "name": l["name"], "model": l["model"], "ms": l["ms"], "lap": l["trace"], "length": cur["length"], "map": cur["map"]})

    def _another(self, name, n, now):
        """After a start: does this lap belong to another session than the one from before? Then the laps of a driver begin again."""
        before = [l["n"] for l in self.current["laps"] if l["name"] == name]
        return now - self.current["laps"][-1]["at"] > AGAIN or bool(n and before and n <= max(before))

    # ------------------------------------------------------------ writing down

    def drove(self, who, lap, samples, length, outline, session=None):
        """A whole lap of a person, from drivers.py."""
        outline = shape(outline)
        t = None if not outline else trace(samples, lap["ms"], length)
        if not t:
            return
        now = time.monotonic()
        with self.lock:
            if not lap["pit"]:
                self.waiting = [w for w in self.waiting if now - w["since"] < WAIT][-60:] + [{"since": now, "name": who[0], "model": who[1], "ms": lap["ms"], "lap": t, "length": length, "map": outline}]
            if session and self.app.friends.load()["stats"]:
                wall = time.time()
                track = session.get("track") or self.app.game.current()[0]
                kind = self._kind(session.get("kind"))
                if self.current and ((self.current["track"], self.current["kind"]) != (track, kind) or self.brought and self._another(who[0], lap.get("n"), wall)):
                    self.end_session()
                new = self.current is None
                if new:
                    self.current = {"id": secrets.token_hex(4), "track": track, "cls": self.app.game.current()[1], "kind": kind, "began": round(wall), "length": length, "map": outline, "laps": []}
                self.current["length"], self.current["map"] = length, outline
                n = lap.get("n") or (sum(1 for x in self.current["laps"] if x["name"] == who[0]) + 1)
                one = {"n": n, "name": who[0], "model": who[1], "ms": lap["ms"], "at": round(wall), "pit": bool(lap["pit"]), "mark": "pit" if lap["pit"] else "unknown", "trace": t}
                self.current["laps"].append(one)
                self.brought = False
                line = {"lap": one, "seen": {k: session.get(k) for k in ("key", "left", "started")}}
                self._note(*([{"session": {k: v for k, v in self.current.items() if k != "laps"}}] if new else []), line, new=new)

    def _mark_session_lap(self, name, model, track, ms, mark):
        if self.current and self.current["track"] == track:
            for i, l in enumerate(self.current["laps"]):
                if l["name"] == name and l["model"] == model and abs(l["ms"] - ms) <= 1 and l["mark"] == "unknown":
                    l["mark"] = mark
                    self._note({"mark": [i, mark]})
                    return
        now = time.monotonic()
        self.recent = [r for r in self.recent if now - r["since"] < WAIT][-8:]
        for r in reversed(self.recent):
            if r["track"] != track:
                continue
            for item in r["laps"]:
                idx, l_name, l_model, l_ms, l_mark = item
                if l_name == name and l_model == model and abs(l_ms - ms) <= 1 and l_mark == "unknown":
                    doc = self._open_session(r["id"])
                    if doc and idx < len(doc["laps"]) and doc["laps"][idx].get("mark") == "unknown":
                        doc["laps"][idx]["mark"] = mark
                        size = self._write_gz(self._session_path(r["id"]), doc)
                        item[4] = mark
                        slist = self._load_sessions()
                        slist[:] = [s for s in slist if s["id"] != r["id"]] + [self._session_brief(r["id"], doc, size)]
                        self._save_slist()
                    return

    def counted(self, account, name, key, ms, now):
        """The statistics say that this lap had no cuts. key: track|car, like there."""
        track, _, model = key.partition("|")
        with self.lock:
            self._mark_session_lap(name, model, track, ms, "clean")
            w = next((w for w in self.waiting if w["name"] == name and w["model"] == model and abs(w["ms"] - ms) <= 1), None)
            if w:
                self.waiting.remove(w)
                self.keep(track, account, model, name, w["ms"], w["lap"], w["length"], w["map"], now)

    def marked_cut(self, name, key, ms):
        """The statistics say that this lap had a cut."""
        track, _, model = key.partition("|")
        with self.lock:
            self._mark_session_lap(name, model, track, ms, "cut")

    def _save_session(self, cur, now, race_id=None):
        sid = cur["id"]
        doc = {"id": sid, "at": round(now), "track": cur["track"], "class": cur.get("cls") or "", "kind": cur["kind"], "race": race_id,
               "length": cur["length"], "map": cur["map"], "laps": cur["laps"]}
        size = self._write_gz(self._session_path(sid), doc)
        self.under_way.unlink(missing_ok=True)
        slist = self._load_sessions()  # it may have found the new one already
        slist[:] = [s for s in slist if s["id"] != sid] + [self._session_brief(sid, doc, size)]
        self._save_slist()
        self.recent = [r for r in self.recent if time.monotonic() - r["since"] < WAIT][-7:] + [
            {"id": sid, "since": time.monotonic(), "track": cur["track"],
             "laps": [[i, l["name"], l["model"], l["ms"], l["mark"]] for i, l in enumerate(cur["laps"])]}]
        return sid

    def end_session(self, now=None):
        """Called when the live session switches or the server stops."""
        with self.lock:
            cur, self.current, brought, self.brought = self.current, None, self.brought, False
            if cur and cur["laps"]:  # nobody drove since the start: it ended when Pitwall was away
                return self._save_session(cur, now or (cur["laps"][-1]["at"] if brought else time.time()))
        return None

    @staticmethod
    def _race_session_summary(sid, doc, cars):
        return {"id": sid, "kind": doc["kind"], "at": doc["at"],
                "laps": [{"id": f"{sid}-{i}", "n": l["n"], "name": l["name"], "model": l["model"],
                          "car": cars.get(l["model"], l["model"]), "ms": l["ms"], "pit": bool(l.get("pit")), "mark": l.get("mark") or "unknown"}
                         for i, l in enumerate(doc.get("laps") or [])]}

    def link_race(self, race_id, track, cls, now, cars=None):
        """Attach the Practice, Qualifying and Race sessions of this race. Returns lightweight summaries without traces."""
        cars = cars or {}
        with self.lock:
            chosen = {}
            if self.current and self.current["laps"] and self.current["track"] == track and self.current["kind"] == "Race":
                sid = self._save_session(self.current, now, race_id=race_id)
                self.current = None
                chosen["Race"] = (sid, self._open_session(sid))
            slist = self._load_sessions()
            for s in sorted(slist, key=lambda x: -x["at"]):
                if s["track"] != track:
                    continue
                if s.get("race") is not None:
                    if s["race"] != race_id:
                        break  # belongs to an older race
                    continue
                if not 0 <= now - s["at"] <= 6 * 3600 or cls and s.get("class") and s["class"] != cls:
                    continue
                kind = s["kind"]
                if kind in chosen:
                    continue
                doc = self._open_session(s["id"])
                if not doc:
                    continue
                doc["race"] = race_id
                size = self._write_gz(self._session_path(s["id"]), doc)
                s["race"], s["size"] = race_id, size
                chosen[kind] = (s["id"], doc)
            if chosen:
                self._save_slist()
            ordered = sorted(((sid, doc) for sid, doc in chosen.values() if doc), key=lambda x: (KIND_ORDER.get(x[1]["kind"], 9), x[1]["at"]))
            return [self._race_session_summary(sid, doc, cars) for sid, doc in ordered]

    def drop_race(self, race_id):
        """Delete sessions linked to a removed race."""
        with self.lock:
            slist = self._load_sessions()
            drop = [s for s in slist if s.get("race") == race_id]
            if not drop:
                return
            for s in drop:
                path = self._session_path(s["id"])
                if path:
                    path.unlink(missing_ok=True)
            slist[:] = [s for s in slist if s.get("race") != race_id]
            self._save_slist()

    def tidy_sessions(self, now, days, live_races, room):
        """Drop orphaned linked sessions, and old/over-quota unlinked sessions."""
        with self.lock:
            slist = self._load_sessions()
            if not slist:
                return
            keep, changed = [], False
            for s in sorted(slist, key=lambda x: -x["at"]):
                linked = s.get("race") is not None
                if linked and s["race"] not in live_races:
                    path = self._session_path(s["id"])
                    if path:
                        path.unlink(missing_ok=True)
                    changed = True
                    continue
                if room is not None:
                    room -= s["size"]
                if not linked and (days and s["at"] < now - days * 86400 or (room is not None and room < 0)):
                    path = self._session_path(s["id"])
                    if path:
                        path.unlink(missing_ok=True)
                    changed = True
                    continue
                keep.append(s)
            if changed:
                slist[:] = keep
                self._save_slist()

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
                self.bring_sessions()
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
            self.bring_sessions()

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

    def session_meta(self, sid, tracks, cars, driver_ids=None):
        """Metadata of one session, without the traces."""
        with self.lock:
            d = self._open_session(sid)
        if not d:
            return None
        return {"id": sid, "at": d["at"], "track": d["track"], "trackTitle": tracks.get(d["track"], d["track"]), "class": d.get("class") or "",
                "kind": d["kind"], "race": d.get("race"),
                "laps": [{"id": f"{sid}-{i}", "n": l["n"], "name": l["name"], "who": (driver_ids or {}).get(l["name"]),
                          "car": cars.get(l["model"], l["model"]), "model": l["model"], "ms": l["ms"],
                          "at": l.get("at") or d["at"], "pit": bool(l.get("pit")), "mark": l.get("mark") or "unknown"}
                         for i, l in enumerate(d.get("laps") or [])]}

    def sessions_of(self, name, tracks, classes):
        """Unlinked sessions where this driver completed at least one lap, newest first. Only from the list: the laps are in session_meta()."""
        out = []
        for s in self.sessions_list():
            me = next((p for p in s["people"] if p["name"] == name), None) if s.get("race") is None else None
            if me:
                out.append({"id": s["id"], "at": s["at"], "kind": s["kind"], "track": tracks.get(s["track"], s["track"]), "trackKey": s["track"],
                            "class": classes.get(s["class"], s["class"]), "laps": me["laps"], "best": me["best"], "bestId": me["bestId"], "fastestId": s["fastest"]})
        return out

    def _resolve(self, secret, ident):
        m = LAP_ID.fullmatch(ident)
        if m:
            d = self._open_session(m[1])
            idx = int(m[2])
            if not d or idx >= len(d.get("laps") or []):
                return None
            l = d["laps"][idx]
            return d["track"], d["length"], d["map"], {"ms": l["ms"], "at": l.get("at") or d["at"], **l["trace"]}
        found = next((x for x in self._each(secret) if x[0] == ident), None)
        if not found:
            return None
        d = self._whole(found[1])
        lap = (d["laps"].get(found[2]) or {}).get(found[3])
        return (found[1], d["length"], d["map"], lap) if lap else None

    def two(self, secret, one, other):
        """Two laps of the same track next to each other, or None."""
        if one == other:
            return None
        with self.lock:
            self.load()
            ra, rb = self._resolve(secret, one), self._resolve(secret, other)
        if not ra or not rb or ra[0] != rb[0]:
            return None
        _, len_a, map_a, a = ra
        _, len_b, map_b, b = rb
        length, outline = len_a or len_b, map_a or map_b
        b = fit(b, a["n"])
        return {"length": length, "map": outline, "laps": [a, b], **compare(a, b, length, (outline or {}).get("marks"))}
