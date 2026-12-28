"""The friends vote on what comes next: first the kind of race, then the track. The change waits for the end of the race.

The server counts the races that were driven to the end on a track. With a vote every three races, the third one opens it,
and when that race is over the winner comes. Whatever the owner changes in Pitwall goes first and closes the vote.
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
MOST = 5  # races to pick from
VOTERS = 300
ANY = "any"
KART = re.compile(r"kart|gpk", re.I)
CHAT = {"en": "Vote for the next race at {0}", "pt": "Vota na proxima corrida em {0}"}


class Closed(Exception):
    pass


class Ballot:
    def __init__(self, key, done, now, left):
        self.key, self.done, self.stage, self.votes = key, done, "", {}
        # the kind gets a part of the race, the track the rest of it
        self.until, self.races = now + max(40, min(300, left * .4 if left else 240)), {}
        self.options, self.id, self.next, self.touched = [], "", None, False

    def ask(self, stage, options):
        self.stage, self.options, self.votes, self.id = stage, options, {}, secrets.token_hex(4)


class Vote(threading.Thread):
    def __init__(self, app, chance=None):
        super().__init__(daemon=True)
        self.app, self.chance = app, chance or random.SystemRandom()
        self.ballot, self.skip, self.recent, self.lock = None, None, deque(maxlen=6), threading.RLock()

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

    def _tracks(self, b, races):
        g = self.app.game
        tracks, classes = {t["key"]: t["title"] for t in g.tracks()}, {c["key"]: c["title"] for c in g.classes()}
        b.ask("race", [{"id": f"{t}+{c}", "title": tracks[t], "note": classes[c]} for t, c in self.some(races)])

    # ------------------------------------------------------------ the vote

    def cast(self, ident, who, choice):
        with self.lock:
            b = self.ballot
            if not b or b.id != ident or b.stage == "next" or choice != ANY and choice not in [o["id"] for o in b.options]:
                raise Closed
            if who not in b.votes and len(b.votes) >= VOTERS:
                raise Closed
            b.votes[who], b.touched = choice, True

    def cancel(self):
        with self.lock:
            if self.ballot:
                self.skip, self.ballot = (self.ballot.key, self.ballot.done), None

    def winner(self, b):
        """The most votes. A draw, no votes at all or 'surprise me' are left to chance."""
        ids = [o["id"] for o in b.options]
        count = Counter(b.votes.values())
        best = max(count.values(), default=0)
        won = self.chance.choice(sorted(k for k, n in count.items() if n == best)) if best else ANY
        return self.chance.choice(ids) if won == ANY else won

    def public(self):
        with self.lock:
            b = self.ballot
            if not b:
                return None
            if b.stage == "next":
                return {"stage": "next", "title": b.next}
            count = Counter(b.votes.values())
            return {"id": b.id, "stage": b.stage, "options": [{**o, "votes": count[o["id"]]} for o in b.options] + [{"id": ANY, "title": "", "votes": count[ANY]}],
                    "left": max(0, round(b.until - time.monotonic())) if b.stage == "kind" else None}

    def look(self, now, rot, session, people):
        """One look at the race. people() is only asked when it matters."""
        d, after = self.app.friends.load(), None
        key, done = (rot.get("current"), rot.get("runningClass")), rot.get("racesDone") or 0
        with self.lock:
            b = self.ballot
            if b and (not d["on"] or not d["vote"] or b.key != key or done < b.done or b.stage == "next" and now > b.until):
                b = self.ballot = None
            if not d["on"] or not d["vote"] or not rot.get("active") or rot.get("changing"):
                return
            racing = session.get("type") == "Race"
            if not b:
                if racing and done % d["every"] == d["every"] - 1 and self.skip != (key, done):
                    after = self._open(key, done, now, session, set(rot.get("tracks") or []))
            elif b.stage == "next":
                pass
            elif done > b.done:
                after = self._finish(b, now, people)
            elif b.stage == "kind" and now >= b.until:
                self._tracks(b, b.races[self.winner(b)])
        if after:  # talks to the server and takes the lock of Pitwall, so not while holding this one
            after()

    def _open(self, key, done, now, session, known):
        here = (key[0] or "").partition("+")[0]
        races = self.races(known, here)
        if not races:
            self.skip = (key, done)
            return None
        b = Ballot(key, done, now, session.get("timeLeft"))
        b.races = races
        if len(races) > 1:
            b.ask("kind", [{"id": k, "title": k} for k in races])
        else:
            self._tracks(b, next(iter(races.values())))
        self.ballot = b
        d = self.app.friends.load()
        return lambda: self.say(re.sub(r"^https?://", "", d["address"]) or d["title"] or "Pitwall")

    def _finish(self, b, now, people):
        if not b.touched and people() == 0:
            self.ballot = None  # nobody there and nobody asked for it: carry on here
            return None
        if b.stage == "kind":  # a race too short for both questions
            self._tracks(b, b.races[self.winner(b)])
        race = self.winner(b)
        option = next(o for o in b.options if o["id"] == race)
        track, _, cls = race.partition("+")
        b.stage, b.next, b.until = "next", f"{option['title']} · {option['note']}", now + 300
        self.recent.append(next(t["folder"] for t in self.app.game.tracks() if t["key"] == track))

        def change():
            try:
                with self.app.lock:
                    self.app.change(track, cls)
                print("vote:", b.next, flush=True)
            except BadRequest as e:
                print("vote:", e, flush=True)
                self.ballot = None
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
                if (d["on"] and d["vote"] or self.ballot) and self.app.guard.status()["running"]:
                    tools, state = self.app.try_ask("/api/tools/state"), self.app.try_ask("/api/admin/state")
                    if tools and state:
                        self.look(time.monotonic(), tools["rotation"], state.get("session") or {}, self.app.power.people)
                else:
                    self.ballot = None
            except Exception as e:
                print("vote:", type(e).__name__, e, flush=True)
            time.sleep(STEP)
