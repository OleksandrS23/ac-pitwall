"""A pretend normal AssettoServer: the UDP plugin protocol, RCON and its public web address, and a guard to start and stop it.

Like the real one it only reads its files when it starts, and only listens to the address in UDP_PLUGIN_ADDRESS."""
import json
import socket
import struct
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

from pitwall.files import ini_read, yaml_read

NONE = 999999999


def wide(text):
    return bytes([len(text)]) + text.encode("utf-32-le")


def short(text):
    return bytes([len(text.encode())]) + text.encode()


def free_port(kind=socket.SOCK_STREAM):
    with socket.socket(socket.AF_INET, kind) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakePlain:
    elapsed = 0  # ms since the session began
    old = False  # like 0.0.54, which gives a wrong number to a session that begins

    def __init__(self, data, start=True):
        self.data, self.calls, self.commands, self.got = data, [], [], []
        self.running, self.udp, self.tcp = False, None, None
        self.sessions = [(1, "Practice", 10, 0, 0), (3, "Race", 0, 2, 5)]  # type, name, minutes, laps, wait
        if start:
            self.start()

    # ------------------------------------------------------------ on and off

    def start(self):
        self.srv = ini_read((self.data / "cfg/server_cfg.ini").read_text("utf-8"))["SERVER"]
        cars = ini_read((self.data / "cfg/entry_list.ini").read_text("utf-8"))
        extra = self.data / "cfg/extra_cfg.yml"
        self.extra = yaml_read(extra.read_text("utf-8")) if extra.is_file() else {}
        self.slots = [(c["MODEL"], c.get("SKIN", "")) for c in cars.values()]
        self.people, self.now, self.running, self.every = {}, 0, True, None
        ip, _, port = self.srv.get("UDP_PLUGIN_ADDRESS", "").partition(":")
        if port and self.talks():
            self.to = (ip, int(port))
            self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.udp.bind(("127.0.0.1", int(self.srv["UDP_PLUGIN_LOCAL_PORT"])))
            Thread(target=self._listen, args=(self.udp,), daemon=True).start()
            self.send(b"\x38\x04")
            self.send(self.info(0x32))
        if self.extra.get("RconPort"):
            self.tcp = socket.create_server(("127.0.0.1", self.extra["RconPort"]))
            Thread(target=self._rcon, args=(self.tcp,), daemon=True).start()

    def talks(self):
        return self.extra.get("EnableLegacyPluginInterface")

    def stop(self):
        self.running = False
        for s in (self.udp, self.tcp):
            if s:
                try:
                    s.shutdown(socket.SHUT_RDWR)  # wakes whoever waits on it, so that the port is free at once
                except OSError:
                    pass
                s.close()
        self.udp = self.tcp = None

    # ------------------------------------------------------------ UDP

    def send(self, packet):
        if self.udp:
            self.udp.sendto(packet, self.to)

    def info(self, code):
        kind, name, minutes, laps, wait = self.sessions[self.now]
        return bytes([code, 4, self.now, self.now, len(self.sessions)]) + wide(self.srv["NAME"]) + short("csp/2651/../" + self.srv["TRACK"]) + short(self.srv.get("CONFIG_TRACK", "")) + short(name) \
            + struct.pack("<BHHHBB", kind, minutes, laps, wait, 20, 28) + self.weather() + struct.pack("<i", self.elapsed)

    def weather(self):
        return wide("3_clear")

    def _listen(self, sock):
        while True:
            try:
                data, who = sock.recvfrom(2048)
            except OSError:
                return
            if not data:
                return
            if who[0] != self.to[0]:
                continue
            self.got.append(data)
            if data[0] == 0xC8:
                self.every = struct.unpack("<H", data[1:3])[0]
            elif data[0] == 0xCC:
                self.send(self.info(0x3B))
            elif data[0] == 0xC9 and data[1] in self.people:
                p, (model, skin) = self.people[data[1]], self.slots[data[1]]
                self.send(bytes([0x36, data[1], 1]) + wide(model) + wide(skin) + wide(p[0]) + wide("") + wide(p[1]))
            elif data[0] == 0xD1:
                self.order(data[2:].decode("utf-32-le"))
            elif data[0] == 0xCE:
                self.leave(data[1])
            elif data[0] in (0xCF, 0xD0):
                self.session((self.now + (data[0] == 0xCF)) % len(self.sessions))

    def session(self, now):
        self.now = now
        self.send(b"\x3c" + wide("ERROR: ACSP_GET_SESSION_INFO out of bounds: 2") if self.old else self.info(0x32))

    def _who(self, code, ident):
        (name, guid), (model, skin) = self.people[ident], self.slots[ident]
        self.send(bytes([code]) + wide(name) + wide(guid) + bytes([ident]) + short(model) + short(skin))

    def join(self, ident, name, guid, say=True):
        self.people[ident] = (name, guid)
        if say:
            self._who(0x33, ident)

    def leave(self, ident):
        self._who(0x34, ident)
        del self.people[ident]

    def move(self, ident, at, x=0.0, z=0.0, vx=0.0, vz=0.0, gear=3, rpm=6000):
        self.send(struct.pack("<BBffffffBHf", 0x35, ident, x, 0, z, vx, 0, vz, gear, rpm, at))

    def hit(self, ident, other=None, speed=30.0):
        self.send(bytes([0x82, 0x0B if other is None else 0x0A, ident]) + (b"" if other is None else bytes([other])) + struct.pack("<7f", speed, *[0.0] * 6))

    def lap(self, ident, ms, board, cuts=0):
        self.send(struct.pack("<BBIBB", 0x49, ident, ms, cuts, len(board)) + b"".join(struct.pack("<BIHB", *b) for b in board) + struct.pack("<f", .97))

    # ------------------------------------------------------------ RCON

    def _rcon(self, tcp):
        while True:
            try:
                s, _ = tcp.accept()
            except OSError:
                return
            Thread(target=self._talk, args=(s,), daemon=True).start()

    def _talk(self, s):
        ok = False
        with s, s.makefile("rb") as f:
            while head := f.read(4):
                body = f.read(struct.unpack("<i", head)[0])
                (ident, kind), text, out = struct.unpack_from("<ii", body), body[8:-2].decode(), ""
                if kind == 3:
                    ok = text == self.srv["ADMIN_PASSWORD"]
                    ident, kind = ident if ok else -1, 2
                elif ok:
                    self.commands.append(text)
                    kind, out = 0, f"Did {text}"
                reply = struct.pack("<ii", ident, kind) + out.encode() + b"\0\0"
                s.sendall(struct.pack("<i", len(reply)) + reply)

    # ------------------------------------------------------------ web

    def details(self):
        cars = [{"Model": m, "Skin": s, "DriverName": self.people.get(i, (None,))[0], "IsConnected": i in self.people} for i, (m, s) in enumerate(self.slots)]
        return {"players": {"Cars": cars}, "ambientTemperature": 21, "roadTemperature": 29, "currentWeatherId": "FewClouds", "grip": 97, "name": self.srv["NAME"], "timeleft": 300, "timeofday": 16, "clients": len(self.people)}

    def answer(self, method, path):
        if path in ("/status", "/start", "/stop", "/restart", "/logs"):  # the guard
            if method == "POST":
                self.calls.append(path)
                if path != "/start" and self.running:
                    self.stop()
                if path != "/stop" and not self.running:
                    self.start()
                return 200, {"ok": True}
            return 200, {"found": True, "running": self.running} if path == "/status" else {"text": "docker log"}
        if not self.running:
            return 503, {}
        return (200, self.details()) if path == "/api/details" else (404, {})

    def serve(self, port=0):
        fake = self

        class H(BaseHTTPRequestHandler):
            def go(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                code, out = fake.answer(self.command, self.path)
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


class FakeOriginal(FakePlain):
    """acServer: no RCON, no extra_cfg.yml, /INFO and /JSON| instead of /api/details, and the weather in short letters."""

    def talks(self):
        return True

    def weather(self):
        return short(ini_read((self.data / "cfg/server_cfg.ini").read_text("utf-8")).get("WEATHER_0", {}).get("GRAPHICS", "3_clear"))

    def order(self, text):
        self.commands.append(text)
        if text.startswith("/wrong"):
            self.send(b"\x3c" + wide("Unknown command"))

    def answer(self, method, path):
        if not self.running or path not in ("/INFO", "/JSON|"):
            return super().answer(method, path) if path != "/api/details" else (404, {})
        if path == "/INFO":
            return 200, {"name": self.srv["NAME"], "clients": len(self.people), "timeofday": 16, "timeleft": 222}
        return 200, {"Cars": self.details()["players"]["Cars"]}


def until(work, seconds=6):
    """Waits for something to become true, and gives what it was."""
    end = time.monotonic() + seconds
    while not (out := work()) and time.monotonic() < end:
        time.sleep(.03)
    return out
