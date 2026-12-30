"""The web page's server: login, API and static files. Python's standard library only."""
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import threading
import time
import traceback
import urllib.parse
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import schema
from .archive import Archive
from .diary import Diary
from .botlaps import BotLaps
from .laps import Laps
from .blocked import Blocked
from .feed import Friends, make_feed, new_code
from .files import BadRequest, Store
from .game import ONCE, GROUP_ORDER, Game
from .league import League
from .mods import MAX_PART, Mods
from .original import Original, OriginalGame, is_original
from .plain import Plain
from .plain_files import PlainGame, is_plain
from .power import Power
from .remote import Guard, Offline, Server
from .vote import Vote
from .web import Replies, save_private

SESSION_DAYS = 30
SETUP_MINUTES = 60


class Denied(Exception):
    pass


class Auth:
    """One user, one password (scrypt). Sessions are random tokens of which only the hash is stored."""

    def __init__(self, folder):
        self.file, self.sessions_file = Path(folder) / "auth.json", Path(folder) / "sessions.json"
        self.started, self.lock = time.time(), threading.Lock()
        self.fails, self.blocked_until = 0, 0.0
        self.sessions = self._load(self.sessions_file)

    @staticmethod
    def _load(p):
        try:
            return json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            return {}

    @property
    def configured(self):
        return self.file.is_file()

    @property
    def setup_open(self):
        return not self.configured and time.time() - self.started < SETUP_MINUTES * 60

    @staticmethod
    def _hash(password, salt):
        return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1).hex()

    def set_password(self, password):
        if not isinstance(password, str) or not 1 <= len(password) <= 200:
            raise BadRequest("Type a password, up to 200 characters.")
        salt = secrets.token_hex(16)
        save_private(self.file, {"salt": salt, "hash": self._hash(password, salt)})
        self.sessions = {}

    def setup(self, password):
        with self.lock:
            if self.configured:
                raise BadRequest("The password is already set.")
            if not self.setup_open:
                raise BadRequest("The time to create the password is over. Restart the Pitwall app and try again.")
            self.set_password(password)
            return self._new_session()

    def _verify(self, password):
        d = self._load(self.file)
        return bool(d) and isinstance(password, str) and len(password) <= 200 and hmac.compare_digest(self._hash(password, d["salt"]), d["hash"])

    def login(self, password):
        with self.lock:
            wait = self.blocked_until - time.time()
            if wait > 0:
                raise BadRequest(f"Too many attempts. Wait {int(wait) + 1} seconds.")
            if not self._verify(password):
                self.fails += 1
                if self.fails >= 5:
                    self.blocked_until = time.time() + min(900, 15 * 2 ** (self.fails - 5))
                raise BadRequest("Wrong password.")
            self.fails = 0
            return self._new_session()

    def change(self, old, new):
        with self.lock:
            if not self._verify(old):
                raise BadRequest("The current password is wrong.")
            self.set_password(new)
            return self._new_session()

    def _new_session(self):
        token = secrets.token_urlsafe(32)
        now = time.time()
        self.sessions = {k: v for k, v in self.sessions.items() if v > now}
        self.sessions[hashlib.sha256(token.encode()).hexdigest()] = now + SESSION_DAYS * 86400
        save_private(self.sessions_file, self.sessions)
        return token

    def valid(self, token):
        return self.configured and bool(token) and self.sessions.get(hashlib.sha256(token.encode()).hexdigest(), 0) > time.time()

    def logout(self, token):
        with self.lock:
            if self.sessions.pop(hashlib.sha256((token or "").encode()).hexdigest(), None):
                save_private(self.sessions_file, self.sessions)


ACCENTS = ("yellow", "orange", "red", "pink", "purple", "blue", "green")  # as in web/accent.js


class App:
    def __init__(self, data, state, ac_url, guard_url, share=None, friends=False, archive=None):
        self.store = Store(data, Path(state) / "backups")
        self.game = (OriginalGame if is_original(self.store.root) else PlainGame if is_plain(self.store.root) else Game)(self.store)
        self.auth = Auth(state)
        self.guard = Guard(guard_url)
        password = lambda: self.game.password(admin=True)  # noqa: E731
        self.server = (Original if self.game.original else Plain)(ac_url, password, self.game, self.restart, keep=lambda: self.friends.load()["stats"]) if self.game.plain else Server(ac_url, password)
        self.dirty_file = Path(state) / "changed-at"
        self.safety_file, self.accent_file = Path(state) / "safety-car", Path(state) / "accent"
        self.lock = threading.RLock()
        self.friends = Friends(Path(state), Path(share) if share else None, friends)
        self.mods = Mods(self.game, self.changed, self.friends)
        self.power, self.vote, self.league = Power(self), Vote(self), League(self, Path(state))
        self.archive = Archive(self, Path(state), Path(archive) if archive else None)
        self.laps = Laps(self, Path(state), Path(archive) if archive else None)
        self.botlaps = BotLaps(self, Path(state), Path(archive) if archive else None)
        self.diary = Diary(self, Path(state), Path(archive) if archive else None)
        self.blocked = Blocked(self, Path(state))

    # ------------------------------------------------------------ helpers

    def run_server(self, action):
        """Every start, stop and restart goes through here: the normal AssettoServer needs its files put together first."""
        if self.game.plain and (action == "restart" or action == "start" and not self.guard.status()["running"]):
            self.game.compose(self.server.address())
            self.server.starts()
        self.guard.do(action)
        if self.game.plain:
            self.server.kept = (-99.0, None)  # what it said before is no longer true

    def restart(self):
        with self.lock:
            self.game.hold_once()
            self.run_server("restart")

    def changed(self):
        self.dirty_file.write_text(str(time.time()))

    def pending(self):
        """Something was saved after the server last read its files (it writes current-preset on every start)."""
        try:
            return float(self.dirty_file.read_text()) > (self.store.root / "current-preset").stat().st_mtime
        except (OSError, ValueError):
            return False

    def safety_car(self):
        """Its speed while it is out, else 0. The server does not tell, so the last order counts, until the next start."""
        try:
            if self.safety_file.stat().st_mtime > (self.store.root / "current-preset").stat().st_mtime:
                return int(self.safety_file.read_text())
        except (OSError, ValueError):
            pass
        return 0

    def accent(self):
        """The colour of the page, for everybody who opens it. The friends' page has one for each browser instead."""
        try:
            name = self.accent_file.read_text().strip()
        except (OSError, ValueError):
            name = ""
        return name if name in ACCENTS else ACCENTS[0]

    def try_ask(self, path):
        try:
            return self.server.ask(path, timeout=3)
        except Offline:
            return None

    # ------------------------------------------------------------ reading

    def get_live(self, q):
        docker = self.guard.status()
        out = {"docker": docker, "pending": self.pending(), "safetyCar": self.safety_car() if docker["running"] else 0, "state": None, "bots": None, "stopIn": self.power.left, "vote": self.vote.brief(), "problem": docker.get("error"), "deaf": self.game.plain and docker["running"] and self.server.deaf}
        if docker["running"] or docker.get("error"):
            try:
                out["state"] = self.try_ask("/api/admin/state")
                if out["state"]:
                    out["bots"] = self.try_ask("/api/bots/state")
            except BadRequest as e:
                out["problem"] = str(e)
        track, cls = self.game.current()
        out["current"] = {"track": track, "class": cls}
        return out

    def get_cars_now(self, q):
        """Only what the map needs, for many updates per second."""
        state = self.try_ask("/api/admin/state") or {}
        return [{k: c.get(k) for k in ("id", "bot", "pos", "x", "z", "vx", "vz", "ts", "inPit")} for c in state.get("cars", [])]

    def get_map(self, q):
        return self.try_ask("/api/admin/track") or {"available": False}

    def get_game(self, q):
        track, cls = self.game.current()
        return {"tracks": self.game.tracks(), "classes": self.game.classes(), "races": self.game.ready_races(), "groups": GROUP_ORDER,
                "newTracks": self.game.new_tracks(), "slots": self.game.total_slots(), "carNames": {c["key"]: c["name"] for c in self.game.cars()}, "current": {"track": track, "class": cls, "once": self.game.once_values(), "onceCars": self.game.once_cars()}}

    def get_schema(self, q):
        return {"plain": self.game.plain, "original": self.game.original, "server": self.game.schema(), "bots": [] if self.game.plain else schema.BOTS, "traits": schema.TRAITS, "rules": schema.RULES, "version": os.environ.get("PITWALL_VERSION", "dev")}

    def get_cars(self, q):
        return self.game.cars()

    def get_settings(self, q):
        return self.game.settings(q.get("scope", "base"), q.get("key", ""))

    def get_rules(self, q):
        return self.game.rules(q.get("track", ""), q.get("class", ""))

    def get_bots(self, q):
        d = self.game.bots()
        for k in self._bots_too_new():
            del d["values"][k]
        return d

    def _bots_too_new(self):
        """The settings that this game server may not know yet."""
        missing = [k for k in schema.BOT_NEWER if k not in self.game.bots_written()]
        if missing:
            try:
                ai = ((self.try_ask("/api/bots/state") if self.guard.status()["running"] else None) or {}).get("ai") or {}
            except BadRequest:
                ai = {}
            missing = [k for k in missing if schema.BOT_FIELDS[k]["live"] not in (ai.get("features") or {})]
        return missing

    def get_weather(self, q):
        return self.server.ask("/api/admin/server", {"action": "weathertypes"})

    def get_files(self, q):
        return self.game.editable_files()

    def get_file(self, q):
        rel = q.get("path", "")
        if not self.store.path(rel).is_file():
            raise BadRequest("That file does not exist.")
        text = self.store.read(rel)
        return {"path": rel, "text": text.encode("utf-8", "replace").decode(), "stamp": hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()}

    def get_history(self, q):
        return self.store.history()

    def get_log(self, q):
        if q.get("source") == "docker":
            return {"name": "Docker", "text": self.guard.logs()[-60000:]}
        logs = sorted((self.store.root / "logs").glob("*.txt"), key=lambda p: p.stat().st_mtime)
        if not logs:
            return {"name": "", "text": ""}
        with open(logs[-1], "rb") as f:
            f.seek(max(0, logs[-1].stat().st_size - 60000))
            return {"name": logs[-1].name, "text": f.read().decode("utf-8", "replace")}

    # ------------------------------------------------------------ changing

    def post_power(self, d):
        if d.get("action") == "restart":
            self.game.hold_once()
        self.run_server(d.get("action"))
        return {"message": {"start": "Starting the server.", "stop": "Server stopped.", "restart": "Restarting the server."}[d["action"]]}

    def post_change(self, d):
        track, cls, values, cars = str(d.get("track", "")), str(d.get("class", "")), d.get("values") or {}, d.get("cars") or None
        if cls in ONCE:
            raise BadRequest("That class is not on the server.")
        out = self.change(track, self.game.once(track, cls, values, cars) if values or cars else cls, bool(d.get("again")))
        self.vote.cancel()
        return out

    def post_vote_cancel(self, d):
        self.vote.cancel()
        return {"message": "All votes are gone. Everybody can vote again."}

    def change(self, track, cls, again=False):
        t, c = self.game.check_combo(track, cls)
        title = f"{t['title']} · {c['title']}"
        if self.game.plain and self.guard.status()["running"]:
            if self.game.preset() == (track, cls) and not again:
                return {"message": f"The server is already in {title}."}
            self.game.set_next_start(track, cls)
            self.run_server("restart")
            return {"message": f"Changing to {title}. Anyone connected has to join again."}
        state = self.try_ask("/api/tools/state") if self.guard.status()["running"] else None
        if not state:
            self.game.set_next_start(track, cls)
            return {"message": f"Saved. The server starts in {title}."}
        rot = state["rotation"]
        same_track = rot["current"] == track
        if rot["active"] and track in rot["tracks"]:
            if same_track and rot.get("runningClass") == cls:
                if again:  # the same race with other rules
                    self.run_server("restart")
                    return {"message": f"Changing to {title}. Anyone connected has to join again."}
                return {"message": f"The server is already in {title}."}
            act = "/api/tools/action"
            if same_track:
                self.server.ask(act, {"action": "class", "text": cls})
            else:
                self.server.ask(act, {"action": "class", "text": cls + " next"})
                if not self.server.ask(act, {"action": "rotate", "text": track}).get("ok"):
                    raise BadRequest("A change is already under way. Wait a few seconds.")
        else:
            # the running server does not know this track yet
            self.game.set_next_start(track, cls)
            self.run_server("restart")
        return {"message": f"Changing to {title}. Anyone connected has to join again."}

    def end_once(self):
        """Rules for one race: once it runs, the class goes back to the real one, for the next track and the next start."""
        cls = self.game.preset()[1]
        if cls not in ONCE or self.game._class_line() != cls:
            return
        rot = (self.try_ask("/api/tools/state") or {}).get("rotation") or {}
        if rot.get("runningClass") == cls and not rot.get("changing"):
            self.server.ask("/api/tools/action", {"action": "class", "text": self.game.origin(cls) + " next"})

    def post_race(self, d):
        self.game.save_race(str(d.get("track", "")), str(d.get("class", "")), bool(d.get("keep")))
        return {"message": "Race saved." if d.get("keep") else "Race removed."}

    def post_settings(self, d):
        if self.game.save_settings(d.get("scope"), d.get("key", ""), d.get("values") or {}, str(d.get("track") or "")):
            self.changed()
        return {"message": "Saved. It applies from the next start."}

    def post_accent(self, d):
        if d.get("name") not in ACCENTS:
            raise BadRequest("Pick a colour from the list.")
        self.accent_file.write_text(d["name"])
        return {"ok": True}

    def post_reveal(self, d):
        return {"password": self.game.password()}

    def post_bots(self, d):
        if self.game.plain:
            raise BadRequest("This server has no race bots.")
        if d.get("values") and any(k in d["values"] for k in self._bots_too_new()):
            raise BadRequest("Your game server does not have this setting yet. Update it and start it, then try again.")
        values = self.game.save_bots(d.get("values") or {}, d.get("shares"), d.get("traits"))
        live = {schema.BOT_FIELDS[k]["live"]: v for k, v in values.items() if schema.BOT_FIELDS[k].get("live")}
        later = bool(d.get("shares") or d.get("traits")) or len(live) < len(values)
        try:
            if live and self.guard.status()["running"]:
                self._bots_now(live)
        except (Offline, BadRequest):
            later = True
        if later:
            self.changed()
        return {"message": "Saved. Some of it only applies from the next start." if later else "Saved and already in effect.", "later": later}

    def _bots_now(self, live):
        ai = "/api/bots/ai"
        if "strength" in live or "spread" in live:
            now = self.game.bots()["values"]
            self.server.ask(ai, {"strength": now.get("AiStrength", 94), "spread": now.get("AiStrengthSpread", 3)})
        if "aggression" in live:
            self.server.ask(ai, {"aggression": live["aggression"]})
        if "rubber" in live:
            self.server.ask(ai, {"rubber": live["rubber"]})
        if "grid" in live:
            self.server.ask(ai, {"gridOrder": live["grid"]})
        if "count" in live:
            self.server.command(f"bots_count {live['count'] if live['count'] >= 0 else 'on'}")
        for name, value in live.items():
            if isinstance(value, bool):
                self.server.ask(ai, {"feature": name, "on": value})

    def post_bot(self, d):
        body = {}
        if d.get("strength") is not None:
            body["strength"] = schema.check({"label": "Strength", "type": "float", "key": "s", "min": 50, "max": 110}, d["strength"])
        if d.get("aggression") is not None:
            body["aggression"] = schema.check({"label": "Aggression", "type": "float", "key": "a", "min": 0, "max": 100}, d["aggression"])
        if d.get("personality"):
            body["personality"] = str(d["personality"])
        body["pit"] = bool(d.get("pit"))
        self.server.ask(f"/api/bots/bot/{int(d['id'])}", body)
        return {"message": "Bot called to the pits." if body["pit"] else "Bot changed until the next start."}

    def post_action(self, d):
        kind = d.get("action")
        if kind in ("next", "restart"):
            ok = self.server.ask("/api/admin/server", {"action": kind}).get("ok")
            return {"message": ("Next session." if kind == "next" else "Session restarted.") if ok else "The server did not allow a session change right now."}
        if kind in ("time", "cspweather", "rain", "grip", "chat", "kick", "temperature"):
            body = {k: d[k] for k in ("text", "a", "b", "c", "id") if k in d}
            self.server.ask("/api/admin/server", {"action": kind, **body})
            return {"message": {"chat": "Message sent.", "kick": "Player kicked."}.get(kind, "Changed. It lasts until the next start.")}
        if kind == "safetycar" and not self.game.plain:
            kmh = schema.check({"label": "Safety car", "type": "int", "key": "SC", "min": 31, "max": 299}, d.get("a", 100)) if d.get("on") else 0
            self.server.command(f"bots_sc on {kmh}" if kmh else "bots_sc off")
            self.safety_file.write_text(str(kmh))
            return {"message": f"Safety car out: the bots slow down to {kmh} km/h." if kmh else "Safety car in: racing again."}
        if kind == "command":
            text = str(d.get("text", "")).strip()
            if not text:
                raise BadRequest("Type a command.")
            return {"output": self.server.command(text) or "Done. The server gave no reply."}
        raise BadRequest("Unknown action.")

    def get_blocked(self, q):
        return self.blocked.state()

    def post_block(self, d):
        name = self.blocked.add(d.get("id", ""))
        return {"message": f"{name} is blocked." if name else "Blocked."}

    def post_unblock(self, d):
        return {"message": "Unblocked. They can join again." if self.blocked.remove(d.get("id", "")) else "Unblocked. They can join again from the next start of the server."}

    def post_class(self, d):
        self.game.save_class(str(d.get("key", "")), str(d.get("title", "")), str(d.get("description", "")), [str(m) for m in d.get("models", [])],
                             d.get("people"), d.get("bots"), bool(d.get("create")), None if d.get("group") is None else str(d["group"]), d.get("values") or {}, str(d.get("source") or ""), str(d.get("track") or ""))
        if d.get("key") == self.game.current()[1]:
            self.changed()
        return {"message": "Class saved."}

    def post_class_copy(self, d):
        title = d.get("title")
        key = self.game.copy_class(str(d.get("key", "")), title, d.get("values") or {}, str(d.get("track") or ""), d.get("cars") or None)
        return {"message": f"New class: {str(title).strip()}.", "key": key}

    def post_class_cars(self, d):
        """The cars of a mod just installed, put in one or more classes."""
        keys = [str(k) for k in d.get("classes") or []]
        names = self.game.add_to_classes([str(m) for m in d.get("cars") or []], keys, d.get("title"))
        if self.game.current()[1] in keys:
            self.changed()
        return {"message": f"Now in: {', '.join(names)}"}

    def get_liveries(self, q):
        return self.game.liveries(q.get("class", ""))

    def post_liveries(self, d):
        self.game.save_liveries(str(d.get("key", "")), d.get("skins"))
        if d.get("key") == self.game.current()[1]:
            self.changed()
        return {"message": "Liveries saved."}

    def post_class_delete(self, d):
        self.game.delete_class(str(d.get("key", "")))
        return {"message": "Class deleted. You can undo it in the history."}

    def post_track(self, d):
        return {"key": self.game.add_track(str(d.get("folder", "")), str(d.get("config", "")), str(d.get("title", ""))), "message": "Track added."}

    # ------------------------------------------------------------ mods

    def get_mods(self, q):
        return self.mods.state()

    def post_mod_start(self, d):
        return {"id": self.mods.start(d.get("name", ""), d.get("size"))}

    def post_mod_check(self, d):
        self.mods.check(str(d.get("id", "")))
        return {"ok": True}

    def post_mod_discard(self, d):
        self.mods.discard(str(d.get("id", "")))
        return {"ok": True}

    def post_mod_install(self, d):
        kept = self.mods.install(str(d.get("id", "")), d.get("picks"), str(d.get("offer") or ""), d.get("url"))
        return {"message": "Installed on the server." if kept else "Installed on the server, but the file could not be kept for the Public Pitwall. Check the space and the owner of that folder."}

    def post_mod_undo(self, d):
        self.mods.undo(str(d.get("id", "")))
        return {"message": "Undone. The server's folder is as it was before."}

    # ------------------------------------------------------------ the races so far

    def get_archive(self, q):
        return {**self.archive.settings(), "page": self.friends.active, "apart": self.archive.apart, "writable": self.archive.writable, "races": self.archive.list(), "sessionsSize": sum(s["size"] for s in self.laps.sessions_list())}

    def get_botlaps(self, q):
        """How the bots drive next to people, to tune them."""
        return self.botlaps.read()

    def post_archive(self, d):
        self.archive.save_settings(d)
        return {"message": "Saved."}

    def post_archive_remove(self, d):
        self.archive.remove(str(d.get("id", "")))
        return {"message": "Race deleted."}

    # ------------------------------------------------------------ the friends' page

    def get_friends(self, q):
        groups = {c["group"] for c in self.game.classes()}
        return {**self.friends.state(), "results": self.league.recent(), "kinds": [g for g in GROUP_ORDER if g in groups] + sorted(groups - set(GROUP_ORDER)), "tracks": [{"key": t["key"], "title": t["title"]} for t in self.game.tracks() if t["installed"]]}

    def post_friends(self, d):
        if d.get("start") and not self.game.password():
            raise BadRequest("Give the server a password in Settings first. Without one, anybody could start it.")
        self.friends.save(d)
        rel = "cfg/csp_extra_options.ini"
        old = self.store.read(rel)
        new = self.friends.script(old)
        if new.strip() != old.strip():
            self.store.write({rel: new}, "Data of the cars")
            self.changed()
            return {"message": "Saved. The data of the cars changes from the next start of the server."}
        return {"message": "Saved. The Public Pitwall shows it in a few seconds."}

    def post_league_remove(self, d):
        self.league.remove(str(d.get("id", "")))
        return {"message": "Race taken out. The points are worked out without it."}

    def post_friends_code(self, d):
        return {"code": new_code()}

    def post_friends_link(self, d):
        self.friends.add(d.get("name") or "", url=self.friends.link(d.get("url")))
        return {"message": "Link added."}

    def post_friends_item(self, d):
        self.friends.edit(str(d.get("id", "")), d.get("name"), d.get("show"), bool(d.get("remove")))
        return {"message": "Link removed." if d.get("remove") else "Saved. The Public Pitwall shows it in a few seconds."}

    def post_file(self, d):
        rel, text = str(d.get("path", "")), d.get("text")
        if rel == "current-preset" or not self.store.path(rel).is_file() or not isinstance(text, str) or len(text) > 500_000:
            raise BadRequest("That file cannot be saved.")
        old = self.store.read(rel)
        if hashlib.sha256(old.encode("utf-8", "surrogateescape")).hexdigest() != d.get("stamp"):
            raise BadRequest("The file changed in the meantime. Open it again before saving.")
        text = text.replace("\r\n", "\n")
        if self.store.write({rel: text.replace("\n", "\r\n") if "\r\n" in old else text}, f"File {rel}"):
            self.changed()
        return {"message": "File saved. It applies from the next start."}

    def post_undo(self, d):
        self.store.undo(str(d.get("id", "")))
        self.changed()
        return {"message": "Undone. It applies from the next start."}


def host_ok(host):
    """Only addresses, localhost and Tailscale names. A foreign domain pointed at this machine (DNS rebinding) is refused."""
    name = urllib.parse.urlsplit("//" + (host or "")).hostname or ""
    if not name:
        return False
    if name == "localhost" or name.endswith(".ts.net") or name in os.environ.get("ALLOWED_HOSTS", "").split(","):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return False


def make_handler(app):
    class Handler(Replies, BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version, sys_version = "pitwall", ""
        timeout = 30

        def token(self):
            try:
                c = SimpleCookie(self.headers.get("Cookie", "")).get("pitwall")
            except CookieError:
                return ""
            return c.value if c else ""

        def cookie(self, token):
            age = SESSION_DAYS * 86400 if token else 0
            return (("Set-Cookie", f"pitwall={token}; Path=/; HttpOnly; SameSite=Strict; Max-Age={age}"),)

        def run(self, work):
            try:
                if not host_ok(self.headers.get("Host")):
                    return self.reply(403, {"error": "Address not allowed."})
                work()
            except Denied:
                self.reply(401, {"error": "Sign in first."})
            except BadRequest as e:
                self.reply(400, {"error": str(e)})
            except Offline:
                self.reply(400, {"error": "The server is not answering. Is it on?"})
            except (KeyError, TypeError, ValueError, AttributeError):
                traceback.print_exc()
                self.reply(400, {"error": "Invalid request."})
            except (BrokenPipeError, ConnectionResetError):
                pass
            except Exception:
                traceback.print_exc()
                self.reply(500, {"error": "Something went wrong on the page. Look at the logs of the Pitwall app."})

        def do_GET(self):
            self.run(self._get)

        do_HEAD = do_GET

        def _get(self):
            url = urllib.parse.urlsplit(self.path)
            if not url.path.startswith("/api/"):
                return self.page("index.html" if url.path == "/" else url.path.lstrip("/"))
            if url.path == "/api/session":
                return self.reply(200, {"in": app.auth.valid(self.token()), "setup": not app.auth.configured, "setupOpen": app.auth.setup_open, "accent": app.accent()})
            if not app.auth.valid(self.token()):
                raise Denied
            if url.path == "/api/preview":
                q = dict(urllib.parse.parse_qsl(url.query))
                image = app.game.preview(q.get("car", ""), q.get("skin", ""))
                return self.reply(200, image, "image/jpeg") if image else self.reply(404, {"error": "Not found."})
            if url.path.startswith("/api/archive/"):
                return self.reply(200, app.archive.read(url.path[13:]), extra=(("Content-Encoding", "gzip"),))
            work = getattr(app, "get_" + url.path[5:], None) if re.fullmatch(r"/api/[a-z_]+", url.path) else None
            if not work:
                return self.reply(404, {"error": "Not found."})
            self.reply(200, work(dict(urllib.parse.parse_qsl(url.query))))

        def do_POST(self):
            self.run(self._post)

        def _mod_part(self, size):
            """A piece of a mod, as plain bytes. Whoever is not signed in is turned away before anything is read."""
            self.close_connection = True
            if self.headers.get("X-Pitwall") != "1":
                return self.reply(403, {"error": "Request refused."})
            if not app.auth.valid(self.token()):
                raise Denied
            if not 0 < size <= MAX_PART:
                raise BadRequest("Request too large.")
            q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            done = app.mods.part(q.get("id", ""), int(q.get("at", "-1")), self.rfile, size)
            self.close_connection = False
            self.reply(200, done)

        def _post(self):
            size = int(self.headers.get("Content-Length") or 0)
            if self.path.startswith("/api/mod-part?"):
                return self._mod_part(size)
            if not 0 <= size <= 1_000_000:
                self.close_connection = True
                raise BadRequest("Request too large.")
            raw = self.rfile.read(size)
            # a form on another site can send neither this header nor JSON
            if self.headers.get("X-Pitwall") != "1" or "application/json" not in self.headers.get("Content-Type", ""):
                return self.reply(403, {"error": "Request refused."})
            d = json.loads(raw or b"{}")
            if not isinstance(d, dict):
                raise ValueError("object expected")
            path = self.path
            if path == "/api/setup":
                return self.reply(200, {"ok": True}, extra=self.cookie(app.auth.setup(d.get("password"))))
            if path == "/api/login":
                return self.reply(200, {"ok": True}, extra=self.cookie(app.auth.login(d.get("password"))))
            if not app.auth.valid(self.token()):
                raise Denied
            if path == "/api/logout":
                app.auth.logout(self.token())
                return self.reply(200, {"ok": True}, extra=self.cookie(""))
            if path == "/api/account":
                return self.reply(200, {"message": "Password changed."}, extra=self.cookie(app.auth.change(d.get("old"), d.get("new"))))
            work = getattr(app, "post_" + path[5:].replace("-", "_"), None) if re.fullmatch(r"/api/[a-z-]+", path) else None
            if not work:
                return self.reply(404, {"error": "Not found."})
            with app.lock:
                self.reply(200, work(d))

        def log_message(self, fmt, *args):
            if self.command == "POST" and not self.path.startswith("/api/mod-part?"):
                print(time.strftime("%H:%M:%S"), self.path, args[1] if len(args) > 1 else "", flush=True)

    return Handler


def main():
    data, state = os.environ.get("AC_DATA", "/data"), os.environ.get("PITWALL_STATE", "/state")
    port, feed = int(os.environ.get("PORT", "8095")), os.environ.get("FEED_PORT", "")
    Path(state).mkdir(parents=True, exist_ok=True)
    app = App(data, state, os.environ.get("AC_URL", "http://assetto-corsa:9601").rstrip("/"), os.environ.get("GUARD_URL", "http://pitwall-guard:8096").rstrip("/"), os.environ.get("PITWALL_SHARE", "/share"), bool(feed), os.environ.get("PITWALL_ARCHIVE", "/archive"))
    if feed:  # only what the friends may see, for their container: this port is never published
        threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", int(feed)), make_feed(app)).serve_forever, daemon=True).start()
    if app.game.plain:
        app.server.start()
    app.power.start()
    app.vote.start()
    app.league.start()
    app.archive.start()
    app.diary.start()
    print(f"Pitwall on port {port}", flush=True)
    ThreadingHTTPServer((os.environ.get("BIND", "0.0.0.0"), port), make_handler(app)).serve_forever()


if __name__ == "__main__":
    main()
