"""The races of the last days: how each one ended, lap by lap, and where every car was, to watch it again on the map.

Everything comes from what the server tells about the cars while a race goes on, so it works with every kind of server. A race with
people in it becomes one file, <id>.json.gz, with the shape of the track in it. No accounts in there, only names. The files go to a folder
that can be on another disk (/archive), or else to the state folder. A race stays in memory until it is over and the list is kept there
too, so that a disk that sleeps is only woken up to write a race down or to show one.
"""
import gzip
import json
import math
import os
import re
import secrets
import shutil
import threading
import time
import zlib
from array import array

from .files import BadRequest
from .league import _ms, sign_of, titles
from .web import save_private

FORMAT = 1
STEP = 500                       # ms between two positions of a car
MOST = 4 * 3600 * 1000 // STEP   # positions of a car. A longer race keeps its laps, but the replay ends there
LOST = 3000                      # ms without news of a car until it counts as gone
JUMP = 150                       # m/s: whoever is faster was put somewhere else
WAIT = 10                        # seconds for the result, once the race is no longer there
SPACES = (1, 2, 5, 10, 20, 50, 0)  # GB for races and sessions together (0: no limit)
DAYS = (7, 14, 30, 90, 180, 365, 0)
IDENT = re.compile(r"[0-9a-f]{8}")


class Car:
    def __init__(self, c):
        self.name, self.bot, self.model = c.get("name"), bool(c.get("bot")), c.get("model")
        self.grid, self.laps, self.stops, self.in_pit = None, None, 0, True
        self.history, self.path, self.places, self.before = [], [], [], None

    def move(self, ts, x, z, zero):
        """Positions come when they come. Kept is where the car was at every STEP, worked out between two of them."""
        a, self.before = self.before, (ts, x, z)
        if not a or not 0 < ts - a[0] <= LOST or math.hypot(x - a[1], z - a[2]) > JUMP * (ts - a[0]) / 1000 + 5:
            if a and ts <= a[0] and ts > a[0] - LOST:
                self.before = a  # nothing new
            return
        first, last = max(0, math.ceil((a[0] - zero) / STEP)), min(MOST, math.floor((ts - zero) / STEP))
        if self.path:
            first = max(first, self.path[-1][0] + len(self.path[-1][1]))
        for k in range(first, last + 1):
            u = (zero + k * STEP - a[0]) / (ts - a[0])
            if not self.path or self.path[-1][0] + len(self.path[-1][1]) != k:
                self.path.append((k, array("i"), array("i")))
            self.path[-1][1].append(round((a[1] + (x - a[1]) * u) * 10))
            self.path[-1][2].append(round((a[2] + (z - a[2]) * u) * 10))

    def packed(self):
        """[[first step, x, z, then how much x and z change each time]], in tenths of a metre."""
        out = []
        for k, xs, zs in self.path:
            line = [k, xs[0], zs[0]]
            for i in range(1, len(xs)):
                line += (xs[i] - xs[i - 1], zs[i] - zs[i - 1])
            out.append(line)
        return out


class Recording:
    """One race while it goes on."""

    def __init__(self, sign, now):
        self.sign, self.began, self.over = sign, now, None
        self.cars, self.zero, self.end, self.touches, self.outline, self.asked = {}, None, 0, None, None, -99

    def add(self, state, started):
        cars = [c for c in state.get("cars") or [] if c.get("name")]
        stamps = [c["ts"] for c in cars if c.get("ts") and c.get("x") is not None]
        waiting = not started and self.zero is None  # on the grid
        if started and self.zero is None and stamps:
            self.zero = max(stamps)
        if stamps and self.zero is not None:
            self.end = max(self.end, max(stamps) - self.zero)
        if state.get("touches") is not None:
            self.touches = state["touches"]
        seen = set()
        for c in cars:
            key = (c["name"], bool(c.get("bot")))
            if key in seen:  # two with the same name: the first one counts
                continue
            seen.add(key)
            car = self.cars.setdefault(key, Car(c))
            car.model = c.get("model")
            if waiting:
                car.grid = c.get("pos")
            if not c.get("ts") or c.get("x") is None:
                continue
            if self.zero is None:
                car.before = (c["ts"], c["x"], c["z"])
                continue
            t, laps, pit = c["ts"] - self.zero, c.get("laps") or 0, bool(c.get("inPit"))
            car.move(c["ts"], c["x"], c["z"], self.zero)
            if 0 <= t <= MOST * STEP and c.get("pos") and (not car.places or car.places[-1][1] != c["pos"]):
                car.places.append([max(0, t // STEP), c["pos"]])
            car.stops += pit and not car.in_pit
            if car.laps is not None and laps == car.laps + 1 and c.get("last"):
                car.history.append({"n": laps, "ms": round(c["last"] * 1000), "pos": c.get("pos"), "t": max(0, t), **({"pit": True} if pit or car.in_pit and car.history else {})})
            car.laps, car.in_pit = laps, pit

    def result(self, rows, names):
        """The final classification of the server, with what was seen of each one."""
        left, out = dict(self.cars), []
        for place, r in enumerate(rows, 1):
            car, best = left.pop((r.get("name"), bool(r.get("bot"))), None), _ms(r.get("best"))
            row = {"name": r.get("name"), "bot": bool(r.get("bot")), "place": place, "laps": r.get("laps") or 0, "gap": r.get("gap") or "", "best": best}
            if car:
                row |= {"car": names.get(car.model) or car.model, "grid": car.grid, "stops": car.stops, "history": [x for x in car.history if x["n"] <= row["laps"]], "places": car.places, "path": car.packed()}
            out.append(row)
        # who drove but is not in the result, for example because they left on the first lap
        out += [{"name": c.name, "bot": c.bot, "place": None, "laps": c.laps or 0, "gap": "", "best": None, "car": names.get(c.model) or c.model, "grid": c.grid, "stops": c.stops, "history": c.history, "places": c.places, "path": c.packed()}
                for c in left.values() if c.path]
        return out

    def contacts(self):
        """[{t, who, other}], with no other for a wall. None when the server does not tell. Both cars report the same touch: one is enough."""
        if self.touches is None or self.zero is None:
            return None
        out, last = [], {}
        for ts, who, other in sorted(self.touches, key=lambda x: x[0]):
            pair = tuple(sorted((who, other))) if other else (who,)
            if ts >= self.zero and ts - last.get(pair, -9e9) > 2000:
                out.append({"t": round(ts - self.zero), "who": who, "other": other})
            last[pair] = ts
        return out


def shape(outline):
    """Only what the map needs, small enough to go with every race."""
    if not (outline or {}).get("available"):
        return None
    thin = lambda line: [[round(p[0], 1), round(p[1], 1)] for p in (line or [])[::max(1, len(line or []) // 700)]]  # noqa: E731
    return {"available": True, "line": thin(outline.get("line")), "pit": thin(outline.get("pit")), "marks": [{k: m.get(k) for k in ("kind", "x", "z", "name")} for m in outline.get("marks") or []]}


class Archive(threading.Thread):
    def __init__(self, app, state, folder=None):
        super().__init__(daemon=True)
        self.app, self.file, self.lock, self.known = app, state / "archive.json", threading.RLock(), None
        self.own, self.apart = state / "races", bool(folder and folder.is_dir())
        self.folder = folder if self.apart else self.own
        self.rec, self.done, self.was, self.laps, self.tidied = None, False, False, {}, -9e9

    # ------------------------------------------------------------ settings and files

    def settings(self):
        try:
            d = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            d = {}
        return {"on": True, "days": 30, "space": 10, "friends": False, **(d if isinstance(d, dict) else {})}

    def save_settings(self, new):
        with self.lock:
            days = new.get("days")
            if days not in DAYS:
                raise BadRequest("Pick how long the races are kept from the list.")
            space = self.settings()["space"] if new.get("space") is None else new.get("space")
            if space not in SPACES:
                raise BadRequest("Pick how much space the races may take from the list.")
            save_private(self.file, {"on": bool(new.get("on")), "days": days, "space": space, "friends": bool(new.get("friends"))})
            self.tidy(time.time())

    def _path(self, ident):
        if not IDENT.fullmatch(ident):
            raise BadRequest("That race is no longer there.")
        return self.folder / f"{ident}.json.gz"

    @property
    def writable(self):
        return not self.apart or os.access(self.folder, os.W_OK)

    def bring(self):
        """The races from before there was a folder apart."""
        for p in self.own.glob("*.json.gz") if self.apart and self.writable else ():
            shutil.move(p, self.folder / p.name)
            self.known = None
        if getattr(self.app, "laps", None):
            self.app.laps.bring_sessions()
        if getattr(self.app, "botlaps", None):
            self.app.botlaps.bring()

    def list(self):
        """What each race was, the newest first. Kept apart from the races, and made again from them when it is lost."""
        with self.lock:
            if self.known is None:
                self.known = self._list()
            return sorted(self.known, key=lambda r: -r["at"])

    def _list(self):
        files = {p.name[:8]: p.stat().st_size for p in self.folder.glob("*.json.gz") if IDENT.fullmatch(p.name[:-8])} if self.folder.is_dir() else {}
        try:
            known = {r["id"]: r for r in json.loads((self.folder / "list.json").read_text("utf-8"))}
        except (OSError, ValueError, TypeError, KeyError):
            known = {}
        if files.keys() != known.keys():
            for ident in files.keys() - known.keys():
                try:
                    known[ident] = self.brief(ident, json.loads(gzip.decompress(self._path(ident).read_bytes())))
                except (EOFError, ValueError, LookupError, TypeError, AttributeError, gzip.BadGzipFile, zlib.error):
                    if self.writable:
                        self._path(ident).rename(self.folder / f"{ident}.broken")  # not ours to throw away
                except OSError as e:  # the disk, not the race
                    print("archive:", e, flush=True)
            known = {k: r for k, r in known.items() if k in files}
            if self.writable:
                save_private(self.folder / "list.json", list(known.values()))
        return [{**r, "size": files[k]} for k, r in known.items()]

    @staticmethod
    def brief(ident, race):
        rows = [r for r in race["cars"] if r["place"]]
        fast = min((r for r in rows if r["best"]), key=lambda r: r["best"], default=None)
        return {"id": ident, **{k: race[k] for k in ("at", "track", "class", "kind")}, "of": len(rows), "laps": rows[0]["laps"], "winner": rows[0]["name"], "fastest": fast and {"name": fast["name"], "ms": fast["best"]},
                "people": [{"name": r["name"], "place": r["place"]} for r in rows if not r["bot"]], "replay": any(r.get("path") for r in race["cars"])}

    def read(self, ident):
        try:
            return self._path(ident).read_bytes()
        except OSError:
            self.known = None  # somebody was in the folder
            raise BadRequest("That race is no longer there.") from None

    def remove(self, ident):
        with self.lock:
            try:
                self._path(ident).unlink()
                self.known = None
            except OSError:
                self.known = None
                raise BadRequest("That race is no longer there.") from None
        if getattr(self.app, "laps", None):
            self.app.laps.drop_race(ident)

    def tidy(self, now):
        """Old races go, and the oldest ones when all of them together take too much space."""
        with self.lock:
            conf = self.settings()
            days, limit = conf["days"], conf["space"]
            room = limit * 1_000_000_000 if limit else None
            live = set()
            for r in self.list():
                if room is not None:
                    room -= r["size"]
                if days and r["at"] < now - days * 86400 or (room is not None and room < 0):
                    self._path(r["id"]).unlink(missing_ok=True)
                    self.known = None
                else:
                    live.add(r["id"])
        if getattr(self.app, "laps", None):
            self.app.laps.tidy_sessions(now, days, live, room)

    # ------------------------------------------------------------ writing down

    def look(self, state, now):
        """Once for every answer of the server. The id of the race that was written down, if one was."""
        s, sign, ident = state.get("session") or {}, sign_of(state.get("lastRace")), None
        cars = state.get("cars") or []
        racing, started = s.get("type") == "Race", bool(s.get("raceStarted"))
        laps = {(c.get("name"), bool(c.get("bot"))): c.get("laps") or 0 for c in cars}
        both = laps.keys() & self.laps.keys()
        again = not racing or self.was and not started or bool(both) and 2 * sum(laps[k] < self.laps[k] for k in both) > len(both)
        self.was, self.laps = racing and started, laps
        if again:
            self.done = False
        if self.rec and self.rec.over is None and not again:
            self.rec.add(state, started)  # also when the result is there already: the last lap came with it
        if self.rec and sign and sign != self.rec.sign:
            ident, self.rec, self.done = self._write(self.rec, state["lastRace"], now), None, not again
        elif self.rec and self.rec.over is None and again:
            self.rec.over = now
        elif self.rec and self.rec.over is not None and now - self.rec.over > WAIT:
            self.rec = None  # it never ended: nothing to keep
        if racing and not self.rec and not self.done and any(not c.get("bot") for c in cars):
            self.rec = Recording(sign, now)
            self.rec.add(state, started)
        if self.rec and self.rec.over is None and not self.rec.outline and now - self.rec.asked > 5:
            self.rec.asked, self.rec.outline = now, shape(self.app.get_map({}))
        return ident

    def _write(self, rec, last, now):
        rows = last.get("rows") or []
        if rec.zero is None or not any(not r.get("bot") for r in rows):
            return None
        ident, names = secrets.token_hex(4), {c["key"]: c["name"] for c in self.app.game.cars()}
        preset_track, preset_cls = last.get("preset") or self.app.game.current()
        sessions = self.app.laps.link_race(ident, preset_track, preset_cls, now, names) if getattr(self.app, "laps", None) else []
        race = {"pitwall": FORMAT, "id": ident, "at": round(now), **titles(self.app.game, preset_track, preset_cls), "trackKey": preset_track, "length": rec.end, "step": STEP, "cars": rec.result(rows, names), "touches": rec.contacts(), "map": rec.outline, **({"sessions": sessions} if sessions else {})}
        with self.lock:
            self.folder.mkdir(mode=0o700, exist_ok=True)
            tmp = self.folder / f"{ident}.tmp"
            tmp.write_bytes(gzip.compress(json.dumps(race, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace"), 6))
            tmp.chmod(0o600)
            tmp.replace(self._path(ident))
            self.known = None
            self.tidy(now)
        return ident

    def step(self, now):
        """Seconds until the next look."""
        if now - self.tidied > 3600:
            self.tidied = now
            self.tidy(now)
        if not self.settings()["on"] or self.rec is None and not self.app.guard.status()["running"]:
            self.rec, self.was, self.laps = None, False, {}
            return 5
        state = self.app.try_ask("/api/admin/state")
        if not state:  # starting again, perhaps with the result of the race that just ended
            if self.rec:
                self.rec.over = self.rec.over or now
                if now - self.rec.over > 90:
                    self.rec = None
            return 1
        self.look(state, now)
        return .4 if self.rec else 1 if any(not c.get("bot") for c in state.get("cars") or []) else 3

    def run(self):
        try:
            self.bring()
        except OSError as e:
            print("archive:", e, flush=True)
        while True:
            try:
                wait = self.step(time.time())
            except Exception as e:
                print("archive:", type(e).__name__, e, flush=True)
                wait = 5
            time.sleep(wait)
