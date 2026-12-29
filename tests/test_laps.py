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
from fake_server import Fake, driven  # noqa: E402
from pitwall import drivers, laps  # noqa: E402
from pitwall.archive import shape  # noqa: E402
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


for _name in [n for n in dir(Days) if n.startswith("test_") and n not in vars(Kept)]:
    setattr(Kept, _name, None)
del Days, Drivers, FriendsPage  # only their helpers, not their tests once more

if __name__ == "__main__":
    unittest.main()
