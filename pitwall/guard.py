"""The only part that touches Docker. It can look at, start, stop and restart ONE container, and nothing else.

Access to the Docker socket is as good as root on the machine. That is why the web page never gets it: it asks this
small service, on an internal network without any published port.
"""
import http.client
import json
import os
import re
import socket
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONTAINER = os.environ.get("AC_CONTAINER", "assetto-corsa")
SOCKET = os.environ.get("DOCKER_SOCKET", "/var/run/docker.sock")
PORT = int(os.environ.get("GUARD_PORT", "8096"))


class DockerConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(SOCKET)


def docker(method, tail, timeout=60):
    c = DockerConnection("docker", timeout=timeout)
    try:
        c.request(method, f"/containers/{urllib.parse.quote(CONTAINER, safe='')}{tail}")
        r = c.getresponse()
        return r.status, r.read()
    finally:
        c.close()


def status():
    code, body = docker("GET", "/json", 10)
    if code != 200:
        return {"found": False, "running": False}
    d = json.loads(body)
    return {"found": True, "running": d["State"]["Running"], "startedAt": d["State"].get("StartedAt"), "exitCode": d["State"].get("ExitCode")}


def logs():
    code, raw = docker("GET", "/logs?stdout=1&stderr=1&tail=200", 15)
    if code != 200:
        return ""
    out, i = [], 0
    while i + 8 <= len(raw) and raw[i] in (0, 1, 2) and raw[i + 1:i + 4] == b"\0\0\0":  # Docker's frames: type, size, text
        size = int.from_bytes(raw[i + 4:i + 8], "big")
        out.append(raw[i + 8:i + 8 + size])
        i += 8 + size
    return re.sub(r"\x1b\[[0-9;]*m", "", (b"".join(out) if out else raw).decode("utf-8", "replace"))


class Handler(BaseHTTPRequestHandler):
    timeout = 70

    def reply(self, code, data):
        body = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            if self.path == "/status":
                return self.reply(200, status())
            if self.path == "/logs":
                return self.reply(200, {"text": logs()})
        except OSError as e:
            return self.reply(502, {"error": f"Docker: {e}"})
        self.reply(404, {"error": "not found"})

    def do_POST(self):
        tail = {"/start": "/start", "/stop": "/stop?t=15", "/restart": "/restart?t=15"}.get(self.path)
        if not tail:
            return self.reply(404, {"error": "not found"})
        try:
            code, body = docker("POST", tail)
        except OSError as e:
            return self.reply(502, {"error": f"Docker: {e}"})
        if code in (204, 304):  # 304: it already was in that state
            return self.reply(200, {"ok": True})
        self.reply(502, {"error": body.decode("utf-8", "replace")[:300]})

    def log_message(self, fmt, *args):
        if self.command == "POST":
            print("guard:", self.path, flush=True)


if __name__ == "__main__":
    print(f"guard: only container {CONTAINER!r}, port {PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
