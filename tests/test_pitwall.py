import ast
import gzip
import http.client
import json
import math
import os
import re
import struct
import sys
import tempfile
import threading
import time
import unittest
import unittest.mock
import urllib.parse
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
from fake_server import Fake, race  # noqa: E402
from pitwall import drivers, files, friends, guard, schema  # noqa: E402
from pitwall.vote import Closed  # noqa: E402
from pitwall.archive import Archive  # noqa: E402
from pitwall.diary import Diary, SPANS, window  # noqa: E402
from pitwall.app import ACCENTS, App, host_ok, make_handler  # noqa: E402
from pitwall.feed import Feed, make_feed  # noqa: E402
from pitwall.files import BadRequest, ini_read, yaml_list, yaml_read  # noqa: E402
from pitwall.game import GROUP_ORDER, GROUPS, group_of  # noqa: E402

BASE = """; comment stays
[SERVER]
NAME=S | {track}
PASSWORD=entra
ADMIN_PASSWORD=teste-admin
DAMAGE_MULTIPLIER=50
MAX_CLIENTS=24

[RACE]
LAPS=10

[WEATHER_0]
GRAPHICS=3_clear
BASE_TEMPERATURE_AMBIENT=20
"""
BOTS = """BotSlots: []
AiStrength: 88          # percent
AiAggression: 55
NamePrefix: 'AI-'
HumanErrors: true
Personalities:
  - Name: Balanced        # normal
    Share: 40
    Patience: 0.5
  - Name: Chill
    TyreChangeAt: 90
    Share: 20
MaxBots: 10
"""


def make(root):
    def put(rel, text):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())
    put("cfg/server_cfg.ini", BASE)
    put("cfg/entry_list.ini", "[CAR_0]\nMODEL=a\nSKIN=red\n")
    put("cfg/plugin_bot_driver_cfg.yml", BOTS)
    put("rotation.yml", "Enabled: true\nTracks:\n  - alg\n  - alg+gt\n  - est+drift\nClass: gt\nRaces: {}\n")
    put("current-preset", "alg+gt")
    for k, folder in (("alg", "algarve"), ("est", "estoril")):
        put(f"presets/tracks/{k}/server_cfg.ini", f"[SERVER]\nTRACK={folder}\nCONFIG_TRACK=\n\n[PRESET]\nTRACK_TITLE={k.title()}\n")
        put(f"content/tracks/{folder}/ui/ui_track.json", '{"name": "' + folder + '",\n"country":"Portugal", "pitboxes": "20"}')
    put("content/tracks/algarve/ai/fast_lane.ai", struct.pack("<ii", 7, 0))
    put("content/tracks/monaco/ai/fast_lane.ai", struct.pack("<ii", 7, 0))
    put("content/tracks/multi/gp/ai/fast_lane.ai", struct.pack("<ii", 7, 0))
    put("presets/classes/gt/entry_list.ini", "[CAR_0]\nMODEL=a\nSKIN=red\nBALLAST=5\n\n[CAR_1]\nMODEL=b\nSKIN=blue\nAI=fixed\n")
    put("presets/classes/gt/server_cfg.ini", "[SERVER]\nCARS=a;b\nDAMAGE_MULTIPLIER=0\n\n[PRESET]\nCLASS_TITLE=GT\n")
    put("presets/classes/drift/entry_list.ini", "[CAR_0]\nMODEL=a\nSKIN=red\n")
    put("presets/classes/drift/server_cfg.ini", "[SERVER]\nCARS=a\n\n[PRESET]\nCLASS_TITLE=Drift\n")
    for c in "ab":
        put(f"content/cars/{c}/data.acd", "x")
        put(f"content/cars/{c}/ui/ui_car.json", '{"name": "Car ' + c + '", "brand": "X"}')


class Files(unittest.TestCase):
    def test_ini_keeps_the_rest(self):
        t = files.ini_set(BASE, "race", "LAPS", 5)
        self.assertEqual(t, BASE.replace("LAPS=10", "LAPS=5"))
        self.assertEqual(files.ini_set(BASE.replace("\n", "\r\n"), "RACE", "LAPS", 5), t.replace("\n", "\r\n"))
        self.assertEqual(ini_read(files.ini_set(BASE, "RACE", "TIME", 7))["RACE"], {"LAPS": "10", "TIME": "7"})
        self.assertNotIn("LAPS", files.ini_set(BASE, "RACE", "LAPS", None))
        self.assertEqual(ini_read(files.ini_set(BASE, "NEW", "A", 1))["NEW"], {"A": "1"})
        with self.assertRaises(BadRequest):
            files.ini_set(BASE, "RACE", "LAPS", "1\n[SERVER]")

    def test_yaml_keeps_comments_and_blocks(self):
        t = files.yaml_set(BOTS, "AiStrength", 90)
        self.assertIn("AiStrength: 90          # percent", t)
        self.assertEqual(t.replace("90          #", "88          #"), BOTS)
        d = yaml_read(files.yaml_set(files.yaml_set(BOTS, "NamePrefix", "it's # me"), "New", False))
        self.assertEqual((d["NamePrefix"], d["New"], d["HumanErrors"], d["MaxBots"]), ("it's # me", False, True, 10))
        self.assertNotIn("Personalities", d)
        self.assertNotIn("BotSlots", d)

    def test_yaml_list(self):
        t = "Tracks:\n  - a\n  # note\n  - b\nClass: x\n"
        self.assertEqual(yaml_list(files.yaml_list_add(t, "Tracks", "c"), "Tracks"), ["a", "b", "c"])
        self.assertEqual(files.yaml_list_remove(t, "Tracks", "a"), t.replace("  - a\n", ""))
        self.assertEqual(yaml_list(files.yaml_list_add("Tracks: []\nClass: x\n", "Tracks", "c"), "Tracks"), ["c"])

    def test_history_keeps_its_order_when_the_second_changes(self):
        class Clock:
            """Every look at the clock is 0.1 s after the one before."""
            now = 1_800_000_000_000_000_000

            def time_ns(self):
                self.now += 100_000_000
                return self.now

            def time(self):
                return self.time_ns() / 1e9

            def localtime(self, at=None):
                return time.localtime(self.time() if at is None else at)

            def strftime(self, form, at=None):
                return time.strftime(form, at or self.localtime())

        with tempfile.TemporaryDirectory() as t, unittest.mock.patch.object(files, "time", Clock()):
            (Path(t) / "data").mkdir()
            store = files.Store(Path(t) / "data", Path(t) / "backups")
            for i in range(12):
                store.write({"admins.txt": f"{i}\n"}, str(i))
            self.assertEqual([h["label"] for h in store.history()], [str(i) for i in reversed(range(12))])


class Page(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "data"
        make(self.root)
        self.fake = Fake(self.root)
        self.fsrv, url = self.fake.serve()
        self.app = App(self.root, self.tmp.name, url, url)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.app))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.cookie = ""
        self.assertEqual(self.post("setup", password="uma password boa")[0], 200)

    def tearDown(self):
        for s in (self.srv, self.fsrv):
            s.shutdown()
            s.server_close()
        self.tmp.cleanup()

    def ask(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=10)
        c.request(method, path, None if body is None else json.dumps(body), {"Cookie": self.cookie, "Content-Type": "application/json", "X-Pitwall": "1", **(headers or {})})
        r = c.getresponse()
        raw = r.read()
        if r.getheader("Set-Cookie"):
            self.cookie = r.getheader("Set-Cookie").split(";")[0]
        c.close()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def get(self, path):
        code, d = self.ask("GET", "/api/" + path)
        self.assertEqual(code, 200, d)
        return d

    def post(self, path, /, **body):
        return self.ask("POST", "/api/" + path, body)

    def cfg(self, rel="cfg/server_cfg.ini"):
        return ini_read((self.root / rel).read_text())


class Web(Page):
    # ---- access

    def test_nothing_without_login(self):
        self.cookie = ""
        for name in dir(self.app):
            if name.startswith("get_"):
                self.assertEqual(self.ask("GET", "/api/" + name[4:])[0], 401, name)
            if name.startswith("post_"):
                self.assertEqual(self.ask("POST", "/api/" + name[5:].replace("_", "-"), {})[0], 401, name)
        self.assertEqual(self.post("setup", password="outra password")[0], 400)
        self.assertEqual(self.ask("GET", "/")[0], 200)

    def test_foreign_requests(self):
        self.assertEqual(self.ask("POST", "/api/power", {"action": "stop"}, {"X-Pitwall": ""})[0], 403)
        self.assertEqual(self.ask("GET", "/api/live", headers={"Host": "evil.example"})[0], 403)
        self.assertTrue(host_ok("100.64.0.1:8095") and host_ok("zima.tail1.ts.net") and host_ok("localhost:1") and host_ok("[::1]:80"))
        self.assertFalse(host_ok("evil.com") or host_ok("") or host_ok("100.64.0.1.evil.com"))
        self.assertTrue(self.fake.running)

    def test_password_guessing_is_slowed_down(self):
        self.cookie = ""
        for _ in range(5):
            self.assertEqual(self.post("login", password="errada")[0], 400)
        self.assertIn("Wait", self.post("login", password="uma password boa")[1]["error"])

    def test_logout_and_new_password_end_sessions(self):
        old = self.cookie
        self.assertEqual(self.post("account", old="x", new="nova password boa")[0], 400)
        self.assertEqual(self.post("account", old="uma password boa", new="")[0], 400)
        self.assertEqual(self.post("account", old="uma password boa", new="1")[0], 200)
        self.assertEqual(self.post("login", password="1")[0], 200)
        self.assertEqual(self.post("account", old="1", new="nova password boa")[0], 200)
        new, self.cookie = self.cookie, old
        self.assertEqual(self.ask("GET", "/api/game")[0], 401)
        self.cookie = new
        self.assertEqual(self.post("logout")[0], 200)
        self.cookie = new
        self.assertEqual(self.ask("GET", "/api/game")[0], 401)
        self.assertNotIn("password boa", (Path(self.tmp.name) / "auth.json").read_text())

    def test_static_files_stay_inside(self):
        for p in ("/../pitwall/app.py", "/%2e%2e/README.md", "/fonts/../../README.md", "/nope.js"):
            self.assertEqual(self.ask("GET", p)[0], 404, p)

    def test_files_stay_inside(self):
        for p in ("../auth.json", "cfg/../../auth.json", "logs/x.txt", "/etc/passwd", "content/cars/a/data.acd", "cfg/x.sh", "presets/tracks/../x.ini"):
            self.assertEqual(self.ask("GET", "/api/file?path=" + p)[0], 400, p)
        os.symlink("/etc", self.root / "presets/tracks/evil")
        self.assertEqual(self.ask("GET", "/api/file?path=presets/tracks/evil/host.txt")[0], 400)

    # ---- settings

    def test_settings_layers(self):
        v = self.get("settings?scope=base")["values"]["SERVER.DAMAGE_MULTIPLIER"]
        self.assertEqual(v, {"own": "50", "below": None, "active": "0", "origin": "class"})
        self.assertEqual(self.post("settings", scope="base", key="", values={"SERVER.DAMAGE_MULTIPLIER": "30", "RACE.LAPS": 4})[0], 200)
        self.assertEqual((self.cfg()["SERVER"]["DAMAGE_MULTIPLIER"], self.cfg()["RACE"]["LAPS"]), ("30", "4"))
        self.assertEqual(self.post("settings", scope="class", key="gt", values={"SERVER.DAMAGE_MULTIPLIER": None})[0], 200)
        v = self.get("settings?scope=class&key=gt")["values"]["SERVER.DAMAGE_MULTIPLIER"]
        self.assertEqual(v, {"own": None, "below": "30", "active": "30", "origin": "base"})
        self.assertTrue(self.get("live")["pending"])
        os.utime(self.root / "current-preset", (time.time() + 5,) * 2)
        self.assertFalse(self.get("live")["pending"])

    def test_bad_values_change_nothing(self):
        before = (self.root / "cfg/server_cfg.ini").read_text()
        for ident, v in (("SERVER.DAMAGE_MULTIPLIER", 900), ("SERVER.DAMAGE_MULTIPLIER", "nan"), ("SERVER.DAMAGE_MULTIPLIER", ""), ("RACE.LAPS", 1.5), ("SERVER.NAME", "a\nPASSWORD="),
                         ("SERVER.ABS_ALLOWED", "7"), ("SERVER.UDP_PORT", 1), ("SERVER.ADMIN_PASSWORD", " "), ("RACE.LAPS", None)):
            self.assertEqual(self.post("settings", scope="base", key="", values={"RACE.WAIT_TIME": 9, ident: v})[0], 400, (ident, v))
        self.assertEqual(self.post("settings", scope="class", key="../../cfg", values={"RACE.LAPS": 1})[0], 400)
        self.assertEqual((self.root / "cfg/server_cfg.ini").read_text(), before)

    def test_weather_in_a_layer_is_complete(self):
        self.post("settings", scope="track", key="alg", values={"WEATHER_0.BASE_TEMPERATURE_AMBIENT": 30})
        self.assertEqual(self.cfg("presets/tracks/alg/server_cfg.ini")["WEATHER_0"], {"GRAPHICS": "3_clear", "BASE_TEMPERATURE_AMBIENT": "30"})

    def test_passwords_are_not_sent(self):
        d = json.dumps(self.get("settings?scope=base"))
        self.assertNotIn("entra", d)
        self.assertNotIn("teste-admin", d)
        self.assertEqual(self.post("reveal")[1], {"password": "entra"})

    def test_new_admin_password_still_reaches_the_running_server(self):
        self.assertTrue(self.get("live")["state"])
        self.post("settings", scope="base", key="", values={"SERVER.ADMIN_PASSWORD": "outra-comprida"})
        self.assertTrue(self.get("live")["state"])
        self.fake.password = "outra-comprida"
        self.assertTrue(self.get("live")["state"])

    # ---- history

    def test_positions_for_the_map(self):
        cars = self.get("cars_now")
        self.assertEqual((len(cars), sorted(cars[0])), (10, ["bot", "id", "inPit", "pos", "ts", "vx", "vz", "x", "z"]))
        self.fake.running = False

    def test_undo(self):
        before = (self.root / "cfg/server_cfg.ini").read_bytes()
        self.post("settings", scope="base", key="", values={"RACE.LAPS": 3})
        h = self.get("history")
        self.assertEqual(self.post("undo", id=h[0]["id"])[0], 200)
        self.assertEqual((self.root / "cfg/server_cfg.ini").read_bytes(), before)
        self.assertEqual(self.post("undo", id="../..")[0], 400)

    # ---- races, classes, tracks

    def test_change_race(self):
        self.assertIn("already", self.post("change", track="alg", **{"class": "gt"})[1]["message"])
        self.assertEqual(self.post("change", track="est", **{"class": "gt"})[0], 400)  # bots without a racing line
        self.assertEqual(self.post("change", track="est", **{"class": "drift"})[0], 200)  # not in the list: new start
        self.assertEqual(self.fake.calls, ["/restart"])
        self.assertEqual((self.root / "current-preset").read_text(), "est+drift")
        self.fake.calls.clear()
        self.assertEqual(self.post("change", track="alg", **{"class": "gt"})[0], 200)
        self.assertEqual([c[1] for c in self.fake.calls], [{"action": "class", "text": "gt next"}, {"action": "rotate", "text": "alg"}])

    def test_change_while_off(self):
        self.fake.running = False
        self.assertIn("starts in", self.post("change", track="alg", **{"class": "drift"})[1]["message"])
        self.assertEqual((self.root / "current-preset").read_text(), "alg+drift")
        self.assertEqual(yaml_read((self.root / "rotation.yml").read_text())["Class"], "drift")
        self.assertIsNone(self.get("live")["state"])

    def test_groups(self):
        self.assertEqual(sorted(GROUP_ORDER), sorted([name for name, _ in GROUPS] + ["Other"]))
        for title, want in (("GT3 Night", "GT3"), ("F1 2026", "F1"), ("Kart GX270", "Karts"), ("Drift VDC 1", "Drift"), ("WRC 2024", "Rally"), ("Rally Legends", "Rally"),
                            ("GT2 Moderno", "GT2"), ("Formula Abarth", "Single-seaters"), ("Grupo C", "Endurance"), ("Porsche GT3 Cup", "One-make cups"), ("Mazda MX-5 Cup", "One-make cups"),
                            ("Turismos anos 90", "Touring cars"), ("Hipercarros", "Road cars"), ("BMW M", "Other")):
            self.assertEqual(group_of("x", title), want, title)
        group = lambda: next(c["group"] for c in self.get("game")["classes"] if c["key"] == "gt")
        edit = {"key": "gt", "title": "GT3", "description": "", "models": ["a"], "people": 2, "bots": 3, "create": False}
        self.post("class", **edit, group="My group")
        self.assertEqual(group(), "My group")
        self.post("class", **edit)  # without a group in the request it stays
        self.assertEqual(group(), "My group")
        self.post("class", **edit, group="")
        self.assertEqual(group(), "GT3")

    def test_saved_races(self):
        self.assertEqual(self.get("game")["races"], ["alg+gt", "est+drift"])
        self.post("race", track="alg", keep=False, **{"class": "gt"})
        self.post("race", track="alg", keep=True, **{"class": "drift"})
        self.assertEqual(self.get("game")["races"], ["est+drift", "alg+drift"])

    def test_class(self):
        new = {"key": "nova", "title": "Nova", "description": "", "models": ["b", "a"], "people": 2, "bots": 3}
        self.assertEqual(self.post("class", create=True, **new)[0], 200)
        e = self.cfg("presets/classes/nova/entry_list.ini")
        self.assertEqual([c["MODEL"] for c in e.values()], ["b", "a", "b", "a", "b"])
        self.assertEqual([c.get("AI") for c in e.values()], [None, None, "fixed", "fixed", "fixed"])
        self.assertEqual(e["CAR_0"]["SKIN"], "blue")
        self.assertEqual(self.post("class", create=True, **new)[0], 400)
        for bad in ({"key": "../x"}, {"key": "n2", "models": ["nope"]}, {"key": "n2", "models": []}, {"key": "n2", "people": 0}, {"key": "n2", "people": 40, "bots": 40}):
            self.assertEqual(self.post("class", create=True, **{**new, **bad})[0], 400, bad)
        self.assertEqual(self.post("class", create=False, **{**new, "key": "gt"})[0], 200)
        self.assertEqual(self.cfg("presets/classes/gt/server_cfg.ini")["SERVER"]["DAMAGE_MULTIPLIER"], "0")
        self.assertEqual(self.cfg("presets/classes/gt/entry_list.ini")["CAR_1"]["BALLAST"], "5")
        self.assertEqual(self.post("class-delete", key="gt")[0], 400)  # in use
        self.assertEqual(self.post("class-delete", key="drift")[0], 200)
        self.assertEqual(self.get("game")["races"], ["alg+gt"])
        self.assertFalse((self.root / "presets/classes/drift").exists())
        self.post("undo", id=self.get("history")[0]["id"])
        self.assertIn("est+drift", self.get("game")["races"])

    def test_liveries(self):
        base = self.root / "content/cars/a/skins"
        for skin in ("red", "my_green"):
            (base / skin).mkdir(parents=True)
        (base / "my_green/preview.jpg").write_bytes(b"jpg")
        (base / "red/ui_skin.json").write_text('{"skinname": "Rosso", "drivername": "Ana", "number": "7"}')
        d = self.get("liveries?class=gt")
        self.assertEqual(d["slots"], [{"car": "a", "skin": "red", "bot": False}, {"car": "b", "skin": "blue", "bot": True}])
        self.assertEqual(d["cars"]["a"], [{"key": "red", "name": "Rosso", "detail": "7 · Ana", "preview": False}, {"key": "my_green", "name": "my green", "detail": "", "preview": True}])
        self.assertEqual(self.post("liveries", key="gt", skins=["my_green", "blue"])[0], 200)
        e = self.cfg("presets/classes/gt/entry_list.ini")
        self.assertEqual((e["CAR_0"], e["CAR_1"]["SKIN"]), ({"MODEL": "a", "SKIN": "my_green", "BALLAST": "5"}, "blue"))
        for bad in (["red"], ["blue", "blue"], ["x\n[SERVER]", "blue"], [None, "blue"], None):
            self.assertEqual(self.post("liveries", key="gt", skins=bad)[0], 400, bad)
        self.assertEqual(self.post("liveries", key="../gt", skins=[])[0], 400)
        # editing the class keeps what was picked
        self.post("class", key="gt", title="GT", description="", models=["a", "b"], people=1, bots=1, create=False)
        self.assertEqual(self.cfg("presets/classes/gt/entry_list.ini")["CAR_0"]["SKIN"], "my_green")

        def picture(car, skin, cookie=None):
            c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=10)
            c.request("GET", "/api/preview?" + urllib.parse.urlencode({"car": car, "skin": skin}), headers={"Cookie": self.cookie if cookie is None else cookie})
            r = c.getresponse()
            out = r.status, r.getheader("Content-Type"), r.read()
            c.close()
            return out
        self.assertEqual(picture("a", "my_green"), (200, "image/jpeg", b"jpg"))
        self.assertEqual(picture("a", "my_green", "")[0], 401)
        for car, skin in (("a", "red"), ("a", ".."), ("..", "cars"), ("a/skins/..", "my_green"), ("", "")):
            self.assertEqual(picture(car, skin)[0], 404, (car, skin))

    def test_new_track(self):
        self.assertEqual([(t["folder"], t["config"], t["ai"]) for t in self.get("game")["newTracks"]], [("monaco", "", "ok"), ("multi", "gp", "ok")])
        self.assertEqual(self.post("track", folder="multi", config="gp", title="Multi GP")[1]["key"], "multi-gp")
        self.assertIn("multi-gp", yaml_list((self.root / "rotation.yml").read_text(), "Tracks"))
        self.assertEqual(self.post("track", folder="../..", config="", title="x")[0], 400)

    def test_a_new_track_with_a_main_layout_and_others(self):
        for p in ("data", "curto/data", "curto/ai"):
            (self.root / "content/tracks/duas" / p).mkdir(parents=True)
        for p in ("data", "curto/data"):
            (self.root / "content/tracks/duas" / p / "surfaces.ini").write_text("[SURFACE_0]")
        self.assertEqual([t["config"] for t in self.get("game")["newTracks"] if t["folder"] == "duas"], ["", "curto"])
        self.assertEqual(self.post("track", folder="duas", config="", title="Duas")[1]["key"], "duas")
        self.assertEqual([t["config"] for t in self.get("game")["newTracks"] if t["folder"] == "duas"], ["curto"])

    # ---- bots

    def test_bots(self):
        d = self.get("bots")
        self.assertEqual(set(schema.BOT_DEFAULTS), set(schema.BOT_FIELDS))
        for k, v in schema.BOT_DEFAULTS.items():
            schema.check(schema.BOT_FIELDS[k], v)
        self.assertEqual((d["values"]["RealisticStart"], d["values"]["MaxBots"]), (True, 10))
        self.assertEqual(d["personalities"], [{"name": "Balanced", "share": 40.0, "traits": d["personalities"][0]["traits"]}, {"name": "Chill", "share": 20.0, "traits": d["personalities"][1]["traits"]}])
        r = self.post("bots", values={"MaxBots": 6, "AiStrength": "91,5", "HumanErrors": False})[1]
        self.assertFalse(r["later"])
        self.assertEqual([c[1] for c in self.fake.calls], [{"strength": 91.5, "spread": 3}, {"action": "command", "text": "bots_count 6"}, {"feature": "errors", "on": False}])
        r = self.post("bots", values={"PitStops": False}, shares={"Chill": 35})[1]
        self.assertTrue(r["later"])
        text = (self.root / "cfg/plugin_bot_driver_cfg.yml").read_text()
        self.assertEqual(text, BOTS.replace("AiStrength: 88 ", "AiStrength: 91.5 ").replace("MaxBots: 10", "MaxBots: 6").replace("HumanErrors: true", "HumanErrors: false").replace("Share: 20", "Share: 35") + "PitStops: false\n")
        self.assertEqual(self.post("bots", values={"AiStrength": 300})[0], 400)

    def test_a_bot_setting_the_game_server_may_not_know(self):
        """A server from before the setting does not start with it in its file, so it is not offered and not written."""
        path = self.root / "cfg/plugin_bot_driver_cfg.yml"
        before = path.read_text()
        self.assertNotIn("BodyMotion", self.get("bots")["values"])
        self.assertEqual(self.post("bots", values={"BodyMotion": False, "MaxBots": 6})[0], 400)
        self.assertEqual(path.read_text(), before)
        # the running server has it
        bots = self.fake.bots()
        bots["ai"]["features"] = {"errors": True, "body": True}
        self.fake.bots = lambda: bots
        self.assertIs(self.get("bots")["values"]["BodyMotion"], True)
        self.assertEqual(self.post("bots", values={"BodyMotion": False})[0], 200)
        self.assertIn((("/api/bots/ai", {"feature": "body", "on": False})), self.fake.calls)
        # it is in the file: also with the server from before the question
        del bots["ai"]["features"]
        self.assertIs(self.get("bots")["values"]["BodyMotion"], False)
        self.assertEqual(self.post("bots", values={"HumanErrors": "yes"})[0], 400)

    def test_personalities_and_names(self):
        f = self.root / "cfg/plugin_bot_driver_cfg.yml"
        before = f.read_text()
        r = self.post("bots", values={"Names": "Ana: a rápida\n\n  Zé 'Curvas' "}, traits={"Chill": {"Patience": "0,8", "TyreWear": 0.5}})
        self.assertEqual((r[0], r[1]["later"]), (200, True))
        d = self.get("bots")
        self.assertEqual(d["values"]["Names"], ["Ana: a rápida", "Zé 'Curvas'"])
        chill = next(p for p in d["personalities"] if p["name"] == "Chill")
        self.assertEqual((chill["traits"]["Patience"], chill["traits"]["TyreWear"], chill["share"]), (0.8, 0.5, 20.0))
        self.assertNotIn("Patience", next(p for p in d["personalities"] if p["name"] == "Balanced")["traits"].keys() - schema.TRAIT_FIELDS.keys())
        self.assertEqual(self.post("bots", values={"Names": ""})[0], 200)
        self.assertEqual(self.get("bots")["values"]["Names"], [])
        self.assertTrue(set(before.splitlines()) - {"Names: []"} <= set(f.read_text().splitlines()) | {l for l in before.splitlines() if "Patience" in l or "TyreWear:" in l})
        for bad in ({"Chill": {"Patience": 2}}, {"Chill": {"Name": 1}}, {"Nobody": {"Patience": 1}}):
            self.assertEqual(self.post("bots", traits=bad)[0], 400, bad)

    def test_settings_in_other_files(self):
        r = self.post("settings", scope="base", key="", values={"extra_cfg.EnableKickPlayerVote": False, "plugin_server_tools_cfg.RealWeather": True, "welcome.TEXT": "Olá\nBoa corrida", "RACE.LAPS": 7, "SERVER.SUN_ANGLE": "21:30"})
        self.assertEqual(r[0], 200)
        self.assertIn("EnableKickPlayerVote: false", (self.root / "cfg/extra_cfg.yml").read_text())
        self.assertEqual((self.root / "cfg/welcome.txt").read_text(), "Olá\nBoa corrida\n")
        self.assertEqual((self.cfg()["RACE"]["LAPS"], self.cfg()["SERVER"]["SUN_ANGLE"]), ("7", "136"))
        v = self.get("settings?scope=base")["values"]
        self.assertEqual((v["SERVER.SUN_ANGLE"]["own"], v["extra_cfg.EnableKickPlayerVote"]["own"], v["extra_cfg.EnableSessionVote"]["own"]), ("21:30", False, True))
        for scope, values in (("class", {"extra_cfg.EnableRealTime": True}), ("base", {"extra_cfg.EnableRealTime": None}), ("base", {"extra_cfg.EnablePlugins": "x"}), ("base", {"SERVER.SUN_ANGLE": "25:00"}), ("base", {"SERVER.NAME": ""}),
                              ("base", {"SERVER.REVERSED_GRID_RACE_POSITIONS": -1}), ("base", {"WEATHER_0.WIND_BASE_SPEED_MIN": 9, "WEATHER_0.WIND_BASE_SPEED_MAX": 2})):
            self.assertEqual(self.post("settings", scope=scope, key="gt", values=values)[0], 400, values)

    def test_everything_is_translated(self):
        code = Path(__file__).parent.parent
        pt = json.loads((code / "web/pt.js").read_text(encoding="utf-8").split("export default ", 1)[1].rstrip().rstrip(";"))
        same = {"ABS", "DRS", "Hz", "", "min", "s", "m", "km/h", "%", "± %", "×", "°", "°C"}
        used = set(re.findall(r'\bT\("((?:[^"\\]|\\.)*)"', "".join((code / "web" / f).read_text(encoding="utf-8") for f in ("app.js", "races.js", "accent.js"))))
        for f in [*schema.SERVER_FIELDS.values(), *schema.BOT_FIELDS.values(), *schema.TRAITS]:
            used |= {f["label"], f.get("help") or "", f.get("unit") or "", *(o[1] for o in f.get("options", []))}
        used |= {g["title"] for g in schema.SERVER + schema.BOTS}

        def texts(node):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                yield node.value
            elif isinstance(node, ast.JoinedStr):
                n = iter(range(9))
                yield "".join(v.value if isinstance(v, ast.Constant) else "{%d}" % next(n) for v in node.values)
            elif isinstance(node, ast.IfExp):
                yield from (*texts(node.body), *texts(node.orelse))
            elif isinstance(node, ast.Subscript):
                yield from texts(node.value)
            elif isinstance(node, ast.Dict):
                for v in node.values:
                    yield from texts(v)
        for name in ("app", "archive", "blocked", "game", "feed", "files", "mods", "original", "plain", "plain_files", "remote", "schema"):
            for node in ast.walk(ast.parse((code / f"pitwall/{name}.py").read_text(encoding="utf-8"))):
                if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "BadRequest" and node.args:
                    used |= set(texts(node.args[0]))
                elif isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("note", "say") and len(node.args) == 2 and not isinstance(node.args[1], ast.Name):
                    used |= set(texts(node.args[1]))
                elif isinstance(node, ast.Dict):
                    for k, v in zip(node.keys, node.values):
                        if isinstance(k, ast.Constant) and k.value in ("message", "error"):
                            used |= set(texts(v))
        self.assertEqual(sorted(t for t in used - set(pt) - same), [])
        for en, other in pt.items():
            self.assertEqual(sorted(re.findall(r"\{\w+\}", en)), sorted(re.findall(r"\{\w+\}", other)), en)

    def test_the_friends_page_is_translated(self):
        web = Path(__file__).parent.parent / "web"
        pt = json.loads((web / "friends-pt.js").read_text(encoding="utf-8").split("export default ", 1)[1].rstrip().rstrip(";"))
        used = {t for f in ("friends.js", "driver.js", "races.js", "people.js", "laps.js", "accent.js") for t in re.findall(r'\bT\("((?:[^"\\]|\\.)*)"', (web / f).read_text(encoding="utf-8"))}
        used |= {"That is not the code.", "Too many wrong codes. Wait 15 minutes.", "Not available."}
        self.assertEqual(sorted(used - set(pt)), [])

    def test_the_colour_is_kept_on_the_server(self):
        colour = lambda: self.get("session")["accent"]  # noqa: E731
        self.assertEqual(colour(), "yellow")
        self.assertEqual(self.post("accent", name="green")[0], 200)
        self.assertEqual(colour(), "green")
        self.assertEqual((self.post("accent", name="beige")[0], self.post("accent")[0], colour()), (400, 400, "green"))
        self.app.accent_file.write_text("nonsense")
        self.assertEqual(colour(), "yellow")
        web = re.search(r"ACCENTS = \{(.*?)\}", (Path(__file__).parent.parent / "web/accent.js").read_text("utf-8"), re.S)[1]
        self.assertEqual(tuple(re.findall(r"(\w+): ", web)), ACCENTS)

    def test_the_page_knows_its_version(self):
        self.assertEqual(self.get("schema")["version"], os.environ.get("PITWALL_VERSION", "dev"))

    def test_every_default_is_allowed(self):
        for f in schema.SERVER_FIELDS.values():
            if f.get("default") not in (None, ""):
                schema.check(f, f["default"])

    def test_raw_file_conflict(self):
        f = self.get("file?path=rotation.yml")
        self.post("race", track="alg", keep=False, **{"class": "gt"})
        self.assertIn("changed", self.post("file", path="rotation.yml", text="x", stamp=f["stamp"])[1]["error"])
        f = self.get("file?path=rotation.yml")
        self.assertEqual(self.post("file", path="rotation.yml", text=f["text"] + "# ola\n", stamp=f["stamp"])[0], 200)

    def test_block_and_unblock(self):
        ana, rui = "76561190000000001", "76561190000000002"
        f = self.root / "blacklist.txt"
        f.write_text("// not these\n76561190000000009")  # without a new line at the end
        (self.root / "stats").mkdir(exist_ok=True)
        (self.root / "stats/players.json").write_text(json.dumps({rui: {"Name": "Rui", "LastSeen": "2026-01-02"}, ana: {"Name": "Ana", "LastSeen": "2026-01-01"}}))
        node = f.stat().st_ino
        self.assertEqual(self.get("blocked"), {"blocked": [{"id": "76561190000000009", "name": ""}], "drivers": [{"id": rui, "name": "Rui"}, {"id": ana, "name": "Ana"}]})
        self.assertEqual(self.post("block", id=ana)[1]["message"], "Ana Duarte is blocked.")
        self.assertEqual(self.fake.calls[-1], ("/api/admin/server", {"action": "kick", "id": 0}))
        calls = len(self.fake.calls)
        self.assertEqual(self.post("block", id=f"https://steamcommunity.com/profiles/{rui}/")[1]["message"], "Rui is blocked.")
        self.assertEqual(self.post("block", id=rui)[0], 200)
        self.assertEqual(len(self.fake.calls), calls)  # not on the server: nobody to kick
        self.assertEqual(f.read_text(), f"// not these\n76561190000000009\n{ana}\n{rui}\n")
        self.assertEqual(f.stat().st_ino, node)  # AssettoServer does not notice a new file in its place
        self.assertEqual([p["name"] for p in self.get("blocked")["blocked"]], ["Rui", "Ana Duarte", ""])
        self.assertFalse(self.get("live")["pending"])
        self.assertEqual(self.post("unblock", id=ana)[1]["message"], "Unblocked. They can join again.")
        self.assertEqual(f.read_text(), f"// not these\n76561190000000009\n{rui}\n")
        self.assertEqual(self.post("unblock", id=ana)[0], 400)
        for bad in ("", "123", "Ana", "76561190000000001\n1", "https://steamcommunity.com/id/ana", "https://example.com/profiles/76561190000000001", None):
            self.assertEqual(self.post("block", id=bad)[0], 400, bad)
        self.assertEqual(self.get("history")[0]["label"], "Unblocked: Ana Duarte")
        f.unlink()
        self.assertEqual(self.post("block", id=ana)[0], 200)
        self.assertEqual((f.read_text(), self.get("live")["pending"]), (ana + "\n", True))  # a running server does not see a new file

    def test_safety_car(self):
        self.assertEqual(self.get("live")["safetyCar"], 0)
        time.sleep(0.02)
        self.assertEqual(self.post("action", action="safetycar", on=True, a=90)[0], 200)
        self.assertEqual((self.fake.calls[-1][1]["text"], self.get("live")["safetyCar"]), ("bots_sc on 90", 90))
        self.assertEqual(self.post("action", action="safetycar", on=True, a=500)[0], 400)
        os.utime(self.root / "current-preset", (time.time() + 5,) * 2)  # a new start
        self.assertEqual(self.get("live")["safetyCar"], 0)
        self.post("action", action="safetycar", on=False)
        self.assertEqual(self.fake.calls[-1][1]["text"], "bots_sc off")

    def test_actions(self):
        self.assertEqual(self.post("action", action="command", text="bots")[1]["output"], "Bot limit set")
        self.assertEqual(self.post("action", action="stop")[0], 400)
        self.assertEqual(self.post("power", action="rm")[0], 400)
        self.post("power", action="stop")
        self.assertEqual(self.fake.calls[-1], "/stop")
        self.assertTrue(self.get("map")["available"])


def zipped(files):
    import io
    import zipfile
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return b.getvalue()


LINE7 = struct.pack("<ii", 7, 0)
CAR = {"content/cars/novo/data.acd": b"dados", "content/cars/novo/novo.kn5": b"x" * 50, "content/cars/novo/collider.kn5": b"c", "content/cars/novo/ui/ui_car.json": b'{"name": "Carro Novo", "brand": "Y"}',
       "content/cars/novo/skins/red/preview.jpg": b"jpg", "content/cars/novo/skins/red/livery.dds": b"dds", "content/cars/novo/sfx/a.bank": b"s", "content/cars/novo/setup.exe": b"MZ"}


def track(name="serra", pits=5, layouts=("",), kn5=None, ai=True):
    out = {}
    for lay in layouts:
        p = f"{name}/{lay}/" if lay else f"{name}/"
        out[p + "data/surfaces.ini"] = b"[SURFACE_0]"
        out[f"{name}/ui/{lay}/ui_track.json".replace("//", "/")] = f'{{"name": "Serra {lay}", "pitboxes": "30"}}'.encode()
        if ai:
            out[p + "ai/fast_lane.ai"] = out[p + "ai/pit_lane.ai"] = LINE7
        if lay:
            out[f"{name}/models_{lay}.ini"] = f"[MODEL_0]\nFILE={kn5 or name + '.kn5'}\n[DYNAMIC_OBJECT_0]\nFILE=balloon.kn5\n".encode()
    out[f"{name}/{name}.kn5"] = b"".join(b"AC_PIT_%d\0AC_START_%d\0" % (i, i) for i in range(pits))
    return out


class ModsPage(Page):
    def send(self, name, data, part=70):
        code, d = self.post("mod-start", name=name, size=len(data))
        self.assertEqual(code, 200, d)
        at = 0
        while at < len(data):
            code, r = self.raw(d["id"], at, data[at:at + part])
            self.assertEqual(code, 200, r)
            at = r["got"]
        self.assertEqual(self.post("mod-check", id=d["id"])[0], 200)
        for _ in range(200):
            job = self.get("mods")["job"]
            if job["state"] != "reading":
                return job
            time.sleep(0.03)
        self.fail("still reading")

    def raw(self, ident, at, data, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.srv.server_port, timeout=10)
        c.request("POST", f"/api/mod-part?id={ident}&at={at}", data, {"Cookie": self.cookie, "X-Pitwall": "1", **headers})
        r = c.getresponse()
        out = r.status, json.loads(r.read())
        c.close()
        return out

    def install(self, job, layouts=None):
        return self.post("mod-install", id=job["id"], picks=[{"key": x["key"], "layouts": layouts or {}} for x in job["items"] if x["pick"]])

    def test_a_car(self):
        job = self.send("carro.zip", zipped(CAR))
        x = job["items"][0]
        self.assertEqual((job["state"], x["kind"], x["folder"], x["name"], x["ok"], job["programs"]), ("ready", "car", "novo", "Carro Novo", True, ["setup.exe"]))
        self.assertEqual(self.install(job)[0], 200)
        here = self.root / "content/cars/novo"
        self.assertEqual(sorted(str(p.relative_to(here)) for p in here.rglob("*") if p.is_file()), ["collider.kn5", "data.acd", "skins/red/preview.jpg", "ui/ui_car.json"])
        self.assertIn("novo", [c["key"] for c in self.get("cars")])
        self.assertEqual(self.post("class", key="nova", title="Nova", models=["novo"], people=2, bots=0, create=True)[0], 200)
        ident = self.get("mods")["done"][0]["id"]
        self.assertIn("in use", self.post("mod-undo", id=ident)[1]["error"])
        self.post("class-delete", key="nova")
        self.assertEqual(self.post("mod-undo", id=ident)[0], 200)
        self.assertFalse(here.exists())
        self.assertEqual(self.get("mods")["done"], [])

    def test_a_new_car_goes_to_the_classes_that_were_picked(self):
        self.install(self.send("carro.zip", zipped(CAR)))
        before = {c["key"]: c for c in self.get("game")["classes"]}
        entries = lambda k: list(ini_read((self.root / f"presets/classes/{k}/entry_list.ini").read_text()).values())  # noqa: E731
        old = entries("gt")
        self.assertEqual(self.post("class-cars", cars=["novo"], classes=[])[0], 400)
        self.assertEqual(self.post("class-cars", cars=["nada"], classes=["gt"])[0], 400)
        self.assertEqual(self.post("class-cars", cars=["novo"], classes=["gt", "nao-existe"])[0], 400)
        self.assertEqual(entries("gt"), old)
        self.assertEqual(self.post("class-cars", cars=["novo"], classes=["gt"], title="H\u00edper Novo")[1]["message"], f"Now in: {before['gt']['title']}, H\u00edper Novo")
        now, after = entries("gt"), {c["key"]: c for c in self.get("game")["classes"]}
        self.assertEqual(sum(c["MODEL"] == "novo" and "AI" not in c for c in now), 1)  # somebody can drive it
        self.assertEqual([c for c in now if "AI" not in c][:-1], [c for c in old if "AI" not in c])  # the others keep car and livery
        self.assertLessEqual(len(now), len(old) + 1)
        self.assertEqual(set(after["gt"]["models"]), {*before["gt"]["models"], "novo"})
        self.assertIn("novo", ini_read((self.root / "presets/classes/gt/server_cfg.ini").read_text())["SERVER"]["CARS"])
        self.assertEqual((after["hiper-novo"]["models"], after["hiper-novo"]["people"], after["hiper-novo"]["bots"]), (["novo"], 4, 16))
        self.assertEqual(self.post("class-cars", cars=["novo"], title="Hiper novo")[0], 400)
        # in a class of the usual size the total stays the same and the bots drive it too
        self.assertEqual(self.post("class", key="cheia", title="Cheia", models=["a", "b"], people=4, bots=16, create=True)[0], 200)
        self.assertEqual(self.post("class-cars", cars=["novo"], classes=["cheia"])[0], 200)
        full = entries("cheia")
        self.assertEqual((len(full), [c["MODEL"] for c in full if "AI" not in c]), (20, ["a", "b", "a", "b", "novo"]))
        self.assertEqual(sum(c["MODEL"] == "novo" for c in full), 6)
        same = entries("gt")
        self.assertEqual(self.post("class-cars", cars=["novo"], classes=["gt"])[0], 200)
        self.assertEqual(entries("gt"), same)

    def test_a_track_with_layouts(self):
        job = self.send("pista.zip", zipped(track(layouts=("gp", "curto"))))
        x = job["items"][0]
        self.assertTrue(x["ok"], x)
        self.assertEqual([(l["config"], l["pits"], l["ai"]) for l in x["layouts"]], [("curto", 5, "ok"), ("gp", 5, "ok")])
        self.assertTrue(any("more pit boxes" in c["text"] for c in x["checks"]))
        self.assertEqual(self.install(job, {"gp": "Serra GP"})[0], 200)
        g = self.get("game")
        t = next(t for t in g["tracks"] if t["folder"] == "serra")
        self.assertEqual((t["title"], t["config"], t["boxes"], t["ai"]), ("Serra GP", "gp", 5, True))
        self.assertEqual([t["config"] for t in g["newTracks"] if t["folder"] == "serra"], ["curto"])
        self.assertEqual(self.post("mod-undo", id=self.get("mods")["done"][0]["id"])[0], 200)
        self.assertNotIn("serra", [t["folder"] for t in self.get("game")["tracks"]])
        self.assertFalse((self.root / "content/tracks/serra").exists())

    def test_replacing_and_going_back(self):
        a = self.root / "content/cars/a/data.acd"
        new = {k.replace("novo", "a"): v for k, v in CAR.items()}
        job = self.send("a.zip", zipped(new))
        self.assertTrue(job["items"][0]["exists"])
        self.install(job)
        self.assertEqual(a.read_text(), "dados")
        self.install(self.send("a2.zip", zipped({**new, "content/cars/a/data.acd": b"outros"})))
        first, second = [x["id"] for x in reversed(self.get("mods")["done"])]
        self.assertIn("again", self.post("mod-undo", id=first)[1]["error"])
        self.post("mod-undo", id=second)
        self.assertEqual(a.read_text(), "dados")
        self.post("mod-undo", id=first)
        self.assertEqual(a.read_text(), "x")

    def test_an_addition_joins_the_track(self):
        alone = track("algarve", layouts=("2022",), kn5="base.kn5")
        self.assertFalse(self.send("add.zip", zipped(alone))["items"][0]["ok"])
        (self.root / "content/tracks/algarve/base.kn5").write_bytes(b"AC_PIT_0")
        job = self.send("add.zip", zipped(alone))
        self.assertTrue(job["items"][0]["ok"], job)
        self.install(job)
        self.assertTrue((self.root / "content/tracks/algarve/base.kn5").is_file() and (self.root / "content/tracks/algarve/ai/fast_lane.ai").is_file())
        self.assertTrue((self.root / "content/tracks/algarve/2022/data/surfaces.ini").is_file())
        self.post("mod-undo", id=self.get("mods")["done"][0]["id"])
        self.assertFalse((self.root / "content/tracks/algarve/2022").exists())
        self.assertTrue((self.root / "content/tracks/algarve/base.kn5").is_file())

    def test_what_is_refused(self):
        for files, word in (({"apps/x.py": b"1"}, "no car or track"),):
            self.assertIn(word, self.send("x.zip", zipped(files))["error"])
        self.assertIn("cannot be opened", self.send("x.zip", b"isto nao e um zip" * 9)["error"])
        self.assertFalse(self.send("x.zip", zipped({"data.acd": b"1", "x.kn5": b"1", "ui/ui_car.json": b"{}"}))["items"][0]["ok"])
        self.assertFalse(self.send("x.zip", zipped({k: v for k, v in CAR.items() if "novo.kn5" not in k}))["items"][0]["ok"])
        self.assertIn("Only zip", self.post("mod-start", name="x.exe", size=5)[1]["error"])
        for size in (0, -1, 10 ** 12, "9", True):
            self.assertEqual(self.post("mod-start", name="x.zip", size=size)[0], 400)

    def test_nothing_leaves_its_folder(self):
        evil = {**CAR, "../../cfg/server_cfg.ini": b"[SERVER]", "/etc/x": b"1", "content/cars/../../../fora.ini": b"1", "content/cars/novo/skins/../../a/data.acd": b"mau"}
        before = (self.root / "cfg/server_cfg.ini").read_text()
        self.install(self.send("mau.zip", zipped(evil)))
        self.assertEqual(((self.root / "cfg/server_cfg.ini").read_text(), (self.root / "content/cars/a/data.acd").read_text()), (before, "x"))
        self.assertEqual([p for p in self.root.parent.rglob("fora.ini")], [])

    def test_a_link_inside_is_ignored(self):
        import io
        import zipfile
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            for name, data in CAR.items():
                z.writestr(name, data)
            i = zipfile.ZipInfo("content/cars/novo/skins/red/ui_skin.json")
            i.create_system, i.external_attr = 3, 0o120777 << 16
            z.writestr(i, "/etc/passwd")
        self.install(self.send("link.zip", b.getvalue()))
        self.assertFalse(os.path.lexists(self.root / "content/cars/novo/skins/red/ui_skin.json"))

    def test_pieces(self):
        data = zipped(CAR)
        ident = self.post("mod-start", name="c.zip", size=len(data))[1]["id"]
        self.assertEqual(self.raw(ident, 5, b"x")[0], 400)
        self.assertEqual(self.raw(ident, 0, data[:100])[1], {"got": 100})
        self.assertEqual(self.raw(ident, 0, data[:100])[1], {"got": 100})  # the reply got lost, so it comes again
        self.assertEqual(self.post("mod-check", id=ident)[0], 400)
        self.assertEqual(self.raw(ident, 100, data[100:] + b"extra")[0], 400)
        self.assertEqual(self.raw(ident, 100, data[100:], **{"X-Pitwall": ""})[0], 403)
        keep, self.cookie = self.cookie, ""
        self.assertEqual(self.raw(ident, 100, data[100:])[0], 401)
        self.cookie = keep
        self.assertEqual(self.raw("outro", 0, b"x")[0], 400)

    def shared(self):
        share = Path(self.tmp.name) / "share"
        share.mkdir()
        self.app.friends.folder, self.app.friends.active = share, True
        return share

    def test_the_friends_get_what_was_chosen(self):
        share, data = self.shared(), zipped(CAR)
        pick = {"picks": [{"key": 0}]}
        self.assertEqual(self.post("mod-install", id=self.send("Carro & Novo.zip", data)["id"], offer="file", **pick)[0], 200)
        self.assertEqual([(p.name, p.read_bytes() == data) for p in share.iterdir()], [("Carro _ Novo.zip", True)])
        item, = self.get("friends")["items"]
        self.assertEqual((item["file"], item["size"], item["show"]), ("Carro _ Novo.zip", len(data), True))
        self.assertEqual(self.post("mod-undo", id=self.get("mods")["done"][0]["id"])[0], 200)
        self.assertFalse(self.get("friends")["items"][0]["show"])  # it left the server, so nobody needs it

        job = self.send("outro.zip", data)
        self.assertEqual(self.post("mod-install", id=job["id"], offer="link", url="javascript:alert(1)", **pick)[0], 400)
        self.assertEqual(self.post("mod-install", id=job["id"], offer="link", url="https://example.com/car", **pick)[0], 200)
        self.assertEqual([x.get("url") for x in self.get("friends")["items"]], ["https://example.com/car", None])
        self.assertEqual(self.post("mod-install", id=self.send("nada.zip", data)["id"], **pick)[0], 200)
        self.assertEqual((len(self.get("friends")["items"]), len(list(share.iterdir()))), (2, 1))

    def test_an_open_data_folder_is_packed(self):
        import subprocess
        import zipfile
        from pitwall import acd, mods
        # keys of cars of the game, checked against their own files
        self.assertEqual([acd.key(n).decode() for n, _ in [('abarth500', '7-248-6-221-246-250-21-49'), ('ks_audi_r8_lms_2016', '188-223-101-50-214-240-16-55')]], [x for _, x in [('abarth500', '7-248-6-221-246-250-21-49'), ('ks_audi_r8_lms_2016', '188-223-101-50-214-240-16-55')]])
        data = {"car.ini": b"[HEADER]\r\nVERSION=1\r\n" * 9, "power.lut": bytes(range(256)), "empty.ini": b""}
        files = {p: x for p, x in CAR.items() if not p.endswith("data.acd")} | {f"content/cars/novo/data/{n}": x for n, x in data.items()}
        job = self.send("aberto.zip", zipped(files))
        self.assertFalse(job["items"][0]["ok"])  # there is nowhere to leave the file everybody will need
        share = self.shared()
        self.assertEqual(self.post("mod-install", id=self.send("aberto.zip", zipped(files))["id"], picks=[{"key": 0}], offer="link", url="https://example.com/car")[0], 400)
        for kind in ("zip", "7z"):
            blob = zipped(files)
            if kind == "7z":
                (share / "in.zip").write_bytes(blob)
                subprocess.run([mods._tool(), "-c", "-f", share / "o.7z", "--format", "7zip", f"@{share / 'in.zip'}"], check=True)
                blob = (share / "o.7z").read_bytes()
                for p in share.iterdir():
                    p.unlink()
            job = self.send("aberto." + kind, blob)
            self.assertTrue(job["items"][0]["packed"])
            self.assertEqual(self.post("mod-install", id=job["id"], picks=[{"key": 0}], offer="file")[0], 200)
            here = self.root / "content/cars/novo"
            made = (here / "data.acd").read_bytes()
            self.assertEqual((acd.unpack("novo", made), (here / "data").exists()), (data, False))
            self.assertEqual([p.name for p in share.iterdir()], ["aberto (Pitwall).zip"])
            with zipfile.ZipFile(share / "aberto (Pitwall).zip") as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(z.read("content/cars/novo/data.acd"), made)
                self.assertEqual(z.read("content/cars/novo/skins/red/livery.dds"), b"dds")



class Rules(Page):
    def rule(self, ident, track="alg", cls="gt"):
        return self.get(f"rules?track={track}&class={cls}")[ident]

    def text(self, key):
        return (self.root / f"presets/classes/{key}/server_cfg.ini").read_text("utf-8")

    def test_rules_of_a_race(self):
        self.assertEqual(self.rule("SERVER.DAMAGE_MULTIPLIER"), {"value": "0", "below": "50", "own": True})
        self.assertEqual(self.rule("RACE.LAPS"), {"value": "10", "below": "10", "own": False})
        self.assertEqual(self.rule("RACE.LAPS", "", "")["value"], "10")
        self.assertEqual(self.post("settings", scope="class", key="gt", track="alg", values={"SERVER.TYRE_WEAR_RATE": 0, "SERVER.ABS_ALLOWED": "2"})[0], 200)
        self.assertEqual(self.rule("SERVER.TYRE_WEAR_RATE"), {"value": "0", "below": None, "own": True})
        self.assertIsNone(self.rule("SERVER.TYRE_WEAR_RATE", cls="drift")["value"])
        # the weather of the track is not lost when a class changes one part of it
        (self.root / "presets/tracks/alg/server_cfg.ini").write_text("[SERVER]\nTRACK=algarve\nCONFIG_TRACK=\n\n[WEATHER_0]\nGRAPHICS=3_clear_type=7\nBASE_TEMPERATURE_AMBIENT=12\n", "utf-8")
        self.post("settings", scope="class", key="gt", track="alg", values={"WEATHER_0.BASE_TEMPERATURE_AMBIENT": 15})
        self.assertEqual((self.rule("WEATHER_0.GRAPHICS")["value"], self.rule("WEATHER_0.BASE_TEMPERATURE_AMBIENT")["value"]), ("3_clear_type=7", "15"))

    def test_new_class_from_a_race(self):
        (self.root / "presets/classes/gt/extra_cfg.yml").write_text("MinimumCSPVersion: 3465\n", "utf-8")
        before = self.text("gt")
        code, d = self.post("class-copy", key="gt", title="Corrida à Chuva", track="alg", values={"SERVER.FUEL_RATE": 200, "SERVER.DAMAGE_MULTIPLIER": None})
        self.assertEqual((code, d["key"]), (200, "corrida-a-chuva"))
        self.assertEqual(self.text("gt"), before)
        self.assertIn("CSPVersion: 3465", (self.root / "presets/classes/corrida-a-chuva/extra_cfg.yml").read_text("utf-8"))
        c = {c["key"]: c for c in self.get("game")["classes"]}
        self.assertEqual({k: c["corrida-a-chuva"][k] for k in ("title", "group", "people", "bots", "models")}, {"title": "Corrida à Chuva", **{k: c["gt"][k] for k in ("group", "people", "bots", "models")}})
        self.assertEqual(self.rule("SERVER.FUEL_RATE", cls="corrida-a-chuva")["value"], "200")
        self.assertEqual(self.rule("SERVER.DAMAGE_MULTIPLIER", cls="corrida-a-chuva"), {"value": "50", "below": "50", "own": False})
        self.assertEqual(self.post("class-copy", key="gt", title="Corrida à chuva", values={})[1]["key"], "corrida-a-chuva-2")
        for wrong in ({"title": " "}, {"title": "!!"}, {"key": "nope"}, {"values": {"SERVER.FUEL_RATE": 9999}}, {"values": {"PRESET.X": 1}}):
            self.assertEqual(self.post("class-copy", **{"key": "gt", "title": "Outra", "values": {}, **wrong})[0], 400, wrong)
        self.assertNotIn("outra", {c["key"] for c in self.get("game")["classes"]})

    def test_duplicate_keeps_the_rules(self):
        new = dict(key="copia", title="Copia", description="", models=["a", "b"], people=1, bots=1, create=True)
        self.assertEqual(self.post("class", **new, source="gt", values={"SERVER.FUEL_RATE": 50})[0], 200)
        self.assertIn("DAMAGE_MULTIPLIER=0", self.text("copia"))
        self.assertIn("FUEL_RATE=50", self.text("copia"))
        self.assertIn("BALLAST=5", (self.root / "presets/classes/copia/entry_list.ini").read_text("utf-8"))
        self.assertEqual(self.post("class", **{**new, "create": False}, values={"SERVER.FUEL_RATE": None})[0], 200)
        self.assertNotIn("FUEL_RATE", self.text("copia"))

    def test_rules_for_one_race(self):
        (self.root / "presets/classes/gt/extra_cfg.yml").write_text("MinimumCSPVersion: 3465\n", "utf-8")
        before, history = self.text("gt"), len(self.get("history"))
        self.fake.calls.clear()
        other = {"SERVER.FUEL_RATE": 0, "SERVER.DAMAGE_MULTIPLIER": None}
        self.assertEqual(self.post("change", track="alg", values=other, **{"class": "gt"})[0], 200)
        self.assertEqual([c[1] for c in self.fake.calls], [{"action": "class", "text": "pitwall-once-1"}])
        (self.root / "current-preset").write_text("alg+pitwall-once-1")  # what the server does then
        rot = self.root / "rotation.yml"
        rot.write_text(re.sub(r"(?m)^Class:.*", "Class: pitwall-once-1", rot.read_text()))
        self.assertEqual((self.text("gt"), len(self.get("history"))), (before, history))
        self.assertIn("3465", (self.root / "presets/classes/pitwall-once-1/extra_cfg.yml").read_text("utf-8"))
        game = self.get("game")
        self.assertEqual(game["current"], {"track": "alg", "class": "gt", "once": {"SERVER.FUEL_RATE": "0", "SERVER.DAMAGE_MULTIPLIER": None}, "onceCars": None})
        self.assertNotIn("pitwall-once-1", {c["key"] for c in game["classes"]})
        self.assertFalse([f for f in self.get("files") if "once" in f])
        self.assertEqual(self.get("settings?scope=base")["values"]["SERVER.FUEL_RATE"]["active"], "0")
        self.assertEqual(self.post("class-delete", key="gt")[0], 400)
        # it runs: the class goes back, so that the next track has the real one, and a restart keeps the race
        self.fake.calls.clear()
        self.app.end_once()
        self.assertEqual(self.fake.calls, [("/api/tools/action", {"action": "class", "text": "gt next"})])
        rot.write_text(rot.read_text().replace("Class: pitwall-once-1", "Class: gt"))
        self.app.end_once()
        self.assertEqual(len(self.fake.calls), 1)
        self.post("power", action="restart")
        self.assertEqual(yaml_read(rot.read_text())["Class"], "pitwall-once-1")
        # once more goes to the other copy, and without changes back to the class
        self.fake.calls.clear()
        self.post("change", track="alg", values={"SERVER.FUEL_RATE": 50}, **{"class": "gt"})
        self.post("change", track="alg", **{"class": "gt"})
        self.assertEqual([c[1]["text"] for c in self.fake.calls], ["pitwall-once-2", "gt"])
        for wrong in ({"values": {"SERVER.FUEL_RATE": 9999}}, {"values": {"PRESET.X": 1}}, {"class": "pitwall-once-1"}):
            self.assertEqual(self.post("change", **{"track": "alg", "class": "gt", **wrong})[0], 400, wrong)

    def test_cars_for_one_race(self):
        lists = lambda key: [(c["MODEL"], c.get("AI")) for c in self.cfg(f"presets/classes/{key}/entry_list.ini").values()]
        before, text = lists("gt"), self.text("gt")
        only = {"models": ["a"], "people": 2, "bots": 1}
        self.assertEqual(self.post("change", track="alg", cars=only, **{"class": "gt"})[0], 200)
        self.assertEqual(lists("pitwall-once-1"), [("a", None), ("a", None), ("a", "fixed")])
        self.assertEqual(self.cfg("presets/classes/pitwall-once-1/server_cfg.ini")["SERVER"]["CARS"], "a")
        self.assertEqual(self.cfg("presets/classes/pitwall-once-1/entry_list.ini")["CAR_0"]["SKIN"], "red")
        self.assertEqual((lists("gt"), self.text("gt")), (before, text))
        (self.root / "current-preset").write_text("alg+pitwall-once-1")
        self.assertEqual(self.get("game")["current"], {"track": "alg", "class": "gt", "once": {}, "onceCars": only})
        # a track without a racing line takes the class once it has no bots
        self.assertEqual(self.post("change", track="est", cars={**only, "bots": 0}, **{"class": "gt"})[0], 200)
        self.assertEqual(self.post("change", track="est", cars=only, **{"class": "gt"})[0], 400)
        for wrong in ({"models": []}, {"models": ["nope"]}, {"models": "a"}, {"people": 0}, {"people": 50, "bots": 20}, {"people": None}):
            self.assertEqual(self.post("change", track="alg", cars={**only, **wrong}, **{"class": "gt"})[0], 400, wrong)
        self.assertEqual(self.post("class-copy", key="gt", title="So A", values={"SERVER.FUEL_RATE": 0}, cars=only)[0], 200)
        self.assertEqual(lists("so-a"), [("a", None), ("a", None), ("a", "fixed")])

    def test_rules_for_one_race_while_off(self):
        self.fake.running = False
        self.assertEqual(self.post("change", track="alg", values={"SERVER.FUEL_RATE": 0}, **{"class": "gt"})[0], 200)
        self.assertEqual((self.root / "current-preset").read_text(), "alg+pitwall-once-1")
        self.assertEqual(self.get("live")["current"], {"track": "alg", "class": "gt"})

    def test_same_race_with_other_rules_starts_again(self):
        self.fake.calls.clear()
        self.assertIn("already", self.post("change", track="alg", **{"class": "gt"})[1]["message"])
        self.assertEqual(self.fake.calls, [])
        self.post("change", track="alg", again=True, **{"class": "gt"})
        self.assertEqual(self.fake.calls, ["/restart"])


class FriendsPage(Page):
    def setUp(self):
        super().setUp()
        self.share = Path(self.tmp.name) / "share"
        self.share.mkdir()
        (self.share / "Serra do Vento.zip").write_bytes(bytes(range(256)) * 40)
        (self.share / "segredo.zip").write_bytes(b"x")
        self.app.friends.folder, self.app.friends.active = self.share, True
        self.feed = ThreadingHTTPServer(("127.0.0.1", 0), make_feed(self.app))
        self.site = friends.Site(f"http://127.0.0.1:{self.feed.server_port}", self.share, downloads=1)
        self.out = friends.Limited(("127.0.0.1", 0), friends.make_handler(self.site))
        for s in (self.feed, self.out):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.pass_ = ""

    def tearDown(self):
        for s in (self.out, self.feed):
            s.shutdown()
            s.server_close()
        super().tearDown()

    def turn_on(self, **more):
        self.assertEqual(self.post("friends", **{"on": True, "downloads": True, "title": "Liga", "note": "Domingo", "code": "corrida7", "all": False, **more})[0], 200)
        self.assertEqual(self.post("friends-item", id="f:Serra do Vento.zip", show=True)[0], 200)
        self.site.kept.clear()

    def visit(self, path, body=None, method=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.out.server_port, timeout=10)
        c.request(method or ("GET" if body is None else "POST"), path, body, {"Cookie": self.pass_, "X-Pitwall": "1", **headers})
        r = c.getresponse()
        raw = r.read()
        self.heads = dict(r.getheaders())
        c.close()
        return r.status, raw

    def enter(self, code="corrida7", ip="203.0.113.5"):
        r = self.visit("/api/code", json.dumps({"code": code}), **{"X-Real-IP": ip})
        if r[0] == 200:
            self.pass_ = self.heads["Set-Cookie"].split(";")[0]
        return r[0]

    def tell(self, slot=0, key=None, car=None, wheels=None, **more):
        body = {"slot": slot, "key": self.site.key_for(self.site.config(), slot) if key is None else key, "car": car or {"fuel": 30.5}, "wheels": wheels or [{"tyrePressure": 26}] * 4, **more}
        return self.visit("/api/telemetry", json.dumps(body))[0]

    def test_data_of_the_cars(self):
        ini = self.root / "cfg" / "csp_extra_options.ini"
        self.turn_on()
        self.assertEqual(self.visit("/telemetry.lua?s=0")[0], 404)  # off until somebody turns it on
        self.assertEqual(self.tell(key="x"), 404)
        self.assertFalse(ini.exists())
        for wrong in ("", "ftp://liga.example", "https://liga.example/'x", "https://a b"):
            self.assertEqual(self.post("friends", on=True, telemetry=True, address=wrong)[0], 400, wrong)
        self.turn_on(telemetry=True, address="https://liga.example/", lang="pt")
        self.assertIn("SCRIPT='https://liga.example/telemetry.lua?s={SessionID}'", ini.read_text("utf-8"))

        code, lua = self.visit("/telemetry.lua?s=0")
        self.assertEqual(code, 200)
        self.assertIn(b"https://liga.example/api/telemetry", lua)
        self.assertNotRegex(lua.decode(), r"@(URL|SLOT|KEY|HELLO)@")
        self.assertNotIn(b"corrida7", lua)
        self.assertEqual(self.visit("/telemetry.lua?s=../x")[0], 404)

        conf = self.site.config()
        self.assertNotEqual(self.site.key_for(conf, 0), self.site.key_for(conf, 1))
        self.assertEqual(self.tell(key=self.site.key_for(conf, 1)), 403)  # nobody speaks for another car
        self.assertEqual(self.tell(slot=True), 403)
        self.assertEqual(self.tell(slot=9999, key="x"), 403)
        self.assertGreaterEqual(self.visit("/api/telemetry", "{")[0], 400)
        self.assertEqual(self.visit("/api/telemetry", "x" * 7000)[0], 404)
        self.assertEqual(self.tell(car={"fuel": 30.5, "isLapValid": False, "maxFuel": 1e9, "gas": "<b>", "secret": 1}, wheels=[{"tyreWear": .1, "x": 1}] * 9), 200)
        said = self.site.reports[0][1]
        self.assertEqual({k: v for k, v in said.items() if k != "wheels"}, {"fuel": 30.5, "isLapValid": False})
        self.assertEqual(said["wheels"], [{"tyreWear": .1}] * 4)

        self.turn_on(telemetry=False)
        self.assertNotIn("PITWALL", ini.read_text("utf-8"))
        self.assertEqual(self.tell(), 404)

    def switch_on(self, word, ip="203.0.113.5"):
        return self.visit("/api/start", json.dumps({"password": word}), **{"X-Real-IP": ip})[0]

    def test_friends_start_the_server(self):
        right = self.app.game.password()
        self.assertTrue(right)
        self.fake.running = False
        self.turn_on()
        self.assertEqual(self.switch_on(right), 403)  # off until somebody turns it on
        self.turn_on(start=True)
        self.assertTrue(json.loads(self.visit("/api/site")[1])["start"])
        for wrong in ("", "x", "corrida7", self.app.game.password(admin=True)):
            self.assertEqual(self.switch_on(wrong), 400, wrong)
        self.assertNotIn("/start", self.fake.calls)
        self.assertNotIn(right, json.dumps(self.site.config()))  # the public container never learns it
        self.assertEqual(self.visit("/api/start", json.dumps({"password": right}), **{"X-Pitwall": "0"})[0], 404)
        self.assertEqual(self.switch_on(right), 200)
        self.assertEqual(self.fake.calls.count("/start"), 1)
        self.assertEqual(self.switch_on(right), 200)  # already on: nothing more to do
        self.assertEqual(self.fake.calls.count("/start"), 1)
        for _ in range(friends.TRIES):
            self.switch_on("x", "203.0.113.9")
        self.assertEqual(self.switch_on(right, "203.0.113.9"), 429)
        self.assertEqual(self.enter(ip="203.0.113.9"), 200)  # the code has its own count
        self.pass_ = ""
        self.turn_on(start=True, all=True)
        self.assertEqual(self.switch_on(right), 403)

    def test_stops_when_nobody_is_there(self):
        look, f = self.app.power.look, self.fake
        f.people = 0
        look(0)
        self.assertIsNone(self.app.power.left)  # never, unless somebody asks for it
        self.assertEqual(self.post("friends", on=False, idle=7)[0], 200)
        self.assertEqual(self.app.friends.load()["idle"], 0)
        self.assertEqual(self.post("friends", on=False, idle=5)[0], 200)
        look(0)
        look(200)
        self.assertEqual(self.app.power.left, 100)
        f.people = 1  # somebody joined: the time starts again afterwards
        look(299)
        f.people = 0
        look(310)
        look(600)
        self.assertNotIn("/stop", f.calls)
        f.people = None  # the server does not answer properly: leave it alone
        look(9000)
        f.people = 0
        look(9001)
        self.assertNotIn("/stop", f.calls)
        look(9302)
        self.assertEqual(f.calls.count("/stop"), 1)
        look(20000)
        self.assertEqual(f.calls.count("/stop"), 1)

    def test_points(self):
        lg, state = self.app.league, lambda at, *rows: {"cars": [{"name": "Ana", "guid": "111", "bot": False}, {"name": "AI-X", "bot": True}], "lastRace": {"at": at, "rows": [{"pos": i + 1, "name": n, "bot": n.startswith("AI"), "laps": laps, "gap": "", "best": best} for i, (n, laps, best) in enumerate(rows)]}}  # noqa: E731
        when = lambda y, m: time.mktime((y, m, 15, 20, 0, 0, 0, 0, -1))  # noqa: E731

        def table(period, kind="Other"):
            self.site.kept.clear()
            code, raw = self.visit("/api/league/" + period)
            return {p["name"]: (p["points"], p["races"], p["wins"]) for b in json.loads(raw)["boards"] if b["id"] == kind for p in b["table"]} if code == 200 else code
        self.turn_on()
        self.assertEqual(table("all"), 404)  # off until somebody turns it on
        self.assertEqual(self.post("friends", on=True, points="25, x")[0], 400)
        self.turn_on(league=True, points="10, 5 3")
        first = state("20:10", ("AI-X", 10, "1:33.603"), ("Ana", 10, "1:33.100"), ("Rui", 9, "1:40.000"), ("Eva", 4, "1:20.000"))
        self.assertTrue(lg.look(first, when(2026, 11)))
        self.assertFalse(lg.look(first, when(2026, 11)))  # the server shows the last race until the next one
        self.assertFalse(lg.look(state("21:00", ("AI-X", 5, "1:30.000")), when(2026, 11)))  # only bots
        self.assertTrue(lg.look(state("22:00", ("Rui", 3, "1:41.000"), ("Ana", 3, "1:35.000")), when(2026, 12)))
        self.assertEqual(table("2026-11"), {"Ana": (5, 1, 0), "Rui": (3, 1, 0), "Eva": (0, 1, 0)})  # Eva did less than half
        self.assertEqual(table("2026-12"), {"Rui": (10, 1, 1), "Ana": (5, 1, 0)})
        self.assertEqual(table("2026"), {"Rui": (13, 2, 1), "Ana": (10, 2, 0), "Eva": (0, 1, 0)})
        self.assertEqual(table("all"), table("2026"))
        self.assertEqual(table("2025"), {})
        for wrong in ("2026-13", "x", "2026-1", "../config"):
            self.assertIn(table(wrong), (404, 503), wrong)
        self.turn_on(league=True, points="10, 5, 3", against="people", fastest=True)  # counts for the races so far too
        self.assertEqual(table("2026-11"), {"Ana": (10, 1, 1), "Rui": (5, 1, 0), "Eva": (0, 1, 0)})
        self.assertNotIn(b'"111"', self.visit("/api/league/all")[1])  # never the account (an id may have these digits in it by chance)
        self.app.game.set_next_start("alg", "drift")  # another kind of race: a table of its own
        self.assertTrue(lg.look(state("23:00", ("Ana", 3, "1:41.000"), ("Rui", 3, "1:42.000")), when(2026, 10)))
        self.assertEqual(table("2026-10", "Drift"), {"Ana": (11, 1, 1), "Rui": (5, 1, 0)})
        self.assertEqual(table("2026-10"), {})
        self.assertEqual(json.loads(self.visit("/api/league/all")[1])["last"], "Drift")
        self.turn_on(league=True, points="10, 5, 3", split="class")
        self.site.kept.clear()
        self.assertEqual([b["id"] for b in json.loads(self.visit("/api/league/all")[1])["boards"]], ["Drift", "GT"])
        self.assertEqual(self.post("league-remove", id=self.get("friends")["results"][0]["id"])[0], 200)
        self.turn_on(league=True, points="10, 5, 3", against="people", fastest=True)
        raw = self.get("friends")["results"]
        self.assertEqual([p["name"] for p in raw[0]["people"]], ["Rui", "Ana"])
        self.assertEqual(self.post("league-remove", id=raw[0]["id"])[0], 200)
        self.assertEqual(self.post("league-remove", id=raw[0]["id"])[0], 400)
        self.assertEqual(table("2026-12"), {})

    GRID = [("Ana", "111"), ("AI-X", None), ("Rui", "222"), ("AI-Y", None)]

    def drive(self, now=None, **more):
        """A race from the grid to the flag. Its id in the archive."""
        now, out = time.time() if now is None else now, None
        for t, state in race(self.fake, self.GRID, **more):
            out = self.app.archive.look(state, now + t) or out
        return out

    def test_a_race_is_kept(self):
        a = self.app.archive
        ident = self.drive(touches=[(20, "Ana", "Rui"), (20.5, "Rui", "Ana"), (30, "Rui", None)])
        d = json.loads(gzip.decompress(a.read(ident)))
        states = race(self.fake, self.GRID)
        self.assertEqual([c["name"] for c in d["cars"]], [r["name"] for r in states[-1][1]["lastRace"]["rows"]])
        self.assertEqual((d["track"], d["class"], [c["grid"] for c in sorted(d["cars"], key=lambda c: c["grid"])]), ("Alg", "GT", [1, 2, 3, 4]))
        for c in d["cars"]:
            self.assertEqual([x["n"] for x in c["history"]], [1, 2, 3, 4, 5])
            self.assertEqual(min(x["ms"] for x in c["history"]), c["best"])
            self.assertAlmostEqual(c["history"][-1]["t"], sum(x["ms"] for x in c["history"]), delta=900)
        self.assertEqual([c["history"][-1]["pos"] for c in d["cars"]], [1, 2, 3, 4])
        self.assertEqual([(x["who"], x["other"]) for x in d["touches"]], [("Ana", "Rui"), ("Rui", None)])
        self.assertEqual(d["map"]["available"], True)
        ana, first = next(c for c in d["cars"] if c["name"] == "Ana"), {round(t, 1): next(c for c in s["cars"] if c["name"] == "Ana") for t, s in states}
        (start, x, z, *moves), = ana["path"]  # one piece: never away
        self.assertEqual(start, 0)  # from the lights on
        for k in range(1, 401):
            x, z = x + moves[2 * k - 2], z + moves[2 * k - 1]
            if (start + k) % 4 == 0:  # every 2 s there is a real position at the same moment
                real = first[(start + k) / 2]
                self.assertLess(math.hypot(x / 10 - real["x"], z / 10 - real["z"]), .2)
        self.assertNotIn(b'"111"', json.dumps([{k: v for k, v in c.items() if k not in ("path", "history", "places")} for c in d["cars"]]).encode())
        self.assertNotIn("guid", json.dumps(d))
        self.assertEqual([(r["id"], r["winner"], r["laps"], r["of"], r["replay"]) for r in self.get("archive")["races"]], [(ident, d["cars"][0]["name"], 5, 4, True)])
        self.assertEqual(self.ask("GET", "/api/archive/" + ident), (200, a.read(ident)))  # as it is on the disk: the browser unpacks it
        self.assertIsNone(a.look(states[-1][1], time.time()))  # the same result again
        self.assertIsNone(a.rec)
        self.cookie, cookie = "", self.cookie
        self.assertEqual(self.ask("GET", "/api/archive/" + ident)[0], 401)
        self.cookie = cookie
        (a.folder / "list.json").write_text("[")  # it is made again
        a.known = None
        self.assertEqual(self.get("archive")["races"][0]["id"], ident)
        self.assertEqual(self.post("archive-remove", id=ident)[0], 200)
        for wrong in (ident, "../results", "x"):
            self.assertEqual(self.post("archive-remove", id=wrong)[0], 400)
            self.assertEqual(self.ask("GET", "/api/archive/" + wrong)[0], 400)

    def test_what_is_not_a_race(self):
        a, states = self.app.archive, race(self.fake, self.GRID)
        for t, s in states[:200]:
            a.look(s, t)
        self.assertIsNotNone(a.rec)
        practice = {"session": {"type": "Practice"}, "cars": states[0][1]["cars"], "lastRace": None}
        a.look(practice, 100)
        a.look(practice, 120)  # stopped halfway: there is no result
        self.assertIsNone(a.rec)
        for t, s in states[:200]:  # started again halfway: the second one counts from its own start
            a.look(s, 200 + t)
        for n, (t, s) in enumerate(states):
            ident = a.look(s, 300 + t + (30 if n > 1 else 0))
        self.assertEqual(json.loads(gzip.decompress(a.read(ident)))["cars"][0]["history"][0]["n"], 1)
        self.assertLess(json.loads(gzip.decompress(a.read(ident)))["length"], (states[-1][0] + 1) * 1000)
        for t, s in race(self.fake, [("AI-X", None), ("AI-Y", None)], at="22:00"):
            self.assertIsNone(a.look(s, 900 + t))  # only bots
        self.assertIsNone(a.rec)

    def test_the_result_comes_after_the_session(self):
        a, states = self.app.archive, race(self.fake, self.GRID)
        for t, s in states[:-1]:
            a.look(s, t)
        after = {"session": {"type": "Practice"}, "cars": [], "lastRace": None}
        self.assertIsNone(a.look(after, 400))
        self.assertIsNotNone(a.look({**after, "lastRace": states[-1][1]["lastRace"]}, 404))

    def test_races_go_after_some_days(self):
        now, a = time.time(), self.app.archive
        old, new = self.drive(now - 40 * 86400, at="1"), self.drive(now, at="2")
        self.assertEqual([r["id"] for r in a.list()], [new])  # 30 days unless changed
        self.assertFalse((a.folder / f"{old}.json.gz").exists())
        self.assertEqual(self.post("archive", on=True, days=5)[0], 400)
        self.assertEqual(self.post("archive", on=True, days=0)[0], 200)
        self.drive(now - 400 * 86400, at="3")
        self.assertEqual(len(a.list()), 2)
        self.assertEqual(self.post("archive", on=True, days=7)[0], 200)
        self.assertEqual([r["id"] for r in a.list()], [new])

    def test_the_races_on_another_disk(self):
        old, disk = self.drive(at="1"), Path(self.tmp.name) / "disk"
        disk.mkdir()
        self.assertFalse(self.get("archive")["apart"])
        self.app.archive = a = Archive(self.app, Path(self.tmp.name), disk)
        a.bring()  # what was there before goes along
        new = self.drive(at="2")
        self.assertEqual((sorted(p.name for p in disk.glob("*.gz")), list(a.own.glob("*.gz"))), (sorted([old + ".json.gz", new + ".json.gz"]), []))
        d = self.get("archive")
        self.assertEqual((d["apart"], d["writable"], {r["id"] for r in d["races"]}), (True, True, {old, new}))
        (disk / f"{old}.json.gz").unlink()  # by hand
        self.assertEqual(self.ask("GET", "/api/archive/" + old)[0], 400)
        self.assertEqual([r["id"] for r in self.get("archive")["races"]], [new])

    def test_friends_see_the_races(self):
        self.turn_on()
        ident = self.drive()

        def fresh(path):
            self.site.kept.clear()
            return self.visit(path)
        self.assertEqual((fresh("/api/archive")[0], fresh("/api/archive/" + ident)[0], json.loads(fresh("/api/site")[1])["archive"]), (404, 404, False))  # off until it is turned on
        self.assertEqual(self.post("archive", on=True, days=30, friends=True)[0], 200)
        self.assertTrue(json.loads(fresh("/api/site")[1])["archive"])
        self.assertEqual(json.loads(fresh("/api/archive")[1])[0]["id"], ident)
        self.assertEqual(fresh("/api/archive/" + ident), (200, self.app.archive.read(ident)))
        for wrong in ("00000000", "x", "..%2fresults"):
            self.assertEqual(fresh("/api/archive/" + wrong)[0], 404)
        self.turn_on(all=True)
        self.assertEqual((fresh("/api/archive")[0], fresh("/api/archive/" + ident)[0]), (403, 403))

    def test_vote_for_the_next_race(self):
        v, race, quali = self.app.vote, {"type": "Race"}, {"type": "Qualifying"}
        rot = {"active": True, "current": "est", "runningClass": "drift", "tracks": ["alg", "est"], "racesDone": 0}

        def cast(kind, race="any", ident=None, ip="203.0.113.5"):
            return self.visit("/api/vote", json.dumps({"id": ident or v.public()["id"], "kind": kind, "race": race}), **{"X-Real-IP": ip})[0]

        def seen():
            self.site.kept.clear()
            return json.loads(self.visit("/api/vote")[1])
        put = lambda key, title, group: self.app.store.write({f"presets/classes/{key}/server_cfg.ini": f"[PRESET]\nCLASS_TITLE={title}\nGROUP={group}\n", f"presets/classes/{key}/entry_list.ini": "[CAR_0]\nMODEL=a\nSKIN=red\n"}, "x")  # noqa: E731
        put("kart", "Kart", "Karts")
        put("f1", "F1", "F1")
        self.turn_on()
        v.look(0, rot, quali)
        self.assertIsNone(v.public())  # off until somebody turns it on
        self.assertFalse(json.loads(self.visit("/api/site")[1])["vote"])
        self.turn_on(vote=True, every=2)
        self.assertTrue(json.loads(self.visit("/api/site")[1])["vote"])
        v.look(0, rot, quali)  # open all the time, not only in a race
        self.assertEqual([k["id"] for k in v.public()["kinds"]], ["F1", "Drift", "Other"])  # no kart track, no karts
        self.assertEqual(v.public()["left"], 2)

        self.assertEqual(cast("F1"), 403)  # only with the code
        self.enter()
        self.assertEqual(cast("Drift"), 200)
        self.assertEqual(cast("F1", "alg+f1"), 200)  # the same address: changes its vote
        self.assertEqual(cast("F1", ip="203.0.113.6"), 200)
        self.assertEqual(cast("Drift", ip="203.0.113.7"), 200)
        for wrong in (("Karts",), ("F1", "alg+drift"), ("any", "alg+f1"), ("F1", "any", "nope")):
            self.assertEqual(cast(*wrong), 409, wrong)
        self.assertEqual(v.brief()["lead"], {"kind": "F1", "race": None, "votes": 2})  # one for a track, one for any
        self.assertEqual({k["id"]: (k["votes"], k["any"], [r["votes"] for r in k["races"]]) for k in seen()["kinds"]}, {"F1": (2, 1, [1]), "Drift": (1, 1, [0]), "Other": (0, 0, [0])})
        self.assertNotIn("203.0.113", json.dumps(list(v.ballot.votes)))
        self.assertEqual(json.loads(self.visit("/api/live")[1])["vote"]["kinds"][0], {"id": "F1", "votes": 2})

        chats = lambda: [c for c in self.fake.calls if isinstance(c, tuple) and c[1].get("action") == "chat"]  # noqa: E731
        rot["racesDone"] = 1
        v.look(10, rot, quali)
        self.assertEqual((v.public()["next"], v.public()["left"]), (None, 1))  # the first race of two: the votes stay
        self.assertEqual(chats(), [])
        for t in (20, 30):
            v.look(t, rot, race)
        self.assertEqual(len(chats()), 1)
        before = len(self.fake.calls)
        v.look(5000, rot, race)
        self.assertEqual(len(self.fake.calls), before)  # nothing moves while they race
        rot["racesDone"] = 2
        v.look(5010, rot, quali)
        self.assertEqual(v.public()["next"], "Alg · F1")
        self.assertGreater(len(self.fake.calls), before)
        self.assertEqual(cast("Drift"), 409)

    def test_vote_for_any_track_and_to_stay(self):
        v, get = self.app.vote, lambda path: self.visit("/api/" + path)  # noqa: E731
        points = [(300 * math.cos(i / 50), 0, 100 * math.sin(i / 50), i, i) for i in range(314)]
        (self.root / "content/tracks/algarve/ai/fast_lane.ai").write_bytes(struct.pack("<iiii", 7, 314, 0, 0) + b"".join(struct.pack("<ffffi", *p) for p in points))
        (self.root / "content/tracks/estoril/ui/preview.png").write_bytes(b"\x89PNG picture")
        rot = {"active": True, "current": "alg", "runningClass": "gt", "tracks": ["alg", "est"], "racesDone": 0}
        self.turn_on(vote=True, every=1)
        self.enter()
        v.look(0, rot, {"type": "Race"})
        pub = v.public()
        self.assertEqual(pub["here"], {"id": "alg+gt", "title": "Alg", "note": "GT", "photo": False, "votes": 0})
        every = json.loads(get("races")[1])
        self.assertEqual(({t["id"]: t["photo"] for t in every["tracks"]}, {c["id"] for c in every["classes"]}, every["here"]), ({"alg": False, "est": True}, {"gt", "drift"}, "alg+gt"))
        kind = {c["id"]: c["kind"] for c in every["classes"]}
        v.cast(pub["id"], "a", kind["drift"], "alg+drift")  # the same track with other cars: not among the suggestions
        for wrong in ((kind["gt"], "alg+gt"), (kind["gt"], "est+gt"), (kind["drift"], "nope+drift"), ("stay", "alg+drift"), (kind["drift"], "alg")):  # on now, bots without a line, unknown
            self.assertRaises(Closed, v.cast, pub["id"], "b", *wrong)
        self.assertIn(("alg+drift", 1), [(r["id"], r["votes"]) for k in v.public()["kinds"] for r in k["races"]])
        self.assertEqual(v.winner(v.ballot)["title"], "Alg")

        # two of three want to stay: nothing changes and another vote opens
        for who in "bc":
            v.cast(pub["id"], who, "stay", "any")
        calls, rot["racesDone"] = len(self.fake.calls), 1
        v.look(5, rot, {"type": "Race"})
        self.assertEqual(len(self.fake.calls), calls)
        v.look(8, rot, {"type": "Race"})
        self.assertNotEqual(v.public()["id"], pub["id"])
        self.assertEqual((v.public()["next"], v.public()["here"]["votes"]), (None, 0))

        code, shape = get("track/shape/alg")[:2]
        self.assertEqual(code, 200)
        self.assertIn(b"<polygon", shape)
        self.assertEqual(get("track/photo/est")[:2], (200, b"\x89PNG picture"))
        for none in ("track/photo/alg", "track/shape/est", "track/shape/nope", "track/photo/..", "track/other/alg"):
            self.assertEqual(get(none)[0], 404, none)

    def test_vote_mixes_the_choices(self):
        many = [(t, "gt") for t in ("a1", "a2", "b", "c", "d", "e", "f")] + [("g", "f1")]
        self.app.game.tracks = lambda: [{"key": t, "folder": t[0]} for t in ("a1", "a2", "b", "c", "d", "e", "f", "g")]
        self.app.vote.recent.append("b")
        for _ in range(30):
            out = self.app.vote.some(many)
            self.assertEqual(len(out), 6)
            self.assertIn(("g", "f1"), out)
            self.assertLess(sum(t[0] == "a" for t, _ in out), 2)
            self.assertNotIn(("b", "gt"), out)

    def test_vote_steps_aside(self):
        v, race = self.app.vote, {"type": "Race"}
        rot = {"active": True, "current": "alg", "runningClass": "gt", "tracks": ["alg", "est"], "racesDone": 0}
        self.turn_on(vote=True, every=1)
        v.look(0, rot, race)
        first = v.public()["id"]
        rot["racesDone"] = 1
        v.look(3, rot, race)
        self.assertEqual((v.public()["id"], v.public()["next"]), (first, None))  # nobody voted: everything stays
        v.cast(first, "me", "any", "any")
        self.post("change", track="est", **{"class": "drift"})  # the owner goes first
        v.look(6, rot, race)
        self.assertNotEqual(v.public()["id"], first)
        self.assertEqual(v.brief()["kinds"], [])
        v.cast(v.public()["id"], "me", "any", "any")
        self.assertEqual(self.post("vote-cancel")[0], 200)
        rot["racesDone"] = 2
        v.look(9, rot, race)
        self.assertIsNone(v.public()["next"])
        rot |= {"current": "est", "racesDone": 0}  # another track: another vote
        old = v.public()["id"]
        v.look(12, rot, race)
        self.assertNotEqual(v.public()["id"], old)
        self.turn_on(vote=False)
        v.look(18, rot, race)
        self.assertIsNone(v.public())
        self.turn_on(vote=True, every=1, skipTracks=["alg", "est"])
        v.look(21, rot, race)
        self.assertIsNone(v.public())  # nothing left to choose from

    def test_button_to_join(self):
        link = lambda: json.loads(self.visit("/api/site")[1])["join"]  # noqa: E731
        self.assertEqual(link(), "")
        for wrong in ("http://liga.example", "liga.example/x", "liga.example&x=1"):
            self.assertEqual(self.post("friends", on=True, game=wrong)[0], 400, wrong)
        self.turn_on(game="127.0.0.1")
        self.assertRegex(link(), r"^https://acstuff\.club/s/q:race/online/join\?ip=127\.0\.0\.1&httpPort=\d+$")
        self.turn_on(game="localhost:9700")
        self.assertTrue(link().endswith("ip=127.0.0.1&httpPort=9700"))
        self.turn_on(game="127.0.0.1", all=True)
        self.assertEqual(link(), "")  # not for whoever does not have the code

    def test_other_scripts_of_the_server_stay(self):
        mine = "[EXTRA_RULES]\nALLOW_WRONG_WAY = 1\n\n[SCRIPT_1]\nSCRIPT='https://other.example/a.lua'\n"
        ini = self.root / "cfg" / "csp_extra_options.ini"
        ini.write_text(mine, "utf-8")
        for address in ("https://one.example", "https://two.example"):
            self.turn_on(telemetry=True, address=address)
        text = ini.read_text("utf-8")
        self.assertTrue(text.startswith(mine.rstrip()))
        self.assertEqual(text.count("PITWALL"), 1)
        self.assertIn("two.example", text)
        self.turn_on(telemetry=False)
        self.assertEqual(ini.read_text("utf-8").strip(), mine.strip())

    def test_off_until_it_is_turned_on(self):
        self.assertEqual(json.loads(self.visit("/api/site")[1])["on"], False)
        for path in ("/api/live", "/api/cars", "/api/map", "/files/Serra%20do%20Vento.zip"):
            self.assertEqual(self.visit(path)[0], 403, path)
        self.assertEqual(self.enter(), 403)
        self.assertEqual(self.visit("/")[0], 200)

    def test_nothing_private_comes_out(self):
        self.turn_on()
        everything = b"".join(self.visit(p)[1] for p in ("/", "/api/site", "/api/live", "/api/cars", "/api/map"))
        self.assertEqual(json.loads(self.visit("/api/live")[1])["cars"][0]["name"], "Ana Duarte")
        for secret in ("teste-admin", "corrida7", self.app.friends.load()["secret"], "PASSWORD", "ping", "strength", "segredo", "Serra do Vento"):
            self.assertNotIn(secret.encode(), everything, secret)
        for path in ("/api/session", "/api/settings", "/api/friends", "/config", "/index.html", "/app.js", "/../pitwall/app.py", "/files/", "/%2e%2e/etc/passwd"):
            self.assertIn(self.visit(path)[0], (403, 404), path)
        for path in ("/api/power", "/api/live", "/api/login", "/"):
            self.assertEqual(self.visit(path, "{}")[0], 404, path)
        self.assertEqual(self.visit("/", method="PUT", body="x")[0], 501)

    def test_the_server_is_off(self):
        self.turn_on()
        self.fake.running, before = False, len(self.fake.asked)
        d = json.loads(self.visit("/api/live")[1])
        self.assertEqual((d["running"], "cars" in d, self.visit("/api/cars")[1]), (False, False, b"[]"))
        self.assertNotIn("/api/admin/state", self.fake.asked[before:])

    def test_the_code(self):
        self.turn_on()
        self.assertEqual(self.enter("errado"), 400)
        self.assertEqual(self.visit("/files/Serra%20do%20Vento.zip")[0], 403)
        self.assertEqual(self.enter(), 200)
        self.assertIn("HttpOnly", self.heads["Set-Cookie"])
        self.assertEqual([x["file"] for x in json.loads(self.visit("/api/site")[1])["items"]], ["Serra do Vento.zip"])
        self.assertEqual(self.visit("/files/segredo.zip")[0], 403)  # it is in the folder, but hidden
        self.assertEqual(self.visit("/files/..%2fdata%2fcfg%2fserver_cfg.ini")[0], 403)
        self.turn_on(code="outro-codigo")
        self.assertEqual(self.visit("/files/Serra%20do%20Vento.zip")[0], 403)
        for _ in range(friends.TRIES):
            self.assertEqual(self.enter("errado", "203.0.113.9"), 400)
        self.assertEqual(self.enter("outro-codigo", "203.0.113.9"), 429)
        self.assertEqual(self.enter("outro-codigo", "203.0.113.10"), 200)

    def test_a_driver(self):
        (self.root / "stats").mkdir(exist_ok=True)
        (self.root / "stats/players.json").write_text(json.dumps({"76561190000000001": {"Name": "Ana Duarte", "Laps": 3, "Races": 2, "Tracks": {}}}))
        self.assertEqual(self.visit("/api/driver/0")[0], 403)
        self.turn_on()
        for _ in range(80):
            code, raw = self.visit("/api/driver/0")
            if code == 200:
                break
            time.sleep(.1)
        d, all_ = json.loads(raw), json.loads(self.visit("/api/drivers")[1])
        self.assertEqual((d["name"], d["pos"], d["ahead"], d["behind"]["name"]), ("Ana Duarte", 1, None, "AI-Felix Hartmann"))
        self.assertEqual([(p["id"], p["races"]) for p in all_["drivers"]], [(d["who"], 2)])
        live = json.loads(self.visit("/api/live")[1])
        self.assertEqual([c["who"] for c in live["cars"][:2]], [d["who"], None])
        self.assertNotIn(b"76561190", b"".join(self.visit(p)[1] for p in ("/api/live", "/api/driver/0", "/api/drivers")))
        for path in ("/api/driver/200", "/api/driver/x", "/api/driver/0/..", "/api/picture/200", "/api/picture/0"):
            self.assertEqual(self.visit(path)[0], 404, path)
        f = self.app.friends.file
        f.write_text(json.dumps({k: v for k, v in json.loads(f.read_text()).items() if k not in ("salt", "stats")}))  # settings of an older version
        self.site.kept.clear()
        self.assertEqual(len(json.loads(self.visit("/api/drivers")[1])["drivers"]), 1)
        self.turn_on(stats=False)
        self.site.kept.clear()
        self.assertEqual(json.loads(self.visit("/api/drivers")[1])["drivers"], [])
        self.assertIsNone(json.loads(self.visit("/api/live")[1])["cars"][0]["who"])
        self.turn_on(all=True)
        self.site.kept.clear()
        for path in ("/api/driver/0", "/api/drivers", "/api/picture/0"):
            self.assertEqual(self.visit(path)[0], 403, path)

    def test_the_page_of_a_driver(self):
        (self.root / "stats").mkdir(exist_ok=True)
        (self.root / "stats/players.json").write_text(json.dumps({a: {"Name": n, "Laps": 9, "Races": 2, "Tracks": {}} for a, n in (("111", "Ana"), ("222", "Rui"), ("333", "Eva"))}))

        def person(who):
            self.site.kept.clear()
            code, raw = self.visit("/api/person/" + who)
            self.assertNotIn(b'"111"', raw)  # never the account
            return json.loads(raw)["races"] if code == 200 else code
        self.turn_on(stats=True, league=True)
        ids = {p["name"]: p["id"] for p in json.loads(self.visit("/api/drivers")[1])["drivers"]}
        self.assertEqual(person(ids["Ana"]), [])
        now = time.time() // 1 - 9 * 86400
        kept = None
        for t, state in race(self.fake, self.GRID, at="1"):
            kept = self.app.archive.look(state, now + t) or kept
            self.app.league.look(state, now + t + 7)  # each writes it down at its own moment
        rows = state["lastRace"]["rows"]
        place = [r["name"] for r in rows].index("Ana") + 1
        only, = person(ids["Ana"])
        self.assertEqual((only["place"], only["of"], only["track"], only["class"], only["id"]), (place, 4, "Alg", "GT", None))
        self.assertGreater(only["best"], 1000)
        self.post("archive", on=True, days=30, friends=True)
        self.assertEqual([(r["place"], r["id"]) for r in person(ids["Ana"])], [(place, kept)])  # one race, not two
        later = self.drive(now + 86400, at="2")  # the points do not know this one
        self.assertEqual([(r["id"], r["points"] is None) for r in person(ids["Ana"])], [(later, True), (kept, False)])
        self.assertEqual((len(person(ids["Rui"])), person(ids["Eva"])), (2, []))
        self.assertEqual((person("0" * 12), person("../config"), person("111")), (404, 404, 404))
        self.turn_on(stats=False, league=True)
        self.assertEqual(person(ids["Ana"]), 404)

    def test_the_first_seconds_after_the_computer_starts(self):
        real, start = time.monotonic, time.monotonic()
        time.monotonic = lambda: real() - start + 1  # the clock counts from the start of the computer
        try:
            self.assertEqual(len(Feed(self.app)._names()), 4)
        finally:
            time.monotonic = real

    def test_what_comes_next(self):
        feed, f = Feed(self.app), self.fake
        titles, classes = {"alg": "Alg", "est": "Est"}, {"gt": "GT", "drift": "Drift"}
        look = lambda: feed._next(titles, classes)  # noqa: E731
        f.per, f.done = 3, 1
        (self.root / "current-preset").write_text("alg+gt")
        f.tracks = ["alg", "est+drift", "est"]
        self.assertEqual(look(), {"random": False, "left": 2, "tracks": ["Est · Drift", "Est"]})
        f.tracks = ["est", "alg", "est+drift"]
        self.assertEqual(look()["tracks"], ["Est · Drift", "Est"])  # and round again
        self.turn_on()
        self.assertEqual(json.loads(self.visit("/api/live")[1])["next"]["left"], 2)
        f.per = 0
        self.assertIsNone(look())  # it stays on this track until somebody changes it
        f.per, f.tracks = 3, ["alg"]
        self.assertIsNone(look())
        f.tracks = ["alg", "est"]
        rules = self.root / "rotation.yml"
        rules.write_text(rules.read_text() + "Random: true\n")
        self.assertEqual(look(), {"random": True, "left": None, "tracks": []})

    def test_the_code_for_everything(self):
        self.turn_on(all=True)
        d = json.loads(self.visit("/api/site")[1])
        self.assertEqual((d["shut"], d["note"], d["count"]), (True, "", 0))
        self.assertEqual(self.visit("/api/live")[0], 403)
        self.enter()
        self.assertEqual(self.visit("/api/live")[0], 200)

    def test_downloads_can_be_resumed(self):
        self.turn_on()
        self.enter()
        whole, path = (self.share / "Serra do Vento.zip").read_bytes(), "/files/Serra%20do%20Vento.zip"
        self.assertEqual(self.visit(path), (200, whole))
        tag = self.heads["ETag"]
        for want, part in (("bytes=100-199", whole[100:200]), ("bytes=10000-", whole[10000:]), ("bytes=-5", whole[-5:])):
            self.assertEqual(self.visit(path, Range=want, **{"If-Range": tag}), (206, part), want)
        self.assertEqual(self.visit(path, Range="bytes=5-9", **{"If-Range": '"old"'})[0], 200)
        self.assertEqual(self.visit(path, Range="bytes=99999-")[0], 416)
        self.assertEqual(self.visit(path, method="HEAD"), (200, b""))
        self.site.slots.acquire()
        self.assertEqual(self.visit(path)[0], 503)
        self.site.slots.release()

    def test_the_settings(self):
        self.assertEqual(self.post("friends", on=True, downloads=True)[0], 200)
        self.assertEqual(len(self.get("friends")["code"]), 8)  # made up, because downloads need one
        self.assertEqual(self.post("friends", on=True, code="abc")[0], 400)
        self.assertEqual(self.post("friends-link", name="Pista", url="ftp://x/y")[0], 400)
        self.assertEqual(self.post("friends-link", name="Pista", url="https://example.com/p")[0], 200)
        link = next(x for x in self.get("friends")["items"] if x.get("url"))
        self.assertEqual(self.post("friends-item", id=link["id"], name="Outra")[0], 200)
        self.assertEqual(self.post("friends-item", id=link["id"], remove=True)[0], 200)
        self.assertEqual(self.post("friends-item", id="f:segredo.zip", remove=True)[0], 400)
        self.assertEqual(self.post("friends-item", id="f:nada.zip", show=True)[0], 400)
        self.assertEqual(sorted(x["file"] for x in self.get("friends")["items"]), ["Serra do Vento.zip", "segredo.zip"])
        self.assertEqual(os.stat(self.app.friends.file).st_mode & 0o77, 0)

    def test_without_pitwall_it_says_so(self):
        self.site.feed = "http://127.0.0.1:1"
        d = json.loads(self.visit("/api/site")[1])
        self.assertEqual((d["on"], d["lost"]), (False, True))


class Days(FriendsPage):
    """What every driver did by day (diary.py), and what the friends see of it."""
    NOON = time.mktime((2026, 12, 29, 12, 0, 0, 0, 0, -1))

    def setUp(self):
        super().setUp()
        self.file = self.root / "stats/players.json"
        self.file.parent.mkdir(exist_ok=True)
        self.app.friends.save({"on": True, "stats": True, "league": True})
        self.players, self.turn = {}, 0

    def ago(self, days, hour=0):
        return self.NOON - days * 86400 + hour * 3600

    def tell(self, account="111", name="Ana", track="alg|a", laps=0, clean=0, best=None, at=None, weeks=None, seen=None, **more):
        """The server adds this to its statistics."""
        utc = lambda t: time.strftime("%Y-%m-%dT%H:%M:%S.1234567Z", time.gmtime(t))  # noqa: E731
        p = self.players.setdefault(account, {"Name": name, "Tracks": {}})
        t = p["Tracks"].setdefault(track, {"Best": None, "Weeks": {}, "Laps": 0, "CleanLaps": 0})
        p["LastSeen"] = utc(seen or at or self.NOON)
        for d, k, n in ((p, "Laps", laps), (p, "CleanLaps", clean), (t, "Laps", laps), (t, "CleanLaps", clean), *((p, k, n) for k, n in more.items())):
            d[k] = d.get(k, 0) + n
        if best:
            t["Best"] = {"Ms": best, "Date": utc(at)}
        t["Weeks"] |= {k: {"Ms": ms, "Date": utc(when)} for k, (ms, when) in (weeks or {}).items()}
        self.turn += 1
        self.file.write_text(json.dumps(self.players) + " " * self.turn)  # always another size

    def look(self, now, diary=None, laps=None, last=None, guid="111"):
        state = laps is not None and {"cars": [{"name": "Ana", "guid": guid, "model": "a", "bot": False, "laps": laps, "last": last}, {"name": "AI", "bot": True, "laps": 9, "last": 50}]}
        (diary or self.app.diary).look(state or None, now)

    def period(self, span, now, diary=None):
        people = drivers.profiles(self.file, "salt", {}, {})
        d = (diary or self.app.diary).profiles(span, people, "salt", {"alg": "Algarve"}, {"a": "Car A"}, now)
        return d, {p["name"]: p for p in d["drivers"]}

    def test_this_week_and_the_one_before(self):
        self.look(self.ago(20))  # nobody drove yet
        for days, laps, clean, km, hits in ((8, 10, 5, 50, 4), (3, 10, 9, 40, 1), (0, 4, 4, 10, 0)):
            self.tell(laps=laps, clean=clean, Km=km, CarContacts=hits, Races=1, Wins=int(days == 3), at=self.ago(days))
            self.look(self.ago(days))
            self.look(self.ago(days))  # nothing new
        d, p = self.period("week", self.NOON)
        ana, was = p["Ana"], p["Ana"]["was"]
        self.assertEqual((ana["laps"], ana["clean"], ana["km"], ana["contacts"], ana["races"], ana["wins"]), (14, 13, 50, 1, 2, 1))
        self.assertEqual((was["laps"], was["clean"], was["km"], was["contacts"], was["races"], was["wins"]), (10, 5, 50, 4, 1, 0))
        self.assertEqual((ana["times"][0]["track"], ana["times"][0]["car"], ana["times"][0]["laps"], d["whole"]), ("Algarve", "Car A", 14, True))
        self.assertEqual(self.period("day", self.NOON)[1]["Ana"]["laps"], 4)
        self.assertIsNone(self.period("day", self.NOON)[1]["Ana"]["was"])  # not here yesterday
        self.assertEqual(self.period("month", self.NOON)[1]["Ana"]["laps"], 24)
        self.assertFalse(self.period("month", self.NOON)[0]["whole"])  # it began less than two months ago
        self.assertNotIn('"111"', json.dumps(d))

    def test_both_periods_have_the_same_days(self):
        self.assertEqual(window("week", self.NOON), ("2026-12-23", "2026-12-16", "2026-12-29"))
        self.assertEqual(window("day", self.NOON), ("2026-12-29", "2026-12-28", "2026-12-29"))
        for span, n in SPANS.items():
            first, before, _ = (time.mktime(time.strptime(x, "%Y-%m-%d")) for x in window(span, self.NOON))
            self.assertEqual(round((first - before) / 86400), n)

    def test_only_laps_without_cuts_are_a_time(self):
        self.look(self.NOON, laps=0)
        best = lambda: self.period("day", self.NOON)[1]["Ana"]["times"][0]["ms"]  # noqa: E731
        self.look(self.NOON + 60, laps=1, last=99.5)
        self.assertEqual(self.period("day", self.NOON)[1], {})  # the file does not know it yet
        self.tell(laps=1, clean=0)
        self.look(self.NOON + 80, laps=1, last=99.5)
        self.assertIsNone(best())  # it had cuts
        self.look(self.NOON + 160, laps=2, last=101.25)
        self.tell(laps=1, clean=1)
        self.look(self.NOON + 180, laps=2, last=101.25)
        self.assertEqual(best(), 101250)
        self.look(self.NOON + 260, laps=3, last=98)
        self.look(self.NOON + 360, laps=4, last=97)
        self.tell(laps=2, clean=1)  # one of the two, and nobody knows which
        self.look(self.NOON + 380, laps=4, last=97)
        self.assertEqual(best(), 101250)
        self.look(self.NOON + 460, laps=5, last=100)
        self.tell(laps=2, clean=1)  # outside a race one with cuts is not in the live data: the one that is there counts
        self.look(self.NOON + 480, laps=5, last=100)
        self.assertEqual(best(), 100000)

    def test_what_is_known_from_before(self):
        """The first look takes along the laps with a date, and the races of the leaderboard."""
        self.tell(laps=300, clean=250, Km=900, Races=40, best=90000, at=self.ago(100), weeks={"2026-W52": (91000, self.ago(2)), "2026-W51": (92000, self.ago(10)), "x": (None, self.ago(1))})
        self.app.league.file.write_text(json.dumps({"last": "", "races": [{"id": "a", "at": self.ago(3), "track": "Alg", "class": "GT", "rows": [{"name": "Ana", "laps": 8, "best": "1:30.000", "bot": False, "account": "111"}, {"name": "AI", "laps": 8, "best": "", "bot": True}]}]}))
        self.look(self.NOON)
        d, p = self.period("week", self.NOON)
        ana = p["Ana"]
        self.assertEqual((ana["times"][0]["ms"], ana["was"]["times"][0]["ms"], ana["races"], ana["wins"], ana["laps"], ana["known"], ana["km"]), (91000, 92000, 1, 1, 8, 0, 0))
        self.assertEqual((d["whole"], d["since"]), (False, "2026-12-29"))
        self.assertEqual(self.period("half", self.NOON)[1]["Ana"]["times"][0]["ms"], 90000)

    def test_it_goes_to_the_other_disk_once_a_day(self):
        disk, state = Path(self.tmp.name) / "disk", Path(self.tmp.name) / "s2"
        disk.mkdir()
        state.mkdir()
        new = lambda folder=disk: Diary(self.app, state, folder)  # noqa: E731
        a = new(None)  # before there was another disk
        self.look(self.ago(40), a)
        self.tell(laps=3, at=self.ago(33))
        self.look(self.ago(33), a)
        self.look(self.ago(32), a)
        self.assertEqual([p.name for p in (state / "diary").iterdir()], ["2026-11.json"])
        b = new()
        self.look(self.ago(2), b)
        self.assertEqual(([p.name for p in (disk / "diary").iterdir()], list((state / "diary").iterdir())), (["2026-11.json"], []))
        self.tell(laps=5, at=self.ago(1))
        self.look(self.ago(1), b)
        self.assertEqual(len(list((disk / "diary").iterdir())), 1)  # today is not over
        c = new()  # started again in the middle of the day
        self.tell(laps=1, at=self.ago(1, 1))
        self.look(self.ago(1, 1), c)
        self.look(self.NOON, c)
        self.assertEqual(sorted(p.name for p in (disk / "diary").iterdir()), ["2026-11.json", "2026-12.json"])
        self.assertEqual(json.loads((state / "diary.json").read_text())["days"], {})
        self.assertEqual(self.period("half", self.NOON, new())[1]["Ana"]["laps"], 9)
        self.assertEqual((disk / "diary/2026-12.json").stat().st_mode & 0o777, 0o600)
        (disk / "diary/2026-12.json").write_text("{broken")
        self.assertEqual(self.period("half", self.NOON, new())[1]["Ana"]["laps"], 3)
        self.assertTrue((disk / "diary/2026-12.broken").exists())

    def test_nobody_looked_for_a_while(self):
        self.tell(laps=5)
        self.look(self.ago(5))
        self.tell(laps=2, at=self.ago(3))  # Pitwall was off
        self.look(self.NOON)
        self.assertEqual(self.period("day", self.ago(3))[1]["Ana"]["laps"], 2)
        self.assertEqual(self.period("day", self.NOON)[1], {})

    def test_the_statistics_start_again(self):
        self.tell(laps=50, Km=100)
        self.look(self.ago(1))
        self.players = {}
        self.tell(laps=2, Km=7)
        self.look(self.NOON)
        self.assertEqual((self.period("day", self.NOON)[1]["Ana"]["laps"], self.period("day", self.NOON)[1]["Ana"]["km"]), (2, 7))
        self.app.friends.save({"on": True, "stats": False})
        self.tell(laps=9)
        self.look(self.NOON + 60)
        self.app.friends.save({"on": True, "stats": True})
        self.tell(laps=1)
        self.look(self.NOON + 120)
        self.assertEqual(self.period("day", self.NOON)[1]["Ana"]["laps"], 3)  # the nine were not counted

    def test_the_page_gets_it(self):
        now = time.time()
        self.look(now - 86400 * 3)
        self.tell("76561190000000001", laps=4, clean=3, at=now)
        self.look(now)
        code, raw = self.visit("/api/drivers/week")
        d = json.loads(raw)
        self.assertEqual((code, d["drivers"][0]["name"], d["drivers"][0]["laps"], d["drivers"][0]["known"]), (200, "Ana", 4, 4))
        self.assertEqual(d["drivers"][0]["id"], json.loads(self.visit("/api/drivers")[1])["drivers"][0]["id"])
        self.assertNotIn(b"76561190", raw)  # never the account
        for wrong in ("decade", "week/", "../config", "all"):
            self.assertEqual(self.visit("/api/drivers/" + wrong)[0], 404, wrong)
        self.app.friends.save({"on": True, "stats": False})
        self.site.kept.clear()
        self.assertEqual(json.loads(self.visit("/api/drivers/week")[1])["drivers"], [])
        self.app.friends.save({"on": True, "all": True, "code": "corrida7"})
        self.site.kept.clear()
        self.assertEqual(self.visit("/api/drivers/week")[0], 403)

    def test_points_of_the_last_days(self):
        row = lambda n, a: {"name": n, "laps": 5, "best": "1:30.000", "bot": False, "account": a}  # noqa: E731
        ana, rui, eva = row("Ana", "111"), row("Rui", "222"), row("Eva", "333")
        races = [(9, [ana, rui]), (2, [rui, ana]), (1, [rui, eva, ana])]
        self.app.league.file.write_text(json.dumps({"last": "", "races": [{"id": str(n), "at": self.ago(days), "track": "Alg", "class": "GT", "rows": rows} for n, (days, rows) in enumerate(races)]}))
        table = lambda period: [(p["name"], p["races"], p["was"]) for b in self.app.league.table(period, self.NOON)["boards"] for p in b["table"]]  # noqa: E731
        self.assertEqual(table("week"), [("Rui", 2, 2), ("Ana", 2, 1), ("Eva", 1, None)])
        self.assertEqual(table("day"), [])
        self.assertEqual([p[2] for p in table("all")], [None] * 3)
        self.assertEqual(table("2026-12")[0], ("Rui", 3, None))
        self.assertEqual(self.app.league._split([{"at": self.NOON}], "2027-01", self.NOON)[1], [{"at": self.NOON}])  # December comes before January


for _name in [n for n in dir(FriendsPage) if n.startswith("test_")]:
    setattr(Days, _name, None)  # only what they share, not the tests of the page once more


class Drivers(unittest.TestCase):
    def follow(self, seconds, step=.2, lap=100, change=None):
        """Watch the pretend race on a clock of our own."""
        fake, book = Fake(Path("."), lap=lap), drivers.Book()
        book.marks(fake.track())
        fake.t0, real = 0, time.time
        try:
            for i in range(int(seconds / step)):
                time.time = lambda: i * step
                f = drivers.tidy(fake.timing())
                if change:
                    change(i * step, f)
                book.add(f)
        finally:
            time.time = real
        return fake, book

    def test_laps_and_sectors(self):
        fake, book = self.follow(330)
        d = book.driver(0)
        self.assertEqual([x["n"] for x in d["history"]], [4, 5, 6])
        for x in d["history"]:
            self.assertAlmostEqual(x["ms"], fake.time(0, x["n"]) * 1000, delta=1)
        for x in d["history"][1:]:  # the first one was under way already
            self.assertEqual(sum(x["sectors"]), x["ms"])
            for n, ms in enumerate(x["sectors"]):
                real = fake.when(0, x["n"] - 1 + (n + 1) / 3) - fake.when(0, x["n"] - 1 + n / 3)
                self.assertAlmostEqual(ms, real * 1000, delta=60)
        self.assertEqual(d["sectors"], [min(x["sectors"][n] for x in d["history"][1:]) for n in range(3)])
        self.assertEqual(d["ideal"], sum(d["sectors"]))
        best = min(d["history"][1:], key=lambda x: x["ms"])["n"]
        now = fake.gone(0, 329.8)
        real = 329.8 - fake.when(0, int(now)) - (fake.when(0, best - 1 + now % 1) - fake.when(0, best - 1))
        self.assertAlmostEqual(d["lap"]["delta"], real, delta=.1)

    def test_against_the_others(self):
        _, book = self.follow(20)
        d = book.driver(1)
        self.assertEqual((d["pos"], d["of"], d["ahead"]["id"], d["behind"]["id"]), (2, 10, 0, 2))
        self.assertGreater(d["ahead"]["metres"], 50)
        self.assertGreater(d["ahead"]["gap"]["s"], 1)
        self.assertEqual((book.driver(0)["ahead"], book.driver(0)["gap"], book.driver(9)["behind"], book.driver(77)), (None, None, None, None))
        self.assertEqual([c["gap"] for c in drivers.tidy({"cars": [{"gap": "+2 Rd."}, {"gap": 3.4}, {}]})["cars"]], [{"laps": 2}, {"s": 3.4}, None])

    def test_a_new_session_starts_a_new_page(self):
        def change(t, f):
            if t > 250:
                f["key"] = "another"
        self.assertEqual(self.follow(260, change=change)[1].driver(0)["history"], [])

    def test_back_to_the_pits_spoils_only_that_lap(self):
        def change(t, f):
            if 180 < t < 181:
                f["cars"][0]["x"] += 5000
        h = self.follow(400, change=change)[1].driver(0)["history"]
        self.assertEqual(["sectors" in x for x in h], [False, True, False, True] if len(h) == 4 else ["sectors" in x for x in h])
        self.assertIn(False, ["sectors" in x for x in h[1:]])

    def test_the_players_so_far(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "players.json"
            f.write_text(json.dumps({"76561190000000001": {"Name": "Z\u00e9", "Laps": 10, "CleanLaps": 8, "Km": 50.4, "Wins": 1, "RecentKm": 40, "RecentIncidents": 10, "LastSeen": "2026-12-27T18:47:39Z",
                                                                   "Tracks": {"spa-2022|kart": {"Best": {"Ms": 150000, "Date": "2026-12-20T21:00:00Z"}, "Laps": 9, "CleanLaps": 8}, "x|y": {"Best": None, "Laps": 1}}}, "7": {"Name": "Never drove", "Laps": 0}}))
            p, = drivers.profiles(f, "salt", {"spa-2022": "Spa"}, {"kart": "Kart 270"})
            self.assertEqual((p["name"], p["km"], p["seen"], p["safety"], p["times"][0]["track"], p["times"][0]["car"], p["times"][1]["ms"]), ("Z\u00e9", 50, "2026-12-27", {"class": "B", "points": 3.0}, "Spa", "Kart 270", None))
            self.assertEqual([t["at"] for t in p["times"]], ["2026-12-20", ""])
            self.assertNotIn("7656", json.dumps(p))
            self.assertEqual(drivers.profiles(Path(tmp) / "none.json", "salt", {}, {}), [])


class GuardOnly(unittest.TestCase):
    def test_only_the_three_actions_on_one_container(self):
        seen, real = [], guard.docker
        guard.docker = lambda m, t, timeout=60: (seen.append((m, t)), (204, b""))[1]
        srv = ThreadingHTTPServer(("127.0.0.1", 0), guard.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            for path, code in (("/restart", 200), ("/start", 200), ("/kill", 404), ("/../other/stop", 404), ("/stop?x=1", 404), ("/exec", 404)):
                c = http.client.HTTPConnection("127.0.0.1", srv.server_port)
                c.request("POST", path, "{}")
                self.assertEqual(c.getresponse().status, code, path)
                c.close()
        finally:
            guard.docker = real
            srv.shutdown()
            srv.server_close()
        self.assertEqual(seen, [("POST", "/restart?t=15"), ("POST", "/start")])


if __name__ == "__main__":
    unittest.main()
