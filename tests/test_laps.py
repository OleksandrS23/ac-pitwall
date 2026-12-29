"""The laps point by point (pitwall/laps.py), and where one loses time to the other."""
import gzip
import json
import math
import sys
import tempfile
import time
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
from fake_server import Fake, driven, race  # noqa: E402
from pitwall import drivers, laps  # noqa: E402
from pitwall.archive import Archive, shape  # noqa: E402
from test_pitwall import Days, Drivers, FriendsPage  # noqa: E402

follow = Drivers.follow
LINE = [Fake.pos(None, i / 1200) for i in range(1200)]
MAP = shape(Fake(Path(".")).track())


class Compare(unittest.TestCase):
    def two(self, slow, **more):
        (a, length), (b, _) = driven(LINE, slow, **more), driven(LINE, **more)
        a, b = (laps.trace(s, round(s[-1][1] - s[0][1]), length) for s in (a, b))
        return a, b, length, laps.compare(a, b, length, MAP["marks"])

    def test_a_lap_at_even_steps(self):
        s, length = driven(LINE)
        t = laps.trace(s, 90_000, length)
        self.assertEqual((t["t"][0], t["t"][-1], len(t["t"]), len(t["x"])), (0, 90_000, t["n"] + 1, t["n"] + 1))
        self.assertEqual(t["t"], sorted(t["t"]))
        for k in range(0, t["n"], 7):  # on the road all the time, also between two positions
            self.assertLess(min(math.dist((t["x"][k], t["z"][k]), p) for p in LINE), 4)
        self.assertEqual((set(t["brk"]), max(t["thr"])), ({0, 1}, 100))
        self.assertIsNone(laps.trace(s[:50] + s[70:], 90_000, length))  # 4 seconds are missing
        self.assertIsNone(laps.trace(s[3:], 90_000, length))
        self.assertIsNone(laps.trace([], 90_000, length))
        still = [*s[:30], *[(s[29][0], s[29][1] + 1, *s[29][2:])] * 3, *s[30:]]  # the same place twice
        self.assertEqual(laps.trace(still, 90_000, length), t)

    def test_the_time_is_lost_where_it_was_lost(self):
        _, b, length, plain = self.two(())
        self.assertEqual((set(plain["gap"]), {p["ms"] for p in plain["parts"]}), ({0}, {0}))
        low = [p for p in plain["parts"] if p["kind"] == "corner"][3]
        a, b, length, d = self.two([(low["low"] / b["n"], .04, .8)])
        lost = a["t"][-1] - b["t"][-1]
        self.assertGreater(lost, 300)
        self.assertEqual((sum(p["ms"] for p in d["parts"]), d["gap"][-1]), (lost, lost))
        worst = max(d["parts"], key=lambda p: p["ms"])
        self.assertEqual(worst["no"], low["no"])
        self.assertGreater(worst["ms"], lost * .8)
        self.assertLess(worst["slowest"][0], worst["slowest"][1] - 10)
        self.assertTrue(0 < worst["out"] < worst["ms"])
        self.assertLess(worst["brake"], 0)  # it needs to brake earlier for that
        self.assertEqual([d["parts"][0]["from"], d["parts"][-1]["to"]], [0, a["n"]])
        self.assertTrue(all(x["to"] == y["from"] for x, y in zip(d["parts"], d["parts"][1:])))
        self.assertTrue({p.get("name") for p in d["parts"]} & {"Hairpin", "Lighthouse", "Bridge", "Old Harbour", "Pines"})

    def test_the_other_way_round_is_the_opposite(self):
        a, b, length, d = self.two([(.4, .05, .8)])
        self.assertEqual(laps.compare(b, a, length)["gap"], [-x for x in d["gap"]])

    def test_servers_that_do_not_tell_the_pedals(self):
        a, b, _, d = self.two([(.4, .05, .8)], pedals=False)
        self.assertEqual((a["thr"], a["brk"]), (None, None))
        corner = next(p for p in d["parts"] if p["kind"] == "corner")
        self.assertIsNotNone(corner["brake"])  # from the speed
        self.assertNotIn("throttle", corner)

    def test_the_lap_under_way_against_another_one(self):
        fake, book = follow(None, 330)
        now = 329.8
        lap = int(fake.gone(0, now))
        ref = {"name": "Rui", "ms": 90_000, "t": [900 * i for i in range(drivers.MARKS + 1)]}  # the same pace all around
        a = book.driver(0, None, ref)["against"]
        self.assertEqual((a["best"]["name"], a["best"]["ms"], a["own"]["ms"]), ("Rui", 90_000, book.cars[0].best))
        driven_, lost = int(fake.gone(0, now) % 1 * drivers.MARKS), a["best"]["lost"]
        self.assertEqual([x is None for x in lost], [i >= driven_ for i in range(drivers.MARKS)])
        real = (fake.when(0, lap + driven_ / drivers.MARKS) - fake.when(0, lap)) * 1000 - 900 * driven_
        self.assertAlmostEqual(sum(lost[:driven_]), real, delta=60)
        self.assertAlmostEqual(a["before"], fake.time(0, lap) * 1000, delta=30)
        self.assertEqual(book.driver(0, {**ref, "ms": 1})["against"]["own"]["name"], "Rui")  # the kept one counts when it is the faster one
        self.assertEqual(set(book.driver(3)["against"]), {"lap", "before", "own"})

    def test_another_number_of_steps(self):
        a, b, length, _ = self.two([(.4, .05, .8)])
        other = laps.trace(driven(LINE)[0], b["t"][-1], length * 1.3)
        self.assertNotEqual(other["n"], a["n"])
        d = laps.compare(a, other, length)
        self.assertEqual(len(d["gap"]), a["n"] + 1)
        self.assertAlmostEqual(d["gap"][-1], a["t"][-1] - b["t"][-1], delta=1)

    def test_a_corner_on_the_line_counts_once(self):
        v = [150 + round(100 * abs(math.sin(math.pi * (i / 100 + .1)))) for i in range(101)]  # slowest a bit before the line
        self.assertEqual(len(laps.turns(v)), 1)
        self.assertEqual(laps.turns([200] * 50 + list(range(200, 100, -2))), [])  # still braking there

    def test_a_track_without_corners(self):
        flat = {"n": 100, "t": list(range(0, 10100, 100)), "x": [0.0] * 101, "z": [0.0] * 101, "v": [200] * 101, "g": [6] * 101, "thr": None, "brk": None}
        self.assertEqual(laps.compare(flat, flat, 1000)["parts"], [{"kind": "straight", "from": 0, "to": 100, "ms": 0}])


class Kept(Days):
    def lap(self, ms, name="Ana", model="a", slow=(), pit=False):
        s, length = driven(LINE, slow)
        self.app.laps.drove((name, model, False), {"ms": ms, "pit": pit}, s, length, MAP)

    def list(self, store=None):
        return {(t["key"], x["name"], x["kind"]): x["ms"] for t in (store or self.app.laps).list("salt", {"alg": "Algarve"}, {"a": "Car A"}) for x in t["laps"]}

    def test_only_what_the_statistics_confirm(self):
        self.look(self.ago(1))
        self.lap(90_000)
        self.look(self.ago(1, 1), laps=1)
        self.assertEqual(self.list(), {})
        self.look(self.ago(1, 1), laps=2, last=90)
        self.tell(laps=1, clean=1, best=90_000, at=self.ago(1, 1))
        self.look(self.ago(1, 1))
        self.assertEqual(self.list(), {("alg", "Ana", "best"): 90_000})
        self.lap(91_000)  # with a cut
        self.look(self.ago(1, 2), laps=3, last=91)
        self.tell(laps=1, clean=0)
        self.look(self.ago(1, 2))
        self.assertEqual(self.list(), {("alg", "Ana", "best"): 90_000})
        self.lap(92_000)
        self.look(self.ago(1, 3), laps=4, last=92)
        self.tell(laps=1, clean=1)
        self.look(self.ago(1, 3))
        self.assertEqual(self.list(), {("alg", "Ana", "best"): 90_000, ("alg", "Ana", "last"): 92_000})

    def test_a_best_lap_of_a_race_with_cuts(self):
        self.look(self.NOON)
        for ms in (90_000, 89_000):
            self.lap(ms)
        self.tell(laps=5, clean=3, best=89_000, at=self.NOON)
        self.look(self.NOON + 60)
        self.assertEqual(self.list(), {("alg", "Ana", "best"): 89_000})

    def test_what_is_never_kept(self):
        self.app.friends.save({"on": True, "stats": False})
        self.look(self.NOON)
        self.lap(90_000)
        self.tell(laps=1, clean=1, best=90_000, at=self.NOON)
        self.look(self.NOON + 60)
        self.assertEqual(self.app.laps.list("salt", {}, {}), [])  # the statistics are off
        self.app.laps.waiting.clear()
        self.lap(90_000, pit=True)
        self.app.laps.drove(("Ana", "a", False), {"ms": 90_000, "pit": False}, driven(LINE)[0], 4000, None)  # no map
        self.assertEqual(self.app.laps.waiting, [])

    def test_the_other_disk(self):
        state, disk = Path(self.tmp.name) / "s", Path(self.tmp.name) / "disk"
        state.mkdir()
        disk.mkdir()
        s, length = driven(LINE)
        keep = lambda store, ms, account="111", track="alg", at=1: store.keep(track, account, "a", "Ana", ms, laps.trace(s, ms, length), length, MAP, at)  # noqa: E731
        first = laps.Laps(self.app, state)
        keep(first, 90_000)
        first.flush()
        self.assertEqual(len(list((state / "laps").glob("*.gz"))), 1)
        new = laps.Laps(self.app, state, disk)  # the folder came later
        new.flush()
        self.assertFalse((state / "laps").exists())
        self.assertEqual(self.list(new), {("alg", "Ana", "best"): 90_000})
        keep(new, 91_000, at=2)
        self.assertEqual(len(list((disk / "laps").glob("*.gz"))), 1)
        again = laps.Laps(self.app, state, disk)  # Pitwall started again
        self.assertEqual(self.list(again), {("alg", "Ana", "best"): 90_000, ("alg", "Ana", "last"): 91_000})
        a, b = again.list("salt", {}, {})[0]["laps"]
        d = again.two("salt", b["id"], a["id"])
        self.assertEqual((d["laps"][0]["ms"], d["laps"][1]["ms"], d["gap"][-1]), (91_000, 90_000, 1000))
        again.flush()
        self.assertEqual(json.loads((state / "laps.json").read_text()), {})
        self.assertEqual((next((disk / "laps").glob("*.gz")).stat().st_mode & 0o777), 0o600)
        keep(again, 88_000, at=3)
        again.flush()
        (disk / "laps/list.json").unlink(missing_ok=True)
        self.assertEqual(self.list(laps.Laps(self.app, state, disk)), {("alg", "Ana", "best"): 88_000})
        file = next((disk / "laps").glob("*.gz"))
        file.write_bytes(gzip.compress(b"{broken"))
        (disk / "laps/list.json").unlink(missing_ok=True)
        self.assertEqual(self.list(laps.Laps(self.app, state, disk)), {})
        self.assertEqual(len(list((disk / "laps").glob("*.broken"))), 1)

    def test_the_laps_to_drive_against(self):
        state = Path(self.tmp.name) / "s"
        state.mkdir()
        s, length = driven(LINE)
        store = laps.Laps(self.app, state)
        for account, name, ms in (("111", "Ana", 90_000), ("222", "Rui", 89_000), ("333", "Eva", 95_000)):
            store.keep("alg", account, "a", name, ms, laps.trace(s, ms, length), length, MAP, 1)
        store.flush()
        own, best = store.marks("alg", "111", "a")
        self.assertEqual([(x["name"], x["ms"], len(x["t"]), x["t"][0], x["t"][-1]) for x in (own, best)], [("Ana", 90_000, 101, 0, 90_000), ("Rui", 89_000, 101, 0, 89_000)])
        self.assertEqual([x["name"] for x in store.marks("alg", "222", "a")], ["Rui", "Ana"])
        self.assertEqual([x and x["name"] for x in store.marks("alg", None, "a")], [None, "Rui"])  # a bot
        self.assertEqual(store.marks("est", "111", "a"), (None, None))
        store._whole = None  # the disk is not asked again
        self.assertEqual(store.marks("alg", "111", "a"), (own, best))

    def test_from_the_live_data_to_the_page(self):
        """Ana drives, the statistics say that it counts, and the friends compare two laps."""
        self.app.friends.save({"on": True, "stats": True})
        fake, book = Fake(Path("."), lap=20), drivers.Book(self.app.laps.drove)
        book.marks(fake.track())
        fake.t0, real = 0, time.time
        try:
            for i in range(300):
                time.time = lambda i=i: i * .2
                f = drivers.tidy(fake.timing())
                f["length"] = 1500
                book.add(f)
        finally:
            time.time = real
        waiting = [w["ms"] for w in self.app.laps.waiting]
        self.assertEqual(len(waiting), 2)
        account, now = "76561190000000001", time.time()
        for ms in waiting:
            self.app.laps.counted(account, "Ana Duarte", "algarve|vento_gt3", ms, now)
        self.site.kept.clear()
        code, raw = self.visit("/api/laps")
        track, = json.loads(raw)
        self.assertEqual((code, track["key"], len(track["laps"])), (200, "algarve", 2 if waiting[0] < waiting[1] else 1))
        self.app.laps.keep("algarve", "222", "a", "Rui", 21_000, laps.trace(driven(LINE)[0], 21_000, 1500), 1500, MAP, now)
        self.app.laps.keep("estoril", "222", "a", "Rui", 21_000, laps.trace(driven(LINE)[0], 21_000, 1500), 1500, MAP, now)
        self.site.kept.clear()
        self.assertNotIn(b"76561190", raw)
        here, there = json.loads(self.visit("/api/laps")[1])
        one, other = here["laps"][0]["id"], here["laps"][-1]["id"]
        code, raw = self.visit(f"/api/laps/{one}/{other}")
        d = json.loads(raw)
        self.assertEqual((code, len(d["gap"]), d["map"]["available"]), (200, d["laps"][0]["n"] + 1, True))
        self.assertNotIn(b"76561190", raw)
        for wrong in (f"{one}/{one}", f"{one}/{there['laps'][0]['id']}", f"{one}/{'0' * 12}", one, f"{one}/../config"):
            self.assertEqual(self.visit("/api/laps/" + wrong)[0], 404, wrong)
        self.app.friends.save({"on": True, "stats": False})
        self.site.kept.clear()
        self.assertEqual((json.loads(self.visit("/api/laps")[1]), self.visit(f"/api/laps/{one}/{other}")[0]), ([], 404))
        self.app.friends.save({"on": True, "all": True, "code": "corrida7"})
        self.site.kept.clear()
        self.assertEqual((self.visit("/api/laps")[0], self.visit(f"/api/laps/{one}/{other}")[0]), (403, 403))


class Sessions(Days):
    def drove_lap(self, name="Ana Duarte", model="vento_gt3", ms=90_000, n=1, pit=False, slow=(), track="costa-norte", kind="Practice", bot=False):
        s, length = driven(LINE, slow)
        if not bot:
            self.app.laps.drove((name, model, False), {"n": n, "ms": ms, "pit": pit}, s, length, MAP, {"track": track, "kind": kind})

    def test_marks_clean_cut_pit_and_unknown_including_late_mark(self):
        self.app.friends.save({"on": True, "stats": True})
        self.look(self.NOON)
        self.drove_lap(ms=90_000, n=1, pit=True, track="alg", model="a", kind="Race")
        self.drove_lap(ms=91_000, n=2, track="alg", model="a", kind="Race")
        self.drove_lap(ms=92_000, n=3, track="alg", model="a", kind="Race")
        self.drove_lap(ms=93_000, n=4, track="alg", model="a", kind="Race")
        self.drove_lap(ms=94_000, n=5, track="alg", model="a", kind="Race")
        # lap 2 clean, lap 3 cut, laps 4 & 5 mixed (stay unknown)
        self.app.laps.counted("111", "Ana Duarte", "alg|a", 91_000, self.NOON)
        self.app.laps.marked_cut("Ana Duarte", "alg|a", 92_000)
        # end session BEFORE late clean mark for lap 4 arrives
        sid = self.app.laps.end_session(self.NOON + 10)
        self.assertIsNotNone(sid)
        self.app.laps.counted("111", "Ana Duarte", "alg|a", 93_000, self.NOON + 20)
        meta = self.app.laps.session_meta(sid, {"alg": "Algarve"}, {"a": "Car A"})
        self.assertEqual([l["mark"] for l in meta["laps"]], ["pit", "clean", "cut", "clean", "unknown"])
        raw = self.app.laps._session_path(sid).read_bytes()
        self.assertNotIn(b"76561190", gzip.decompress(raw))
        self.assertNotIn(b'"111"', gzip.decompress(raw))

    def test_session_flushes_on_switch_and_on_book_clear(self):
        self.app.friends.save({"on": True, "stats": True})
        fake = Fake(Path("."), lap=20)
        book = drivers.Book(self.app.laps.drove, self.app.laps.end_session)
        book.marks(fake.track())
        fake.t0, real = 0, time.time
        try:
            for i in range(250):
                time.time = lambda i=i: i * .2
                f = drivers.tidy(fake.timing())
                f["length"] = 1500
                book.add(f)
        finally:
            time.time = real
        self.assertIsNotNone(self.app.laps.current)
        # only humans recorded
        self.assertTrue(all(l["name"] == "Ana Duarte" for l in self.app.laps.current["laps"]))
        self.assertEqual(self.app.laps.sessions_list(), [])
        book.clear()  # server crashed / stopped
        self.assertIsNone(self.app.laps.current)
        slist = self.app.laps.sessions_list()
        self.assertEqual(len(slist), 1)
        self.assertEqual(slist[0]["people"][0]["name"], "Ana Duarte")

    def test_link_race_and_unlinked_sessions_and_compare_api(self):
        self.app.friends.save({"on": True, "stats": True})
        self.app.archive.save_settings({"on": True, "days": 30, "friends": True})
        self.app.game.current = lambda: ("algarve", "gt3")
        now = time.time()
        # Practice and Qualifying before race (Ana & Rui in Practice, only Ana in Quali)
        self.drove_lap("Ana Duarte", "vento_gt3", 92_000, n=1, track="algarve", kind="Practice")
        self.drove_lap("Rui Prata", "vento_gt3", 93_000, n=1, track="algarve", kind="Practice")
        self.app.laps.counted("76561190000000001", "Ana Duarte", "algarve|vento_gt3", 92_000, now - 300)
        # switching to Qualifying automatically saves Practice
        self.drove_lap("Ana Duarte", "vento_gt3", 91_000, n=1, track="algarve", kind="Qualifying")
        self.app.laps.counted("76561190000000001", "Ana Duarte", "algarve|vento_gt3", 91_000, now - 150)
        # switching to Race automatically saves Qualifying
        self.drove_lap("Ana Duarte", "vento_gt3", 90_500, n=1, slow=[(.4, .05, .85)], track="algarve", kind="Race")
        self.app.laps.counted("76561190000000001", "Ana Duarte", "algarve|vento_gt3", 90_500, now - 20)
        self.drove_lap("Ana Duarte", "vento_gt3", 91_500, n=2, pit=True, track="algarve", kind="Race")

        # Write finished race via Archive.look
        grid = [("Ana Duarte", "76561190000000001"), ("Rui Prata", "76561190000000002"), ("AI-Bot", None)]
        race_id = None
        for t, state in race(self.fake, grid, 3, 100, at="linked1"):
            race_id = self.app.archive.look(state, now + t) or race_id
        self.assertIsNotNone(race_id)

        # Verify race JSON has trackKey and linked sessions WITHOUT trace arrays
        doc = json.loads(gzip.decompress(self.app.archive.read(race_id)))
        self.assertEqual(doc["trackKey"], "algarve")
        self.assertEqual([s["kind"] for s in doc["sessions"]], ["Practice", "Qualifying", "Race"])
        for s in doc["sessions"]:
            for l in s["laps"]:
                self.assertNotIn("trace", l)
        # Verify linked Race session lap can be compared against kept best lap AND against another session lap
        self.site.kept.clear()
        ana_race_lap = doc["sessions"][2]["laps"][0]["id"]
        ana_quali_lap = doc["sessions"][1]["laps"][0]["id"]
        kept_list = json.loads(self.visit("/api/laps")[1])
        ana_best_id = next(x["id"] for t in kept_list if t["key"] == "algarve" for x in t["laps"] if x["kind"] == "best")
        code, raw = self.visit(f"/api/laps/{ana_race_lap}/{ana_quali_lap}")
        self.assertEqual(code, 200)
        self.assertIn(b"gap", raw)
        self.assertNotIn(b"76561190", raw)
        code, raw = self.visit(f"/api/laps/{ana_race_lap}/{ana_best_id}")
        self.assertEqual(code, 200)
        self.assertEqual(self.visit(f"/api/laps/{ana_race_lap}/{ana_race_lap}")[0], 404)
        self.assertEqual(self.visit("/api/session/deadbeef")[0], 404)
        code, raw = self.visit(f"/api/session/{doc['sessions'][0]['id']}")
        self.assertEqual(code, 200)
        self.assertNotIn(b"trace", raw)

        # Now add an UNLINKED Practice session with only Ana (no finished race)
        self.drove_lap("Ana Duarte", "vento_gt3", 89_500, n=1, track="algarve", kind="Practice")
        self.app.laps.counted("76561190000000001", "Ana Duarte", "algarve|vento_gt3", 89_500, now + 400)
        unlinked_sid = self.app.laps.end_session(now + 410)
        self.site.kept.clear()

        # Unlinked session must NOT appear in /api/archive
        archive_list = json.loads(self.visit("/api/archive")[1])
        self.assertEqual([r["id"] for r in archive_list], [race_id])

        # Unlinked session appears ONLY in Ana's driver page, NOT Rui's
        self.app.store.root.joinpath("stats").mkdir(exist_ok=True)
        self.app.store.root.joinpath("stats/players.json").write_text(json.dumps({
            "76561190000000001": {"Name": "Ana Duarte", "Laps": 5, "CleanLaps": 4, "Tracks": {}},
            "76561190000000002": {"Name": "Rui Prata", "Laps": 3, "CleanLaps": 2, "Tracks": {}},
        }), "utf-8")
        self.site.kept.clear()
        self.app.feed.kept.clear() if hasattr(self.app, "feed") else None
        drvs = json.loads(self.visit("/api/drivers")[1])["drivers"]
        ana_id = next(p["id"] for p in drvs if p["name"] == "Ana Duarte")
        rui_id = next(p["id"] for p in drvs if p["name"] == "Rui Prata")
        ana_person = json.loads(self.visit(f"/api/person/{ana_id}")[1])
        rui_person = json.loads(self.visit(f"/api/person/{rui_id}")[1])
        self.assertEqual([s["id"] for s in ana_person["sessions"]], [unlinked_sid])
        self.assertEqual(rui_person["sessions"], [])

        # Linked session hidden when archive.friends is off; unlinked stays visible
        self.app.archive.save_settings({"on": True, "days": 30, "friends": False})
        self.site.kept.clear()
        self.assertEqual(self.visit(f"/api/session/{doc['sessions'][0]['id']}")[0], 404)
        self.assertEqual(self.visit(f"/api/session/{unlinked_sid}")[0], 200)
        self.assertEqual(self.visit(f"/api/laps/{ana_race_lap}/{ana_best_id}")[0], 404)

        # Stats off hides sessions and session laps
        self.app.friends.save({"on": True, "stats": False})
        self.site.kept.clear()
        self.assertEqual(self.visit(f"/api/session/{unlinked_sid}")[0], 404)
        self.assertEqual(self.visit(f"/api/laps/{ana_race_lap}/{ana_quali_lap}")[0], 404)

        # Code required returns 403
        self.app.friends.save({"on": True, "stats": True, "all": True, "code": "corrida7"})
        self.site.kept.clear()
        self.assertEqual(self.visit(f"/api/session/{unlinked_sid}")[0], 403)
        self.assertEqual(self.visit(f"/api/laps/{ana_race_lap}/{ana_quali_lap}")[0], 403)

        # Removing the race deletes its linked sessions, keeping unlinked session
        self.app.archive.remove(race_id)
        remaining = {s["id"] for s in self.app.laps.sessions_list()}
        self.assertEqual(remaining, {unlinked_sid})

    def test_the_list_of_a_driver_opens_no_session(self):
        """However many sessions are kept, the page of a driver asks for all of them every half a minute."""
        self.app.friends.save({"on": True, "stats": True})
        self.drove_lap("Ana Duarte", "vento_gt3", 90_000, n=1, track="algarve")
        self.drove_lap("Ana Duarte", "vento_gt3", 92_000, n=2, track="algarve")
        self.drove_lap("Rui Prata", "vento_gt3", 91_000, n=1, track="algarve")
        for name, ms, mark in (("Ana Duarte", 90_000, "cut"), ("Ana Duarte", 92_000, "clean"), ("Rui Prata", 91_000, "clean")):
            self.app.laps._mark_session_lap(name, "vento_gt3", "algarve", ms, mark)
        first = self.app.laps.end_session(time.time() - 100)
        self.drove_lap("Ana Duarte", "vento_gt3", 93_000, n=1, track="algarve")
        second = self.app.laps.end_session(time.time())
        store = laps.Laps(self.app, self.app.laps.sessions_own.parent)
        opened, really = [], store._open_session
        store._open_session = lambda sid: opened.append(sid) or really(sid)
        mine = store.sessions_of("Ana Duarte", {"algarve": "Algarve"}, {"gt3": "GT3"})
        self.assertEqual([s["id"] for s in mine], [second, first])
        self.assertEqual(opened, [])
        self.assertEqual({k: mine[1][k] for k in ("kind", "track", "trackKey", "laps", "best", "bestId", "fastestId")},  # a lap with a cut is never the best one
                         {"kind": "Practice", "track": "Algarve", "trackKey": "algarve", "laps": 2, "best": 92_000, "bestId": f"{first}-1", "fastestId": f"{first}-2"})
        self.assertEqual([s["id"] for s in store.sessions_of("Rui Prata", {}, {})], [first])

        # a list from a version that did not write down the fastest lap: each session is opened once, never again
        path = store.sessions_dir / "list.json"
        path.write_text(json.dumps([{k: v for k, v in s.items() if k != "fastest"} for s in json.loads(path.read_text("utf-8"))]), "utf-8")
        for times in (2, 0):
            store, opened = laps.Laps(self.app, self.app.laps.sessions_own.parent), []
            really = store._open_session
            store._open_session = lambda sid, opened=opened, really=really: opened.append(sid) or really(sid)
            self.assertEqual(store.sessions_of("Ana Duarte", {}, {})[1]["fastestId"], f"{first}-2")
            self.assertEqual(len(opened), times)

    def restart(self):
        """Pitwall starts again: only what is on the disk is left."""
        self.app.laps = laps.Laps(self.app, self.app.laps.file.parent)
        return self.app.laps

    def only(self):
        """The laps of the one session that is kept, as (n, name, ms, mark)."""
        kept = self.app.laps.sessions_list()
        self.assertEqual(len(kept), 1)
        return [(l["n"], l["name"], l["ms"], l["mark"]) for l in self.app.laps.session_meta(kept[0]["id"], {}, {})["laps"]]

    def test_a_restart_in_the_middle_of_a_session_loses_no_lap(self):
        self.drove_lap(ms=90_000, n=1)
        self.drove_lap(ms=91_000, n=2)
        self.app.laps._mark_session_lap("Ana Duarte", "vento_gt3", "costa-norte", 90_000, "clean")
        self.restart()
        self.assertEqual(self.app.laps.sessions_list(), [])  # it still goes on
        self.app.laps._mark_session_lap("Ana Duarte", "vento_gt3", "costa-norte", 91_000, "cut")
        self.restart()
        self.drove_lap(ms=92_000, n=3)
        sid = self.app.laps.end_session()
        self.assertEqual(self.only(), [(1, "Ana Duarte", 90_000, "clean"), (2, "Ana Duarte", 91_000, "cut"), (3, "Ana Duarte", 92_000, "unknown")])
        self.assertIsNotNone(self.app.laps.two("salt", f"{sid}-0", f"{sid}-2"))
        self.assertIsNone(self.restart().current)  # written down: not a second time

    def test_a_best_lap_is_confirmed_after_a_restart(self):
        self.drove_lap(ms=90_000, n=1)
        self.drove_lap(ms=80_000, n=2, pit=True)
        self.restart()
        for ms in (80_000, 90_000):
            self.app.laps.counted("111", "Ana Duarte", "costa-norte|vento_gt3", ms, self.NOON)
        self.assertEqual([x["ms"] for x in self.app.laps.list("salt", {}, {})[0]["laps"]], [90_000])

    def test_another_session_after_the_restart_is_kept_apart(self):
        for n, kind, ago in ((1, "Practice", 0), (3, "Qualifying", 0), (3, "Practice", 7 * 3600)):
            with self.subTest(n=n, kind=kind, ago=ago):
                self.app.laps.tidy_sessions(time.time() + 9e9, 1, set(), None)
                self.drove_lap(ms=90_000, n=1)
                self.drove_lap(ms=91_000, n=2)
                before = self.restart().current["laps"][-1]
                before["at"] -= ago
                self.drove_lap(ms=92_000, n=n, kind=kind)
                self.app.laps.end_session()
                kept = self.app.laps.sessions_list()
                self.assertEqual(sorted(s["count"] for s in kept), [1, 2])
                self.assertEqual(max(kept, key=lambda s: s["count"])["at"], before["at"])  # when it was driven

    def test_a_file_cut_short_keeps_the_laps_before(self):
        self.drove_lap(ms=90_000, n=1)
        self.drove_lap(ms=91_000, n=2)
        p = self.app.laps.under_way
        whole = p.read_bytes()
        self.assertEqual((p.stat().st_mode & 0o777, len(self.restart().current["laps"])), (0o600, 2))
        p.write_bytes(whole[:-40])
        self.restart()
        self.drove_lap(ms=92_000, n=3)  # goes after what could be read
        self.assertEqual([l["ms"] for l in self.restart().current["laps"]], [90_000, 92_000])
        p.write_bytes(b"nothing of ours")
        self.assertIsNone(self.restart().current)
        self.drove_lap(ms=93_000, n=1)
        self.assertEqual(len(self.restart().current["laps"]), 1)

    def test_a_session_that_was_written_down_does_not_come_back(self):
        self.drove_lap()
        left = self.app.laps.under_way.read_bytes()
        self.app.laps.end_session()
        self.app.laps.under_way.write_bytes(left)  # it stopped right between the two
        self.assertIsNone(self.restart().current)
        self.assertFalse(self.app.laps.under_way.exists())

    def test_a_full_disk_does_not_stop_the_laps(self):
        self.app.laps.under_way = Path(self.tmp.name) / "not/there"
        self.drove_lap(n=1)
        self.drove_lap(n=2)
        self.app.laps.end_session()
        self.assertEqual(len(self.only()), 2)

    def ride(self, book, fake, steps, change=lambda f: f):
        real = time.time
        try:
            for i in steps:
                time.time = lambda i=i: i * .2
                f = drivers.tidy(fake.timing())
                f["length"] = 1500
                book.add(change(f))
        finally:
            time.time = real

    def test_the_live_timing_goes_on_with_the_same_session(self):
        """What the servers tell right after a restart: the same session, nothing yet (the normal server), another one, or that it stopped."""
        fake = Fake(Path("."), lap=20)
        fake.t0 = 0

        def start():
            book = drivers.Book(self.app.laps.drove, self.app.laps.end_session, self.app.laps.seen)
            book.marks(fake.track())
            return book
        self.ride(start(), fake, range(250))
        had = len(self.app.laps.current["laps"])
        self.assertGreater(had, 0)
        self.restart()
        self.ride(start(), fake, range(260, 270), lambda f: {**f, "key": "costa_norte||–", "kind": ""})
        self.assertEqual(self.app.laps.sessions_list(), [])
        self.ride(start(), fake, range(270, 500))
        self.assertGreater(len(self.app.laps.current["laps"]), had)
        self.assertEqual(self.app.laps.sessions_list(), [])
        had = len(self.app.laps.current["laps"])

        file = self.app.laps.under_way.read_bytes()
        for end in (lambda book: self.ride(book, fake, range(510, 512), lambda f: {**f, "key": "costa_norte|Practice|P"}), lambda book: book.clear()):
            self.app.laps.under_way.write_bytes(file)
            self.restart()
            end(start())
            self.assertEqual(len(self.only()), had)
            self.assertFalse(self.app.laps.under_way.exists())
            self.app.laps.tidy_sessions(time.time() + 9e9, 1, set(), None)

    def test_tidy_and_disk_migration_for_sessions(self):
        state, disk = Path(self.tmp.name) / "st", Path(self.tmp.name) / "dk"
        state.mkdir()
        disk.mkdir()
        self.app.friends.save({"on": True, "stats": True})
        old_store = laps.Laps(self.app, state)
        self.app.laps = old_store
        old_store.drove(("Ana Duarte", "a", False), {"n": 1, "ms": 90_000, "pit": False}, driven(LINE)[0], 4000, MAP, {"track": "alg", "kind": "Practice"})
        old_sid = old_store.end_session(time.time() - 40 * 86400)
        old_store.drove(("Ana Duarte", "a", False), {"n": 1, "ms": 89_000, "pit": False}, driven(LINE)[0], 4000, MAP, {"track": "alg", "kind": "Practice"})
        fresh_sid = old_store.end_session(time.time())
        new_store = laps.Laps(self.app, state, disk)
        new_store.bring_sessions()
        self.assertFalse((state / "sessions").exists())
        self.assertEqual({s["id"] for s in new_store.sessions_list()}, {old_sid, fresh_sid})
        new_store.tidy_sessions(time.time(), 30, set(), 500_000_000)
        self.assertEqual({s["id"] for s in new_store.sessions_list()}, {fresh_sid})
        new_store.tidy_sessions(time.time(), 30, set(), None)
        self.assertEqual({s["id"] for s in new_store.sessions_list()}, {fresh_sid})
        new_store.tidy_sessions(time.time(), 30, set(), 0)
        self.assertEqual(new_store.sessions_list(), [])
        self.assertEqual(self.get("archive")["space"], 10)
        self.assertEqual(self.post("archive", on=True, days=30, space=3)[0], 400)
        self.assertEqual(self.post("archive", on=True, days=30, space=0)[0], 200)
        self.assertEqual(self.get("archive")["space"], 0)
        self.assertEqual(self.post("archive", on=True, days=30, space=1)[0], 200)
        self.assertEqual(self.get("archive")["space"], 1)


for _name in [n for n in dir(Days) if n.startswith("test_") and n not in vars(Kept)]:
    setattr(Kept, _name, None)
for _name in [n for n in dir(Days) if n.startswith("test_") and n not in vars(Sessions)]:
    setattr(Sessions, _name, None)
del Days, Drivers, FriendsPage  # only their helpers, not their tests once more

if __name__ == "__main__":
    unittest.main()
