"""The laps of the bots next to the ones of people (pitwall/botlaps.py)."""
import gzip
import json
import sys
import time
import unittest
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
from fake_server import Fake, driven  # noqa: E402
from pitwall import botlaps, drivers  # noqa: E402
from test_laps import LINE, MAP  # noqa: E402
from test_pitwall import Days  # noqa: E402


class BotLaps(Days):
    SESSION = {"track": "alg", "kind": "Practice"}

    def drove(self, name, bot, slow=(), n=1, ms=None, ident=1, session=None):
        s, length = driven(LINE, slow)
        self.app.botlaps.drove(ident, (name, "vento_gt3", bot), {"n": n, "ms": ms or round(s[-1][1] - s[0][1]), "pos": 1, "pit": False}, s, length, MAP, session or self.SESSION)

    def test_bots_next_to_people(self):
        self.app.botlaps.about = {"7": {"strength": 88.0, "personality": "Chill", "fuel": 3}}
        for n in range(1, 4):
            self.drove("Ana Duarte", False, n=n)
            self.drove("Bot One", True, [(.42, .05, .75)], n=n, ident=7)
        self.drove("Bot One", True, ms=200_000, n=4)  # it spun: that says nothing about its corners
        self.assertEqual(self.app.botlaps.read()["sessions"], [])  # not on the disk for every lap
        self.app.botlaps.end()
        d = self.app.botlaps.read()
        self.assertEqual([(s["bots"], s["people"], s["strengths"]) for s in d["sessions"]], [(4, 3, [("Bot One", 88.0)])])
        c, = d["compared"]
        self.assertEqual((c["bots"]["laps"], c["people"]["laps"], c["left"]), (3, 3, 1))
        worst = max(c["parts"], key=lambda p: p["ms"])
        self.assertGreater(worst["ms"], 200)
        self.assertLess(worst["slowest"][0], worst["slowest"][1])
        self.assertLessEqual(abs(sum(p["ms"] for p in c["parts"]) - (c["bots"]["middle"] - c["people"]["middle"])), 5 * len(c["parts"]))
        path, = self.app.botlaps.folder.glob("*.json.gz")
        text = gzip.decompress(path.read_bytes()).decode()
        self.assertNotIn("Ana", text)  # people have no names in there
        self.assertNotIn("fuel", text)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_a_session_without_bots_and_a_switched_off_archive_leave_nothing(self):
        self.drove("Ana Duarte", False)
        self.app.botlaps.end()
        self.app.archive.save_settings({"on": False, "days": 30})
        self.drove("Bot One", True)
        self.app.botlaps.end()
        self.assertEqual(self.app.botlaps.read(), {"size": 0, "compared": [], "sessions": []})

    def test_another_session_is_another_file_and_the_oldest_go(self):
        for kind in ("Practice", "Qualify", "Race"):
            self.drove("Bot One", True, session={"track": "alg", "kind": kind})
        self.app.botlaps.end()
        self.assertEqual({s["kind"] for s in self.app.botlaps.read()["sessions"]}, {"Practice", "Qualify", "Race"})
        size, was = self.app.botlaps.read()["size"], botlaps.SPACE
        try:
            botlaps.SPACE = size - 1
            self.assertEqual(len(self.app.botlaps.read()["sessions"]), 2)
        finally:
            botlaps.SPACE = was

    def test_a_broken_file_does_not_stop_the_others(self):
        self.drove("Bot One", True)
        self.app.botlaps.end()
        (self.app.botlaps.folder / "0123abcd.json.gz").write_bytes(b"nothing")
        self.assertEqual(len(self.app.botlaps.read()["sessions"]), 1)

    def test_the_book_hands_over_bots_only_while_there_are_people(self):
        for people in (True, False):
            fake, told, real = Fake(Path("."), lap=20), [], time.time
            book = drivers.Book(every=lambda ident, who, *_: told.append(who[2]))
            book.marks(fake.track())
            fake.t0 = 0
            try:
                for i in range(250):
                    time.time = lambda i=i: i * .2
                    f = drivers.tidy(fake.timing())
                    if not people:
                        f["cars"] = [c for c in f["cars"] if c["bot"]]
                    book.add(f)
            finally:
                time.time = real
            self.assertEqual(set(told), {True, False} if people else set())


if __name__ == "__main__":
    unittest.main()
