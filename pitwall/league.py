"""The points of the friends in every kind of race, by month, by year and altogether.

The server only remembers the last race. Each one with people in it is written down as it ended (results.json in Pitwall's own
state folder), and the points are worked out when somebody looks: another way to give points also counts for the races so far.
"""
import hashlib
import json
import re
import secrets
import threading
import time

from .diary import SPANS, day_of, window
from .drivers import alias
from .files import BadRequest
from .game import GROUP_ORDER, OTHER
from .web import save_private

STEP = 5
KEEP = 5000
POINTS = [25, 18, 15, 12, 10, 8, 6, 4, 2, 1]
PERIOD = re.compile(r"\d{4}(?:-\d{2})?|all|" + "|".join(SPANS))


def parse_points(text):
    """'25, 18, 15' as a list."""
    parts = [p for p in re.split(r"[\s,;]+", str(text or "").strip()) if p]
    if not parts or len(parts) > 60 or not all(re.fullmatch(r"\d{1,4}", p) for p in parts):
        raise BadRequest("The points have to be numbers with commas, the winner first. For example: 25, 18, 15, 12, 10.")
    return [int(p) for p in parts]


def _ms(text):
    """'1:33.603' in ms, or None."""
    m = re.fullmatch(r"(?:(\d+):)?(\d+):(\d+)\.(\d+)", text or "")
    return ((int(m[1] or 0) * 60 + int(m[2])) * 60 + int(m[3])) * 1000 + int(m[4]) if m else None


def sign_of(last):
    """Tells one result of the server from the next. None without any."""
    rows = (last or {}).get("rows")
    return hashlib.sha256(json.dumps([last.get("at"), rows], sort_keys=True).encode()).hexdigest()[:16] if rows else None


def titles(game, track, cls):
    """The names of a race, as they are when it ends."""
    c = next((c for c in game.classes() if c["key"] == cls), {})
    return {"track": {t["key"]: t["title"] for t in game.tracks()}.get(track, track), "class": c.get("title") or cls, "kind": c.get("group") or OTHER}


def score(race, d):
    """[(row, place, points)] of the people in a race. Whoever did less than half the laps of the winner gets nothing."""
    alone = d["against"] == "people"
    rows = [r for r in race["rows"] if not (alone and r["bot"])]
    people, lead = [r for r in rows if not r["bot"]], max((r["laps"] for r in race["rows"]), default=0)
    times = [t for t in (_ms(r["best"]) for r in rows) if t]
    out = []
    for place, r in enumerate(rows, 1):
        if r["bot"]:
            continue
        n = 0
        if r["laps"] * 2 >= lead and not (alone and len(people) < 2):  # nobody wins points against nobody
            n = d["points"][place - 1] if place <= len(d["points"]) else 0
            n += 1 if d["fastest"] and times and _ms(r["best"]) == min(times) else 0
        out.append((r, place, n))
    return out


class League(threading.Thread):
    def __init__(self, app, state):
        super().__init__(daemon=True)
        self.app, self.file, self.lock, self.names = app, state / "results.json", threading.RLock(), {}

    def load(self):
        try:
            d = json.loads(self.file.read_text("utf-8"))
            if not isinstance(d.get("races"), list):
                return {"last": "", "races": []}
            for r in d["races"]:
                r.setdefault("kind", OTHER)
            return d
        except (OSError, ValueError, AttributeError):
            return {"last": "", "races": []}

    def _account(self, name):
        """The account behind a name: seen on track, or else in the statistics of the server."""
        if name in self.names:
            return self.names[name]
        try:
            stats = json.loads((self.app.store.root / "stats/players.json").read_text("utf-8"))
            return max(((p.get("LastSeen") or "", k) for k, p in stats.items() if p.get("Name") == name), default=("", None))[1]
        except (OSError, ValueError, AttributeError):
            return None

    def look(self, state, now):
        """True when a race was written down."""
        for c in state.get("cars") or []:
            if not c.get("bot") and c.get("guid") and c.get("name"):
                self.names[c["name"]] = str(c["guid"])
        last = state.get("lastRace") or {}
        rows, sign = last.get("rows") or [], sign_of(last)
        if not sign:
            return False
        with self.lock:
            d = self.load()
            if d["last"] == sign:
                return False
            d["last"] = sign
            people = any(not r.get("bot") for r in rows)
            if people:
                d["races"] = d["races"][-KEEP + 1:] + [{"id": secrets.token_hex(4), "at": round(now), **titles(self.app.game, *(last.get("preset") or self.app.game.current())), "rows": [
                    {**{k: r.get(k) for k in ("name", "laps", "gap", "best")}, "bot": bool(r.get("bot")), **({} if r.get("bot") else {"account": self._account(r.get("name"))})} for r in rows]}]
            save_private(self.file, d)
        return people

    def _boards(self, races, d):
        """{board: ({who: their points}, [every race])}, and the board of the last race."""
        boards, last = {}, None
        for race in races:
            last = race["class"] if d["split"] == "class" else race["kind"]
            people, shown = boards.setdefault(last, ({}, []))
            rows = []
            for r, place, n in score(race, d):
                who = alias(d["salt"], r["account"] or "name " + str(r["name"]))
                p = people.setdefault(who, {"id": who, "points": 0, "races": 0, "wins": 0, "podiums": 0, "best": place})
                p["name"], p["known"] = r["name"], bool(r["account"])  # the name used last
                p["points"], p["races"], p["wins"], p["podiums"], p["best"] = p["points"] + n, p["races"] + 1, p["wins"] + (place == 1), p["podiums"] + (place <= 3), min(p["best"], place)
                rows.append({"id": who, "name": r["name"], "place": place, "points": n})
            shown.append({"at": race["at"], "track": race["track"], "class": race["class"], "of": len(race["rows"]), "winner": race["rows"][0]["name"], "people": rows})
        return boards, last

    @staticmethod
    def _split(races, period, now):
        """The races of a period, and those of the one before it. None before all time."""
        if period == "all":
            return races, None
        if period in SPANS:
            first, before, _ = window(period, now)
            return [r for r in races if day_of(r["at"]) >= first], [r for r in races if before <= day_of(r["at"]) < first]
        year, _, month = period.partition("-")
        before = str(int(year) - 1) if not month else f"{int(year) - 1}-12" if month == "01" else f"{year}-{int(month) - 1:02}"
        return [r for r in races if day_of(r["at"]).startswith(period)], [r for r in races if day_of(r["at"]).startswith(before)]

    def table(self, period, now=None):
        """What the friends' page shows for '2026-12', '2026', 'all' or the last days ('week'): one table for each kind of race, or for
        each class. Points of one never count in another. No accounts, only the names used for the drivers there. was: the place in the
        period before, None for whoever was not in it."""
        d, races, now = self.app.friends.load(), self.load()["races"], now or time.time()
        months = sorted({day_of(at)[:7] for at in [now, *(r["at"] for r in races)]}, reverse=True)
        some, before = self._split(races, period, now)
        ranked = lambda people: sorted(people.values(), key=lambda p: (-p["points"], -p["wins"], -p["podiums"], p["best"], p["name"] or ""))  # noqa: E731
        (boards, last), old = self._boards(some, d), self._boards(before or [], d)[0]
        for k, (people, _) in boards.items():
            places = {p["id"]: n for n, p in enumerate(ranked(old[k][0]), 1)} if k in old else {}
            for p in people.values():
                p["was"] = places.get(p["id"])
        order = {g: n for n, g in enumerate(GROUP_ORDER)} if d["split"] == "kind" else {}
        return {"period": period, "months": months, "years": sorted({m[:4] for m in months}, reverse=True), "last": last, "split": d["split"], "boards": [
            {"id": k, "before": k in old, "table": ranked(people), "races": shown[:-16:-1]}
            for k, (people, shown) in sorted(boards.items(), key=lambda x: (order.get(x[0], len(order)), x[0].lower()))]}

    def races_of(self, who):
        """Every race of one driver, by the name used for them on the friends' page, the newest first."""
        d, out = self.app.friends.load(), []
        for race in reversed(self.load()["races"]):
            for r, place, n in score(race, d):
                if r["account"] and alias(d["salt"], r["account"]) == who:
                    out.append({"at": race["at"], "track": race["track"], "class": race["class"], "of": len([x for x in race["rows"] if d["against"] != "people" or not x["bot"]]), "place": place, "points": n, "best": _ms(r["best"])})
        return out

    def recent(self):
        """For Pitwall itself: the last races, to take one out."""
        d = self.app.friends.load()
        return [{"id": r["id"], "at": r["at"], "title": f"{r['track']} · {r['class']}", "people": [{"name": x["name"], "place": place, "points": n} for x, place, n in score(r, d)]} for r in self.load()["races"][:-21:-1]]

    def remove(self, ident):
        with self.lock:
            d = self.load()
            left = [r for r in d["races"] if r["id"] != ident]
            if len(left) == len(d["races"]):
                raise BadRequest("That race is no longer there.")
            d["races"] = left
            save_private(self.file, d)

    def run(self):
        while True:
            try:
                if self.app.friends.load()["league"] and self.app.guard.status()["running"]:
                    state = self.app.try_ask("/api/admin/state")
                    if state:
                        self.look(state, time.time())
            except Exception as e:
                print("league:", type(e).__name__, e, flush=True)
            time.sleep(STEP)
