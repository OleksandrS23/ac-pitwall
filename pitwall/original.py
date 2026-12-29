"""The original server of the game, acServer. The UDP plugin protocol is its own, so most of it is in plain.py and plain_files.py.

What it does not have: RCON, extra_cfg.yml, and any way to change the time, the weather or the grip while it runs. Commands go over UDP,
and it gives no answer to them. Its web address only knows /INFO and /JSON|, so the rest comes from what it says about the session.
"""
import base64
import binascii
import math
import threading
import urllib.error
import zlib

from . import schema
from .files import BadRequest, ini_read
from .plain import Plain, wide
from .plain_files import EXTRA, WELCOME, PlainGame, is_plain, said
from .remote import Offline, _call

GREETING = "cfg/pitwall_welcome.txt"
CSP = "cfg/csp_extra_options.ini"
HIDDEN = "\t" * 32 + "$CSP0:"  # Custom Shaders Patch looks for its options after this, at the end of the welcome message
SKIES = [["3_clear", "Clear"], ["4_mid_clear", "Few clouds"], ["5_light_clouds", "Scattered clouds"], ["6_mid_clouds", "Broken clouds"],
         ["7_heavy_clouds", "Overcast"], ["2_light_fog", "Mist"], ["1_heavy_fog", "Fog"]]
NAMES = dict(zip((s for s, _ in SKIES), ("Clear", "FewClouds", "ScatteredClouds", "BrokenClouds", "OvercastClouds", "Mist", "Fog")))
ONLY_ASSETTOSERVER = ("PRACTICE.INFINITE",)


def is_original(root):
    """AC_SERVER says it for sure. Else its program is in the folder, without the file that AssettoServer always writes."""
    kind = said()
    if kind:
        return kind == "acserver"
    return is_plain(root) and not (root / EXTRA).is_file() and any((root / p).is_file() for p in ("acServer", "acServer.exe"))


def hide(text):
    return HIDDEN + base64.b64encode(zlib.compress(text.encode())).decode().rstrip("=")


def unhide(message):
    """(message, options) of a welcome message. None when there are no options in it that can be read."""
    seen, _, code = message.partition("$CSP0:")
    code = "".join(code.split())
    if not code:
        return None
    try:
        text = zlib.decompressobj().decompress(base64.b64decode(code + "=" * (-len(code) % 4)), 1_000_000).decode()
    except (binascii.Error, zlib.error, ValueError):
        return None
    return seen.rstrip(), text


class OriginalGame(PlainGame):
    NOTE = ""  # it gets nothing but sections and keys
    original = True

    def adopt(self):
        super().adopt()
        found = unhide(self.store.read(WELCOME))
        if found:
            options = "\n\n".join(t for t in (found[1].strip(), self.store.read(CSP).strip()) if t)
            self.store.write({WELCOME: found[0] + "\n", CSP: options + "\n"}, "Options of CSP taken out of the welcome message")

    def _greet(self, srv):
        """AssettoServer reads the options for Custom Shaders Patch from a file. Here they travel at the end of the welcome message."""
        text, options = self.store.read(WELCOME).strip(), self.store.read(CSP).strip()
        self.store._put(GREETING, text + (hide(options) if options else ""))
        srv["WELCOME_MESSAGE"] = GREETING if text or options else ""

    def _switch_on(self, out):
        pass  # the two UDP lines in server_cfg.ini are enough

    def schema(self):
        """Only what is in its own server_cfg.ini, and the skies that come with the game."""
        out = []
        for g in super().schema():
            fields = []
            for f in g["fields"]:
                ident = f"{f['section']}.{f['key']}"
                if f.get("file") not in (None, WELCOME) or ident in ONLY_ASSETTOSERVER:
                    continue
                if ident == "WEATHER_0.GRAPHICS":
                    f = {**f, "options": SKIES, "help": ""}
                elif ident == "SERVER.SUN_ANGLE":
                    f = {**f, "help": "The game itself only goes from 8:00 to 18:00."}
                elif ident == "DYNAMIC_TRACK.LAP_GAIN":
                    f = {**f, "min": 1, "help": ""}
                fields.append(f)
            if fields:
                out.append({**g, "fields": fields})
        return out

    def editable_files(self):
        return [f for f in super().editable_files() if f != GREETING]

    def begins(self):
        """What the running server started with, for what it does not say itself: (angle of the sun, grip in %)."""
        ini = ini_read(self.store.read("cfg/server_cfg.ini"))

        def number(section, key, other):
            try:
                n = float(ini.get(section, {}).get(key, ""))
                return n if math.isfinite(n) else other
            except ValueError:
                return other
        return number("SERVER", "SUN_ANGLE", 0), number("DYNAMIC_TRACK", "SESSION_START", 100)


class Original(Plain):
    stays = False  # it goes to the next session by itself

    def __init__(self, *args, **more):
        super().__init__(*args, **more)
        self.refused, self.complained = "", threading.Event()

    def cannot(self):
        return BadRequest("The original server of the game cannot do that.")

    def take(self, data):
        super().take(data)
        if data[0] == 0x3C:
            self.refused = data[2:2 + 4 * data[1]].decode("utf-32-le", "replace")
            self.complained.set()

    @staticmethod
    def _sky(name):
        base, _, kind = name.partition("_type=")
        if kind:  # a sky of Custom Shaders Patch: the plain name in front says nothing
            kind = kind.partition("_")[0]
            return next((x for (value, _), x in zip(schema.SKY[1:], schema.SKY_NAMES) if value.endswith(f"_type={kind}")), "None")
        return NAMES.get(base, "None")

    def _fetch(self):
        cars = _call(self.url + "/JSON|", timeout=3, loose=True)
        if not isinstance(cars, dict):
            raise Offline("no cars")
        try:
            info = _call(self.url + "/INFO", timeout=3, loose=True)
        except (Offline, urllib.error.HTTPError):
            info = None
        info, (sun, grip) = info if isinstance(info, dict) else {}, self.game.begins()
        s = self.race.session if self.linked else {}
        left = info.get("timeleft")
        if s.get("time") and "elapsed" in s:
            left = max(0, min(s["time"] * 60, s["time"] * 60 - s["elapsed"] // 1000))
        return {"players": {"Cars": cars.get("Cars")}, "name": info.get("name"), "timeleft": left, "timeofday": round(sun),
                "ambientTemperature": s.get("ambient"), "roadTemperature": s.get("road"), "currentWeatherId": self._sky(s.get("sky", "")),
                "grip": round(self.grip * 100, 1) if self.grip is not None and 0 < self.grip <= 1 else grip}

    def _do(self, d):
        if d.get("action") in ("weathertypes", "time", "cspweather", "rain", "grip"):
            raise self.cannot()
        return super()._do(d)

    def command(self, text):
        """It gives no answer, and only complains about some mistakes."""
        self.details()
        if not self.linked:
            raise BadRequest("The server does not talk to Pitwall yet. Restart it from here.")
        self.complained.clear()
        self.send(0xD1, wide("/" + " ".join(text.split()).lstrip("/")))
        return self.refused if self.complained.wait(.5) else ""
