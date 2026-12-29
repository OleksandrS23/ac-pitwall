"""The normal AssettoServer, with a pretend one that speaks its protocols."""
import json
import os
import socket
import struct
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
from fake_plain import NONE, FakePlain, free_port, until  # noqa: E402
from pitwall import files, league, plain  # noqa: E402
from pitwall.app import App  # noqa: E402
from pitwall.drivers import tidy  # noqa: E402
from pitwall.feed import Feed  # noqa: E402
from pitwall.files import BadRequest, ini_read, yaml_list, yaml_read  # noqa: E402
from pitwall.plain_files import is_plain  # noqa: E402
from pitwall.remote import Offline  # noqa: E402
from pitwall.stats import Stats  # noqa: E402

CONFIG = """; my own server
[SERVER]
NAME=Friends | {track} | {class}
CARS=a;b
TRACK=csp/2144/../oval
CONFIG_TRACK=
PASSWORD=entra
ADMIN_PASSWORD=teste-admin
MAX_CLIENTS=3
WELCOME_MESSAGE=cfg/hello.txt

[RACE]
LAPS=2

[WEATHER_0]
GRAPHICS=3_clear
BASE_TEMPERATURE_AMBIENT=20

[WEATHER_1]
GRAPHICS=7_heavy_clouds
"""
ENTRIES = "[CAR_0]\nMODEL=a\nSKIN=red\nGUID=76561190000000009\n\n[CAR_1]\nMODEL=b\nSKIN=blue\n\n[CAR_2]\nMODEL=a\nSKIN=red\nAI=auto\n"
ANA, RUI = "76561190000000001", "76561190000000002"


def lane(points):
    return struct.pack("<iiii", 7, len(points), 0, 0) + b"".join(struct.pack("<ffffi", x, 0, z, i * 10.0, i) for i, (x, z) in enumerate(points))


def make(root, udp=11000):
    def put(rel, text):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())
    put("cfg/server_cfg.ini", CONFIG.replace("[RACE]", f"UDP_PLUGIN_LOCAL_PORT={udp}\n\n[RACE]"))
    put("cfg/entry_list.ini", ENTRIES)
    put("cfg/hello.txt", "Olá!\n")
    put("cfg/extra_cfg.yml", f"# mine\nRconPort: {free_port()}\nServerDescription: hi\nIgnoreConfigurationErrors:\n  MissingTrackParams: false\n---\n!SomePlugin\nRconPort: 1\n")
    for t in ("oval", "park"):
        put(f"content/tracks/{t}/ui/ui_track.json", '{"name": "' + t.title() + ' Ring", "country": "Portugal", "pitboxes": "20"}')
        put(f"content/tracks/{t}/data/surfaces.ini", "")
    put("content/tracks/oval/ai/fast_lane.ai", lane([(0, 0), (100, 0), (100, 100), (0, 100)]))
    put("content/tracks/oval/data/sections.ini", "[SECTION_0]\nIN=0.2\nOUT=0.4\nTEXT=Bend\n")
    for c in "ab":
        put(f"content/cars/{c}/data.acd", "x")


class Kind(unittest.TestCase):
    def test_which_server(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ):
            os.environ.pop("AC_SERVER", None)
            root = Path(tmp)
            self.assertFalse(is_plain(root))  # nothing there yet
            (root / "cfg").mkdir()
            (root / "cfg/server_cfg.ini").write_text(CONFIG)
            self.assertTrue(is_plain(root))
            for rel in ("rotation.yml", "cfg/plugin_bot_driver_cfg.yml", "cfg/plugin_web_portal_cfg.yml"):
                (root / rel).write_text("")
                self.assertFalse(is_plain(root), rel)
                (root / rel).unlink()
            (root / "rotation.yml").write_text("")
            (root / "cfg/pitwall_base.ini").write_text("")
            self.assertTrue(is_plain(root))
            os.environ["AC_SERVER"] = "ai-race"
            self.assertFalse(is_plain(root))

    def test_files_of_ai_race_stay(self):
        """Somebody who changes servers keeps the tracks and classes."""
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, AC_SERVER="assettoserver"):
            root = Path(tmp) / "data"
            make(root)
            for rel, text in (("presets/tracks/p/server_cfg.ini", "[SERVER]\nTRACK=park\nCONFIG_TRACK=\n"), ("presets/classes/gt/entry_list.ini", "[CAR_0]\nMODEL=b\nAI=fixed\n"), ("rotation.yml", "Tracks:\n  - p\nClass: gt\n"), ("current-preset", "p+gt")):
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(text)
            app = App(root, tmp, "http://127.0.0.1:9", "http://127.0.0.1:9")
            self.assertEqual(app.game.current(), ("p", "gt"))
            self.assertEqual([t["key"] for t in app.game.tracks()], ["p"])
            app.game.compose("127.0.0.1:1")  # bots, and a track without an AI line: the server just leaves their slots empty
            self.assertEqual(ini_read((root / "cfg/server_cfg.ini").read_text())["SERVER"]["TRACK"], "park")


class Yaml(unittest.TestCase):
    def test_only_the_first_document(self):
        t = "---\n# x\nA: 1\n---\n!Plugin\nA: 2\nB: 3\n"
        self.assertEqual(yaml_read(t), {"A": 1})
        self.assertEqual(files.yaml_set(t, "A", 5), t.replace("A: 1", "A: 5"))
        self.assertEqual(files.yaml_set(t, "B", True), t.replace("A: 1\n", "A: 1\nB: true\n"))


class Laps(unittest.TestCase):
    """The race itself, without any server."""

    def race(self, kind=3, laps=2):
        r = plain.Race()
        r.begin({"index": 0, "kind": kind, "name": "x", "time": 0, "laps": laps, "wait": 5}, 0, True)
        for i, n in enumerate(("Ana", "Rui")):
            r.join(i, n, f"g{i}", "a", "s", 0)
        return r

    @staticmethod
    def go(r, ident, at, ts):
        r.move(ident, at * 100, 0, 30, 0, 40, 3, 6000, at, ts)

    def test_a_race(self):
        r = self.race()
        for step in range(0, 25):  # Ana starts in front and Rui follows 2 s behind; 10 s for a lap
            t = step * 1000
            self.go(r, 0, (.96 + t / 10000) % 1, t)
            self.go(r, 1, (.96 + (t - 2000) / 10000) % 1 if t > 2000 else .95, t)
            if step == 11:
                self.assertEqual([c["name"] for c in r.order()], ["Ana", "Rui"])
                self.assertAlmostEqual(r.gap(r.cars[1], r.cars[0]), 2, delta=1.1)
                r.lap(0, 10400, 0, [(0, 10400, 1, 0), (1, 0, 0, 0)])
            if step == 13:
                r.lap(1, 12400, 1, [(0, 10400, 1, 0), (1, 12400, 1, 0)])
        self.assertEqual((r.cars[1]["last"], r.cars[1]["best"], r.cars[0]["speed"]), (12400, 12400, 180))
        r.lap(0, 10000, 0, [(0, 20400, 2, 1), (1, 12400, 1, 0)])
        self.assertEqual(r.done, 0)
        r.lap(1, 10100, 0, [(0, 20400, 2, 1), (1, 22500, 2, 1)])
        self.assertEqual(r.gap(r.cars[1], r.cars[0]), 2.1)
        r.leave(1)  # who left still counts
        r.begin(dict(r.session, kind=1), 60, True)
        self.assertEqual((r.done, r.last["rows"]), (1, [{"name": "Ana", "bot": False, "laps": 2, "gap": "", "best": "0:10.000"}, {"name": "Rui", "bot": False, "laps": 2, "gap": "+2.100", "best": "0:10.100"}]))
        self.assertEqual((r.cars[0]["laps"], r.cars[0]["best"]), (0, None))

    def test_when_it_is_over(self):
        r = self.race()
        self.assertIsNone(r.over(60, 10))
        r.lap(0, 9000, 0, [(0, 18000, 2, 1), (1, 9500, 1, 0)], 20)
        self.assertEqual((r.over(60, 79), r.over(60, 85)), (None, 5))
        r.leave(1)
        self.assertEqual((r.over(60, 30), r.over(60, 34)), (0, 4))

    def test_laps_behind_and_backwards(self):
        r = self.race(laps=5)
        for ts, a, b in ((0, .9, .9), (1000, .1, .95), (2000, .5, .02), (3000, .95, .1), (4000, .1, .15), (5000, .6, .19)):
            self.go(r, 0, a, ts), self.go(r, 1, b, ts)
        self.assertEqual(r.gap(r.cars[1], r.cars[0]), "+1 Rd.")
        self.go(r, 1, .98, 6000)  # backwards over the line: not a lap more
        self.assertEqual(r.cars[1]["turn"], -1)

    def test_practice(self):
        r = self.race(kind=1)
        r.lap(0, 9000, 1, [(0, NONE, 0, 0), (1, NONE, 0, 0)])  # with a cut it does not count
        self.assertIsNone(r.cars[0]["best"])
        r.lap(1, 11000, 0, [(1, 11000, 1, 0), (0, NONE, 0, 0)])
        self.assertEqual([c["name"] for c in r.order()], ["Rui", "Ana"])
        self.assertIsNone(r.gap(r.cars[0], r.cars[1]))
        r.begin(dict(r.session, kind=3), 9, True)
        self.assertEqual((r.done, r.last), (0, None))


class Counting(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file, self.on = Path(self.tmp.name) / "stats/players.json", True
        self.s = Stats(self.file, lambda: self.on)
        self.ana = {"guid": ANA, "name": "Ana", "model": "a", "fin": True}

    def read(self):
        return json.loads(self.file.read_text())

    def test_it_adds_to_what_is_there(self):
        self.file.parent.mkdir()
        self.file.write_text(json.dumps({ANA: {"Name": "Old", "Km": 10.5, "Laps": 4, "Other": 1, "Tracks": {"oval|a": {"Best": {"Ms": 50000}, "Weeks": {"1": 2}, "Laps": 4, "CleanLaps": 4}}}, RUI: {"Name": "Rui", "Laps": 1}}))
        self.s.lap(self.ana, "oval", 51000, 0), self.s.lap(self.ana, "oval", 40000, 2), self.s.drove(self.ana, 2)
        self.s.save(100)
        d = self.read()
        self.assertEqual([d[ANA][k] for k in ("Name", "Km", "Laps", "CleanLaps", "Cuts", "Other")], ["Ana", 12.5, 6, 1, 2, 1])
        self.assertEqual((d[ANA]["Tracks"]["oval|a"], d[RUI]), ({"Best": {"Ms": 50000}, "Weeks": {"1": 2}, "Laps": 6, "CleanLaps": 5}, {"Name": "Rui", "Laps": 1}))
        self.s.lap(self.ana, "oval", 49000, 0)
        self.s.save(105)  # not every second
        self.assertEqual(self.read(), d)
        self.s.save(111)
        self.assertEqual(self.read()[ANA]["Tracks"]["oval|a"]["Best"]["Ms"], 49000)
        self.file.unlink()  # start again
        self.s.drove(self.ana, 1), self.s.save(130)
        self.assertEqual(self.read()[ANA]["Laps"], 0)

    def test_alone_turned_off_and_broken(self):
        self.on = False
        self.s.race([self.ana]), self.s.save(1)
        self.assertFalse(self.file.exists())
        self.on = True
        self.s.save(50)
        self.assertFalse(self.file.exists())  # nor later
        self.file.parent.mkdir()
        self.file.write_text("{half")
        self.s.race([self.ana]), self.s.save(51)
        self.assertEqual([self.read()[ANA][k] for k in ("Races", "Finishes", "Wins", "Podiums")], [1, 1, 0, 0])
        self.assertEqual((self.file.parent / "players-broken.json").read_text(), "{half")

    def test_a_folder_that_cannot_be_written(self):
        self.file.parent.write_text("")
        self.s.drove(self.ana, 1)
        self.assertRaises(OSError, self.s.save, 1)
        self.s.save(2)  # waits a while
        self.file.parent.unlink()
        self.s.save(62)
        self.assertEqual(self.read()[ANA]["Km"], 1)  # and nothing got lost

    def test_distance_and_old_touches(self):
        r = plain.Race(self.s)
        r.join(0, "Ana", ANA, "a", "s", 0)
        for ts in (0, 100, 200, 60000, 60100):  # nothing for a minute, and it did not drive on meanwhile
            r.move(0, 0, 0, 30, 0, 40, 3, 6000, .5, ts)
        self.assertAlmostEqual(self.s.new[ANA]["km"], .015)
        for now in (10, 11, 12.5, 14, 20):  # one long scrape, and another touch
            r.hit(0, True, now)
        self.s.save(1)
        self.assertEqual(self.read()[ANA]["WallContacts"], 2)
        self.s.drove(self.ana, 600), self.s.save(20)
        self.assertEqual((round(self.read()[ANA]["RecentKm"]), round(self.read()[ANA]["RecentIncidents"], 1)), (300, 1.0))


class Server(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "data"
        with mock.patch.dict(os.environ):
            os.environ.pop("AC_SERVER", None)
            make(self.root, free_port(socket.SOCK_DGRAM))
            self.fake = FakePlain(self.root)
            self.web, url = self.fake.serve()
            self.app = App(self.root, self.tmp.name, url, url)
        self.game = self.app.game
        self.app.server.port = 0
        self.app.server.start()

    def tearDown(self):
        self.app.server.sock.close()
        self.fake.stop()
        self.web.shutdown()
        self.web.server_close()
        self.tmp.cleanup()

    def cfg(self, rel="cfg/server_cfg.ini"):
        return ini_read((self.root / rel).read_text())

    def restart(self):
        self.app.post_power({"action": "restart"})
        self.assertTrue(until(lambda: self.app.server.linked and self.app.server.race.session))

    def cars(self):
        return {c["name"]: c for c in self.app.get_live({})["state"]["cars"]}

    def test_the_first_time(self):
        """What the server ran becomes the base, a track and a class. Its own files wait for the first start."""
        self.assertTrue(self.app.get_schema({})["plain"])
        self.assertEqual(self.game.current(), ("oval", "main"))
        self.assertIn("; my own server", (self.root / "cfg/pitwall_base.ini").read_text())
        self.assertEqual((self.root / "cfg/server_cfg.ini").read_text().count("Pitwall"), 0)
        self.assertEqual((self.root / "presets/classes/main/entry_list.ini").read_text(), ENTRIES)
        t, c = self.game.tracks()[0], self.game.classes()[0]
        self.assertEqual((t["title"], t["folder"], t["installed"], c["people"], c["models"]), ("Oval Ring", "oval", True, 2, ["a", "b"]))
        self.assertEqual([t["folder"] for t in self.game.new_tracks()], ["park"])
        self.assertEqual(self.app.get_settings({})["values"]["welcome.TEXT"]["own"], "Olá!")
        self.assertFalse({"cfg/server_cfg.ini", "cfg/entry_list.ini"} & set(self.game.editable_files()))

    def test_a_start_writes_the_files(self):
        extra = (self.root / "cfg/extra_cfg.yml").read_text()
        self.app.post_settings({"scope": "base", "values": {"RACE.LAPS": 7, "WEATHER_0.GRAPHICS": "3_clear_type=17"}})
        self.assertTrue(self.app.pending())
        self.restart()
        self.assertFalse(self.app.pending())
        cfg = self.cfg()
        self.assertEqual((cfg["SERVER"]["NAME"], cfg["RACE"]["LAPS"], cfg["SERVER"]["CARS"], cfg["SERVER"]["TRACK"]), ("Friends | Oval Ring | Main", "7", "a;b", "csp/2144/../oval"))
        self.assertEqual((cfg["SERVER"]["UDP_PLUGIN_ADDRESS"], cfg["SERVER"]["WELCOME_MESSAGE"]), (f"127.0.0.1:{self.app.server.port}", "cfg/welcome.txt"))
        self.assertNotIn("PRESET", cfg)
        self.assertIn("WEATHER_1", cfg)
        self.assertEqual((self.root / "cfg/entry_list.ini").read_text(), ENTRIES)
        self.assertEqual((self.root / "cfg/extra_cfg.yml").read_text(), extra.replace("MissingTrackParams: false\n", "MissingTrackParams: true\nEnableLegacyPluginInterface: true\nEnableWeatherFx: true\n"))

    def test_weather_of_a_track_replaces_all_of_it(self):
        self.app.post_settings({"scope": "track", "key": "oval", "values": {"WEATHER_0.BASE_TEMPERATURE_AMBIENT": 9}})
        self.restart()
        self.assertEqual(self.cfg()["WEATHER_0"], {"GRAPHICS": "3_clear", "BASE_TEMPERATURE_AMBIENT": "9"})
        self.assertNotIn("WEATHER_1", self.cfg())

    def test_started_without_pitwall(self):
        """It runs, but was never told to talk to Pitwall."""
        self.fake.join(0, "Ana", ANA, say=False)
        self.assertTrue(until(lambda: self.app.server.alone))
        self.app.server.alone -= 60
        live = self.app.get_live({})
        self.assertTrue(live["deaf"])
        self.assertEqual([(c["name"], c["x"]) for c in live["state"]["cars"]], [("Ana", None)])
        self.assertEqual(self.app.server.people(), 1)
        with self.assertRaises(BadRequest):
            self.app.post_action({"action": "next"})
        self.assertEqual(self.fake.calls, [])  # it never restarts by itself what somebody else started
        self.fake.leave(0)
        self.restart()
        self.assertFalse(self.app.get_live({})["deaf"])

    def test_a_wrong_address_is_put_right(self):
        with mock.patch.object(self.app.server, "address", lambda: "127.0.0.1:9"):
            self.app.post_power({"action": "restart"})
        self.assertTrue(until(lambda: self.app.server.linked, 9))
        self.assertEqual(self.fake.calls, ["/restart", "/restart"])

    def test_the_cars(self):
        self.restart()
        self.fake.join(0, "Ana", ANA)
        self.fake.join(1, "Rui", RUI, say=False)  # their packet got lost
        self.assertTrue(until(lambda: len(self.app.server.race.cars) == 2))
        self.assertEqual(self.fake.every, 100)
        self.assertIsNone(self.cars()["Ana"]["x"])
        self.assertTrue(until(lambda: self.fake.move(0, .5, 10, 20, 30, 40) or self.cars()["Ana"]["x"]))
        ana = self.cars()["Ana"]
        self.assertEqual((ana["x"], ana["z"], ana["speed"], ana["guid"], ana["model"], ana["bot"]), (10, 20, 180, ANA, "a", False))
        self.fake.lap(0, 61234, [(0, 61234, 1, 0), (1, NONE, 0, 0)])
        self.assertTrue(until(lambda: self.cars()["Ana"]["best"]))
        self.assertEqual((self.cars()["Ana"]["best"], self.cars()["Ana"]["laps"]), (61.234, 1))
        s = self.app.get_live({})["state"]
        self.assertEqual((s["session"]["type"], s["session"]["timeLeft"], s["weather"]["time"], s["weather"]["type"], s["weather"]["grip"]), ("Practice", 300, "14:00", "FewClouds", .97))
        f = tidy(self.app.try_ask("/api/live/state"))
        self.assertEqual([(c["name"], c["best"], c["at"], c["bot"]) for c in f["cars"]], [("Ana", 61234, .5, False)])
        self.fake.leave(0)
        self.assertTrue(until(lambda: "Ana" not in self.cars()))

    def test_a_race_is_written_down(self):
        self.restart()
        self.app.friends.save({"league": True})
        self.app.post_action({"action": "next"})
        self.assertEqual(self.app.get_live({})["state"]["session"]["type"], "Race")
        for i, (n, g) in enumerate((("Ana", ANA), ("Rui", RUI))):
            self.fake.join(i, n, g)
        self.fake.lap(1, 60000, [(1, 121000, 2, 1), (0, 122500, 2, 1)])
        self.assertTrue(until(lambda: all(c["fin"] for c in self.app.server.race.cars.values()) and len(self.app.server.race.cars) == 2))
        self.app.league.look(self.app.try_ask("/api/admin/state"), time.time())
        self.fake.session(0)
        self.assertTrue(until(lambda: self.app.server.race.done))
        self.assertEqual(self.app.try_ask("/api/tools/state")["rotation"]["racesDone"], 1)
        self.assertTrue(self.app.league.look(self.app.try_ask("/api/admin/state"), time.time()))
        self.assertFalse(self.app.league.look(self.app.try_ask("/api/admin/state"), time.time()))
        race = self.app.league.load()["races"][0]
        self.assertEqual((race["track"], race["class"], [(r["name"], r["gap"], r["account"]) for r in race["rows"]]), ("Oval Ring", "Main", [("Rui", "", RUI), ("Ana", "+1.500", ANA)]))
        self.assertEqual([p for _, _, p in league.score(race, self.app.friends.load())][1], 18)

    def test_the_statistics(self):
        self.restart()
        self.app.friends.save({"on": True, "stats": True})
        self.app.post_action({"action": "next"})
        for i, (n, g) in enumerate((("Ana", ANA), ("Rui", RUI))):
            self.fake.join(i, n, g)
        self.fake.hit(0, 1), self.fake.hit(0, 1), self.fake.hit(0), self.fake.hit(7)
        self.assertTrue(until(lambda: [x[1:] for x in self.app.try_ask("/api/admin/state")["touches"]] == [("Ana", "Rui"), ("Ana", None)]))  # for the replay
        self.fake.lap(0, 61000, [(0, 61000, 1, 0), (1, 0, 0, 0)])
        self.fake.lap(1, 60000, [(1, 121000, 2, 1), (0, 122500, 2, 1)], cuts=1)
        self.assertTrue(until(lambda: all(c["fin"] for c in self.app.server.race.cars.values()) and len(self.app.server.race.cars) == 2))
        self.fake.session(0)
        file = self.root / "stats/players.json"
        self.assertTrue(until(lambda: file.is_file() and json.loads(file.read_text())[RUI].get("Wins")))
        d = json.loads(file.read_text())
        self.assertEqual([d[ANA][k] for k in ("Name", "Races", "Finishes", "Wins", "Podiums", "Laps", "CleanLaps", "CarContacts", "WallContacts")], ["Ana", 1, 1, 0, 1, 1, 1, 1, 1])
        self.assertEqual((list(d[ANA]["Tracks"]), d[ANA]["Tracks"]["oval|a"]["Best"]["Ms"], d[RUI]["Tracks"]["oval|b"]["Best"]), (["oval|a"], 61000, None))
        out = Feed(self.app).drivers()
        self.assertEqual((out["track"], [(p["name"], p["wins"], p["times"][0]["track"]) for p in out["drivers"]]), ("oval", [("Rui", 1, "Oval Ring"), ("Ana", 0, "Oval Ring")]))

    def test_sessions_of_an_older_version(self):
        self.fake.old = True
        self.restart()
        self.assertEqual(self.app.post_action({"action": "next"})["message"], "Next session.")
        self.assertEqual(self.app.server.race.session["kind"], 3)
        since = self.app.server.race.since
        self.assertEqual(self.app.post_action({"action": "restart"})["message"], "Session restarted.")
        self.assertGreater(self.app.server.race.since, since)

    def test_a_race_that_never_ends(self):
        """0.0.54 stays in it: Pitwall moves on, after the time for the results."""
        self.restart()
        self.app.post_action({"action": "next"})
        self.fake.join(0, "Ana", ANA)
        self.fake.lap(0, 60000, [(0, 121000, 2, 1)])
        r = self.app.server.race
        self.assertTrue(until(lambda: r.over(180, time.monotonic()) is not None))
        self.assertIsNone(self.fake.got.count(b"\xcf") - 1 or None)
        r.home -= 14
        self.assertTrue(until(lambda: r.done))
        self.assertEqual((r.last["rows"][0]["name"], self.fake.got.count(b"\xcf")), ("Ana", 2))

    def test_orders(self):
        self.restart()
        self.app.post_action({"action": "time", "text": "21:30"})
        self.app.post_action({"action": "cspweather", "text": "Rain", "a": 30})
        self.app.post_action({"action": "rain", "a": .5, "b": .5, "c": 1 / 3})
        self.assertEqual(self.app.post_action({"action": "command", "text": "/help"})["output"], "Did help")
        self.assertEqual(self.fake.commands, ["settime 21:30", "setcspweather Rain 30", "setrain 0.5 0.5 0.333", "help"])
        self.fake.join(1, "Rui", RUI)
        self.app.post_action({"action": "chat", "text": "Olá"})
        self.app.post_action({"action": "kick", "id": 1})
        self.assertTrue(until(lambda: not self.fake.people))
        self.assertIn(b"\xcb\x03" + "Olá".encode("utf-32-le"), self.fake.got)
        self.assertIn("Rain", self.app.get_weather({}))
        for bad in ({"action": "safetycar", "on": True}, {"action": "temperature", "a": 3}, {"action": "cspweather", "text": "Rain 0\nkick 1"}):
            with self.assertRaises(BadRequest):
                self.app.post_action(bad)

    def test_block(self):
        self.restart()
        self.fake.join(1, "Rui", RUI)
        self.assertTrue(until(lambda: self.app.server.race.cars))
        self.assertEqual(self.app.post_block({"id": RUI})["message"], "Rui is blocked.")
        self.assertTrue(until(lambda: not self.fake.people))
        self.fake.join(0, "Rui", RUI)  # a server that did not read the list again
        self.fake.join(1, "Ana", ANA)
        self.assertTrue(until(lambda: list(self.fake.people) == [1]))
        self.app.post_unblock({"id": RUI})
        self.fake.join(0, "Rui", RUI)
        self.assertFalse(until(lambda: 0 not in self.fake.people, 2.5))

    def test_a_new_admin_password(self):
        self.restart()
        self.app.post_action({"action": "time", "text": "10:00"})
        self.app.post_settings({"scope": "base", "values": {"SERVER.ADMIN_PASSWORD": "another-one"}})
        self.app.post_action({"action": "time", "text": "11:00"})  # the running server still wants the old one
        self.restart()
        self.app.post_action({"action": "time", "text": "12:00"})
        self.assertEqual(len(self.fake.commands), 3)

    def test_change_track_and_class(self):
        self.restart()
        self.game.add_track("park", "", "Park")
        self.game.save_class("solo", "Solo", "", ["b"], 2, 0, True)
        self.assertIn("already", self.app.post_change({"track": "oval", "class": "main"})["message"])
        self.assertIn("Changing to Park · Solo", self.app.post_change({"track": "park", "class": "solo"})["message"])
        self.assertEqual((self.cfg()["SERVER"]["TRACK"], self.cfg()["SERVER"]["CARS"]), ("park", "b"))
        self.assertEqual(list(self.cfg("cfg/entry_list.ini")), ["CAR_0", "CAR_1"])
        self.assertTrue(until(lambda: self.app.try_ask("/api/admin/state")))
        self.assertEqual(self.app.try_ask("/api/admin/state")["track"], "park")
        self.app.post_power({"action": "stop"})
        with self.assertRaises(Offline):
            self.app.server.ask("/api/admin/state")
        self.app.post_change({"track": "oval", "class": "main"})
        self.assertEqual(self.fake.calls[-1], "/stop")
        self.app.post_power({"action": "start"})
        self.assertEqual(self.cfg()["SERVER"]["TRACK"], "csp/2144/../oval")

    def test_rules_for_one_race(self):
        self.restart()
        self.app.post_change({"track": "oval", "class": "main", "values": {"RACE.LAPS": 5}})
        self.assertEqual((self.cfg()["RACE"]["LAPS"], self.cfg()["SERVER"]["NAME"], self.game.current()), ("5", "Friends | Oval Ring | Main", ("oval", "main")))
        self.app.end_once()
        self.app.post_power({"action": "restart"})  # the same race goes on
        self.assertEqual(self.cfg()["RACE"]["LAPS"], "5")
        self.app.end_once()
        self.app.post_power({"action": "stop"})
        self.app.post_power({"action": "start"})
        self.assertEqual((self.cfg()["RACE"]["LAPS"], self.game.preset()), ("2", ("oval", "main")))

    def test_the_map(self):
        m = self.app.get_map({})
        self.assertEqual((m["available"], m["track"], m["length"], m["line"]), (True, "oval", 30, [[0, 0], [100, 0], [100, 100], [0, 100]]))
        self.assertEqual([(x["kind"], x["name"]) for x in m["marks"]], [("start", "Start"), ("section", "Bend")])
        self.game.add_track("park", "", "Park")
        self.assertFalse(self.game.track_map("park")["available"])

    def test_settings_the_version_knows(self):
        shown = lambda: {i: f.get("default") for i, f in self.game.fields().items()}  # noqa: E731
        self.assertFalse({"extra_cfg.EnableSessionVote", "plugin_server_tools_cfg.PlayerStats", "plugin_web_portal_cfg.LiveView"} & set(shown()))
        with self.assertRaises(BadRequest):
            self.app.post_settings({"scope": "base", "values": {"plugin_server_tools_cfg.PlayerStats": True}})
        (self.root / "cfg/reference").mkdir()
        (self.root / "cfg/reference/extra_cfg.reference.yml").write_text("EnableSessionVote: false\nUseSteamAuth: true\n")
        self.assertEqual((shown()["extra_cfg.EnableSessionVote"], shown()["extra_cfg.UseSteamAuth"]), (False, True))
        with self.assertRaises(BadRequest):
            self.app.post_bots({"values": {"AiStrength": 90}})

    def test_what_is_written_in_a_slot_stays(self):
        self.app.post_class({"key": "main", "title": "Main", "models": ["a", "b"], "people": 3, "bots": 1})
        slots = list(self.cfg("presets/classes/main/entry_list.ini").values())
        self.assertEqual((slots[0]["GUID"], slots[3]["AI"]), ("76561190000000009", "auto"))
        self.assertNotIn("AI", slots[2])

    def test_strangers_are_not_heard(self):
        self.restart()
        self.app.server.peer = (time.monotonic() + 99, "10.9.9.9")
        self.app.server.race.cars.clear()
        self.fake.join(0, "Ana", ANA)
        time.sleep(.3)
        self.assertEqual(self.app.server.race.cars, {})
        for junk in (b"", b"\x35\x01", b"\x33\xff\x00", b"\x49" + bytes(6) + b"\xff", os.urandom(40)):
            try:
                self.app.server.take(junk)
            except (struct.error, ValueError, IndexError):
                pass
        self.assertEqual(yaml_list((self.root / "rotation.yml").read_text(), "Tracks"), ["oval"])


if __name__ == "__main__":
    unittest.main()
