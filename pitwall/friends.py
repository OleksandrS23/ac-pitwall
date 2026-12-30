"""The Public Pitwall, the page for everybody else: the race live and the mods to download. Only to look at, nothing here can change the server.

Run it in a container of its own: python -m pitwall.friends. It knows no password of the game and has none of its files, only
the folder with the downloads, read only. What it shows comes from the feed of Pitwall (feed.py). See docs/friends.md.
"""
import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .diary import SPANS
from .remote import Offline, _call
from .web import SAFE, WEB, Replies

PAGES = {"/": "friends.html", "/friends.js": "friends.js", "/friends-pt.js": "friends-pt.js", "/driver.js": "driver.js", "/ui.js": "ui.js", "/map.js": "map.js", "/races.js": "races.js", "/people.js": "people.js", "/laps.js": "laps.js", "/accent.js": "accent.js", "/style.css": "style.css", "/icon.svg": "icon.svg",
         "/fonts/barlow-400.woff2": "fonts/barlow-400.woff2", "/fonts/barlow-600.woff2": "fonts/barlow-600.woff2", "/fonts/barlow-condensed-600.woff2": "fonts/barlow-condensed-600.woff2"}
KEEP = {"config": 2, "live": 1, "vote": 1, "races": 10, "league": 10, "laps": 10, "sessions": 10, "session": 10, "archive": 10, "cars": 0.1, "map": 5, "drivers": 10, "person": 10, "driver": 0.15, "picture": 60}  # seconds an answer serves everybody
LAP_ID = r"(?:[0-9a-f]{12}|[0-9a-f]{8}-\d{1,4})"
TRIES, BLOCK, ALL_TRIES = 8, 900, 200
# what a car may report, everything else is dropped
OWN = {"fuel", "maxFuel", "fuelPerLap", "engineLifeLeft", "gearboxDamage", "waterTemperature", "oilTemperature", "gas", "brake", "clutch", "steer", "steerLock", "rpm", "rpmLimiter", "turboBoost", "absMode", "absModes",
       "absInAction", "tractionControlMode", "tractionControlModes", "tractionControlInAction", "brakeBias", "drsPresent", "drsAvailable", "drsActive", "kersPresent", "kersCharge", "isLapValid", "wheelsOutside",
       "manualPitsSpeedLimiterEnabled", "gx", "gz", "front", "rear", "left", "right"}
WHEEL = {"tyreCoreTemperature", "tyreInsideTemperature", "tyreMiddleTemperature", "tyreOutsideTemperature", "tyreOptimumTemperature", "tyrePressure", "tyreWear", "tyreFlatSpot", "discTemperature", "suspensionDamage", "isBlown"}
HELLO = {"en": "The Public Pitwall of this server shows live data of your car.", "pt": "A Pitwall publica deste server mostra os dados do teu carro ao vivo."}


class Busy(Exception):
    pass


class Broken(Exception):
    pass


class Site:
    def __init__(self, feed, folder, downloads=6):
        self.feed, self.folder = feed.rstrip("/"), Path(folder)
        self.kept, self.locks = {}, {}
        self.slots, self.races = threading.BoundedSemaphore(downloads), threading.BoundedSemaphore(6)
        self.fails, self.lock = {}, threading.Lock()
        self.reports, self.found = {}, {}  # slot: when, and what the car said about itself

    def ask(self, path):
        with self.lock:
            lock = self.locks.setdefault(path, threading.Lock())
        with lock:
            at, value = self.kept.get(path, (0, None))
            if not at or time.monotonic() - at > KEEP[path.split("/")[1]]:
                try:
                    value = _call(self.feed + path, timeout=5)
                except (Offline, urllib.error.HTTPError):
                    value = None
                self.kept[path] = (time.monotonic(), value)
            return value

    def image(self, path, key="image"):
        """Not kept here: there are many, and the browser keeps them."""
        try:
            return base64.b64decode((_call(self.feed + path, timeout=5) or {}).get(key) or "")
        except (Offline, urllib.error.HTTPError):
            return b""

    def fresh(self, path):
        try:
            return _call(self.feed + path, timeout=5)
        except (Offline, urllib.error.HTTPError):
            return None

    def config(self):
        return self.ask("/config") or {"on": False, "lost": True}

    @staticmethod
    def key_for(conf, slot):
        return hmac.new(conf["cars"].encode(), str(slot).encode(), hashlib.sha256).hexdigest()[:24]

    def script(self, conf, slot):
        """The little program for the game of the driver in this slot."""
        text = (WEB / "telemetry.lua").read_text("utf-8")
        for word, value in (("URL", conf["address"] + "/api/telemetry"), ("SLOT", str(slot)), ("KEY", self.key_for(conf, slot)), ("HELLO", HELLO[conf["lang"]])):
            text = text.replace(f"@{word}@", value)
        return text.encode()

    def report(self, conf, d):
        """Keep the last thing a car said. False when the key is not the one of its slot."""
        slot = d["slot"]
        if type(slot) is not int or not 0 <= slot < 256 or not hmac.compare_digest(str(d["key"]).encode(), self.key_for(conf, slot).encode()):
            return False

        def clean(x, names):
            return {k: v if isinstance(v, bool) else round(float(v), 3) for k, v in x.items() if k in names and isinstance(v, (bool, int, float)) and abs(v) < 1e6}
        self.reports[slot] = (time.monotonic(), {**clean(d["car"], OWN), "wheels": [clean(w, WHEEL) for w in d["wheels"][:4]]})
        return True

    def driver(self, ident):
        d = self.ask(f"/driver/{ident}")
        at, own = self.reports.get(ident, (0, None))
        return {**d, "own": own if own and not d["bot"] and time.monotonic() - at < 4 else None} if d else None

    def join(self, conf):
        """The link that opens Content Manager on the server. It wants the HTTP port, and finds the one of the game by itself."""
        if not conf.get("game"):
            return ""
        host, _, port = conf["game"].partition(":")
        at, ip = self.found.get(host, (-999, None))
        if time.monotonic() - at > 60:  # by number, since not every part of the game takes a name. A home connection changes its number now and then
            try:
                ip = socket.gethostbyname(host)
            except OSError:
                ip = ip or host
            self.found = {host: (time.monotonic(), ip)}
        return f"https://acstuff.club/s/q:race/online/join?ip={ip}&httpPort={port or conf['port']}"

    @staticmethod
    def pass_for(conf):
        return hmac.new(conf["secret"].encode(), conf["code"].encode(), hashlib.sha256).hexdigest()

    def attempt(self, who, right, text):
        """Try something secret, with a limit of wrong ones for each address and another for all of them together.
        It counts as wrong until it is known to be right, so that many at the same moment do not get around the limit."""
        with self.lock:
            now = time.time()
            self.fails = {k: v for k, v in self.fails.items() if v[1] > now}
            before = self.fails.get(who, (0, 0))
            if before[0] >= TRIES or sum(v[0] for v in self.fails.values()) >= ALL_TRIES:
                raise Busy(text)
            self.fails[who] = (before[0] + 1, now + BLOCK)
        ok = right()
        if ok:
            with self.lock:
                self.fails.pop(who, None)
        return ok

    def try_code(self, conf, code, who):
        right = bool(conf.get("code")) and hmac.compare_digest(str(code).strip().encode(), conf["code"].encode())
        return self.pass_for(conf) if self.attempt(who, lambda: right, "Too many wrong codes. Wait 15 minutes.") else None

    def cast(self, conf, d, who):
        """One vote for each internet address. Pitwall only gets a number made from it, not the address."""
        voter = hmac.new(conf["cars"].encode(), ("vote " + who).encode(), hashlib.sha256).hexdigest()[:24]
        try:
            _call(self.feed + "/vote", {"id": str(d["id"]), "kind": str(d["kind"]), "race": str(d["race"]), "who": voter})
        except urllib.error.HTTPError as e:
            if e.code == 409:
                return False
            raise Broken from None
        except Offline:
            raise Broken from None
        with self.lock:
            self.kept.pop("/vote", None)  # so that it shows at once
        return True

    def start(self, password, who):
        """Pitwall checks the password: this container does not know it. True, or False when it is wrong."""
        def right():
            try:
                _call(self.feed + "/start", {"password": password}, timeout=75)
                return True
            except urllib.error.HTTPError as e:
                if e.code == 403:
                    return False
                raise Broken from None
            except Offline:
                raise Broken from None
        return self.attempt("start " + who, right, "Too many wrong passwords. Wait 15 minutes.")


def make_handler(site):
    class Handler(Replies, BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version, sys_version, timeout = "pitwall", "", 60

        def who(self):
            """The visitor's address. The proxy in front says it, and only a machine of the own network can be that proxy."""
            peer = self.client_address[0]
            try:
                if ipaddress.ip_address(peer).is_private:
                    return str(ipaddress.ip_address(self.headers.get("X-Real-IP", "").strip()))
            except ValueError:
                pass
            return peer

        def known(self, conf):
            try:
                c = SimpleCookie(self.headers.get("Cookie", "")).get("pitwall_friend")
            except CookieError:
                return False
            return bool(c and conf.get("code")) and hmac.compare_digest(c.value.encode(), site.pass_for(conf).encode())

        def run(self, work):
            try:
                work()
            except Busy as e:
                self.reply(429, {"error": str(e)})
            except Broken:
                self.reply(502, {"error": "The server could not be started. Tell whoever runs it." if self.path == "/api/start" else "No connection. Try again."})
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True
            except (KeyError, TypeError, ValueError, AttributeError):
                self.reply(400, {"error": "Invalid request."})

        def do_GET(self):
            self.run(self._get)

        do_HEAD = do_GET

        def _get(self):
            path = urllib.parse.urlsplit(self.path).path
            if path in PAGES:
                return self.page(PAGES[path])
            if path == "/robots.txt":
                return self.reply(200, b"User-agent: *\nDisallow: /\n", "text/plain")
            conf = site.config()
            if path == "/telemetry.lua":  # asked for by the game, which has no code to type
                slot = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query)).get("s", "")
                if not conf["on"] or not conf["telemetry"] or not re.fullmatch(r"\d{1,3}", slot):
                    return self.reply(404, {"error": "Not found."})
                return self.reply(200, site.script(conf, int(slot)), "text/x-lua; charset=utf-8")
            known = self.known(conf)
            if path == "/api/site":
                shut = conf["on"] and conf["all"] and not known
                return self.reply(200, {"on": conf["on"], "lost": bool(conf.get("lost")), "in": known, "shut": shut, "title": conf.get("title", ""), "downloads": conf.get("downloads", False) and not shut,
                                        "note": "" if shut else conf.get("note", ""), "stats": conf.get("stats", False) and not shut, "start": bool(conf["on"] and not shut and conf.get("start")), "idle": conf.get("idle", 0), "vote": bool(conf["on"] and not shut and conf.get("vote")), "league": bool(conf["on"] and not shut and conf.get("league")), "archive": bool(conf["on"] and not shut and conf.get("archive")), "mayVote": bool(not conf.get("code") or known), "join": site.join(conf) if conf["on"] and not shut else "", "items": conf["items"] if conf["on"] and known else [], "count": 0 if shut else len(conf.get("items", []))})
            if not conf["on"] or conf["all"] and not known:
                return self.reply(403, {"error": "Not available."})
            if path in ("/api/live", "/api/cars", "/api/map"):
                value = site.ask(path[4:])
                return self.reply(503, {"error": "Not available."}) if value is None else self.reply(200, value)
            if path == "/api/vote":
                return self.reply(200, site.ask("/vote"))
            if path == "/api/races":
                return self.reply(200, site.ask("/races"))
            if re.fullmatch(r"/api/track/(photo|shape)/[\w.-]{1,100}", path):
                image = site.image(path[4:])
                return self.reply(200, image, "image/svg+xml" if "/shape/" in path else "image/png") if image else self.reply(404, {"error": "Not found."})
            if re.fullmatch(rf"/api/drivers/({'|'.join(SPANS)})", path):
                value = site.ask(path[4:])
                return self.reply(503, {"error": "Not available."}) if value is None else self.reply(200, value)
            if re.fullmatch(rf"/api/league/(20\d\d(-(0[1-9]|1[0-2]))?|all|{'|'.join(SPANS)})", path):
                value = site.ask(path[4:])
                return self.reply(404, {"error": "Not found."}) if value is None else self.reply(200, value)
            if path == "/api/archive":
                value = site.ask("/archive")
                return self.reply(404, {"error": "Not found."}) if value is None else self.reply(200, value)
            if re.fullmatch(r"/api/archive/[0-9a-f]{8}", path):
                if not site.races.acquire(timeout=10):  # each one is a few MB, and this container is small
                    return self.reply(503, {"error": "Not available."})
                try:
                    race = site.image(path[4:], "file")
                    return self.reply(200, race, extra=(("Content-Encoding", "gzip"),)) if race else self.reply(404, {"error": "Not found."})
                finally:
                    site.races.release()
            if path == "/api/laps":
                value = site.ask("/laps")
                return self.reply(503, {"error": "Not available."}) if value is None else self.reply(200, value)
            if re.fullmatch(r"/api/session/[0-9a-f]{8}", path):
                sid = path[13:]
                value = site.ask(path[4:]) if any(s["id"] == sid for s in site.ask("/sessions") or ()) else None
                return self.reply(404, {"error": "Not found."}) if value is None else self.reply(200, value)
            if re.fullmatch(rf"/api/laps/{LAP_ID}/{LAP_ID}", path):  # not kept here: there are many pairs
                ids = path.split("/")[3:]
                kept = {x["id"] for t in site.ask("/laps") or () for x in t["laps"]}
                sessions = {s["id"]: s for s in site.ask("/sessions") or ()} if any("-" in i for i in ids) else {}
                def valid(i):
                    if "-" not in i:
                        return i in kept
                    sid, idx = i.split("-", 1)
                    s = sessions.get(sid)
                    return bool(s and int(idx) < s["count"] and (s.get("race") is None or conf.get("archive")))
                if not all(valid(i) for i in ids):
                    return self.reply(404, {"error": "Not found."})
                if not site.races.acquire(timeout=10):
                    return self.reply(503, {"error": "Not available."})
                try:
                    value = site.fresh(path[4:])
                finally:
                    site.races.release()
                return self.reply(404, {"error": "Not found."}) if value is None else self.reply(200, value)
            if path == "/api/drivers" or re.fullmatch(r"/api/driver/\d{1,3}", path):
                value = site.ask("/drivers") if path == "/api/drivers" else site.driver(int(path[12:]))
                return self.reply(404, {"error": "Not found."}) if value is None else self.reply(200, value)
            if re.fullmatch(r"/api/person/[0-9a-f]{12}", path):  # only who is in the list, so that nobody fills the memory with made-up ones
                value = site.ask(path[4:]) if any(p["id"] == path[12:] for p in (site.ask("/drivers") or {}).get("drivers", [])) else None
                return self.reply(404, {"error": "Not found."}) if value is None else self.reply(200, value)
            if re.fullmatch(r"/api/picture/\d{1,3}", path):
                value = site.ask(path[4:])
                return self.reply(200, base64.b64decode(value["jpg"]), "image/jpeg") if value else self.reply(404, {"error": "Not found."})
            if path.startswith("/files/"):
                name = urllib.parse.unquote(path[7:])
                if not known or not any(x.get("file") == name for x in conf["items"]):
                    return self.reply(403, {"error": "Type the code on the page first."})
                return self._file(name)
            self.reply(404, {"error": "Not found."})

        def _file(self, name):
            p = site.folder / name
            # the name came from the list, but the folder may have changed since
            if p.parent != site.folder or p.is_symlink() or not p.is_file():
                return self.reply(404, {"error": "Not found."})
            if not site.slots.acquire(blocking=False):
                return self.reply(503, {"error": "Too many downloads at the same time. Try again in a few minutes."}, extra=(("Retry-After", "120"),))
            try:
                with open(p, "rb") as f:
                    info = os.fstat(f.fileno())
                    size, tag = info.st_size, f'"{info.st_mtime_ns:x}-{info.st_size:x}"'
                    first, last, code = 0, size - 1, 200
                    want = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range", ""))
                    if want and any(want.groups()) and self.headers.get("If-Range", tag) == tag:
                        a, b = want.groups()
                        first, last = (int(a), min(int(b), last) if b else last) if a else (max(0, size - int(b)), last)
                        code = 206
                        if first > last:
                            return self.reply(416, {"error": "Invalid request."}, extra=(("Content-Range", f"bytes */{size}"),))
                    self.send_response(code)
                    for k, v in (("Content-Type", "application/octet-stream"), ("Content-Length", str(last - first + 1)), ("Accept-Ranges", "bytes"), ("ETag", tag),
                                 ("Content-Disposition", "attachment; filename*=UTF-8''" + urllib.parse.quote(name)), ("Cache-Control", "private, no-cache"), ("X-Accel-Buffering", "no"),
                                 *([("Content-Range", f"bytes {first}-{last}/{size}")] if code == 206 else []), *SAFE):
                        self.send_header(k, v)
                    self.end_headers()
                    if self.command != "HEAD" and size:
                        self.wfile.flush()
                        self.connection.sendfile(f, first, last - first + 1)
            finally:
                site.slots.release()

        def do_POST(self):
            self.run(self._post)

        def _post(self):
            size = int(self.headers.get("Content-Length") or 0)
            if self.path == "/api/telemetry" and 0 < size <= 6000 and self.headers.get("X-Pitwall") == "1":
                d, conf = json.loads(self.rfile.read(size)), site.config()
                if not conf["on"] or not conf["telemetry"]:
                    return self.reply(404, {"error": "Not found."})
                return self.reply(200, {"ok": True}) if site.report(conf, d) else self.reply(403, {"error": "Not available."})
            if self.path not in ("/api/code", "/api/start", "/api/vote") or not 0 < size <= 1000 or self.headers.get("X-Pitwall") != "1":
                self.close_connection = True
                return self.reply(404, {"error": "Not found."})
            d, conf = json.loads(self.rfile.read(size)), site.config()
            if not conf["on"]:
                return self.reply(403, {"error": "Not available."})
            if self.path == "/api/vote":
                if not conf["vote"] or conf["code"] and not self.known(conf):
                    return self.reply(403, {"error": "Not available."})
                return self.reply(200, {"ok": True}) if site.cast(conf, d, self.who()) else self.reply(409, {"error": "That vote is over."})
            if self.path == "/api/start":
                if not conf["start"] or conf["all"] and not self.known(conf):
                    return self.reply(403, {"error": "Not available."})
                return self.reply(200, {"ok": True}) if site.start(str(d["password"]), self.who()) else self.reply(400, {"error": "That is not the password."})
            token = site.try_code(conf, d["code"], self.who())
            if not token:
                return self.reply(400, {"error": "That is not the code."})
            safe = "; Secure" if self.headers.get("X-Forwarded-Proto") == "https" else ""
            self.reply(200, {"ok": True}, extra=(("Set-Cookie", f"pitwall_friend={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=15552000{safe}"),))

        def log_message(self, fmt, *args):
            if self.command == "GET" and self.path.startswith("/files/") or self.command == "POST" and self.path not in ("/api/telemetry", "/api/vote"):
                print(time.strftime("%H:%M:%S"), self.path, args[1] if len(args) > 1 else "", flush=True)

    return Handler


class Limited(ThreadingHTTPServer):
    """No more than a fixed number of visitors at once, so that the small container cannot be filled up."""
    daemon_threads = True
    room = threading.BoundedSemaphore(150)

    def process_request(self, request, client_address):
        if not self.room.acquire(blocking=False):
            return self.shutdown_request(request)
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.room.release()

    def handle_error(self, request, client_address):
        pass  # somebody closed the page halfway


def main():
    port = int(os.environ.get("PORT", "8097"))
    site = Site(os.environ.get("FEED_URL", "http://pitwall:8098"), os.environ.get("PITWALL_SHARE", "/share"), max(1, int(os.environ.get("MAX_DOWNLOADS", "6"))))
    print(f"The Public Pitwall on port {port}", flush=True)
    Limited((os.environ.get("BIND", "0.0.0.0"), port), make_handler(site)).serve_forever()


if __name__ == "__main__":
    main()
