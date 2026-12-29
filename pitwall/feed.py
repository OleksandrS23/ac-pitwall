"""What the friends may see, and the small server that hands it to their page.

The friends' page runs in a container of its own (friends.py), which can be on the internet. It has no password of the game,
no access to its files and no way to change anything. All it can do is ask this server, on a network without published ports,
for the few things below.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler

from .diary import SPANS
from .drivers import Follower, alias, profiles
from .files import BadRequest, yaml_read
from .league import PERIOD, POINTS, parse_points
from .power import MINUTES, Refused
from .vote import EVERY, Closed
from .web import Replies, save_private

KINDS = (".zip", ".rar", ".7z", ".txt", ".pdf")
SCRIPT = "SCRIPT_90-PITWALL"
ON_MAP = ("id", "bot", "pos", "x", "z", "vx", "vz", "ts", "inPit")
IN_LIST = ("id", "name", "bot", "pos", "laps", "best", "last", "inPit")
SESSION = ("type", "name", "timeLeft", "laps", "leaderLap")
LAP_ID = r"(?:[0-9a-f]{12}|[0-9a-f]{8}-\d{1,4})"
WEATHER = ("type", "ambient", "road", "grip", "time")


def new_code():
    """Easy to read out: no letters or digits that look alike."""
    return "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))


class Friends:
    """The settings of the friends' page and the list of downloads. Kept in Pitwall's own state folder."""

    def __init__(self, state, folder=None, active=False):
        self.file, self.active = state / "friends.json", active
        self.folder = folder if folder and folder.is_dir() else None
        self.lock = threading.RLock()

    @property
    def writable(self):
        return bool(self.active and self.folder and os.access(self.folder, os.W_OK))

    def load(self):
        try:
            d = json.loads(self.file.read_text("utf-8"))
        except (OSError, ValueError):
            d = {}
        d = {"on": False, "title": "", "note": "", "downloads": False, "code": "", "all": False, "stats": True, "telemetry": False, "address": "", "game": "", "start": False, "idle": 0, "vote": False, "every": 3, "skipKinds": [], "skipTracks": [], "league": False, "points": POINTS, "against": "all", "fastest": False, "split": "kind", "lang": "en", "secret": "", "salt": "", "items": {}, **d}
        d["salt"] = d["salt"] or d["secret"]  # settings saved before the statistics came
        return d

    def files(self):
        out = {}
        for p in self.folder.iterdir() if self.folder else ():
            if p.suffix.lower() in KINDS and not p.name.startswith(".") and p.is_file() and not p.is_symlink():
                s = p.stat()
                out[p.name] = (s.st_size, s.st_mtime)
        return out

    def items(self, d=None):
        """Every file in the folder and every link, the newest first. What you put in the folder by hand starts hidden."""
        d, out = d or self.load(), []
        for name, (size, at) in self.files().items():
            known = d["items"].get("f:" + name, {})
            out.append({"id": "f:" + name, "name": known.get("name") or name.rsplit(".", 1)[0], "file": name, "size": size, "at": known.get("at", at), "show": known.get("show", False)})
        out += [{"id": k, **{f: x.get(f) for f in ("name", "url", "at", "show")}} for k, x in d["items"].items() if x.get("url")]
        return sorted(out, key=lambda x: (-x["at"], x["name"]))

    def state(self):
        d = self.load()
        return {"active": self.active, "folder": bool(self.folder), "writable": self.writable, "items": self.items(d), **{k: d[k] for k in ("on", "title", "note", "downloads", "code", "all", "stats", "telemetry", "address", "game", "start", "idle", "vote", "every", "skipKinds", "skipTracks", "league", "points", "against", "fastest", "split")}}

    def save(self, new):
        with self.lock:
            d = self.load()
            for k in ("on", "downloads", "all"):
                d[k] = bool(new.get(k))
            d["stats"], d["salt"] = bool(new.get("stats", True)), d["salt"] or secrets.token_hex(16)
            d["title"], d["note"] = str(new.get("title") or "").strip()[:80], str(new.get("note") or "").strip()[:2000]
            d["telemetry"], d["address"], d["lang"] = bool(new.get("telemetry")), str(new.get("address") or "").strip().rstrip("/"), "pt" if new.get("lang") == "pt" else "en"
            if d["address"] and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?", d["address"]):
                raise BadRequest("The address of the page has to look like https://races.example.com, with nothing after it.")
            d["start"], d["idle"] = bool(new.get("start")), new.get("idle") if new.get("idle") in MINUTES else 0
            d["vote"], d["every"] = bool(new.get("vote")), new.get("every") if new.get("every") in EVERY else 3
            d["league"], d["fastest"], d["against"] = bool(new.get("league")), bool(new.get("fastest")), "people" if new.get("against") == "people" else "all"
            d["split"] = "class" if new.get("split") == "class" else "kind"
            d["points"] = parse_points(new["points"]) if "points" in new else d["points"]
            for k in ("skipKinds", "skipTracks"):
                d[k] = sorted({str(x)[:120] for x in new.get(k) or []})[:2000]
            d["game"] = str(new.get("game") or "").strip()
            if d["game"] and not re.fullmatch(r"[A-Za-z0-9.-]+(:\d{1,5})?", d["game"]):
                raise BadRequest("The address of the game has to look like races.example.com, without http:// and with nothing after it.")
            if d["telemetry"] and not d["address"]:
                raise BadRequest("The data of the cars needs the address of the page: the game of each driver sends it there.")
            code = str(new.get("code") or "").strip()
            if not code and (d["downloads"] or d["all"]):
                code = new_code()
            if code and not 6 <= len(code) <= 60:
                raise BadRequest("The code needs 6 to 60 characters.")
            if code != d["code"] or not d["secret"]:
                d["code"], d["secret"] = code, secrets.token_hex(16)  # another secret: whoever used the old code has to type the new one
            save_private(self.file, d)

    @staticmethod
    def link(url):
        url = str(url or "").strip()
        if not re.fullmatch(r"https?://[^\s\"'<>\\]{3,500}", url):
            raise BadRequest("That link does not look right. It has to start with http:// or https://.")
        return url

    def script(self, text):
        """The server's csp_extra_options.ini with or without the line that makes the game of each driver send its data."""
        d = self.load()
        text = re.sub(r"(?ms)^\[" + SCRIPT + r"\]\s*?$.*?(?=^\[|\Z)", "", text)
        if d["on"] and d["telemetry"]:
            text = text.rstrip() + ("\n\n" if text.strip() else "") + f"[{SCRIPT}]\nSCRIPT='{d['address']}/telemetry.lua?s={{SessionID}}'\n"
        return text

    def add(self, name, file="", url="", mods=()):
        with self.lock:
            d = self.load()
            key = "f:" + file if file else "l:" + secrets.token_hex(6)
            d["items"][key] = {"name": str(name).strip()[:120] or "Mod", "at": time.time(), "show": True, "mods": [list(m) for m in mods], **({"url": self.link(url)} if url else {})}
            save_private(self.file, d)

    def edit(self, ident, name=None, show=None, remove=False):
        with self.lock:
            d = self.load()
            now = next((x for x in self.items(d) if x["id"] == ident), None)
            if not now:
                raise BadRequest("That download no longer exists.")
            if remove:
                if not now.get("url"):
                    raise BadRequest("Delete the file in its folder on the server. Here you can only hide it.")
                del d["items"][ident]
            else:
                x = d["items"].setdefault(ident, {"at": now["at"]})
                if name is not None:
                    x["name"] = str(name).strip()[:120] or now["name"]
                if show is not None:
                    x["show"] = bool(show)
                    if show and not now["show"]:
                        x["at"] = time.time()  # new for the friends from today
            save_private(self.file, d)

    def hide(self, mods):
        """A mod was taken off the server: nobody needs to download it any more."""
        with self.lock:
            d, gone = self.load(), {tuple(m) for m in mods}
            hit = [x for x in d["items"].values() if x.get("mods") and all(tuple(m) in gone for m in x["mods"])]
            for x in hit:
                x["show"] = False
            if hit:
                save_private(self.file, d)

    def public(self, port=9601):
        """For the friends' container only. The code goes along because that container is the one that checks it."""
        d = self.load()
        if not d["on"]:
            return {"on": False}
        items = [{k: v for k, v in x.items() if k != "show"} for x in self.items(d) if x["show"]] if d["downloads"] else []
        return {**{k: d[k] for k in ("on", "title", "note", "downloads", "code", "all", "stats", "telemetry", "address", "game", "start", "idle", "vote", "league", "lang", "secret")}, "port": port, "cars": hashlib.sha256(("cars" + d["salt"]).encode()).hexdigest(), "items": items}


class Feed:
    """Asks the game server at most once for everybody who is watching."""

    def __init__(self, app):
        self.app, self.kept, self.lock, self.docker = app, {}, threading.Lock(), (-9, None)
        self.follower = Follower(app, self._running)

    def _status(self):
        at, value = self.docker
        if time.monotonic() - at > 2:
            value = self.app.guard.status()
            self.docker = (time.monotonic(), value)
        return value

    def _running(self):
        """No need to go looking for a server that Docker says is stopped."""
        docker = self._status()
        return bool(docker["running"] or docker.get("error"))

    def _once(self, key, seconds, work):
        with self.lock:
            at, value = self.kept.get(key, (0, None))
            if not at or time.monotonic() - at > seconds:
                value = work()
                self.kept[key] = (time.monotonic(), value)
            return value

    def _state(self):
        def ask():
            if not self._running():
                return None
            try:
                return self.app.try_ask("/api/admin/state")
            except BadRequest:
                return None
        return self._once("state", 0.1, ask)

    def _names(self):
        g = self.app.game
        return self._once("names", 20, lambda: ({t["key"]: t["title"] for t in g.tracks()}, {c["key"]: c["title"] for c in g.classes()}, {c["key"]: c for c in g.cars()},
                                             {t["folder"] + ("-" + t["config"] if t["config"] else ""): t["title"] for t in g.tracks()}))

    def live(self):
        state, (track, cls), (tracks, classes, cars) = self._state(), self.app.game.current(), self._names()[:3]
        gaps = {c["id"]: c["int"] for c in (self.follower.book.frame or {}).get("cars", [])}
        out = {"track": tracks.get(track, track), "class": classes.get(cls, cls), "key": track, "running": bool(state), "starting": bool(not state and self._status()["running"]), "stopIn": self.app.power.left, "vote": self.app.vote.brief(), "next": self._once("next", 5, lambda: self._next(tracks, classes)) if state else None}
        if state:
            s, w = state.get("session") or {}, state.get("weather") or {}
            out |= {"session": {k: s.get(k) for k in SESSION}, "weather": {k: w.get(k) for k in WEATHER}, "safetyCar": self.app.safety_car(),
                    "cars": [{**{k: c.get(k) for k in IN_LIST}, "car": cars.get(c.get("model"), {}).get("name") or c.get("model"), "who": self._who(c), "int": gaps.get(c.get("id"))} for c in state.get("cars", [])]}
        return out

    def _next(self, titles, classes):
        """The tracks that come next by themselves, or None. Only AssettoServer-AI-Race has such a rotation, and it can stand still."""
        rot = {} if self.app.game.plain else (self.app.try_ask("/api/tools/state") or {}).get("rotation") or {}
        races, tracks = rot.get("racesPerTrack") or 0, rot.get("tracks") or []
        if not rot.get("active") or not races and rot.get("minutesLeft") is None or len(tracks) < 2:
            return None
        if yaml_read(self.app.store.read("rotation.yml")).get("Random"):
            return {"random": True, "left": None, "tracks": []}
        at = tracks.index(rot["current"]) + 1 if rot.get("current") in tracks else 0
        coming = [(tracks + tracks)[at + i].partition("+") for i in range(min(3, len(tracks) - 1))]
        return {"random": False, "left": max(1, races - (rot.get("racesDone") or 0)) if races else None, "tracks": [titles.get(t, t) + (f" · {classes.get(c, c)}" if c else "") for t, _, c in coming]}

    def cars(self):
        return [{k: c.get(k) for k in ON_MAP} for c in (self._state() or {}).get("cars", [])]

    def _who(self, car):
        """The player behind a car, under the name used in drivers(). Never the account itself."""
        d = self.app.friends.load()
        return alias(d["salt"], car["guid"]) if d["stats"] and d["salt"] and not car.get("bot") and car.get("guid") else None

    def driver(self, ident):
        conf, now = self.app.friends.load(), next((c for c in (self._state() or {}).get("cars", []) if c.get("id") == ident), {})
        here = self._here() if conf["stats"] and now else None
        d = self.follower.driver(ident, *(self.app.laps.marks(self._key(here), now.get("guid"), now.get("model")) if here else ()))
        if d:
            car = self._names()[2].get(d["model"], {})
            d |= {"car": car.get("name") or d["model"], "brand": car.get("brand"), "power": car.get("power"),
                  "who": self._who(now)}
        return d

    def _here(self):
        now = self.app.game.current()[0]
        return self._once("track " + now, 20, lambda: next((t for t in self.app.game.tracks() if t["key"] == now), None))

    @staticmethod
    def _key(t):
        """A track the way the statistics call it."""
        return t and t["folder"] + ("-" + t["config"] if t["config"] else "")

    def drivers(self):
        d, (_, _, cars, titles) = self.app.friends.load(), self._names()
        if not d["stats"] or not d["salt"]:
            return {"track": None, "drivers": []}
        return {"track": self._key(self._here()),
                "drivers": profiles(self.app.store.root / "stats/players.json", d["salt"], titles, {k: c["name"] for k, c in cars.items()})}

    def period(self, span):
        """The drivers in the last days only, and in as many days before those."""
        d, all_ = self.app.friends.load(), self.drivers()
        if not d["stats"] or not d["salt"]:
            return {**all_, "from": 0, "before": 0, "since": "", "whole": False}
        _, _, cars, titles = self._names()
        return {"track": all_["track"], **self._once("period " + span, 5, lambda: self.app.diary.profiles(span, all_["drivers"], d["salt"], titles, {k: c["name"] for k, c in cars.items()}, time.time()))}

    def laps(self, ids=None):
        """Every lap that can be compared, or two of them side by side."""
        d, (_, _, cars, titles) = self.app.friends.load(), self._names()
        on = d["stats"] and d["salt"]
        if ids:
            return self.app.laps.two(d["salt"], *ids) if on else None
        return self.app.laps.list(d["salt"], titles, {k: c["name"] for k, c in cars.items()}) if on else []

    def sessions(self):
        """Compact index of saved sessions for request validation."""
        d = self.app.friends.load()
        if not (d["stats"] and d["salt"]):
            return []
        archive = self.app.archive.settings()["friends"]
        return [{"id": s["id"], "count": s["count"], "race": s["race"]} for s in self.app.laps.sessions_list() if s.get("race") is None or archive]

    def session(self, sid):
        """Metadata of one saved session, without traces."""
        d = self.app.friends.load()
        if not (d["stats"] and d["salt"]):
            return None
        _, _, cars, titles = self._names()
        driver_ids = {p["name"]: p["id"] for p in self.drivers()["drivers"]}
        meta = self.app.laps.session_meta(sid, titles, {k: c["name"] for k, c in cars.items()}, driver_ids)
        if not meta or (meta["race"] is not None and not self.app.archive.settings()["friends"]):
            return None
        return meta

    def person(self, who):
        """The races of one driver, the newest first: from the points, and from the past races when the friends may see those.
        id leads to the past race, for as long as that one is kept."""
        d = self.app.friends.load()
        name = next((p["name"] for p in self.drivers()["drivers"] if p["id"] == who), None)
        if name is None:
            return None
        out = [{**r, "id": None} for r in self.app.league.races_of(who)[:1000]] if d["league"] else []
        for past in self.app.archive.list() if self.app.archive.settings()["friends"] else ():
            # the two are written down on their own, a few seconds apart
            same = min((r for r in out if not r["id"] and (r["track"], r["class"]) == (past["track"], past["class"]) and abs(r["at"] - past["at"]) < 90), key=lambda r: abs(r["at"] - past["at"]), default=None)
            place = next((p["place"] for p in past["people"] if p["name"] == name), None)
            if same:
                same["id"] = past["id"]
            elif place:
                out.append({"at": past["at"], "track": past["track"], "class": past["class"], "of": past["of"], "place": place, "points": None, "best": None, "id": past["id"]})
        _, classes, cars, titles = self._names()
        sessions = self.app.laps.sessions_of(name, titles, classes, {k: c["name"] for k, c in cars.items()}) if d["stats"] else []
        return {"races": sorted(out, key=lambda r: -r["at"]), "sessions": sessions}

    def picture(self, ident):
        """The livery of a slot. The game gives every slot a fixed one."""
        try:
            slot = self.app.game.liveries(self.app.game.preset()[1])["slots"][ident]
        except (BadRequest, IndexError):
            return None
        image = self.app.game.preview(slot["car"], slot["skin"])
        return {"jpg": base64.b64encode(image).decode()} if image else None

    def map(self):
        def ask():
            t = self.app.get_map({})
            return {k: t.get(k) for k in ("available", "line", "pit", "marks")}
        return self._once("map", 5, ask)


def make_feed(app):
    feed = Feed(app)
    feed.follower.start()

    class Handler(Replies, BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version, sys_version, timeout = "pitwall", "", 30

        def do_GET(self):
            work = {"/config": lambda: {**app.friends.public(urllib.parse.urlsplit(app.server.url).port or 9601), "archive": app.archive.settings()["friends"]}, "/live": feed.live, "/cars": feed.cars, "/map": feed.map, "/drivers": feed.drivers, "/laps": feed.laps, "/sessions": feed.sessions, "/vote": app.vote.public, "/races": app.vote.every}.get(self.path)
            one = re.fullmatch(r"/(driver|picture)/(\d{1,3})", self.path)
            if one:
                work = lambda: getattr(feed, one[1])(int(one[2]))  # noqa: E731
            span = re.fullmatch(rf"/drivers/({'|'.join(SPANS)})", self.path)
            if span:
                work = lambda: feed.period(span[1])  # noqa: E731
            person = re.fullmatch(r"/person/([0-9a-f]{12})", self.path)
            if person:
                work = lambda: feed.person(person[1])  # noqa: E731
            sess = re.fullmatch(r"/session/([0-9a-f]{8})", self.path)
            if sess:
                work = lambda: feed.session(sess[1])  # noqa: E731
            laps = re.fullmatch(rf"/laps/({LAP_ID})/({LAP_ID})", self.path)
            if laps:
                work = lambda: feed.laps(laps.groups())  # noqa: E731
            track = re.fullmatch(r"/track/(photo|shape)/([\w.-]{1,100})", self.path)
            if track:
                work = lambda: {"image": base64.b64encode(getattr(app.game, "track_" + track[1])(track[2]) or b"").decode()}  # noqa: E731
            league = re.fullmatch(r"/league/(" + PERIOD.pattern + ")", self.path)
            if league and app.friends.load()["league"]:
                work = lambda: app.league.table(league[1])  # noqa: E731
            past = re.fullmatch(r"/archive(?:/([0-9a-f]{8}))?", self.path)
            if past and app.archive.settings()["friends"]:
                work = (lambda: {"file": base64.b64encode(app.archive.read(past[1])).decode()}) if past[1] else app.archive.list  # noqa: E731
            try:
                if not work or self.path != "/config" and not app.friends.load()["on"]:
                    return self.reply(404, {"error": "Not found."})
                self.reply(200, work())
            except (BrokenPipeError, ConnectionResetError):
                pass
            except BadRequest:
                self.reply(404, {"error": "Not found."})
            except Exception as e:
                print("feed:", type(e).__name__, e, flush=True)
                self.reply(500, {"error": "Not available."})

        def do_POST(self):
            """The only two things this port takes: a vote, and to start the server for whoever knows the password of the game."""
            size = int(self.headers.get("Content-Length") or 0)
            if self.path not in ("/start", "/vote") or not 0 < size <= 1000:
                self.close_connection = True
                return self.reply(404, {"error": "Not found."})
            try:
                d = json.loads(self.rfile.read(size))
                if self.path == "/vote":
                    app.vote.cast(str(d["id"]), str(d["who"])[:64], str(d["kind"]), str(d["race"]))
                    return self.reply(200, {"ok": True})
                app.power.start_server(d["password"])
                feed.docker = (-9, None)
                self.reply(200, {"ok": True})
            except Closed:
                self.reply(409, {"error": "Not available."})
            except Refused:
                self.reply(403, {"error": "Not available."})
            except (LookupError, ValueError, TypeError):
                self.reply(404, {"error": "Not found."})
            except BadRequest as e:
                print("feed: start:", e, flush=True)
                self.reply(502, {"error": "Not available."})

        def log_message(self, fmt, *args):
            pass

    return Handler
