"""The original server of the game, with a pretend one: nobody can hand out the real one."""
import os
import socket
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
from fake_plain import FakeOriginal, FakePlain, free_port, until  # noqa: E402
from pitwall import original, schema  # noqa: E402
from pitwall.app import App  # noqa: E402
from pitwall.files import BadRequest, ini_read  # noqa: E402
from pitwall.plain import Packet  # noqa: E402
from test_plain import ANA, RUI, make  # noqa: E402

OPTIONS = "[EXTRA_RULES]\nALLOW_WRONG_WAY=1"


def start(root):
    make(root, free_port(socket.SOCK_DGRAM))
    (root / "cfg/extra_cfg.yml").unlink()
    (root / "acServer").write_text("")


class Parts(unittest.TestCase):
    def test_which_server(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ):
            os.environ.pop("AC_SERVER", None)
            root = Path(tmp)
            start(root)
            self.assertTrue(original.is_original(root))
            (root / "cfg/extra_cfg.yml").write_text("")  # AssettoServer put in the folder of the old server
            self.assertFalse(original.is_original(root))
            os.environ["AC_SERVER"] = "acserver"
            self.assertTrue(original.is_original(root))
            (root / "rotation.yml").write_text("")
            self.assertEqual(App(root, tmp, "http://127.0.0.1:9", "http://127.0.0.1:9").game.original, True)
            os.environ["AC_SERVER"] = "assettoserver"
            self.assertFalse(original.is_original(root))

    def test_options_in_the_welcome_message(self):
        self.assertEqual(original.unhide("Olá!" + original.hide("[A]\nB=ç")), ("Olá!", "[A]\nB=ç"))
        for text in ("Olá!", "Olá!$CSP0:not that", "$CSP0:"):
            self.assertIsNone(original.unhide(text))

    def test_the_weather_in_both_ways(self):
        for name in (b"\x07" + b"3_clear", b"\x07" + "3_clear".encode("utf-32-le")):
            self.assertEqual(Packet(b"\x14\x1c" + name + b"\xe8\x03\0\0").sky(), {"ambient": 20, "road": 28, "sky": "3_clear", "elapsed": 1000})
        self.assertEqual(Packet(b"\x14").sky(), {})

    def test_names_of_the_skies(self):
        self.assertEqual([original.Original._sky(n) for n in ("7_heavy_clouds", "3_clear_type=7", "3_clear_type=17_time=0_mult=1", "3_clear_type=0", "3_clear_type=31", "sol_01")],
                         ["OvercastClouds", "Rain", "ScatteredClouds", "LightThunderstorm", "Windy", "None"])
        self.assertEqual(len(schema.SKY_NAMES), len(schema.SKY) - 1)


class Server(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "data"
        start(self.root)
        (self.root / "cfg/hello.txt").write_text("Olá!" + original.hide(OPTIONS))
        with mock.patch.dict(os.environ):
            os.environ.pop("AC_SERVER", None)
            self.fake = FakeOriginal(self.root)
            self.web, url = self.fake.serve()
            self.app = App(self.root, self.tmp.name, url, url)
        self.app.server.port = 0
        self.app.server.start()

    def tearDown(self):
        self.app.server.sock.close()
        self.fake.stop()
        self.web.shutdown()
        self.web.server_close()
        self.tmp.cleanup()

    def cfg(self):
        return ini_read((self.root / "cfg/server_cfg.ini").read_text())

    def restart(self):
        self.app.post_power({"action": "restart"})
        self.assertTrue(until(lambda: self.app.server.linked and self.app.server.race.session))

    def state(self):
        return self.app.get_live({})["state"]

    def test_the_files(self):
        self.assertTrue(self.app.get_schema({})["original"] and self.app.get_schema({})["plain"])
        self.assertEqual(((self.root / "cfg/welcome.txt").read_text(), (self.root / "cfg/csp_extra_options.ini").read_text()), ("Olá!\n", OPTIONS + "\n"))
        self.app.friends.save({"on": True, "telemetry": True, "address": "https://races.example.com"})
        self.app.post_friends({"on": True, "telemetry": True, "address": "https://races.example.com"})
        self.restart()
        self.assertFalse((self.root / "cfg/extra_cfg.yml").exists())
        srv = self.cfg()["SERVER"]
        self.assertTrue((self.root / "cfg/server_cfg.ini").read_text().startswith("["))
        self.assertEqual((srv["UDP_PLUGIN_ADDRESS"], srv["CARS"], srv["WELCOME_MESSAGE"]), (f"127.0.0.1:{self.app.server.port}", "a;b", original.GREETING))
        seen, options = original.unhide((self.root / original.GREETING).read_text())
        self.assertEqual(seen, "Olá!")
        self.assertTrue(options.startswith(OPTIONS) and "races.example.com/telemetry.lua" in options)
        self.assertNotIn(original.GREETING, self.app.game.editable_files())
        self.app.post_settings({"scope": "base", "values": {"welcome.TEXT": ""}})
        self.app.store.write({original.CSP: ""}, "x")
        self.restart()
        self.assertEqual(self.cfg()["SERVER"]["WELCOME_MESSAGE"], "")

    def test_the_settings(self):
        fields = self.app.game.fields()
        self.assertEqual({f.get("file") for f in fields.values()}, {None, "cfg/welcome.txt"})
        self.assertNotIn("PRACTICE.INFINITE", fields)
        self.assertTrue(all(g["fields"] for g in self.app.game.schema()))
        self.assertLessEqual(set(schema.RULES), set(fields))
        save = lambda v: self.app.post_settings({"scope": "base", "values": v})  # noqa: E731
        save({"WEATHER_0.GRAPHICS": "7_heavy_clouds", "DYNAMIC_TRACK.SESSION_START": 94})
        for bad in ({"WEATHER_0.GRAPHICS": "3_clear_type=7"}, {"extra_cfg.EnableRealTime": True}, {"DYNAMIC_TRACK.LAP_GAIN": 0}):
            with self.assertRaises(BadRequest):
                save(bad)
        with self.assertRaises(BadRequest):
            self.app.post_change({"track": "oval", "class": "main", "values": {"WEATHER_0.GRAPHICS": "3_clear_type=7"}})
        self.restart()
        w = self.state()["weather"]
        self.assertEqual((w["type"], w["grip"], w["ambient"], w["road"], w["time"]), ("OvercastClouds", .94, 20, 28, "13:00"))

    def test_the_cars_and_the_sessions(self):
        self.fake.elapsed = 60_000
        self.restart()
        self.fake.join(0, "Ana", ANA)
        self.fake.join(1, "Rui", RUI, say=False)
        self.assertTrue(until(lambda: len(self.app.server.race.cars) == 2))
        self.assertTrue(until(lambda: self.fake.move(0, .5, 10, 20, 30, 40) or self.state()["cars"][0]["x"]))
        self.fake.lap(0, 61234, [(0, 61234, 1, 0), (1, 999999999, 0, 0)])
        self.assertTrue(until(lambda: self.state()["cars"][0]["best"]))
        s = self.state()
        self.assertEqual((s["cars"][0]["name"], s["cars"][0]["speed"], s["cars"][0]["best"], s["session"]["type"], s["session"]["timeLeft"]), ("Ana", 180, 61.234, "Practice", 540))
        self.assertTrue(until(lambda: self.state()["weather"]["grip"] == .97))
        self.assertEqual((self.app.server.people(), s["track"]), (2, "oval"))
        self.assertEqual(self.app.post_action({"action": "next"})["message"], "Next session.")
        self.assertEqual(self.state()["session"]["type"], "Race")
        self.fake.lap(0, 60000, [(0, 121000, 2, 1), (1, 122000, 2, 1)])
        r = self.app.server.race
        self.assertTrue(until(lambda: r.flag))
        r.flag -= 999
        r.home = r.flag
        nexts = self.fake.got.count(b"\xcf")
        self.app.server.look(time.monotonic())
        self.assertEqual(self.fake.got.count(b"\xcf"), nexts)  # it goes on by itself
        self.fake.session(0)
        self.assertTrue(until(lambda: r.done))
        self.assertEqual([x["name"] for x in r.last["rows"]], ["Ana", "Rui"])

    def test_orders(self):
        self.restart()
        self.assertIn("no reply", self.app.post_action({"action": "command", "text": "ballast 0  30"})["output"])
        self.assertEqual(self.app.post_action({"action": "command", "text": "/wrong"})["output"], "Unknown command")
        self.assertEqual(self.fake.commands, ["/ballast 0 30", "/wrong"])
        self.fake.join(1, "Rui", RUI)
        self.app.post_action({"action": "chat", "text": "Olá"})
        self.app.post_action({"action": "kick", "id": 1})
        self.assertTrue(until(lambda: not self.fake.people))
        self.assertIn(b"\xcb\x03" + "Olá".encode("utf-32-le"), self.fake.got)
        for bad in ({"action": "time", "text": "10:00"}, {"action": "cspweather", "text": "Rain"}, {"action": "rain", "a": 1}, {"action": "grip", "a": 1}, {"action": "safetycar", "on": True}):
            with self.assertRaisesRegex(BadRequest, "original|Unknown"):
                self.app.post_action(bad)

    def test_block(self):
        self.restart()
        self.app.post_block({"id": RUI})
        self.fake.join(1, "Rui", RUI)
        self.assertTrue(until(lambda: not self.fake.people))
        self.assertIn("next start", self.app.post_unblock({"id": RUI})["message"])

    def test_change_track(self):
        self.restart()
        self.app.game.add_track("park", "", "Park")
        self.app.post_change({"track": "park", "class": "main", "values": {"RACE.LAPS": 5}})
        self.assertEqual((self.cfg()["SERVER"]["TRACK"], self.cfg()["RACE"]["LAPS"]), ("park", "5"))
        self.assertTrue(until(lambda: self.app.server.linked))

    def test_started_without_pitwall(self):
        self.fake.join(0, "Ana", ANA)
        self.assertTrue(until(lambda: self.app.server.alone))
        self.assertEqual([(c["name"], c["x"]) for c in self.state()["cars"]], [("Ana", None)])
        with self.assertRaisesRegex(BadRequest, "Restart it"):
            self.app.post_action({"action": "command", "text": "help"})


if __name__ == "__main__":
    unittest.main()
