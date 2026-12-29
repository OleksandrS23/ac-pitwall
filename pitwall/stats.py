"""What every driver did so far, for a server that does not write it down itself. AssettoServer-AI-Race does; the normal one does not.

It goes to the same place and in the same format, stats/players.json in the server's folder, so everything that reads one reads the other.
Only what is new is kept in memory, and is added to what the file says at that moment. So the file may be renamed at any time to start again.
"""
import json
import threading
import time

from .web import save_private

EVERY = 10     # seconds between two writes
RECENT = 300   # km that count for the safety rating: what is older fades away
COUNTS = ("Laps", "CleanLaps", "Cuts", "Races", "Finishes", "Wins", "Podiums", "CarContacts", "WallContacts")


class Stats:
    def __init__(self, file, on=lambda: True):
        self.file, self.on = file, on
        self.new, self.lock, self.due = {}, threading.Lock(), 0

    def _of(self, guid, name):
        p = self.new.setdefault(guid, {"km": 0, "bad": 0, "counts": dict.fromkeys(COUNTS, 0), "tracks": {}})
        p["name"], p["seen"] = name, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        return p

    def drove(self, c, km):
        with self.lock:
            self._of(c["guid"], c["name"])["km"] += km

    def hit(self, c, wall):
        with self.lock:
            p = self._of(c["guid"], c["name"])
            p["counts"]["WallContacts" if wall else "CarContacts"] += 1
            p["bad"] += 1

    def lap(self, c, track, ms, cuts):
        with self.lock:
            p = self._of(c["guid"], c["name"])
            t = p["tracks"].setdefault(f"{track}|{c['model']}", {"laps": 0, "clean": 0, "best": None, "at": None})
            for k, n in (("Laps", 1), ("CleanLaps", not cuts), ("Cuts", cuts)):
                p["counts"][k] += int(n)
            t["laps"] += 1
            if not cuts:
                t["clean"] += 1
                if ms and ms < (t["best"] or ms + 1):
                    t["best"], t["at"] = ms, p["seen"]

    def race(self, rows):
        """rows: who drove at least a lap of it, the winner first. Nobody wins alone."""
        with self.lock:
            for n, c in enumerate(rows):
                counts = self._of(c["guid"], c["name"])["counts"]
                counts["Races"] += 1
                counts["Finishes"] += c["fin"]
                if c["fin"] and len(rows) > 1:
                    counts["Wins"] += n == 0
                    counts["Podiums"] += n < 3
            self.due = 0

    # ------------------------------------------------------------ the file

    def _read(self):
        try:
            d = json.loads(self.file.read_text("utf-8"))
            if isinstance(d, dict) and all(isinstance(p, dict) for p in d.values()):
                return d
        except FileNotFoundError:
            return {}
        except ValueError:
            pass
        self.file.replace(self.file.with_name("players-broken.json"))  # not ours to throw away
        return {}

    @staticmethod
    def _add(old, new):
        old |= {"Name": new["name"], "LastSeen": new["seen"], "Km": (old.get("Km") or 0) + new["km"]}
        for k, n in new["counts"].items():
            old[k] = (old.get(k) or 0) + n
        km, bad = (old.get("RecentKm") or 0) + new["km"], (old.get("RecentIncidents") or 0) + new["bad"]
        fade = min(1, RECENT / km) if km else 1
        old["RecentKm"], old["RecentIncidents"] = km * fade, bad * fade
        tracks = old["Tracks"] = old.get("Tracks") or {}
        for key, n in new["tracks"].items():
            t = tracks.setdefault(key, {"Best": None})
            t["Laps"], t["CleanLaps"] = (t.get("Laps") or 0) + n["laps"], (t.get("CleanLaps") or 0) + n["clean"]
            if n["best"] and n["best"] < ((t.get("Best") or {}).get("Ms") or n["best"] + 1):
                t["Best"] = {"Ms": n["best"], "Date": n["at"]}

    def save(self, now):
        """Called all the time; writes when there is something new. now in seconds."""
        with self.lock:
            if not self.new or now < self.due:
                return
            if self.on():
                self.due = now + 60  # when it fails
                data = self._read()
                for guid, p in self.new.items():
                    self._add(data.setdefault(guid, {}), p)
                self.file.parent.mkdir(exist_ok=True)
                save_private(self.file, data)
            self.new, self.due = {}, now + EVERY
