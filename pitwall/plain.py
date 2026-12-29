"""The normal AssettoServer. It has none of the pages of AssettoServer-AI-Race that Pitwall asks, so the same answers are put together here.

Three ways lead to it: the UDP plugin protocol of the original server (where the cars are, laps, sessions, chat, kick), RCON with the
admin password (time, weather, grip and any other command) and its public web address (time left, weather, who is connected).
Game.compose() turns the first two on in its files at every start.
"""
import math
import os
import socket
import struct
import threading
import time
import urllib.error
import urllib.parse

from .blocked import FILE, ids
from .files import BadRequest
from .remote import Offline, Server, _call
from .stats import Stats

PORT = 12000        # where Pitwall listens. Only the server has to reach it: this port is never published
ANSWERS = 4         # seconds without a sign of life until the server counts as not connected
TYPES = {0: "Booking", 1: "Practice", 2: "Qualifying", 3: "Race"}
WEATHERS = ("Clear FewClouds ScatteredClouds BrokenClouds OvercastClouds Fog Mist LightDrizzle Drizzle HeavyDrizzle LightRain Rain HeavyRain LightThunderstorm Thunderstorm "
            "HeavyThunderstorm LightSnow Snow HeavySnow LightSleet Sleet HeavySleet Smoke Haze Sand Dust Squalls Tornado Hurricane Cold Hot Windy Hail").split()
NO_TIME = 900_000_000  # the server's way to say that there is no lap yet is 999999999
SCRAPE = 2             # seconds without a touch until the next one is another
PER_LAP = 50           # points of a lap where the time is noted, for the gaps


# ---------------------------------------------------------------- the packets

class Packet:
    def __init__(self, data):
        self.data, self.at = data, 0

    def get(self, kind):
        out = struct.unpack_from("<" + kind, self.data, self.at)
        self.at += struct.calcsize("<" + kind)
        return out if len(out) > 1 else out[0]

    def _text(self, width, code):
        size = self.get("B") * width
        if self.at + size > len(self.data):
            raise ValueError("cut short")
        self.at += size
        return self.data[self.at - size:self.at].decode(code, "replace")

    def text(self):
        return self._text(1, "utf-8")

    def wide(self):
        return self._text(4, "utf-32-le")

    def sky(self):
        """The end of what the server says about a session: weather, and ms since it began. The name of the weather comes in one of two
        ways, depending on the server, and its size tells which. Nothing here is worth losing the session for."""
        rest = self.data[self.at:]
        if len(rest) < 7:
            return {}
        size, name = rest[2], rest[3:-4]
        name = name.decode("utf-8", "replace") if len(name) == size else name.decode("utf-32-le", "replace") if len(name) == 4 * size else ""
        return {"ambient": rest[0], "road": rest[1], "sky": name, "elapsed": struct.unpack("<i", rest[-4:])[0]}


def wide(text):
    text = text[:255]
    return bytes([len(text)]) + text.encode("utf-32-le", "replace")


def lap_text(ms):
    return f"{ms // 60000}:{ms % 60000 // 1000:02}.{ms % 1000:03}" if ms else ""


# ---------------------------------------------------------------- what happens on track

class Race:
    """Follows the cars and the sessions from the packets. Nothing in here talks to anybody."""

    def __init__(self, stats=None):
        self.lock, self.stats = threading.RLock(), stats
        self.done, self.last = 0, None  # races driven to the end, and the result of the newest one
        self.clear()

    def clear(self):
        """The server started again."""
        with self.lock:
            self.session, self.since, self.cars, self.left = {}, None, {}, []
            self.touches = []             # of this session: (ms, name, name of the other car or None for a wall)
            self.flag = self.home = None  # when the winner finished, and when everybody had

    @property
    def race(self):
        return self.session.get("kind") == 3

    def begin(self, s, now, new):
        """What the server says about its session. now in seconds. new: it has just started."""
        with self.lock:
            other = self.session and (s["index"], s["kind"]) != (self.session["index"], self.session["kind"])
            if new or other:
                self._finish()
                self.left, self.since, self.flag, self.home, self.touches = [], now, None, None, []
                for c in self.cars.values():
                    c.update(self._fresh(c["at"]))
            self.session = s

    @staticmethod
    def _fresh(at):
        # on the grid a car stands before the line, near the end of a lap that does not count
        return {"laps": 0, "best": None, "last": None, "total": 0, "fin": False, "turn": -1 if at > 0.5 else 0, "passed": {}}

    def join(self, ident, name, guid, model, skin, now):
        with self.lock:
            c = self.cars.get(ident)
            if c and c["guid"] == guid:
                c.update(name=name, model=model, skin=skin)
                return
            self.leave(ident)
            self.cars[ident] = {"id": ident, "name": name, "guid": guid, "model": model, "skin": skin, "since": now, "ts": None, "x": None, "z": None, "vx": 0, "vz": 0, "speed": 0, "gear": 1, "rpm": 0, "at": 0, "hit": {}, **self._fresh(0)}
            back = next((x for x in self.left if x["guid"] == guid), None)
            if back:  # the server starts them again from zero, unless they get the slot that still has their laps: the next lap tells
                self.left.remove(back)

    def leave(self, ident):
        with self.lock:
            c = self.cars.pop(ident, None)
            if c and c["laps"]:
                self.left.append(c)

    def move(self, ident, x, z, vx, vy, vz, gear, rpm, at, ts):
        """ts in ms."""
        with self.lock:
            c = self.cars.get(ident)
            if not c:
                return False
            if c["ts"] is None:
                c["turn"] = c["laps"] - 1 if at > 0.5 else c["laps"]
            elif c["at"] > 0.8 and at < 0.2:
                c["turn"] += 1
            elif c["at"] < 0.2 and at > 0.8:
                c["turn"] -= 1
            speed = math.sqrt(vx * vx + vy * vy + vz * vz)
            if self.stats and c["ts"] is not None and 0 < ts - c["ts"] <= 1000 and 1 < speed < 150:  # by the speed: a car put back to the pits did not drive there
                self.stats.drove(c, speed * (ts - c["ts"]) / 1e6)
            c.update(x=x, z=z, vx=vx, vz=vz, gear=gear, rpm=rpm, at=at, ts=ts, speed=round(speed * 3.6))
            if self.race and not c["fin"]:
                mark = int((c["turn"] + at) * PER_LAP)
                if mark not in c["passed"]:
                    c["passed"][mark] = ts
                    c["passed"].pop(mark - 2 * PER_LAP, None)
            return True

    def hit(self, ident, wall, now, other=None):
        """The game tells again and again while two cars rub. That is one touch."""
        with self.lock:
            c = self.cars.get(ident)
            if c and now - c["hit"].get(wall, -99) > SCRAPE:
                if self.stats:
                    self.stats.hit(c, wall)
                if len(self.touches) < 2000 and (wall or other in self.cars):
                    self.touches.append((round(now * 1000), c["name"], None if wall else self.cars[other]["name"]))
            if c:
                c["hit"][wall] = now

    def lap(self, ident, ms, cuts, board, now=0):
        """A lap of one car, with the standings of everybody: [(id, time, laps, finished)]. Like the server, a lap with cuts only counts in a race."""
        with self.lock:
            c = self.cars.get(ident)
            if c and (self.race or not cuts):
                c["last"], c["best"] = ms, min(ms, c["best"] or ms)
            if c and self.stats and self.session.get("track"):
                self.stats.lap(c, self.session["track"], ms, cuts)
            here = {**{x["id"]: x for x in self.left}, **self.cars}  # a slot keeps the laps of who left, until somebody else takes it
            for ident_, t, laps, fin in board:
                x = here.get(ident_)
                if not x:
                    continue
                if laps != x["laps"]:
                    x["laps"], x["turn"] = laps, laps - 1 if x["at"] > 0.5 else laps
                x["fin"] = bool(fin)
                if self.race:
                    self.flag = now if fin and self.flag is None else self.flag
                    x["total"] = t
                elif t < NO_TIME:
                    x["best"] = t

    @staticmethod
    def _way(c):
        return c["turn"] + c["at"]

    def order(self):
        with self.lock:
            if self.race:
                key = lambda c: (0, -c["laps"], c["total"]) if c["fin"] else (1, -self._way(c), c["id"])  # noqa: E731
            else:
                key = lambda c: (c["best"] or NO_TIME, c["id"])  # noqa: E731
            return sorted(self.cars.values(), key=key)

    def gap(self, c, o):
        """How far c is behind o: seconds, or '+1 Rd.' like the live timing of AssettoServer-AI-Race says it. None when it cannot be known."""
        if not self.race:
            return None
        if c["fin"] and o["fin"]:
            return f"+{o['laps'] - c['laps']} Rd." if o["laps"] > c["laps"] else round((c["total"] - o["total"]) / 1000, 1)
        behind = self._way(o) - self._way(c)
        if behind >= 1:
            return f"+{int(behind)} Rd."
        mark = max(c["passed"], default=None)
        return round(max(0, c["passed"][mark] - o["passed"][mark]) / 1000, 1) if mark in o["passed"] else None

    def over(self, limit, now):
        """How many seconds ago the race ended: everybody is home, or the time after the winner is up. None while it goes on."""
        with self.lock:
            if not self.race or self.flag is None:
                return None
            if self.home is None and all(c["fin"] for c in self.cars.values()):
                self.home = now
            ends = [t for t in (self.home, self.flag + limit) if t is not None and t <= now]
            return now - min(ends) if ends else None

    def _finish(self):
        """The session is over. A race counts when somebody saw the flag."""
        everybody = [*self.cars.values(), *self.left]
        if not self.race or not any(c["fin"] for c in everybody):
            return
        rows = sorted((c for c in everybody if c["laps"]), key=lambda c: (-c["laps"], c["total"]))
        gap = lambda c: "" if c is rows[0] else f"+{rows[0]['laps'] - c['laps']} Rd." if c["laps"] < rows[0]["laps"] else f"+{(c['total'] - rows[0]['total']) / 1000:.3f}"  # noqa: E731
        self.done, self.last = self.done + 1, {"at": str(round(time.time(), 1)), "rows": [{"name": c["name"], "bot": False, "laps": c["laps"], "gap": gap(c), "best": lap_text(c["best"])} for c in rows]}
        if self.stats:
            self.stats.race(rows)


# ---------------------------------------------------------------- the track, from the line that comes with it

def read_lane(path, most=700):
    """([[x, z], ...], metres) of an AI line. Empty when there is none, or in a format of long ago."""
    try:
        data = path.read_bytes()
        kind, count = struct.unpack_from("<ii", data)
    except (OSError, struct.error):
        return [], 0
    count = min(count, (len(data) - 16) // 20)
    if kind != 7 or count < 3:
        return [], 0
    points = [struct.unpack_from("<f4xff", data, 16 + 20 * i) for i in range(count)]
    return [[round(x, 1), round(z, 1)] for x, z, _ in points[::math.ceil(count / most)]], round(points[-1][2])


def track_map(root, folder, config, sections):
    """sections: the [SECTION_n] of the track's sections.ini, with the names of the corners."""
    base = root / "content/tracks" / folder / config
    line, length = read_lane(base / "ai/fast_lane.ai")
    if not line:
        return {"available": False}
    at = lambda part: line[int(part % 1 * len(line)) % len(line)]  # noqa: E731
    marks = [{"kind": "start", "x": line[0][0], "z": line[0][1], "name": "Start"}]
    for s in sections:
        try:
            a, b = float(s["IN"]), float(s["OUT"])
        except (KeyError, ValueError):
            continue
        x, z = at((a + (b if b >= a else b + 1)) / 2)
        marks.append({"kind": "section", "x": x, "z": z, "name": s.get("TEXT", "")})
    return {"available": True, "track": folder, "length": length, "line": line, "pit": read_lane(base / "ai/pit_lane.ai", 200)[0], "marks": marks}


# ---------------------------------------------------------------- RCON

def rcon(host, port, password, text, timeout=4):
    """One command and its answer, or None when the password is wrong."""
    def send(s, ident, kind, body):
        body = struct.pack("<ii", ident, kind) + body.encode("ascii", "replace") + b"\0\0"
        s.sendall(struct.pack("<i", len(body)) + body)

    def take(s, size):
        out = b""
        while len(out) < size:
            part = s.recv(size - len(out))
            if not part:
                raise OSError("closed")
            out += part
        return out

    def answer(s):
        size = struct.unpack("<i", take(s, 4))[0]
        if not 8 <= size <= 100_000:
            raise OSError("not RCON")
        body = take(s, size)
        return struct.unpack_from("<i", body)[0], body[8:].rstrip(b"\0").decode("ascii", "replace").strip()

    try:
        with socket.create_connection((host, port), timeout) as s:
            send(s, 1, 3, password)
            if answer(s)[0] != 1:
                return None
            send(s, 2, 2, text)
            return answer(s)[1]
    except OSError as e:
        raise Offline(str(e)) from None


# ---------------------------------------------------------------- the server

class Plain(Server):
    """Takes the questions that Pitwall has for AssettoServer-AI-Race."""

    stays = True  # 0.0.54 never leaves a race by itself

    def __init__(self, url, password, game, restart, port=None, keep=lambda: True):
        super().__init__(url, password)
        self.game, self.restart = game, restart
        self.stats = Stats(game.store.root / "stats/players.json", keep)
        self.race = Race(self.stats)
        self.host = urllib.parse.urlsplit(url).hostname
        self.sock, self.port = None, int(os.environ.get("PLUGIN_PORT", PORT)) if port is None else port
        self.heard, self.alone, self.begun, self.peer = -99.0, None, None, (-99.0, None)
        self.turned, self.grip = False, None
        self.kept, self.asking, self.news = (-99.0, None), threading.Lock(), threading.Event()

    # ------------------------------------------------------------ the UDP line

    def start(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("0.0.0.0", self.port))
        self.port = self.sock.getsockname()[1]
        for work in (self._listen, self._tend):
            threading.Thread(target=work, daemon=True).start()

    @property
    def linked(self):
        return time.monotonic() - self.heard < ANSWERS

    @property
    def deaf(self):
        """The server runs but does not talk to Pitwall: it was started without the settings that Pitwall writes for it."""
        return self.alone is not None and time.monotonic() - self.alone > 10

    def _peer(self):
        """The address of the server. Its name is only known to Docker while it runs."""
        at, ip = self.peer
        if time.monotonic() - at > 5 or not ip:
            try:
                ip = socket.gethostbyname(self.host)
            except OSError:
                ip = None
            self.peer = (time.monotonic(), ip)
        return ip

    def address(self):
        """Where the server has to send its packets, as it wants it: an IP address and a port."""
        fixed = os.environ.get("PLUGIN_ADDRESS")
        if fixed:
            return fixed
        def toward(ip):
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((ip, 9))
                return s.getsockname()[0]
        self.peer = (-99.0, None)
        try:
            peer = self._peer()
            if peer:
                return f"{toward(peer)}:{self.port}"
            written = self.game.plugin_address()
            own = {x[4][0] for x in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
            if written.rpartition(":")[0] in own:
                return f"{written.rpartition(':')[0]}:{self.port}"
            return f"{toward('192.0.2.1')}:{self.port}"  # a guess, put right by _tend when it was wrong
        except OSError:
            return f"127.0.0.1:{self.port}"

    def send(self, code, body=b""):
        ip = self._peer()
        if ip and self.sock:
            try:
                self.sock.sendto(bytes([code]) + body, (ip, self.game.plugin_port()))
            except OSError:
                pass

    def _listen(self):
        while True:
            try:
                data, (ip, _) = self.sock.recvfrom(4096)
                if ip == self._peer():
                    self.take(data)
            except (struct.error, ValueError, IndexError):
                pass  # a packet of something else
            except OSError as e:
                print("plain:", e, flush=True)
                time.sleep(1)

    def take(self, data):
        p, now = Packet(data), time.monotonic()
        code, race = p.get("B"), self.race
        fresh = not self.linked
        if code == 0x38:  # says its version when it starts
            race.clear()
        elif code == 0x32 or code == 0x3C and "SESSION_INFO" in p.wide():
            # A new session. What comes with it is not always the one that began: 0.0.54 looks it up under a wrong number, or
            # finds none and complains. So ask which one is on.
            self.turned = True
            self.send(0xCC, struct.pack("<h", -1))
        elif code == 0x3B:
            _, index, _, _ = p.get("BBBB")
            p.wide()
            track, layout = p.text().rpartition("/")[2], p.text()  # "csp/2651/../spa" asks for a version of Custom Shaders Patch
            name, kind = p.text(), p.get("B")
            minutes, laps, wait = p.get("HHH")
            done, new, self.turned = race.done, self.turned, False
            race.begin({"index": index, "kind": kind, "name": name, "time": minutes, "laps": laps, "wait": wait, "track": track + ("-" + layout if layout else ""), **p.sky()}, now, new)
            if race.done > done:  # a vote may change the track right after
                race.last["preset"] = self.game.current()
            if new:
                self.news.set()
        elif code in (0x33, 0x34):
            name, guid, ident = p.wide(), p.wide(), p.get("B")
            race.join(ident, name, guid, p.text(), p.text(), now) if code == 0x33 else race.leave(ident)
        elif code == 0x36:
            ident, on = p.get("BB")
            model, skin, name, _, guid = p.wide(), p.wide(), p.wide(), p.wide(), p.wide()
            if on and guid:
                race.join(ident, name, guid, model, skin, now)
        elif code == 0x35:
            ident, x, _, z, vx, vy, vz, gear, rpm, at = p.get("BffffffBHf")
            if all(map(math.isfinite, (x, z, vx, vy, vz, at))):
                race.move(ident, x, z, vx, vy, vz, gear, rpm, at, round(now * 1000))
        elif code == 0x82:
            kind, ident = p.get("BB")
            if kind in (0x0A, 0x0B):
                race.hit(ident, kind == 0x0B, now, p.get("B") if kind == 0x0A and len(data) > p.at else None)
        elif code == 0x49:
            ident, ms, cuts, count = p.get("BIBB")
            race.lap(ident, ms, cuts, [p.get("BIHB") for _ in range(count)], now)
            self.grip = p.get("f") if len(data) - p.at >= 4 else self.grip
        self.heard = now
        if fresh or code == 0x38:
            self.send(0xC8, struct.pack("<H", 100))  # positions every 100 ms

    def _tend(self):
        while True:
            try:
                self.look(time.monotonic())
            except Offline:
                self.alone = None
            except Exception as e:
                print("plain:", type(e).__name__, e, flush=True)
            try:
                self.stats.save(time.monotonic())
            except OSError as e:
                print("stats:", e, flush=True)
            time.sleep(1)

    def look(self, now):
        """Once a second: is the line still open, and are the people the same as the server says?"""
        if not self._peer():
            self.alone = None
            return
        self.send(0xCC, struct.pack("<h", -1))
        people = self._people()
        if not self.linked:
            self.alone = self.alone or now
            # started by Pitwall a moment ago, but with an address that turned out wrong: nobody is on it yet, so put it right
            if self.begun and now - self.alone > 3 and now - self.begun < 90 and not people and self.game.plugin_address() != self.address():
                self.begun = None
                self.restart()
            return
        self.alone = None
        wait, results = self.game.after_race()
        over = self.race.over(wait, now)
        if self.stays and over is not None and over > results + 5 and self.game.goes_on():
            self.send(0xCF)  # 0.0.54 stays in a race for ever. Newer ones moved on 5 seconds ago
        with self.race.lock:
            here = dict(self.race.cars)
        for ident in people:
            if ident not in here:
                self.send(0xC9, bytes([ident]))
        blocked = ids(self.game.store.read(FILE))
        for ident, c in here.items():
            if c["guid"] in blocked:
                self.send(0xCE, bytes([ident]))
            if ident not in people and now - c["since"] > 3:
                self.race.leave(ident)

    def starts(self):
        """Pitwall starts the server now."""
        self.race.clear()
        self.heard, self.alone, self.begun, self.kept, self.grip = -99.0, None, time.monotonic(), (-99.0, None), None

    # ------------------------------------------------------------ its web address

    def details(self):
        with self.asking:
            at, d = self.kept
            if time.monotonic() - at > 1:
                try:
                    d = self._fetch()
                except urllib.error.HTTPError:
                    raise Offline("no details") from None
                if not isinstance(d, dict):
                    raise Offline("no details")
                self.kept = (time.monotonic(), d)
            return d

    def _fetch(self):
        return _call(self.url + "/api/details", timeout=3)

    def _people(self):
        cars = (self.details().get("players") or {}).get("Cars") or []
        return {i: c for i, c in enumerate(cars) if c.get("IsConnected") and c.get("DriverName")}

    def people(self):
        """How many are connected. The traffic of the server does not count."""
        return len(self._people())

    # ------------------------------------------------------------ the answers

    def cannot(self):
        return BadRequest("The normal AssettoServer cannot do that.")

    def ask(self, path, data=None, timeout=5):
        if data is None:
            work = {"/api/admin/state": self.state, "/api/admin/track": self.track, "/api/live/state": self.timing, "/api/tools/state": self.tools, "/api/bots/state": lambda: None}.get(path)
            if work:
                return work()
        elif path == "/api/admin/server":
            return self._do(data)
        elif path == "/api/tools/action" and data.get("action") == "class" and data["text"].endswith(" next"):
            self.game.next_class(data["text"].removesuffix(" next"))
            return {"ok": True}
        raise self.cannot()

    def _session(self, d):
        s, r = self.race.session, self.race
        kind = s.get("kind")
        started = kind != 3 or r.since is None or time.monotonic() - r.since >= s["wait"]
        return {"name": s.get("name") or "–", "type": TYPES.get(kind, ""), "timeLeft": None if kind == 3 and s["laps"] else d.get("timeleft"), "laps": s.get("laps") or 0,
                "leaderLap": max((c["laps"] for c in r.cars.values()), default=0), "started": started}

    def state(self):
        d, r = self.details(), self.race
        with r.lock:
            s, cars = self._session(d), [
                {"id": c["id"], "ts": c["ts"], "name": c["name"], "guid": c["guid"], "model": c["model"], "bot": False, "kind": "player", **{k: c[k] for k in ("x", "z", "vx", "vz", "speed", "laps")},
                 "best": c["best"] and c["best"] / 1000, "last": c["last"] and c["last"] / 1000, "finished": c["fin"], "sector": None, "inPit": False, "pos": n} for n, c in enumerate(r.order(), 1)]
        if not self.linked:  # at least who is there
            cars = [{"id": i, "name": c["DriverName"], "model": c["Model"], "bot": False, "kind": "player", "x": None, "z": None, "speed": 0, "laps": 0, "best": None, "last": None, "inPit": False, "pos": n} for n, (i, c) in enumerate(self._people().items(), 1)]
        clock = (46800 + (d.get("timeofday") or 0) * 225) % 86400  # the angle of the sun: 0 is 13:00, and 16 is an hour
        sky = d.get("currentWeatherId")
        return {"server": d.get("name"), "track": self.game.current()[0], "session": {**s, "raceStarted": s["started"]}, "cars": cars, "lastRace": r.last, "touches": list(r.touches),
                "weather": {"type": sky if sky in WEATHERS else "None", "ambient": d.get("ambientTemperature") or 0, "road": d.get("roadTemperature") or 0, "rain": 0, "wetness": 0, "water": 0,
                            "grip": (d.get("grip") or 0) / 100, "time": f"{clock // 3600:02}:{clock % 3600 // 60:02}"}}

    def timing(self):
        """Like the public live timing of AssettoServer-AI-Race: short names, times in ms."""
        d, r, cars = self.details(), self.race, []
        with r.lock:
            order = [c for c in r.order() if c["ts"] is not None]
            for n, c in enumerate(order):
                cars.append({"id": c["id"], "pos": n + 1, "n": c["name"], "m": c["model"], "k": "player", "x": c["x"], "z": c["z"], "vx": c["vx"], "vz": c["vz"], "ts": c["ts"], "v": c["speed"], "g": c["gear"], "rpm": c["rpm"],
                             "lap": c["laps"], "lf": round(c["at"], 4), "best": c["best"], "last": c["last"], "fin": c["fin"], **({"gap": r.gap(c, order[0]), "int": r.gap(c, order[n - 1])} if n else {})})
            s = self._session(d)
        return {"track": self.game.current()[0], "length": self.track().get("length", 0), "session": s, "cars": cars}

    def track(self):
        return self.game.track_map(self.game.current()[0])

    def tools(self):
        self.details()
        track, cls = self.game.preset()
        return {"rotation": {"active": True, "current": track, "runningClass": cls, "tracks": [t["key"] for t in self.game.tracks()], "racesDone": self.race.done, "changing": False}}

    def _do(self, d):
        kind, number = d.get("action"), lambda k: f"{float(d.get(k) or 0):.3g}"
        if kind == "weathertypes":
            return WEATHERS
        if kind == "command":
            return {"output": self.command(d["text"])}
        if kind == "time":
            return self._order(f"settime {d['text']}")
        if kind == "cspweather" and d.get("text") in WEATHERS:
            return self._order(f"setcspweather {d['text']} {int(d.get('a') or 0)}")
        if kind == "rain":
            return self._order(f"setrain {number('a')} {number('b')} {number('c')}")
        if kind == "grip":
            return self._order(f"setgrip {number('a')}")
        code = {"next": 0xCF, "restart": 0xD0, "chat": 0xCB, "kick": 0xCE}.get(kind)
        if not code:
            raise self.cannot()
        self.details()
        if not self.linked:
            raise BadRequest("The server does not talk to Pitwall yet. Restart it from here.")
        self.news.clear()
        self.send(code, wide(str(d.get("text", ""))) if kind == "chat" else bytes([int(d["id"])]) if kind == "kick" else b"")
        return {"ok": kind in ("chat", "kick") or self.news.wait(2)}

    def _order(self, text):
        out = self.command(text)
        self.kept = (-99.0, None)
        if out.startswith("No command found"):
            raise self.cannot()
        return {"ok": True, "output": out}

    def command(self, text):
        tries = list(dict.fromkeys(p for p in (self._worked, self.password()) if p))
        if not tries:
            raise BadRequest("The server has no admin password. Set one in Settings and restart.")
        text = " ".join(text.split()).lstrip("/")
        for pw in tries:
            out = rcon(self.host, self.game.rcon_port(), pw, text)
            if out is not None:
                self._worked = pw
                return out
        raise BadRequest("The server refused the admin password. Restart it to use the new one.")
