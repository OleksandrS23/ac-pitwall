"""What the two web servers share: the page for you (app.py) and the one for your friends (friends.py)."""
import json
import os
from pathlib import Path

WEB = Path(__file__).resolve().parent.parent / "web"
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".svg": "image/svg+xml", ".woff2": "font/woff2", ".webmanifest": "application/manifest+json"}
SAFE = (("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("X-Frame-Options", "DENY"),
        ("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data:; "
                                    "connect-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"))


class Replies:
    """For a request handler: send an answer with the safety headers every answer needs."""

    def reply(self, code, body, kind="application/json", extra=()):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8", "replace")
        self.send_response(code)
        cache = "max-age=604800" if kind == "font/woff2" else "private, max-age=86400" if kind.startswith("image/") else "no-cache"
        for k, v in (("Content-Type", kind), ("Content-Length", str(len(body))), *SAFE, ("Cache-Control", cache), *extra):
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def page(self, name):
        """A file of the web folder, and never anything outside it."""
        p = (WEB / name).resolve()
        if WEB not in p.parents or not p.is_file() or p.suffix not in TYPES:
            return self.reply(404, {"error": "Not found."})
        return self.reply(200, p.read_bytes(), TYPES[p.suffix])


def save_private(p, data):
    """Write JSON that only the owner can read, whole or not at all."""
    tmp = p.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, p)
