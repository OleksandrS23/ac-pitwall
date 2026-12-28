"""Lets friends start the server with the password of the game, and stops it when nobody has been on it for a while."""
import hmac
import threading
import time
import urllib.error

from .remote import Offline, _call

STEP = 15  # seconds between two looks
TRIES, BLOCK = 60, 900  # wrong passwords from everybody together. The friends' page has a stricter limit for each address
MINUTES = (0, 5, 10, 15, 30, 60)


class Refused(Exception):
    pass


class Power(threading.Thread):
    def __init__(self, app):
        super().__init__(daemon=True)
        self.app, self.since, self.run_, self.left = app, None, None, None
        self.wrong, self.lock = [], threading.Lock()

    def start_server(self, password):
        """For the friends' page. True when it was off and is starting now."""
        d, right = self.app.friends.load(), self.app.game.password()
        if not d["on"] or not d["start"] or not right:
            raise LookupError
        with self.lock:
            now = time.monotonic()
            self.wrong = [t for t in self.wrong if now - t < BLOCK]
            if len(self.wrong) >= TRIES:
                raise Refused
            if not hmac.compare_digest(str(password).encode(), right.encode()):
                self.wrong.append(now)
                raise Refused
        with self.app.lock:
            if self.app.guard.status()["running"]:
                return False
            self.app.guard.do("start")
        self.since = None
        print("power: started from the friends' page", flush=True)
        return True

    def people(self):
        """How many are connected, also those who are still loading the track. None when the server does not say."""
        try:
            cars = _call(self.app.server.url + "/JSON%7C0", timeout=4)["Cars"]
            return sum(bool(c["IsConnected"]) for c in cars)
        except (Offline, urllib.error.HTTPError, KeyError, TypeError):
            return None

    def look(self, now):
        minutes, docker = self.app.friends.load()["idle"], self.app.guard.status()
        if not minutes or not docker["running"] or self.people() != 0:  # not knowing is no reason to stop it
            self.since = self.left = None
            return
        if self.since is None or self.run_ != docker.get("startedAt"):
            self.since, self.run_ = now, docker.get("startedAt")
        self.left = max(0, round(minutes * 60 - (now - self.since)))
        if self.left == 0:
            self.since = self.left = None
            with self.app.lock:
                self.app.guard.do("stop")
            print(f"power: stopped after {minutes} minutes without anybody", flush=True)

    def run(self):
        while True:
            try:
                self.look(time.monotonic())
                if self.app.guard.status()["running"]:
                    with self.app.lock:
                        self.app.end_once()
            except Exception as e:
                print("power:", type(e).__name__, e, flush=True)
            time.sleep(STEP)
