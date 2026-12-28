"""A pretend game server and guard for the tests and for working on the page without the real thing."""
import json
import math
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread


class Fake:
    def __init__(self, data, password="teste-admin"):
        self.data, self.password = data, password
        self.running, self.calls, self.asked, self.tracks, self.t0 = True, [], [], None, time.time()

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
        return {"available": True, "track": "x", "length": 4600, "line": line, "pit": [[p[0] * .95, p[1] * .95] for p in line[480:] + line[:20]], "marks": marks}

    def cars(self):
        names = ["Ana Duarte", "AI-Felix Hartmann", "AI-Diego Ferraz", "AI-Mika Salonen", "AI-Tom Baker", "AI-Luca Moretti", "AI-Jan de Vries", "AI-Pierre Laurent", "AI-Kenji Mori", "AI-Sven Olsen"]
        out = []
        for i, n in enumerate(names):
            s = (int((time.time() - self.t0) * 20) / 20 / 110 + .4 - i * .035) % 1  # 20 new positions a second, like the real one
            (x, z), (x2, z2) = self.pos(s), self.pos(s + .001)
            out.append({"id": i, "ts": int((time.time() - self.t0) * 20) * 50, "name": n, "model": "vento_gt3", "bot": i > 0, "kind": "ai" if i else "player", "x": x, "z": z, "vx": (x2 - x) / .11, "vz": (z2 - z) / .11,
                        "speed": 168 + i, "laps": 3, "best": 101.234 + i * .37, "last": 102.5 + i, "finished": False, "progress": 3 + s, "sector": 1, "inPit": i == 9, "compound": "M", "ping": 21, "pos": i + 1})
        return out

    def state(self):
        return {"server": "S", "track": "costa_norte", "t": 1, "session": {"name": "Race", "type": "Race", "timeLeft": None, "laps": 10, "leaderLap": 3, "raceStarted": True},
                "weather": {"type": "FewClouds", "ambient": 21, "road": 29, "rain": 0, "wetness": 0, "water": 0, "grip": .97, "time": "14:12"}, "cars": self.cars(), "lastRace": None, "health": {}}

    def bots(self):
        return {"ai": {"enabled": True, "strength": 88, "personalities": ["Balanced", "DiveBomber", "Chill", "FuelSaver"]},
                "bots": {str(i): {"strength": 88 - i / 3, "aggression": 55, "personality": "Balanced", "fuel": 41.2, "compound": "M", "tyres": 97.4, "damage": 0} for i in range(1, 10)}}

    def rotation(self):
        text = (self.data / "rotation.yml").read_text("utf-8")
        tracks = self.tracks if self.tracks is not None else [l.strip()[2:] for l in text.splitlines() if l.strip().startswith("- ")]
        track, _, cls = (self.data / "current-preset").read_text().strip().partition("+")
        return {"rotation": {"active": True, "current": track, "runningClass": cls, "tracks": tracks}}

    def answer(self, method, path, body, headers):
        self.asked.append(path)
        if path in ("/status", "/start", "/stop", "/restart", "/logs"):  # the guard
            if method == "POST":
                self.calls.append(path)
                self.running = path != "/stop"
                return 200, {"ok": True}
            return 200, {"found": True, "running": self.running} if path == "/status" else {"text": "docker log"}
        if urllib.parse.unquote(headers.get("X-Admin-Password-Enc", "")) != self.password:
            return 403, {"error": "no", "reason": "password"}
        if method == "GET":
            return 200, {"/api/admin/state": self.state, "/api/admin/track": self.track, "/api/bots/state": self.bots, "/api/tools/state": self.rotation}[path]()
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
