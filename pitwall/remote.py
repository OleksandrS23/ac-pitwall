"""Talks to the running game server (its own admin API) and to the guard."""
import json
import urllib.error
import urllib.parse
import urllib.request

from .files import BadRequest

_open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


class Offline(Exception):
    """The game server or the guard does not answer."""


def _call(url, data=None, headers=None, timeout=5, loose=False):
    """loose: for a server that does not promise that every name in its answer is clean text."""
    body = None if data is None else json.dumps(data).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json", **(headers or {})})
    try:
        with _open(req, timeout=timeout) as r:
            raw = r.read() or b"null"
            return json.loads(raw.decode("utf-8", "replace"), strict=False) if loose else json.loads(raw)
    except urllib.error.HTTPError:
        raise
    except (OSError, ValueError) as e:
        raise Offline(str(e)) from None


class Guard:
    def __init__(self, url):
        self.url = url

    def _ask(self, path, data=None, timeout=10):
        try:
            return _call(self.url + path, data, timeout=timeout)
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read())["error"]
            except (ValueError, KeyError):
                msg = f"error {e.code}"
            raise BadRequest(f"Docker did not allow it: {msg}") from None
        except Offline:
            raise BadRequest("Cannot reach the Docker control (pitwall-guard).") from None

    def status(self):
        try:
            return self._ask("/status", timeout=5)
        except BadRequest as e:
            return {"found": False, "running": False, "error": str(e)}

    def logs(self):
        return self._ask("/logs")["text"]

    def do(self, action):
        if action not in ("start", "stop", "restart"):
            raise BadRequest("Unknown action.")
        return self._ask("/" + action, {}, timeout=70)


class Server:
    """The admin API of the server. The password comes from the server's own file.

    After the admin password was changed in the file the running server still wants the old one until it restarts,
    so the last one that worked is remembered (in memory only).
    """

    def __init__(self, url, password):
        self.url, self.password, self._worked = url, password, None

    def ask(self, path, data=None, timeout=5):
        tries = list(dict.fromkeys(p for p in (self._worked, self.password()) if p))
        if not tries:
            raise BadRequest("The server has no admin password. Set one in Settings and restart.")
        for i, pw in enumerate(tries):
            try:
                out = _call(self.url + path, data, {"X-Admin-Password-Enc": urllib.parse.quote(pw, safe="")}, timeout)
                self._worked = pw
                return out
            except urllib.error.HTTPError as e:
                try:
                    info = json.loads(e.read())
                except ValueError:
                    info = {}
                if e.code == 403 and i + 1 < len(tries):
                    continue
                if e.code == 403:
                    reason = {"remote": "The server does not accept remote administration (DashboardRemoteAccess).",
                              "locked": "The server blocked requests for 15 minutes because of wrong passwords."}
                    raise BadRequest(reason.get(info.get("reason"), "The server refused the admin password. Restart it to use the new one.")) from None
                raise BadRequest(f"The server answered: {info.get('error', e.code)}") from None

    def people(self):
        """How many are connected, also those who are still loading the track."""
        return sum(bool(c["IsConnected"]) for c in _call(self.url + "/JSON%7C0", timeout=4)["Cars"])

    def command(self, text):
        return (self.ask("/api/admin/server", {"action": "command", "text": text}) or {}).get("output", "")
