"""Who may not come in. The list is blacklist.txt of the server, one Steam ID per line, so it also counts without Pitwall.

Both AssettoServers read it again when it changes and put out who is on it. The original server only reads it when it starts, as far as
is known, so for that one Pitwall also watches who comes in: see Plain.look.
"""
import json
import re

from .files import BadRequest
from .remote import Offline
from .web import save_private

FILE = "blacklist.txt"
STEAM = re.compile(r"7656119\d{10}", re.A)
LINE = re.compile(r"\s*(\d{1,20})\s*", re.A)


def ids(text):
    """The Steam IDs of the list, each one once. The servers skip lines that are something else."""
    return list(dict.fromkeys(m[1] for l in text.lstrip("\ufeff").splitlines() if (m := LINE.fullmatch(l))))


def steam_id(text):
    """From a Steam ID, or the address of a profile that has it."""
    m = re.fullmatch(r"(?:(?:https?://)?(?:www\.)?steamcommunity\.com/profiles/)?(\d+)/?", str(text).strip(), re.A)
    if not m or not STEAM.fullmatch(m[1]):
        raise BadRequest("That is not a Steam ID. It has 17 digits and starts with 7656119.")
    return m[1]


class Blocked:
    def __init__(self, app, state):
        self.app, self.file = app, state / "blocked.json"  # only the names: the list of the server has no place for them

    def _names(self):
        try:
            d = json.loads(self.file.read_text("utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _drivers(self):
        """{Steam ID: name} of everybody who drove here, the last one seen first."""
        try:
            d = json.loads((self.app.store.root / "stats/players.json").read_text("utf-8"))
            rows = [(str(p.get("LastSeen") or ""), k, str(p.get("Name") or "")) for k, p in d.items()]
        except (OSError, ValueError, AttributeError):
            return {}
        return {k: name for _, k, name in sorted(rows, reverse=True) if name and STEAM.fullmatch(k)}

    def _here(self, who):
        """The car of somebody who is on the server now."""
        try:
            cars = (self.app.try_ask("/api/admin/state") or {}).get("cars", [])
        except BadRequest:
            return None
        return next((c for c in cars if not c.get("bot") and str(c.get("guid", "")) == who), None)

    def state(self):
        listed, names, drivers = ids(self.app.store.read(FILE)), self._names(), self._drivers()
        return {"blocked": [{"id": i, "name": names.get(i) or drivers.get(i, "")} for i in reversed(listed)],
                "drivers": [{"id": i, "name": n} for i, n in drivers.items() if i not in listed]}

    def add(self, text):
        """Returns the name, if it is known."""
        who, store = steam_id(text), self.app.store
        car, names, old = self._here(who), self._names(), store.read(FILE)
        name = (car or {}).get("name") or names.get(who) or self._drivers().get(who, "")
        if who not in ids(old):
            if name:
                save_private(self.file, {**names, who: name})
            nl = "\r\n" if "\r\n" in old else "\n"
            live = store.live(FILE)
            store.write({FILE: old + (nl if old and not old.endswith("\n") else "") + who + nl}, f"Blocked: {name or who}")
            if not live and not self.app.game.plain:  # with the others Pitwall watches the door itself
                self.app.changed()
        if car:
            try:
                self.app.server.ask("/api/admin/server", {"action": "kick", "id": car["id"]})
            except (BadRequest, Offline):
                pass  # the server was faster
        return name

    def remove(self, who):
        """Returns if it counts at once."""
        who, store = str(who), self.app.store
        old, names = store.read(FILE), self._names()
        if who not in ids(old):
            raise BadRequest("That player is no longer blocked.")
        name = names.pop(who, "") or self._drivers().get(who, "")
        live = store.live(FILE) and not self.app.game.original
        store.write({FILE: "".join(l for l in old.splitlines(True) if not ((m := LINE.fullmatch(l.lstrip("\ufeff"))) and m[1] == who))}, f"Unblocked: {name or who}")
        save_private(self.file, names)
        if not live:
            self.app.changed()
        return live
