"""The page with a pretend server and invented data, to work on it or to try it: python3 tests/demo.py [port]
The page for the friends runs on the next port."""
import bisect
import zlib
import random
import json
import math
import os
import struct
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent.parent), str(Path(__file__).resolve().parent)]
from fake_server import Fake, driven, race  # noqa: E402
from pitwall import friends  # noqa: E402
from pitwall.app import App, make_handler  # noqa: E402
from pitwall.archive import shape  # noqa: E402
from pitwall.diary import brief, day_of  # noqa: E402
from pitwall.feed import make_feed  # noqa: E402
from pitwall.laps import trace  # noqa: E402

TRACKS = [("costa-norte", "Costa Norte", "Portugal", 24, True), ("lakeside", "Lakeside Park", "Canada", 30, True), ("old-harbour", "Old Harbour Street Circuit", "Malta", 18, True),
          ("karthalle", "Karthalle Süd", "Germany", 14, True), ("sierra-alta", "Sierra Alta", "Spain", 28, True), ("passo", "Passo del Vento", "Italy", 26, True), ("fjordring", "Fjordring", "Norway", 24, True), ("mosswood", "Mosswood Hill Climb", "Wales", 6, False)]
CARS = [("vento_gt3", "Vento GT3", "Vento", 540), ("aro_r8c", "Aro R8 Cup", "Aro", 520), ("lince_gt3", "Lince GT3 Evo", "Lince", 550), ("brisa_mx", "Brisa MX Cup", "Brisa", 160),
        ("kart_270", "Kart 270", "Rua Kart", 9), ("faisca_79", "Faísca 312 (1979)", "Faísca", 510)]
CASUAL = "ABS_ALLOWED=2\nTC_ALLOWED=2\nSTABILITY_ALLOWED=1\nAUTOCLUTCH_ALLOWED=1\nTYRE_BLANKETS_ALLOWED=1\nDAMAGE_MULTIPLIER=0\nFUEL_RATE=0\nTYRE_WEAR_RATE=0\n"
CLASSES = [("gt3", "GT3", "Three brands, equal pace", CARS[:3], 4, 20), ("gt3-casual", "GT3 Casual", "All aids, no damage", CARS[:3], 4, 20), ("brisa-cup", "Brisa Cup", "Small, light and close", CARS[3:4], 6, 14),
           ("karts", "Karts", "Nobody lifts", CARS[4:5], 10, 4), ("classics", "Classic Grand Prix", "No aids at all", CARS[5:], 4, 16)]


def lane(key):
    """An invented track in the format of the game: every name another shape."""
    if key == "costa-norte":  # the one on the live map
        points = [Fake.pos(None, i / 600) for i in range(600)]
        return struct.pack("<iiii", 7, 600, 0, 0) + b"".join(struct.pack("<ffffi", x, 0, z, i * 5.0, i) for i, (x, z) in enumerate(points))
    r = random.Random(key)
    waves = [(n, r.uniform(20, 260) / n, r.uniform(0, 6.3)) for n in (2, 3, 4, 5, 7)]
    out = b""
    for i in range(600):
        a = i / 600 * 2 * math.pi
        d = 420 + sum(h * math.sin(n * a + p) for n, h, p in waves)
        out += struct.pack("<ffffi", 1.7 * d * math.cos(a), 0, d * math.sin(a), i * 5.0, i)
    return struct.pack("<iiii", 7, 600, 0, 0) + out


def scene(key, w=480, h=270):
    """An invented landscape as a PNG: a sky, a low sun and four rows of hills."""
    r = random.Random(key + "!")
    top, low, near = [(24, 52, 92), (242, 158, 96), (28, 44, 40)] if r.random() < .4 else [(58, 118, 178), (214, 226, 222), (30, 66, 48)] if r.random() < .6 else [(52, 58, 84), (226, 186, 170), (36, 40, 58)]
    mix = lambda a, b, k: tuple(x + (y - x) * k for x, y in zip(a, b))  # noqa: E731
    sun, rows = (w * r.uniform(.2, .8), h * r.uniform(.3, .5)), []
    ridges = []
    for n in range(4):
        waves = [(f * r.uniform(.7, 1.3), a, r.uniform(0, 6.3)) for f, a in ((.008, 26), (.021, 12), (.055, 4), (.13, 1.6))]
        ridges.append(([h * (.5 + n * .13) + sum(a * math.sin(f * x + c) for f, a, c in waves) for x in range(w)], mix(low, near, .28 + n * .24)))
    for y in range(h):
        row = bytearray(1)
        for x in range(w):
            c = mix(top, low, min(1, y / (h * .62)))
            c = mix(c, (255, 244, 214), max(0, 1 - math.hypot(x - sun[0], y - sun[1]) / 120) ** 2 * .8)
            for line, colour in ridges:
                c = mix(c, colour, max(0, min(1, y - line[x])))
            row += bytes(int(max(0, min(255, v))) for v in c)
        rows.append(bytes(row))
    part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + part(b"IDAT", zlib.compress(b"".join(rows))) + part(b"IEND", b"")


def make(root):
    def put(rel, text):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode())
    put("cfg/server_cfg.ini", "[SERVER]\nNAME=Sunday League | {track} | {class}\nPASSWORD=demo\nADMIN_PASSWORD=demo-admin\nMAX_CLIENTS=24\nSUN_ANGLE=16\nTC_ALLOWED=1\nABS_ALLOWED=1\nSTABILITY_ALLOWED=0\n"
        "AUTOCLUTCH_ALLOWED=1\nTYRE_BLANKETS_ALLOWED=1\nFUEL_RATE=100\nDAMAGE_MULTIPLIER=50\nTYRE_WEAR_RATE=100\nALLOWED_TYRES_OUT=3\nSTART_RULE=1\n\n[PRACTICE]\nTIME=15\nIS_OPEN=1\n\n[QUALIFY]\nTIME=10\nIS_OPEN=1\n\n"
        "[RACE]\nLAPS=10\nTIME=0\nWAIT_TIME=60\nIS_OPEN=2\n\n[DYNAMIC_TRACK]\nSESSION_START=96\nLAP_GAIN=30\n\n[WEATHER_0]\nGRAPHICS=3_clear_type=16\nBASE_TEMPERATURE_AMBIENT=20\nBASE_TEMPERATURE_ROAD=8\nWIND_BASE_SPEED_MIN=0\nWIND_BASE_SPEED_MAX=5\n")
    put("cfg/plugin_bot_driver_cfg.yml", "AiStrength: 88\nMaxBots: -1\nPersonalities:\n" + "".join(f"  - Name: {n}\n    Share: {s}\n" for n, s in (("Balanced", 40), ("DiveBomber", 20), ("Chill", 20), ("FuelSaver", 20))))
    put("cfg/extra_cfg.yml", "EnableWeatherFx: true\n")
    put("rotation.yml", "Tracks:\n" + "".join(f"  - {t[0]}\n" for t in TRACKS if t[4]) + "  - lakeside+brisa-cup\n  - karthalle+karts\n  - old-harbour+classics\n  - sierra-alta+gt3\n  - lakeside+gt3-casual\n  - costa-norte+brisa-cup\nClass: gt3\n")
    put("current-preset", "costa-norte+gt3")
    put("blacklist.txt", "")  # the server makes it at its first start
    for key, title, country, boxes, ai in TRACKS:
        put(f"presets/tracks/{key}/server_cfg.ini", f"[SERVER]\nTRACK={key}\nCONFIG_TRACK=\n\n[PRESET]\nTRACK_TITLE={title}\n")
        put(f"content/tracks/{key}/ui/ui_track.json", f'{{"name": "{title}", "country": "{country}", "pitboxes": "{boxes}"}}')
        if ai:
            put(f"content/tracks/{key}/ai/fast_lane.ai", lane(key))
        if boxes > 20:
            put(f"content/tracks/{key}/ui/preview.png", scene(key))
    for key, name, brand, power in CARS:
        put(f"content/cars/{key}/data.acd", "x")
        put(f"content/cars/{key}/ui/ui_car.json", f'{{"name": "{name}", "brand": "{brand}", "bhp": "{power} bhp"}}')
    for key, title, text, cars, people, bots in CLASSES:
        put(f"presets/classes/{key}/entry_list.ini", "\n".join(f"[CAR_{i}]\nMODEL={cars[i % len(cars)][0]}\nSKIN=\n" + ("AI=fixed\n" if i >= people else "") for i in range(people + bots)))
        put(f"presets/classes/{key}/server_cfg.ini", f"[SERVER]\nCARS={';'.join(c[0] for c in cars)}\n{CASUAL if key == 'gt3-casual' else ''}\n[PRESET]\nCLASS_TITLE={title}\nDESCRIPTION={text}\n" + ("GROUP=Single-seaters\n" if key == "classics" else ""))


def past(root):
    """What invented players did before, in the server's own format."""
    day = lambda n: time.strftime("%Y-%m-%dT21:00:00Z", time.gmtime(time.time() - n * 86400))  # noqa: E731

    def lap(ms, laps, clean, ago=40):
        return {"Best": {"Ms": ms, "Date": day(ago)}, "Weeks": {}, "Laps": laps, "CleanLaps": clean}
    # name, races, wins, podiums, laps, laps without cuts, the tracks, km and incidents of late, days since they were here
    people = [("Ana Duarte", 14, 5, 9, 412, 361, {"costa-norte|vento_gt3": lap(100870, 96, 88), "lakeside|vento_gt3": lap(93410, 61, 50, 2), "karthalle|kart_270": lap(48120, 120, 111)}, 900, 30, 0),
              ("Rui Prata", 12, 3, 7, 350, 280, {"costa-norte|vento_gt3": lap(101560, 80, 60), "sierra-alta|lince_gt3": lap(121300, 44, 31), "karthalle|kart_270": lap(48390, 70, 52), "lakeside|aro_r8c": lap(93980, 30, 21)}, 700, 160, 1),
              ("Marta Reis", 9, 2, 4, 220, 196, {"costa-norte|lince_gt3": lap(100410, 40, 33, 12), "lakeside|lince_gt3": lap(94120, 38, 33), "passo|faisca_79": lap(131870, 24, 20)}, 460, 60, 1),
              ("Tiago Lemos", 9, 1, 3, 205, 141, {"costa-norte|aro_r8c": lap(101990, 52, 30), "karthalle|kart_270": lap(47960, 88, 70, 90)}, 390, 150, 3), ("Inês Faria", 7, 1, 3, 164, 149, {"sierra-alta|vento_gt3": lap(120740, 61, 57), "costa-norte|vento_gt3": lap(102340, 33, 30)}, 350, 20, 3),
              ("Nuno Valente", 4, 0, 1, 71, 48, {"lakeside|brisa_mx": lap(112450, 41, 29)}, 130, 48, 11), ("Joana Pires", 2, 0, 0, 23, 19, {"karthalle|kart_270": lap(49870, 23, 19)}, 15, 4, 26)]
    # and a long list of people who came once or twice
    more = "Afonso Seixas,Álvaro Brito,Beatriz Vilar,Bruno Sá,Carla Teles,Catarina Pinho,César Lobo,Daniel Rocha,Diogo Matos,Eva Moura,Fábio Neto,Gonçalo Reis,Helena Dias,Hugo Farto,Ivo Ramos,Joana Mota,João Leal,Luís Prata,Mara Fonte,Márcio Vale,Nélson Couto,Olga Serra,Paulo Trigo,Raquel Nobre,Sérgio Lima,Sofia Anes,Telmo Cruz,Vera Costa,Xavier Paz,Zita Melo"
    people += [(n, 1 + i % 2, 0, 0, 9 + i % 5, 7 + i % 4, {}, 8, 2, 30 + i) for i, n in enumerate(more.split(","))]
    data = {str(76561190000000001 + i): {"Name": n, "LastSeen": day(seen), "Km": km * 1.9, "Laps": laps, "CleanLaps": clean, "CarContacts": 11 + i, "WallContacts": 7 + i, "Cuts": laps - clean, "Races": races, "Finishes": races - 1, "Wins": wins, "Podiums": pod,
                                                "RecentKm": km, "RecentIncidents": bad, "Tracks": t} for i, (n, races, wins, pod, laps, clean, t, km, bad, seen) in enumerate(people)}
    (root / "stats").mkdir(exist_ok=True)
    (root / "stats/players.json").write_text(json.dumps(data), "utf-8")


def diary(app):
    """What the same people did on each day of the last two years: most of them learn, one gets worse, and some come and go."""
    r, now, days = random.Random(7), time.time(), {}
    people = json.loads((app.store.root / "stats/players.json").read_text("utf-8"))
    for i, (account, p) in enumerate(list(people.items())[:6]):
        for ago in range(720, -1, -1):
            if r.random() > (.9 if ago < 2 else .4 - i * .04) or i == 5 and ago < 11:
                continue
            learn = (ago / 720) ** .7 * (.05 if i != 3 else -.012) + r.uniform(0, .012)
            laps = r.randint(6, 24)
            clean, races = sum(r.random() > .1 + learn * 4 for _ in range(laps)), r.randint(0, 2)
            wins, podiums = sum(r.random() < .3 - i * .04 for _ in range(races)), races and r.randint(0, races)
            d = days.setdefault(day_of(now - ago * 86400), {})[account] = {"km": laps * 4.6, "laps": laps, "clean": clean, "cuts": laps - clean, "races": races, "finishes": races, "wins": wins, "podiums": max(wins, podiums),
                                                                         "contacts": int(laps * r.uniform(0, .08 + learn * 2)), "walls": int(laps * r.uniform(0, .05 + learn * 2)), "safety": round(max(0, min(5, 4.6 - i * .3 - learn * 30)), 1), "tracks": {}}
            for key, t in p["Tracks"].items():
                if t["Best"] and r.random() < .6:
                    d["tracks"][key] = [laps // 2, clean // 2, round(t["Best"]["Ms"] * (1.001 + max(0, learn)))]
    with app.diary.lock:
        app.diary.days, app.diary.changed, app.diary.seen, app.diary.since = days, set(days), None, now - 721 * 86400
        app.diary._dated(people, now)
        app.diary.seen = {k: brief(p) for k, p in people.items()}
        app.diary.save()
        app.diary.flush(day_of(now))
    app.diary.start()


def traced(app, fake):
    """The same best laps as in past(), point by point: everybody is slow somewhere else."""
    slow = {"Ana Duarte": [(.26, .05, .9), (.57, .05, .86)], "Rui Prata": [(.45, .05, .85), (.89, .04, .9)], "Marta Reis": [(.81, .04, .95)], "Tiago Lemos": [(.03, .04, .87), (.57, .05, .9), (.89, .03, .85)], "Inês Faria": [(.26, .04, .84), (.81, .06, .92)]}
    line, r = [fake.pos(i / 1200) for i in range(1200)], random.Random(3)
    for account, p in json.loads((app.store.root / "stats/players.json").read_text("utf-8")).items():
        for key, t in p["Tracks"].items():
            track, _, car = key.partition("|")
            if p["Name"] not in slow or track != "costa-norte":
                continue
            for extra, ago in ((0, 9), (r.randint(240, 900), 1)):
                way = side(line, r.uniform(-3, 3), r.uniform(0, 6))
                points, length = driven(way, slow[p["Name"]] + ([(r.random(), .05, .85)] if extra else []), grip=15 + r.uniform(-.4, .4), ms=t["Best"]["Ms"] + extra)
                app.laps.keep(track, account, car, p["Name"], t["Best"]["Ms"] + extra, trace(points, t["Best"]["Ms"] + extra, length), length, shape(fake.track()), time.time() - ago * 86400)


def side(line, much, begin):
    """The same road, a bit more to one side here and to the other there."""
    out = []
    for i, (x, z) in enumerate(line):
        (a, b), (c, d) = line[i - 1], line[(i + 1) % len(line)]
        far, off = math.dist((a, b), (c, d)), much * math.sin(i / len(line) * 2 * math.pi * 6 + begin)
        out.append((x - (d - b) / far * off, z + (c - a) / far * off))
    return out


class Racing(Fake):
    """The cars of Fake, but they brake for the corners, and lose time somewhere else on every lap."""
    def __init__(self, *args):
        super().__init__(*args)
        raw = [Fake.pos(self, i / 4000) for i in range(4001)]
        self.far = [0]
        for a, b in zip(raw, raw[1:]):
            self.far.append(self.far[-1] + math.dist(a, b))
        line, r = [self.pos(i / 1200) for i in range(1200)], random.Random(5)
        self.ways = [[(p[1], p[0]) for p in driven(line, [(r.random(), .05, r.uniform(.8, .93)) for _ in range(2)], ms=1)[0]] for _ in range(9)]
        for w in self.ways:  # (part of the time, part of the track)
            w[:] = [((t - w[0][0]) / (w[-1][0] - w[0][0]), at) for t, at in w]

    def pos(self, s):
        """In even steps, like the line of a real track."""
        want = s % 1 * self.far[-1]
        i = min(bisect.bisect_right(self.far, want), 4000)
        return Fake.pos(self, (i - 1 + (want - self.far[i - 1]) / (self.far[i] - self.far[i - 1])) / 4000)

    def gone(self, i, t):
        laps = Fake.gone(self, i, t)
        way, u = self.ways[(int(laps) + i) % 9], laps % 1
        k = min(max(1, bisect.bisect_right(way, (u, 2))), len(way) - 1)
        (a, x), (b, y) = way[k - 1], way[k]
        return int(laps) + min(x + (y - x) * (u - a) / (b - a), .999999)

    def when(self, i, laps):
        lo, hi = -9 * self.lap, 999 * self.lap
        for _ in range(40):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if Fake.gone(self, i, mid) < laps else (lo, mid)
        return lo

    def cars(self):
        return [{**c, "speed": round(math.hypot(c["vx"], c["vz"]) * 3.6)} for c in super().cars()]

    def timing(self):
        out, now = super().timing(), time.time() - self.t0
        for c in out["cars"]:
            a, b, d = (self.gone(c["id"], now + k) for k in (-.15, 0, .15))
            push = d - 2 * b + a
            c |= {"thr": 0 if push < -1e-5 else 1, "brk": push < -3e-5}
        return out


def drive(site, fake):
    """What the game of Ana would send about her car."""
    while True:
        conf, me = site.config(), next(c for c in fake.timing()["cars"] if c["id"] == 0)
        if conf["on"]:
            t, hard = me["lap"] + me["lf"], me["brk"]
            wheel = lambda n: {"tyreCoreTemperature": 84 + 9 * math.sin(t * 9 + n), "tyreInsideTemperature": 92 + 14 * math.sin(t * 9 + n), "tyreMiddleTemperature": 85 + 9 * math.sin(t * 9 + n), "tyreOutsideTemperature": 74 + 12 * math.sin(t * 7 + n),  # noqa: E731
                               "tyreOptimumTemperature": 85, "tyrePressure": 26.4 + .5 * math.sin(t + n), "tyreWear": .012 * (t - 3) + .004 * n, "discTemperature": (610 if hard else 380) - 90 * (n > 1) + 40 * math.sin(t * 30), "suspensionDamage": 0, "isBlown": False}
            site.report(conf, {"slot": 0, "key": site.key_for(conf, 0), "wheels": [wheel(n) for n in range(4)], "car": {
                "fuel": max(3, 44 - 2.7 * (t - 3)), "maxFuel": 110, "fuelPerLap": 2.7, "engineLifeLeft": 965, "gearboxDamage": .02, "waterTemperature": 88, "gas": me["thr"], "brake": .85 if hard else 0, "clutch": 0, "rpm": me["rpm"], "rpmLimiter": 8600, "absMode": 3, "absModes": 9,
                "absInAction": hard, "tractionControlMode": 4, "tractionControlModes": 9, "tractionControlInAction": me["thr"] > .97, "brakeBias": .56, "drsPresent": False, "isLapValid": True, "wheelsOutside": 0, "gx": 1.6 * math.sin(t * 19), "gz": 1.4 if hard else -.5, "front": 14, "rear": 0, "left": 0, "right": 0}})
        time.sleep(.25)


if __name__ == "__main__":
    port, bind = int(sys.argv[1]) if len(sys.argv) > 1 else 8095, os.environ.get("BIND", "127.0.0.1")
    with tempfile.TemporaryDirectory() as tmp:
        data, share = Path(tmp) / "data", Path(tmp) / "share"
        make(data)
        past(data)
        share.mkdir()
        for name, size in (("Lakeside Park 1.2.zip", 640), ("Vento GT3 pack.rar", 85), ("Karthalle Sued.7z", 210)):
            with open(share / name, "wb") as f:
                f.truncate(size * 1_000_000)
        fake = Racing(data, "demo-admin", float(os.environ.get("LAP", 101.2)))
        url = fake.serve()[1]
        fake.done, fake.per, fake.running = 2, 4, not os.environ.get("OFF")
        app = App(data, tmp, url, url, share, True)
        app.friends.save({"on": True, "downloads": True, "telemetry": True, "address": "http://127.0.0.1", "game": "127.0.0.1", "start": True, "idle": 10, "vote": True, "every": 1, "league": True, "title": "Sunday League", "code": "demo-code", "note": "We race on Sundays at 21:30. The address of the server and its password are in the group."})
        for item in app.friends.items():
            app.friends.edit(item["id"], show=True)
        app.friends.add("Old Harbour Street Circuit", url="https://example.com/old-harbour")
        feed = ThreadingHTTPServer(("127.0.0.1", 0), make_feed(app))
        page = friends.Site(f"http://127.0.0.1:{feed.server_port}", share)
        site = friends.Limited((bind, port + 1), friends.make_handler(page))
        app.vote.start()
        names, bots = [(n, str(76561190000000001 + i)) for i, n in enumerate(("Ana Duarte", "Rui Prata", "Marta Reis", "Tiago Lemos", "Inês Faria"))], ["AI-Felix Hartmann", "AI-Diego Ferraz", "AI-Mika Salonen", "AI-Tom Baker"]
        for n in range(0 if os.environ.get("NEW") else 14):
            grid = [(p[0], p[1]) for i, p in enumerate(names) if (n + i) % 5] + [(b, None) for b in bots]
            grid.sort(key=lambda g: (len(g[0]) * 7 + n * 13 + ord(g[0][-1]) * (n + 3)) % 11 + (3 if g[1] is None else 0))
            app.league.names.update(names)
            app.game.current = lambda c=("gt3", "karts", "gt3-casual")[n % 3], t=("costa-norte", "karthalle", "lakeside")[n % 3]: (t, c)
            app.league.look({"lastRace": {"at": str(n), "rows": [{"name": g, "bot": a is None, "laps": 10, "gap": "", "best": f"1:4{i}.{n:03}"} for i, (g, a) in enumerate(grid)]}}, time.time() - (20 - n) * 6 * 86400)  # older than what is kept
        everybody = [(p["Name"], a) for a, p in json.loads((data / "stats/players.json").read_text("utf-8")).items()]
        app.league.names.update(everybody)
        for n in range(0 if os.environ.get("NEW") else 24):  # a month of races, short ones, with other people every time
            app.game.current = lambda c=("gt3", "karts", "gt3-casual", "gt3")[n % 4], t=("costa-norte", "karthalle", "lakeside", "sierra-alta")[n % 4]: (t, c)
            grid = [everybody[(n * 5 + i * 7) % len(everybody)] for i in range(3)] + [names[n % 5], names[(n + 2) % 5]] + [(b, None) for b in bots[:2]]
            grid = list(dict(grid[n % 7:] + grid[:n % 7]).items())
            when = time.time() - (30 - n) * 86400 + 3600
            for t, state in race(fake, grid, 4, 100, every=1, at=f"m{n}"):
                app.archive.look(state, when + t)
            app.league.look(state, when + t)
        for n in range(0 if os.environ.get("NEW") else 3):  # races to look at again
            cls, when = ("gt3", "gt3-casual", "gt3")[n], time.time() - (3 - n) * 2 * 86400
            app.game.current = lambda c=cls: ("costa-norte", c)
            grid = names[n % 2:4] + [(b, None) for b in bots + ["AI-Luca Moretti", "AI-Kenji Mori", "AI-Sven Olsen"]]
            grid = grid[n:] + grid[:n]
            if n == 2:  # full weekend: Practice, Qualifying and Race laps with clean, pit and cut marks
                line, outline, car_of = [fake.pos(i / 1200) for i in range(1200)], shape(fake.track()), {"Ana Duarte": "vento_gt3", "Rui Prata": "vento_gt3", "Marta Reis": "lince_gt3", "Tiago Lemos": "aro_r8c"}
                for kind, ago, laps_n in (("Practice", 2400, 3), ("Qualifying", 900, 3), ("Race", 0, 5)):
                    for name, account in names[n % 2:4]:
                        model = car_of.get(name, "vento_gt3")
                        for ln in range(1, laps_n + 1):
                            ms = 100400 + (ln % 3) * 650 + (len(name) % 4) * 180
                            pit = ln == 1 and kind != "Race"
                            slow = [(.26, .05, .86)] if ln == 2 else [(.57, .05, .84)] if ln == 3 else ()
                            pts, length = driven(line, slow, ms=ms)
                            app.laps.drove((name, model, False), {"n": ln, "ms": ms, "pit": pit}, pts, length, outline, {"track": "costa-norte", "kind": kind})
                            if not pit:
                                if kind == "Race" and ln == 3 and name == "Ana Duarte":
                                    app.laps.marked_cut(name, f"costa-norte|{model}", ms)
                                elif kind == "Race" and ln == 4 and name == "Ana Duarte":
                                    pass  # stays unconfirmed
                                else:
                                    app.laps.counted(account, name, f"costa-norte|{model}", ms, when - ago + ln * 100)
                    app.laps.end_session(when - ago + laps_n * 105)
            for t, state in race(fake, grid, 8 + n, 100, at=str(n), touches=[(140, "Ana Duarte", "Rui Prata"), (371, "Marta Reis", None)] if n == 2 else None):
                app.archive.look(state, when + t)
            app.league.look(state, when + t)
        if not os.environ.get("NEW"):  # unlinked Practice session: visible only on Ana's and Rui's driver pages
            line, outline = [fake.pos(i / 1200) for i in range(1200)], shape(fake.track())
            app.game.current = lambda: ("costa-norte", "gt3")
            for name, account, model, base in (("Ana Duarte", "76561190000000001", "vento_gt3", 100750), ("Rui Prata", "76561190000000002", "vento_gt3", 101420)):
                for ln in range(1, 4):
                    ms = base + (ln - 1) * 480
                    pts, length = driven(line, [(.45, .05, .86)] if ln > 1 else (), ms=ms)
                    app.laps.drove((name, model, False), {"n": ln, "ms": ms, "pit": ln == 1}, pts, length, outline, {"track": "costa-norte", "kind": "Practice"})
                    if ln == 2:
                        app.laps.counted(account, name, f"costa-norte|{model}", ms, time.time() - 3600)
                    elif ln == 3:
                        app.laps.marked_cut(name, f"costa-norte|{model}", ms)
            app.laps.end_session(time.time() - 3500)
            for n in range(1, 12):  # and older ones of Ana, more than her page shows at once
                for ln in range(1, 3 + n % 3):
                    ms = 101000 + n * 90 + ln * 210
                    pts, length = driven(line, [(.3, .05, .88)], ms=ms)
                    app.laps.drove(("Ana Duarte", "vento_gt3", False), {"n": ln, "ms": ms, "pit": False}, pts, length, outline, {"track": "costa-norte", "kind": "Qualifying" if n % 4 == 0 else "Practice"})
                app.laps.end_session(time.time() - n * 2 * 86400)
        app.archive.save_settings({"on": True, "days": 30, "friends": True})
        if not os.environ.get("NEW"):
            diary(app)
            traced(app, fake)
        app.game.__dict__.pop("current", None)
        for s in (feed, site):
            threading.Thread(target=s.serve_forever, daemon=True).start()
        def ballots():
            """A few votes, as soon as there is something to vote for."""
            while not app.vote.ballot:
                time.sleep(1)
            b = app.vote.ballot
            for i, k in enumerate(["GT3", "GT3", "GT3", "Karts"]):
                if k in b.kinds:
                    b.votes[f"demo {i}"] = (k, b.kinds[k][0]["id"])
        threading.Thread(target=ballots, daemon=True).start()
        threading.Thread(target=drive, args=(page, fake), daemon=True).start()
        print(f"http://127.0.0.1:{port} (create any password)\nhttp://127.0.0.1:{port + 1} (for the friends, with the code demo-code)", flush=True)
        try:
            ThreadingHTTPServer((bind, port), make_handler(app)).serve_forever()
        except KeyboardInterrupt:
            pass
