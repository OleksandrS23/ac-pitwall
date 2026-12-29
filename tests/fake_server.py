"""A pretend game server and guard for the tests and for working on the page without the real thing."""
import json
import math
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class Fake:
    def __init__(self, data, password="teste-admin", lap=110):
        self.data, self.password = data, password
        self.lap = lap
        self.per = 0  # races on a track before the next one, 0: it stays
        self.running, self.calls, self.asked, self.tracks, self.t0 = True, [], [], None, time.time()
        self.people, self.done, self.last = 1, 0, None

    def pos(self, s):
        a = s * 2 * math.pi
        r = 420 + 130 * math.sin(3 * a) + 60 * math.cos(5 * a)
        return r * math.cos(a) * 1.6, r * math.sin(a)

    def track(self):
        line = []
        for i in range(500):
            x, z = self.pos(i / 500)
            line.append([x, z, x, z, x, z])
        names = ["Turn 1", "Hairpin", "Lighthouse", "Bridge", "Old Harbour", "Pines"]
        marks = [{"kind": "start", "x": line[0][0], "z": line[0][1], "name": "Start"}]
        marks += [{"kind": "section", "x": self.pos(i / 6 + .06)[0], "z": self.pos(i / 6 + .06)[1], "name": n} for i, n in enumerate(names)]
        marks += [{"kind": "sector", "x": self.pos(n / 3)[0], "z": self.pos(n / 3)[1], "name": f"S{n + 1}"} for n in (1, 2)]
        return {"available": True, "track": "x", "length": 4600, "line": line, "pit": [[p[0] * .95, p[1] * .95] for p in line[480:] + line[:20]], "marks": marks}

    def gone(self, i, t):
        """Laps a car has done after t seconds. Each one is a bit faster here and slower there."""
        return 3.4 - i * .035 + t / (self.lap * (1 + i * .002)) + .0035 * math.sin(t / self.lap * 2.1 + i * 1.7)

    def when(self, i, laps):
        lo, hi = -9 * self.lap, 999 * self.lap
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if self.gone(i, mid) < laps else (lo, mid)
        return lo

    def time(self, i, lap):
        return round(self.when(i, lap) - self.when(i, lap - 1), 3)

    def cars(self):
        names = ["Ana Duarte", "AI-Felix Hartmann", "AI-Diego Ferraz", "AI-Mika Salonen", "AI-Tom Baker", "AI-Luca Moretti", "AI-Jan de Vries", "AI-Pierre Laurent", "AI-Kenji Mori", "AI-Sven Olsen"]
        out, t = [], int((time.time() - self.t0) * 20) / 20  # 20 new positions a second, like the real one
        for i, n in enumerate(names):
            done = self.gone(i, t)
            s, laps = done % 1, int(done)
            (x, z), (x2, z2) = self.pos(s), self.pos(self.gone(i, t + .05) % 1)
            out.append({"id": i, "ts": int(t * 1000), "name": n, "model": "vento_gt3", "bot": i > 0, "kind": "ai" if i else "player", "x": x, "z": z, "vx": (x2 - x) * 20, "vz": (z2 - z) * 20,
                        "speed": round(168 + i + 60 * math.sin(s * 19)), "laps": laps, "best": min(self.time(i, k) for k in range(max(1, laps - 9), laps + 1)), "last": self.time(i, laps), "finished": False, "progress": done,
                        "sector": int(s * 3), "inPit": i == 9, "compound": "M", "ping": 21})
            if not i:
                out[-1]["guid"] = "76561190000000001"
        out.sort(key=lambda c: -c["progress"])
        return [{**c, "pos": n + 1} for n, c in enumerate(out)]

    def timing(self):
        """The public live timing, with its own short names and times in ms."""
        cars, out = self.cars(), []
        for n, c in enumerate(cars):
            wave = math.sin(c["progress"] * 19 * 1.0)
            out.append({"id": c["id"], "pos": n + 1, "n": c["name"], "m": c["model"], "k": c["kind"], "x": c["x"], "z": c["z"], "vx": c["vx"], "vz": c["vz"], "ts": c["ts"], "v": c["speed"], "g": 2 + round((wave + 1) * 2), "rpm": 5200 + int((c["progress"] * 40 % 1) * 3300),
                        "thr": round(max(0, wave), 2), "brk": wave < -.5, "lap": c["laps"], "lf": round(c["progress"] % 1, 4), "sec": c["sector"], "pit": c["inPit"], "tc": "M", "best": round(c["best"] * 1000), "last": round(c["last"] * 1000), "fin": False,
                        **({"lic": "A 4.2"} if not c["bot"] else {"stops": 0, "tyre": 91.0}),
                        **({k: round((o["progress"] - c["progress"]) * self.lap, 1) for k, o in (("gap", cars[0]), ("int", cars[n - 1]))} if n else {})})
        return {"server": "S", "track": "costa_norte", "length": 4600, "t": 1, "session": {"name": "Race", "type": "Race", "timeLeft": None, "laps": 10, "leaderLap": 3, "started": True, "sectors": 3}, "cars": out, "events": []}

    def state(self):
        return {"server": "S", "track": "costa_norte", "t": 1, "session": {"name": "Race", "type": "Race", "timeLeft": None, "laps": 10, "leaderLap": 3, "raceStarted": True},
                "weather": {"type": "FewClouds", "ambient": 21, "road": 29, "rain": 0, "wetness": 0, "water": 0, "grip": .97, "time": "14:12"}, "cars": self.cars(), "lastRace": self.last, "health": {}}

    def bots(self):
        return {"ai": {"enabled": True, "strength": 88, "personalities": ["Balanced", "DiveBomber", "Chill", "FuelSaver"]},
                "bots": {str(i): {"strength": 88 - i / 3, "aggression": 55, "personality": "Balanced", "fuel": 41.2, "compound": "M", "tyres": 97.4, "damage": 0} for i in range(1, 10)}}

    def rotation(self):
        text = (self.data / "rotation.yml").read_text("utf-8")
        tracks = self.tracks if self.tracks is not None else [l.strip()[2:] for l in text.splitlines() if l.strip().startswith("- ")]
        track, _, cls = (self.data / "current-preset").read_text().strip().partition("+")
        return {"rotation": {"active": True, "current": track, "runningClass": cls, "tracks": tracks, "racesDone": self.done, "racesPerTrack": self.per, "minutesLeft": None, "changing": False}}

    def answer(self, method, path, body, headers):
        self.asked.append(path)
        if path in ("/status", "/start", "/stop", "/restart", "/logs"):  # the guard
            if method == "POST":
                self.calls.append(path)
                self.running = path != "/stop"
                return 200, {"ok": True}
            return 200, {"found": True, "running": self.running} if path == "/status" else {"text": "docker log"}
        if path == "/JSON%7C0":  # public: who is in which slot, also while loading
            return 200, {"Cars": [{"Model": "vento_gt3", "IsConnected": i < self.people} for i in range(10)] if self.people is not None else None}
        if urllib.parse.unquote(headers.get("X-Admin-Password-Enc", "")) != self.password:
            return 403, {"error": "no", "reason": "password"}
        if method == "GET":
            return 200, {"/api/admin/state": self.state, "/api/admin/track": self.track, "/api/live/state": self.timing, "/api/bots/state": self.bots, "/api/tools/state": self.rotation}[path]()
        self.calls.append((path, body))
        if body.get("action") == "weathertypes":
            return 200, ["Clear", "FewClouds", "Rain", "HeavyRain", "Fog"]
        return 200, {"ok": True, "output": "Bot limit set" if body.get("action") == "command" else ""}

    def serve(self, port=0):
        fake = self

        class H(BaseHTTPRequestHandler):
            def go(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                code, out = fake.answer(self.command, self.path, json.loads(raw or b"{}"), self.headers)
                body = json.dumps(out).encode()
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST = go

            def log_message(self, *a):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        Thread(target=srv.serve_forever, daemon=True).start()
        return srv, f"http://127.0.0.1:{srv.server_port}"


def driven(line, slow=(), grip=15, ms=None, pedals=True, every=.2):
    """A lap that somebody could have driven, the way drivers.py hands it over: [(part, server ms, x, z, km/h, gear, throttle, brake)], and
    its length in metres. line: [(x, z)] all around. slow: [(part of the lap, how wide around it, share of the speed)], where they lose time."""
    n = len(line)
    step = [math.dist(line[i], line[(i + 1) % n]) for i in range(n)]
    far = [0]
    for d in step:
        far.append(far[-1] + d)

    def bend(i):  # one over the radius, from three points
        a, b, c = line[i - 4], line[i], line[(i + 4) % n]
        area = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        return 2 * area / (math.dist(a, b) * math.dist(b, c) * math.dist(a, c))
    v = [min(75, math.sqrt(grip / max(bend(i), 1e-4))) * min([1, *(1 - (1 - k) * max(0, 1 - abs(far[i] / far[-1] - at) / wide) for at, wide, k in slow)]) for i in range(n)]
    for i in range(2 * n - 1, -1, -1):  # brake in time
        v[i % n] = min(v[i % n], math.sqrt(v[(i + 1) % n] ** 2 + 2 * 11 * step[i % n]))
    for i in range(2 * n):  # and no more power than there is
        v[(i + 1) % n] = min(v[(i + 1) % n], math.sqrt(v[i % n] ** 2 + 2 * (7 - v[i % n] / 14) * step[i % n]))
    at = [0]
    for i in range(n):
        at.append(at[-1] + 2000 * step[i] / (v[i] + v[(i + 1) % n]))
    scale, out, i = ms / at[-1] if ms else 1, [], 0
    for k in range(int(at[-1] / every / 1000) + 2):
        t = min(k * every * 1000, at[-1])
        while i < n - 1 and at[i + 1] <= t:
            i += 1
        u, a, b = (t - at[i]) / (at[i + 1] - at[i]), line[i], line[(i + 1) % n]
        push = (v[(i + 1) % n] ** 2 - v[i] ** 2) / 2 / step[i]
        out.append(((far[i] + step[i] * u) / far[-1], 5_000_000 + t * scale, a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u, round((v[i] + (v[(i + 1) % n] - v[i]) * u) * 3.6), 2 + int(v[i] / 14),
                    (0 if push < -1 else 1 if push > 1 else .5) if pedals else None, push < -4 if pedals else None))
    return out[:-1] + [(1, *out[-1][1:])] if out[-1][0] > .9999 else out + [(1, out[-1][1] + 1, *line[0], *out[-1][4:])], far[-1]


def race(fake, grid, laps=5, lap=60, every=.4, wait=2, touches=None, at="20:10", start=1_000_000):
    """A whole race, one answer of /api/admin/state after the other: [(seconds, state)], the last one with the result.
    grid: [(name, account or None for a bot)]. Every car has a pace of its own, so there is some passing."""
    def gone(i, t):
        if t <= 0:
            return -.002 * (i + 1)
        return -.002 * (i + 1) * (1 - min(1, t / 5)) + t / (lap * (1 + .004 * ((i * 7 + 3) % 5))) + .004 * math.sin(t / lap * 2.3 + i * 1.9)

    def when(i, n):
        lo, hi = 0, 99 * lap
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if gone(i, mid) < n else (lo, mid)
        return lo
    ends = {(i, n): when(i, n) for i in range(len(grid)) for n in range(1, laps + 1)}
    took = lambda i, n: round(ends[i, n] - (ends[i, n - 1] if n > 1 else 0), 3)  # noqa: E731
    text = lambda s: f"{int(s // 60)}:{s % 60:06.3f}"  # noqa: E731
    order, out, t = sorted(range(len(grid)), key=lambda i: ends[i, laps]), [], -wait
    while True:
        cars = []
        for i, (name, guid) in enumerate(grid):
            done = sum(ends[i, n] <= t for n in range(1, laps + 1))
            x, z = fake.pos(gone(i, t) % 1)
            cars.append({"id": i, "ts": start + round(t * 1000), "name": name, "model": "vento_gt3", "bot": guid is None, "x": x, "z": z, "vx": 0, "vz": 0, "laps": done, "last": took(i, done) if done else None,
                         "best": min((took(i, n) for n in range(1, done + 1)), default=None), "inPit": False, "finished": done == laps, "way": gone(i, t), **({"guid": guid} if guid else {})})
        cars.sort(key=lambda c: (-c["laps"], ends[c["id"], laps]) if c["finished"] else (-c["laps"], -c["way"]))
        cars = [{**c, "pos": n + 1} for n, c in enumerate(cars)]
        over = all(c["finished"] for c in cars)
        rows = [{"name": grid[i][0], "bot": grid[i][1] is None, "laps": laps, "gap": "" if i == order[0] else f"+{ends[i, laps] - ends[order[0], laps]:.3f}", "best": text(min(took(i, n) for n in range(1, laps + 1)))} for i in order]
        out.append((t, {"session": {"type": "Race", "raceStarted": t >= 0, "laps": laps}, "cars": cars, "lastRace": {"at": at, "rows": rows} if over else None,
                        **({} if touches is None else {"touches": [(start + round(s * 1000), a, b) for s, a, b in touches if s <= t]})}))
        if over:
            return out
        t = round(t + every, 3)
