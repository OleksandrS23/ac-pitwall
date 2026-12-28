"""The friends vote on what comes next: a kind of race, and a track for it. The change waits for the end of the race.

The vote is open all the time while the server is on. The server counts the races that were driven to the end on a track:
after the last one before a change the kind with the most votes wins, and the track with the most votes in it. Without any
vote everything stays as it is. Whatever the owner changes in Pitwall goes first and starts a new vote.
"""
import random
import re
import secrets
import threading
import time
from collections import Counter, deque

from .files import BadRequest
from .game import GROUP_ORDER

STEP = 3
EVERY = (1, 2, 3, 5, 10)
MOST = 6  # races to pick from in each kind
VOTERS = 300
ANY = "any"
KART = re.compile(r"kart|gpk", re.I)
CHAT = {"en": "Vote for the next race at {0}", "pt": "Vota na proxima corrida em {0}"}


class Closed(Exception):
    pass


class Ballot:
    def __init__(self, key, done, kinds):
        self.key, self.done, self.kinds, self.votes = key, done, kinds, {}  # kinds: {kind: [race, ...]}, votes: {who: (kind, race)}
        self.id, self.next, self.until, self.told, self.left = secrets.token_hex(4), None, 0, None, 1


class Vote(threading.Thread):
    def __init__(self, app, chance=None):
        super().__init__(daemon=True)
        self.app, self.chance = app, chance or random.SystemRandom()
        self.ballot, self.recent, self.lock = None, deque(maxlen=6), threading.RLock()

    # ------------------------------------------------------------ what there is to choose from

    def races(self, known, here):
        """{kind: [(track, class), ...]}. Karts go to kart tracks and the rest to the others. A class with races
        of its own, saved by the owner, only gets those."""
        d, g = self.app.friends.load(), self.app.game
        tracks = {t["key"]: t for t in g.tracks() if t["installed"] and t["key"] not in d["skipTracks"] and t["key"] in known and t["key"] != here}
        saved = [r.partition("+")[::2] for r in g.ready_races()]
        out = {}
        for c in g.classes():
            if c["missing"] or not c["models"] or c["group"] in d["skipKinds"]:
                continue
            own = [t for t, cls in saved if cls == c["key"]]
            pool = [t for t in own if t in tracks] if len(own) > 1 else [k for k, t in tracks.items() if bool(KART.search(f"{k} {t['title']}")) == (c["group"] == "Karts")]
            pool = [k for k in pool if tracks[k]["ai"] or not c["bots"]]
            if pool:
                out.setdefault(c["group"], []).extend((k, c["key"]) for k in pool)
        order = {g: n for n, g in enumerate(GROUP_ORDER)}
        return dict(sorted(out.items(), key=lambda x: (order.get(x[0], len(order) - 1.5), x[0])))

    def some(self, races):
        """A few of them: every class with the same chance, however many tracks it has, and each on another circuit.
        The ones of late come only when there is nothing else."""
        place = {t["key"]: t["folder"] for t in self.app.game.tracks()}
        races, out = list(races), []
        self.chance.shuffle(races)
        while races and len(out) < MOST:
            classes = sorted({c for _, c in races} - {c for _, c in out}) or sorted({c for _, c in races})
            cls = self.chance.choice(classes)
            race = min((r for r in races if r[1] == cls), key=lambda r: place[r[0]] in self.recent)
            out.append(race)
            races = [r for r in races if place[r[0]] != place[race[0]]]
        return out

    def _new(self, key, done, known):
        g = self.app.game
        tracks, classes = {t["key"]: t["title"] for t in g.tracks()}, {c["key"]: c["title"] for c in g.classes()}
        kinds = {k: [{"id": f"{t}+{c}", "title": tracks[t], "note": classes[c]} for t, c in self.some(races)] for k, races in self.races(known, (key[0] or "").partition("+")[0]).items()}
        return Ballot(key, done, kinds) if kinds else None

    # ------------------------------------------------------------ the vote

    def cast(self, ident, who, kind, race):
        """A vote for a kind alone counts too: its track is then left to the others, or to chance."""
        with self.lock:
            b = self.ballot
            if not b or b.id != ident or b.next or kind != ANY and kind not in b.kinds or race != ANY and race not in [r["id"] for r in b.kinds.get(kind, [])]:
                raise Closed
            if who not in b.votes and len(b.votes) >= VOTERS:
                raise Closed
            b.votes[who] = (kind, race)

    def cancel(self):
        """All votes are gone. A new vote opens by itself."""
        with self.lock:
            self.ballot = None

    def _most(self, votes, options):
        """The most votes. A draw and 'surprise me' are left to chance."""
        count = Counter(votes)
        best = max(count.values(), default=0)
        won = self.chance.choice(sorted(k for k, n in count.items() if n == best)) if best else ANY
        return self.chance.choice(options) if won == ANY else won

    def winner(self, b):
        kind = self._most([k for k, _ in b.votes.values()], list(b.kinds))
        ident = self._most([r for k, r in b.votes.values() if k == kind and r != ANY], [r["id"] for r in b.kinds[kind]])
        return next(r for r in b.kinds[kind] if r["id"] == ident)

    def brief(self):
        """Just enough to know that there is a vote."""
        with self.lock:
            b = self.ballot
            return b and {"id": b.id, "next": b.next, "kinds": [{"id": k, "votes": n} for k, n in Counter(k for k, _ in b.votes.values()).most_common()]}

    def public(self):
        with self.lock:
            b = self.ballot
            if not b:
                return None
            kinds, races = Counter(k for k, _ in b.votes.values()), Counter(b.votes.values())
            return {"id": b.id, "next": b.next, "left": b.left, "any": kinds[ANY],
                    "kinds": [{"id": k, "votes": kinds[k], "any": races[(k, ANY)], "races": [{**r, "votes": races[(k, r["id"])]} for r in rs]} for k, rs in b.kinds.items()]}

    def look(self, now, rot, session):
        """One look at the race."""
        d, after = self.app.friends.load(), None
        key, done = (rot.get("current"), rot.get("runningClass")), rot.get("racesDone") or 0
        with self.lock:
            b = self.ballot
            if b and (not d["on"] or not d["vote"] or b.key != key or done < b.done or b.next and now > b.until):
                b = self.ballot = None
            if not d["on"] or not d["vote"] or not rot.get("active") or rot.get("changing"):
                return
            if not b:
                b = self.ballot = self._new(key, done, set(rot.get("tracks") or []))
                if not b:
                    return
            if b.next:
                return
            if b.votes and any(n % d["every"] == 0 for n in range(b.done + 1, done + 1)):
                after = self._finish(b, now)
            b.done, b.left = done, d["every"] - done % d["every"]
            if not b.next and session.get("type") == "Race" and b.left == 1 and b.told != done:
                b.told = done
                after = lambda: self.say(re.sub(r"^https?://", "", d["address"]) or d["title"] or "Pitwall")  # noqa: E731
        if after:  # talks to the server and takes the lock of Pitwall, so not while holding this one
            after()

    def _finish(self, b, now):
        race = self.winner(b)
        track, _, cls = race["id"].partition("+")
        b.next, b.until = f"{race['title']} · {race['note']}", now + 300
        self.recent.append(next(t["folder"] for t in self.app.game.tracks() if t["key"] == track))

        def change():
            try:
                with self.app.lock:
                    self.app.change(track, cls)
                print("vote:", b.next, flush=True)
            except BadRequest as e:
                print("vote:", e, flush=True)
                self.cancel()
        return change

    def say(self, where):
        try:
            self.app.post_action({"action": "chat", "text": CHAT[self.app.friends.load()["lang"]].format(where)[:200]})
        except Exception as e:  # nobody has to hear it for the vote to go on
            print("vote: chat:", type(e).__name__, flush=True)

    def run(self):
        while True:
            try:
                d = self.app.friends.load()
                if d["on"] and d["vote"] and self.app.guard.status()["running"]:
                    tools, state = self.app.try_ask("/api/tools/state"), self.app.try_ask("/api/admin/state")
                    if tools and state:
                        self.look(time.monotonic(), tools["rotation"], state.get("session") or {})
                else:
                    self.cancel()
            except Exception as e:
                print("vote:", type(e).__name__, e, flush=True)
            time.sleep(STEP)
