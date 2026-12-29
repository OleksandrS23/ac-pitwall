"""How the bots drive next to how people drive: every lap of both, point by point, for tuning the bots.

Only written down while people are on the track, and only for whoever runs the server. drivers.py hands over the laps. One session is one
file in the folder of the past races (or the state folder). People have no names in there. The oldest files go when there are too many.
"""
import gzip
import json
import os
import re
import secrets
import shutil
import statistics
import threading
import time
import zlib

from .archive import shape
from .laps import compare, fit, trace

MOST = 600               # laps of a session. A longer one keeps its first laps
SPACE = 200_000_000      # bytes for all of them together
EVERY = 300              # seconds between two times that a session under way is written
ASK = 60                 # seconds between two questions about how strong each bot is
NEAR = 1.07              # slower than the best lap of the same driver by more than this: something happened in it
IDENT = re.compile(r"[0-9a-f]{8}")
ABOUT = ("strength", "aggression", "personality", "errors")


def usual(laps):
    """The laps that say how somebody drives: not the ones with a mistake, a crowd or a stop in them."""
    best = {}
    for x in laps:
        best[x["who"]] = min(x["ms"], best.get(x["who"], x["ms"]))
    return [x for x in laps if x["ms"] <= best[x["who"]] * NEAR]


def middle(values):
    values = [v for v in values if v is not None]
    return round(statistics.median(values)) if values else None


def side(laps):
    """The times of one side, bots or people."""
    who = {}
    for x in laps:
        who.setdefault(x["who"], []).append(x["ms"])
    spread = [statistics.pstdev(v) for v in who.values() if len(v) > 2]
    return {"drivers": len(who), "laps": len(laps), "best": min(x["ms"] for x in laps), "middle": middle(x["ms"] for x in laps),
            "spread": middle(spread), "top": middle(max(x["v"]) for x in laps)}


def report(sessions):
    """For each track and class with laps of both: where the bots win or lose time to people. ms, km/h and metres are bots minus people:
    more than 0 is slower, faster in the corner, or braking later. Both are measured against the fastest lap of a person."""
    groups = {}
    for d in sessions:
        g = groups.setdefault((d["track"], d["class"]), {"length": d["length"], "map": d["map"], "laps": []})
        g["laps"] += [{**x["trace"], "ms": x["ms"], "bot": x["bot"], "who": f"{d['id']} {x['who']}"} for x in d["laps"]]
    out = []
    for (track, cls), g in sorted(groups.items()):
        kept = usual(g["laps"])
        bots, people = [x for x in kept if x["bot"]], [x for x in kept if not x["bot"]]
        if not bots or not people:
            continue
        best = min(people, key=lambda x: x["ms"])
        marks = (g["map"] or {}).get("marks")
        # one way to cut the lap for everybody: compare() starts a corner where the first of the two slows down
        cuts = [(p["from"], p["to"], p.get("low"), p.get("name"), p["kind"]) for p in compare(best, best, g["length"], marks)["parts"]]
        both = [[fit(x, best["n"]) for x in laps] for laps in (bots, people)]
        took = lambda x, a, b: x["t"][b] - x["t"][a]  # noqa: E731
        parts = []
        for start, end, low, name, kind in cuts:
            ms = [middle(took(x, start, end) for x in laps) for laps in both]
            p = {"kind": kind, "name": name, "at": round(start / best["n"] * g["length"]), "ms": ms[0] - ms[1]}
            if kind == "corner":
                p["slowest"] = [middle(min(x["v"][start:end + 1]) for x in laps) for laps in both]
                where = [middle(max(i for i in range(start, low + 1) if x["v"][i] >= max(x["v"][start:low + 1]) - 3) for x in laps) for laps in both]
                p["brake"] = round((where[0] - where[1]) / best["n"] * g["length"])
            parts.append(p)
        out.append({"track": track, "class": cls, "bots": side(bots), "people": side(people), "parts": parts,
                    "left": len(g["laps"]) - len(kept)})
    return out


class BotLaps:
    def __init__(self, app, state, folder=None):
        self.app, self.lock = app, threading.RLock()
        self.own, self.apart = state / "bot-laps", bool(folder and folder.is_dir())
        self.folder = folder / "bot-laps" if self.apart else self.own
        self.current, self.about, self.asked = None, {}, -9e9

    @property
    def on(self):
        return self.app.archive.settings()["on"]

    def _writable(self):
        return os.access(self.folder if self.folder.exists() else self.folder.parent, os.W_OK)

    # ------------------------------------------------------------ writing down

    def look(self, frame):
        """Between two frames, so that nobody waits for the disk or the server."""
        now = time.monotonic()
        if any(not c["bot"] for c in frame["cars"]) and any(c["bot"] for c in frame["cars"]) and now - self.asked > ASK and self.on:
            self.asked = now
            try:
                self.about = (self.app.try_ask("/api/bots/state") or {}).get("bots") or {}
            except Exception:  # only the AI-Race server knows
                self.about = {}
        with self.lock:
            if self.current and self.current["new"] and now - self.current["written"] > EVERY:
                self._write()

    def drove(self, ident, who, lap, samples, length, outline, session):
        """A whole lap of anybody, from drivers.py, while people are on the track."""
        if not self.on:
            return
        track = session["track"] or self.app.game.current()[0]
        key = (track, session["kind"])
        with self.lock:
            if self.current and self.current["key"] != key:
                self.end()
            if self.current and len(self.current["doc"]["laps"]) >= MOST:
                return
            outline = shape(outline)
            t = trace(samples, lap["ms"], length) if outline else None
            if not t:
                return
            if not self.current:
                self.current = {"key": key, "new": 0, "written": time.monotonic(), "people": {}, "doc": {
                    "id": secrets.token_hex(4), "at": round(time.time()), "track": track, "class": self.app.game.current()[1] or "", "kind": session["kind"],
                    "length": length, "map": outline, "laps": []}}
            doc, (name, model, bot) = self.current["doc"], who
            people = self.current["people"]
            row = {"who": name if bot else people.setdefault((name, model), f"person {len(people) + 1}"), "bot": bool(bot), "model": model,
                   "n": lap["n"], "ms": lap["ms"], "pos": lap["pos"], "pit": bool(lap["pit"]), "trace": t}
            if bot:
                row |= {k: v for k, v in (self.about.get(str(ident)) or {}).items() if k in ABOUT}
            doc["laps"].append(row)
            self.current["new"] += 1

    def end(self):
        """The session is over, or the server stopped."""
        with self.lock:
            if self.current and self.current["new"]:
                self._write()
            self.current = None

    def _write(self):
        doc = self.current["doc"]
        self.current["written"] = time.monotonic()
        if not any(x["bot"] for x in doc["laps"]):  # nothing to learn about bots
            return
        try:
            if not self._writable():
                return
            self.folder.mkdir(mode=0o700, exist_ok=True)
            tmp = self.folder / f"{doc['id']}.tmp"
            tmp.write_bytes(gzip.compress(json.dumps(doc, ensure_ascii=False, separators=(",", ":")).encode("utf-8", "replace"), 6))
            tmp.chmod(0o600)
            tmp.replace(self.folder / f"{doc['id']}.json.gz")
            self.current["new"] = 0
            self.tidy()
        except OSError as e:
            print("bot laps:", e, flush=True)

    def bring(self):
        """What was written before there was a folder apart."""
        if self.apart and self.own.is_dir() and self._writable():
            self.folder.mkdir(mode=0o700, exist_ok=True)
            for p in self.own.glob("*.json.gz"):
                shutil.move(p, self.folder / p.name)

    def _files(self):
        """The newest first."""
        found = [(p.stat(), p) for p in self.folder.glob("*.json.gz") if IDENT.fullmatch(p.name[:-8])] if self.folder.is_dir() else []
        return [(s, p) for s, p in sorted(found, key=lambda x: -x[0].st_mtime)]

    def tidy(self):
        days, room = self.app.archive.settings()["days"], SPACE
        for s, p in self._files():
            room -= s.st_size
            if room < 0 or days and s.st_mtime < time.time() - days * 86400:
                p.unlink(missing_ok=True)

    # ------------------------------------------------------------ reading

    def read(self, most=20):
        """What the newest sessions say, for whoever is signed in to Pitwall."""
        with self.lock:
            self.tidy()
        files, docs = self._files(), []
        for _, p in files[:most]:
            try:
                docs.append(json.loads(gzip.decompress(p.read_bytes())))
            except (OSError, EOFError, ValueError, zlib.error) as e:
                print("bot laps:", p.name, type(e).__name__, flush=True)
        return {"size": sum(s.st_size for s, _ in files), "compared": report(docs), "sessions": [
            {**{k: d[k] for k in ("id", "at", "track", "class", "kind")}, "bots": sum(x["bot"] for x in d["laps"]), "people": sum(not x["bot"] for x in d["laps"]),
             "strengths": sorted({(x["who"], x["strength"]) for x in d["laps"] if x.get("strength") is not None}, key=lambda x: -x[1])} for d in docs]}
