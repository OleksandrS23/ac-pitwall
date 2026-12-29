"""The files of the normal AssettoServer. It reads one server_cfg.ini and one entry_list.ini, and knows no tracks and classes to change between.

So Pitwall keeps those the way it does for AssettoServer-AI-Race (presets/tracks, presets/classes, rotation.yml, current-preset), keeps what
used to be in server_cfg.ini as the base (cfg/pitwall_base.ini), and puts the two files of the server together at every start.
"""
import os
import re

from . import schema
from .files import BadRequest, ini_read, yaml_list_add, yaml_read, yaml_set
from .game import ONCE, Game
from .plain import track_map

SERVER, ENTRIES, EXTRA, WELCOME = "cfg/server_cfg.ini", "cfg/entry_list.ini", "cfg/extra_cfg.yml", "cfg/welcome.txt"
REFERENCE = "cfg/reference/extra_cfg.reference.yml"  # newer versions write all their settings there
BASE = "cfg/pitwall_base.ini"
UDP_PORT, RCON_PORT = 11000, 9700  # when the files have none yet
NOTE = "; Pitwall writes this file at every start. Change things in Pitwall, or in cfg/pitwall_base.ini.\n"
RACE = ("rotation.yml", "presets/tracks", "presets/classes", "cfg/plugin_bot_driver_cfg.yml", "cfg/plugin_server_tools_cfg.yml", "cfg/plugin_web_portal_cfg.yml")
# not in every version: only shown when the server knows them
NEWER = ("EnableGlobalDrs", "EnableUnlimitedP2P", "EnableSessionVote", "EnableKickPlayerVote", "VoteKickMinimumConnectedPlayers", "MinimumCSPVersion")


KINDS = ("assettoserver", "acserver", "ai-race")


def said():
    """The server that AC_SERVER names, or nothing."""
    kind = os.environ.get("AC_SERVER", "").strip().lower()
    if kind and kind not in KINDS:
        print(f"AC_SERVER={kind!r} is not known. Use {', '.join(KINDS)}.", flush=True)
    return kind if kind in KINDS else ""


def is_plain(root):
    """Not AssettoServer-AI-Race. AC_SERVER says it for sure; else anything only AssettoServer-AI-Race has decides."""
    if said():
        return said() != "ai-race"
    return (root / BASE).is_file() or (root / SERVER).is_file() and not any((root / p).exists() for p in RACE)


class PlainGame(Game):
    BASE = BASE
    NOTE = NOTE
    plain = True

    def __init__(self, store):
        super().__init__(store)
        self.adopt()

    def adopt(self):
        """The first time: what the server runs now becomes the base, the first track and the first class. Nothing is taken away."""
        if self.store.path(BASE).is_file() or not self.store.path(SERVER).is_file():
            return
        text = self.store.read(SERVER)
        srv = ini_read(text).get("SERVER", {})
        welcome = self.root / srv.get("WELCOME_MESSAGE", "")
        if not self.store.read(WELCOME) and welcome.is_file() and self.root in welcome.resolve().parents:
            self.store._put(WELCOME, welcome.read_text("utf-8", "replace"))
        track, cls = self.preset()
        if track not in self._folders("tracks") or cls not in self._folders("classes"):  # not the files of AssettoServer-AI-Race
            self._first(srv)
        self.store._put(BASE, text)  # last, so that a first time that was cut short begins again
        print("plain: the settings of the server are now the base of every race", flush=True)

    def _first(self, srv):
        path, config, cls = srv.get("TRACK", ""), srv.get("CONFIG_TRACK", ""), "main"
        folder = path.rpartition("/")[2]
        key = next((t["key"] for t in self.tracks() if (t["folder"], t["config"]) == (folder, config)), None)
        if not key:
            key = self._track_key(folder, config) or "track"
            if key in self._folders("tracks"):
                key += "-2"
            title = self.ui_field(self.root / "content/tracks" / folder / "ui" / config / "ui_track.json", "name") or folder
            self.store._put(f"presets/tracks/{key}/server_cfg.ini", f"[SERVER]\nTRACK={path}\nCONFIG_TRACK={config}\n\n[PRESET]\nTRACK_TITLE={title}\n")
        if cls not in self._folders("classes"):
            self.store._put(f"presets/classes/{cls}/entry_list.ini", self.store.read(ENTRIES))
            self.store._put(f"presets/classes/{cls}/server_cfg.ini", f"[SERVER]\nCARS={srv.get('CARS', '')}\n\n[PRESET]\nCLASS_TITLE=Main\n")
        self.store._put("rotation.yml", yaml_list_add(yaml_set(self.store.read("rotation.yml"), "Class", cls), "Tracks", key))
        self.store._put("current-preset", f"{key}+{cls}")

    # ------------------------------------------------------------ the start

    def compose(self, address):
        """Puts together the files the server reads. address: where it sends its packets, for UDP_PLUGIN_ADDRESS."""
        self.adopt()
        if not self.store.path(BASE).is_file():
            raise BadRequest("The server has no cfg/server_cfg.ini yet.")
        track, cls = self.preset()
        if cls in ONCE and self._class_line() != cls:  # the rules for one race were for the race before
            cls = self._class_line()
        titles = {t["key"]: t["title"] for t in self.tracks()}
        if track not in titles or cls not in ONCE and cls not in self._folders("classes"):
            raise BadRequest("The track or the class of the next start is no longer there. Pick another one on the Race page.")
        self.store._put("current-preset", f"{track}+{cls}")
        out = {}
        for _, file in self._layer_files():
            layer = ini_read(self.store.read(file))
            if self._has_weather(layer):
                out = {s: keys for s, keys in out.items() if not s.startswith("WEATHER_")}
            for s, keys in layer.items():
                if s.upper() != "PRESET":
                    out.setdefault(s.upper(), {}).update({k.upper(): v for k, v in keys.items()})
        srv, entries = out.setdefault("SERVER", {}), self.store.read(f"presets/classes/{cls}/entry_list.ini")
        srv["CARS"] = ";".join(dict.fromkeys(c["MODEL"] for n, c in ini_read(entries).items() if n.upper().startswith("CAR_") and c.get("MODEL")))
        srv["NAME"] = srv.get("NAME", "").replace("{track}", titles[track]).replace("{class}", self.one_class(self.origin(cls))["title"])
        self._greet(srv)
        srv["UDP_PLUGIN_LOCAL_PORT"], srv["UDP_PLUGIN_ADDRESS"] = str(self._port(srv)), address
        self._switch_on(out)
        self.store._put(ENTRIES, entries)
        self.store._put(SERVER, self.NOTE + "\n".join(f"[{s}]\n" + "".join(f"{k}={v}\n" for k, v in keys.items()) for s, keys in out.items()))

    def _greet(self, srv):
        if self.store.read(WELCOME).strip():
            srv["WELCOME_MESSAGE"] = WELCOME
        elif srv.get("WELCOME_MESSAGE") == WELCOME:
            srv["WELCOME_MESSAGE"] = ""

    def _switch_on(self, out):
        """What has to be on in extra_cfg.yml for Pitwall to reach the server."""
        extra = self.store.read(EXTRA)
        now = yaml_read(extra)
        if not isinstance(now.get("RconPort"), int) or not 0 < now["RconPort"] < 65536:
            extra = yaml_set(extra, "RconPort", RCON_PORT)
        need = ["EnableLegacyPluginInterface"] + ["EnableWeatherFx"] * any("_type=" in keys.get("GRAPHICS", "") for s, keys in out.items() if s.startswith("WEATHER_"))
        for key in need:
            if now.get(key) is not True:
                extra = yaml_set(extra, key, True)
        # without this the server does not start on a track it has no time zone for, which is most of the tracks people make
        if "MissingTrackParams" in extra:
            extra = re.sub(r"(?m)^([ \t]+MissingTrackParams:[ \t]*)\w+", r"\1true", extra)
        elif "IgnoreConfigurationErrors" not in extra:
            extra = "IgnoreConfigurationErrors:\n  MissingTrackParams: true\n" + extra.removeprefix("\ufeff")
        self.store._put(EXTRA, extra)

    @staticmethod
    def _port(srv):
        v = srv.get("UDP_PLUGIN_LOCAL_PORT", "")
        return int(v) if v.isdigit() and 0 < int(v) < 65536 else UDP_PORT

    def _running(self):
        return ini_read(self.store.read(SERVER)).get("SERVER", {})

    def plugin_port(self):
        return self._port(self._running())

    def plugin_address(self):
        return self._running().get("UDP_PLUGIN_ADDRESS", "")

    def rcon_port(self):
        port = yaml_read(self.store.read(EXTRA)).get("RconPort")
        return port if isinstance(port, int) and 0 < port < 65536 else RCON_PORT

    def after_race(self):
        """Seconds that the others have to finish after the winner, and that the results stay."""
        number = lambda key, other: int(v) if (v := self._running().get(key, "")).isdigit() and int(v) else other  # noqa: E731
        return number("RACE_OVER_TIME", 180), number("RESULT_SCREEN_TIME", 10)

    def goes_on(self):
        return self._running().get("LOOP_MODE", "1") != "0"

    def next_class(self, cls):
        self.store._put("rotation.yml", yaml_set(self.store.read("rotation.yml"), "Class", cls))

    # ------------------------------------------------------------ what the page shows

    def track_map(self, key):
        t = next((t for t in self.tracks() if t["key"] == key), None)
        if not t:
            return {"available": False}
        names = ini_read(self._ui(self.root / "content/tracks" / t["folder"] / t["config"] / "data/sections.ini"))
        return {**track_map(self.root, t["folder"], t["config"], [s for n, s in names.items() if n.upper().startswith("SECTION")]), "track": key}

    def schema(self):
        """Without the settings of the plugins of AssettoServer-AI-Race, and with the defaults of the version that runs."""
        reference, own = yaml_read(self._ui(self.root / REFERENCE)), yaml_read(self.store.read(EXTRA))
        out = []
        for g in schema.SERVER:
            fields = []
            for f in g["fields"]:
                if f["section"] in (schema.TOOLS, schema.PORTAL) or f["key"] in NEWER and f["section"] == schema.EXTRA and f["key"] not in reference and f["key"] not in own:
                    continue
                if f["key"] == "MAX_CLIENTS":
                    f = {**f, "help": "Should not be more than the pit boxes of the track."}
                known = reference.get(f["key"]) if f["section"] == schema.EXTRA else None
                fields.append({**f, "default": known} if known is not None and type(known) is type(f["default"]) else f)
            out.append({**g, "fields": fields})
        return out

    def editable_files(self):
        """The two files that are written at every start are left out: a change in them would not last."""
        return [f for f in super().editable_files() if f not in (SERVER, ENTRIES)]
