"""Tracks, classes, settings and bots, as the page needs them. Works on the files, with or without a running server."""
import math
import re
import struct
import unicodedata
from collections import Counter

from . import schema
from .files import BadRequest, ini_read, ini_set, yaml_list, yaml_list_add, yaml_list_set, yaml_list_remove, yaml_read, yaml_set

BOT_FILE = "cfg/plugin_bot_driver_cfg.yml"
SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")
# Copies of a class with other rules for one race. Never shown. Two, so that the one that runs is not the one being written.
ONCE = ("pitwall-once-1", "pitwall-once-2")


# The group of a class, from its name. The first match wins; GROUP in [PRESET] of the class goes before all of this.
GROUPS = [(name, re.compile(rf"\b(?:{words})\b", re.I)) for name, words in (
    ("Karts", r"karts?|karting"), ("Drift", r"drift\w*"), ("Rally", r"wrc|rally\w*|rallye|rali\w*"),
    ("One-make cups", r"cup|trofeo|troféu|taça"), ("GT1", "gt1"), ("GT2", "gt2"), ("GT3", "gt3"), ("GT4", "gt4"), ("GTE", "gte|lmgte"),
    ("F1", r"f1|formula (?:1|one)"), ("Single-seaters", r"f[2-4]|f3000|formula|indy\w*"),
    ("Endurance", r"lmp\d?|lmh|lmdh|le mans|group c|grupo c|endurance|prototypes?"),
    ("Touring cars", r"touring|turismos?|dtm|btcc|wtcc|tcr"),
    ("Road cars", r"jdm|suvs?|road|street|hyper ?cars?|hipercarros|super ?cars?|supercarros"),
)]
OTHER = "Other"
GROUP_ORDER = ["F1", "Single-seaters", "GT3", "GT2", "GT4", "GT1", "GTE", "Endurance", "One-make cups", "Touring cars", "Rally", "Drift", "Karts", "Road cars", OTHER]


def group_of(key, title):
    text = f"{title} {key}".replace("-", " ").replace("_", " ")
    return next((name for name, words in GROUPS if words.search(text)), OTHER)


def split(preset):
    track, _, cls = (preset or "").partition("+")
    return track, cls


def _json_field(raw, key):
    """The game's ui files are often not valid JSON (raw line breaks), so only the fields needed are looked up."""
    m = re.search(rf'"{key}"\s*:\s*(?:"((?:[^"\\]|\\.)*)"|([\d.]+))', raw, re.I)
    return (m[1] if m[1] is not None else m[2]).strip() if m else ""


class Game:
    BASE = "cfg/server_cfg.ini"  # what every race starts from
    plain = False                # the normal AssettoServer: see plain_files.py
    original = False             # the server that comes with the game, which is plain too: see original.py

    def __init__(self, store):
        self.store = store
        self.root = store.root
        self._ui_cache = {}

    def _ui(self, path):
        try:
            stamp = path.stat().st_mtime_ns
            if self._ui_cache.get(path, (None,))[0] != stamp:
                self._ui_cache[path] = (stamp, path.read_bytes().decode("utf-8-sig", "replace"))
            return self._ui_cache[path][1]
        except OSError:
            return ""

    def ui_field(self, path, key):
        return _json_field(self._ui(path), key)

    def _folders(self, kind):
        base = self.root / "presets" / kind
        return sorted(p.name for p in base.iterdir() if p.name not in ONCE and (p / ("server_cfg.ini" if kind == "tracks" else "entry_list.ini")).is_file()) if base.is_dir() else []

    # ------------------------------------------------------------ what runs

    def current(self):
        """(track, class) that runs, or starts next time. A race with rules of its own counts as the class they came from."""
        track, cls = self.preset()
        return track, self.origin(cls)

    def preset(self):
        """The same, with the folder that is really used."""
        track, cls = split(self.store.read("current-preset").strip())
        return track, cls or self._class_line()

    def _class_line(self):
        return str(yaml_read(self.store.read("rotation.yml")).get("Class") or "")

    def default_class(self):
        return self.origin(self._class_line())

    def origin(self, cls):
        return ini_read(self.store.read(f"presets/classes/{cls}/server_cfg.ini")).get("PRESET", {}).get("ONCE_OF", "") if cls in ONCE else cls

    # ------------------------------------------------------------ rules for one race

    def once(self, track, cls, values, cars=None):
        """A hidden copy of the class with these rules and cars. Gives its key. The class itself stays as it is, so there is nothing to undo."""
        if cls not in self._folders("classes"):
            raise BadRequest("That class is not on the server.")
        base = f"presets/classes/{cls}/"
        files = {p.name: self.store.read(base + p.name) for p in (self.root / base).iterdir() if p.is_file()}
        files["server_cfg.ini"] = ini_set(self._with(files.get("server_cfg.ini", ""), "class", values, track), "PRESET", "ONCE_OF", cls)
        if cars:
            files["entry_list.ini"], files["server_cfg.ini"] = self._with_cars(files["entry_list.ini"], files["server_cfg.ini"], cars)
        key = next(k for k in ONCE if k not in (self.preset()[1], self._class_line()))
        folder = self.root / "presets/classes" / key
        for name in {p.name for p in folder.iterdir() if p.is_file()} - set(files) if folder.is_dir() else ():
            self.store._put(f"presets/classes/{key}/{name}", None)
        for name, text in files.items():
            self.store._put(f"presets/classes/{key}/{name}", text)
        return key

    def once_values(self):
        """The rules that only the race on now has: {field: value}, None where it leaves out what the class says."""
        track, cls = self.preset()
        if cls not in ONCE or self.origin(cls) not in self._folders("classes"):
            return {}
        saved, now = self.rules(track, self.origin(cls)), self.rules(track, cls)
        return {k: r["value"] if r["own"] else None for k, r in now.items() if r["value"] != saved[k]["value"]}

    def once_cars(self):
        """The cars and slots that only the race on now has, or None when they are those of the class."""
        cls = self.preset()[1]
        if cls not in ONCE or self.origin(cls) not in self._folders("classes"):
            return None
        now, saved = ({k: c[k] for k in ("models", "people", "bots")} for c in (self.one_class(cls), self.one_class(self.origin(cls))))
        return now if now != saved else None

    def hold_once(self):
        """Before a restart: the same race goes on, with its own rules."""
        cls = self.preset()[1]
        if cls in ONCE:
            self.store._put("rotation.yml", yaml_set(self.store.read("rotation.yml"), "Class", cls))

    def _ai_state(self, track, config):
        p = self.root / "content/tracks" / track / config / "ai/fast_lane.ai"
        try:
            with open(p, "rb") as f:
                return "ok" if struct.unpack("<i", f.read(4))[0] == 7 else "old"
        except (OSError, struct.error):
            return "missing"

    def tracks(self):
        out = []
        for key in self._folders("tracks"):
            cfg = ini_read(self.store.read(f"presets/tracks/{key}/server_cfg.ini"))
            srv = cfg.get("SERVER", {})
            folder, config = srv.get("TRACK", "").rpartition("/")[2], srv.get("CONFIG_TRACK", "")  # without csp/2144/../ in front, which asks for a CSP version
            ui = self._ui(self.root / "content/tracks" / folder / "ui" / config / "ui_track.json")
            boxes = re.match(r"\d+", cfg.get("PRESET", {}).get("PIT_BOXES") or _json_field(ui, "pitboxes"))
            out.append({
                "key": key, "title": cfg.get("PRESET", {}).get("TRACK_TITLE") or key, "folder": folder, "config": config,
                "country": _json_field(ui, "country"), "boxes": int(boxes[0]) if boxes else None,
                "ai": self._ai_state(folder, config) == "ok", "photo": self._photo(folder, config) is not None, "installed": (self.root / "content/tracks" / folder).is_dir(),
            })
        return sorted(out, key=lambda t: t["title"].lower())

    def _photo(self, folder, config):
        """The picture that came with a track. Many of the game's own were never copied to the server."""
        base = self.root / "content/tracks" / folder / "ui"
        return next((p for p in (base / config / "preview.png", base / "preview.png") if folder and p.is_file() and p.stat().st_size < 3_000_000), None)

    def track_photo(self, key):
        t = next((t for t in self.tracks() if t["key"] == key), None)
        p = t and self._photo(t["folder"], t["config"])
        return p.read_bytes() if p else None

    def track_shape(self, key, wide=320, high=180, edge=20):
        """The shape of a track as a small drawing, from the line the bots drive on."""
        t = next((t for t in self.tracks() if t["key"] == key and t["ai"]), None)
        if not t:
            return None
        data = (self.root / "content/tracks" / t["folder"] / t["config"] / "ai/fast_lane.ai").read_bytes()
        count = min(struct.unpack_from("<i", data, 4)[0], (len(data) - 16) // 20)
        if count < 20:
            return None
        points = [struct.unpack_from("<f4xf", data, 16 + 20 * i) for i in range(0, count, max(1, count // 240))]
        loop = math.dist(points[0], points[-1]) < 80

        def fit(pts):
            (x0, x1), (y0, y1) = ((min(v), max(v)) for v in zip(*pts))
            size = min((wide - 2 * edge) / (x1 - x0 or 1), (high - 2 * edge) / (y1 - y0 or 1))
            return size, [(wide / 2 + (x - (x0 + x1) / 2) * size, high / 2 + (y - (y0 + y1) / 2) * size) for x, y in pts]
        line, turned = fit(points), fit([(y, -x) for x, y in points])  # on its side when it fills the picture better that way
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in (turned if turned[0] > line[0] * 1.15 else line)[1])
        shape = "polygon" if loop else "polyline"
        return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {wide} {high}" fill="none" stroke-linejoin="round" stroke-linecap="round">'
                f'<{shape} points="{pts}" stroke="#0b0f12" stroke-opacity=".55" stroke-width="12"/><{shape} points="{pts}" stroke="#f4f6f2" stroke-width="6"/></svg>').encode()

    def classes(self):
        return sorted((self.one_class(key) for key in self._folders("classes")), key=lambda c: c["title"].lower())

    def one_class(self, key):
        cfg = ini_read(self.store.read(f"presets/classes/{key}/server_cfg.ini"))
        cars = [s for n, s in ini_read(self.store.read(f"presets/classes/{key}/entry_list.ini")).items() if n.upper().startswith("CAR_")]
        bots = [c for c in cars if c.get("AI", "").lower() in ("fixed", "auto")]
        models = list(dict.fromkeys(c.get("MODEL", "") for c in cars if c.get("MODEL")))
        title, own = cfg.get("PRESET", {}).get("CLASS_TITLE") or key.upper(), cfg.get("PRESET", {}).get("GROUP", "")
        return {
            "key": key, "title": title, "group": own or group_of(key, title), "ownGroup": own,
            "description": cfg.get("PRESET", {}).get("DESCRIPTION", ""), "people": len(cars) - len(bots), "bots": len(bots),
            "models": models, "missing": [m for m in models if not (self.root / "content/cars" / m / "data.acd").is_file()],
        }

    def total_slots(self):
        """MAX_CLIENTS of the base: people and bots together, whatever the class has."""
        v = ini_read(self.store.read(self.BASE)).get("SERVER", {}).get("MAX_CLIENTS", "")
        return int(v) if v.isdigit() and int(v) else 60

    def cars(self):
        base = self.root / "content/cars"
        out = []
        for p in sorted(base.iterdir()) if base.is_dir() else []:
            if (p / "data.acd").is_file():
                ui = self._ui(p / "ui/ui_car.json")
                out.append({"key": p.name, "name": _json_field(ui, "name") or p.name, "brand": _json_field(ui, "brand"),
                            "power": _json_field(ui, "bhp"), "kind": _json_field(ui, "class")})
        return sorted(out, key=lambda c: (c["brand"].lower(), c["name"].lower()))

    def ready_races(self):
        """Track and class pairs saved in the rotation."""
        return [e for e in yaml_list(self.store.read("rotation.yml"), "Tracks") if "+" in e]

    def check_combo(self, track, cls):
        t = next((x for x in self.tracks() if x["key"] == track), None)
        c = self.one_class(cls) if cls in ONCE or cls in self._folders("classes") else None
        if not t:
            raise BadRequest("That track is not on the server.")
        if not c:
            raise BadRequest("That class is not on the server.")
        if not t["installed"]:
            raise BadRequest(f"The files of the track {t['title']} are missing.")
        if c["missing"]:
            raise BadRequest(f"{c['title']}: cars missing: {', '.join(c['missing'])}.")
        if c["bots"] and not t["ai"] and not self.plain:
            raise BadRequest(f"{t['title']} has no AI line. Pick a class without bots.")
        return t, c

    def prepare(self, track, cls):
        """The rotation must know the track before the server can change to it."""
        self.check_combo(track, cls)
        rot = self.store.read("rotation.yml")
        self.store.write({"rotation.yml": yaml_list_add(rot, "Tracks", track)}, f"Track on the list: {track}")

    def set_next_start(self, track, cls):
        self.prepare(track, cls)
        self.store.write({"rotation.yml": yaml_set(self.store.read("rotation.yml"), "Class", cls),
                          "current-preset": f"{track}+{cls}"}, f"Next start: {track} · {self.origin(cls)}")

    def save_race(self, track, cls, keep):
        entry = f"{track}+{cls}"
        rot = self.store.read("rotation.yml")
        if keep:
            self.check_combo(track, cls)
        new = (yaml_list_add if keep else yaml_list_remove)(rot, "Tracks", entry)
        self.store.write({"rotation.yml": new}, ("Race saved: " if keep else "Race removed: ") + entry)

    # ------------------------------------------------------------ new tracks

    @staticmethod
    def _track_key(folder, layout):
        name = folder.removeprefix("ks_") + (f"-{layout.removeprefix('layout_')}" if layout else "")
        return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60]

    def new_tracks(self):
        known = {(t["folder"], t["config"]) for t in self.tracks()}
        taken = set(self._folders("tracks"))
        out = []
        base = self.root / "content/tracks"
        for tr in sorted(p for p in base.iterdir() if p.is_dir() and p.name != "csp") if base.is_dir() else []:
            layouts = [x.name for x in sorted(tr.iterdir()) if x.is_dir() and x.name not in ("ai", "data", "ui") and ((x / "ai").is_dir() or (x / "data/surfaces.ini").is_file())]
            if not layouts or (tr / "data/surfaces.ini").is_file():
                layouts.insert(0, "")  # some tracks have a main layout next to the folders of the others
            for lay in layouts:
                if (tr.name, lay) in known:
                    continue
                ui = self._ui(tr / "ui" / lay / "ui_track.json")
                key = self._track_key(tr.name, lay)
                boxes = re.match(r"\d+", _json_field(ui, "pitboxes"))
                out.append({"folder": tr.name, "config": lay, "key": key, "title": _json_field(ui, "name") or key,
                            "boxes": int(boxes[0]) if boxes else None, "ai": self._ai_state(tr.name, lay), "taken": key in taken})
        return out

    def add_track(self, folder, config, title, pits=None):
        """pits: how many pit boxes were counted in the 3D files, which beats what the track says about itself."""
        t = next((x for x in self.new_tracks() if (x["folder"], x["config"]) == (folder, config)), None)
        if not t or t["taken"]:
            raise BadRequest("That track is already on the list, or its files are not on the server.")
        title = schema.check({"label": "Name", "type": "text", "key": "TITLE"}, title or t["title"]) or t["key"]
        boxes = pits or t["boxes"]
        limit = f"MAX_CLIENTS={boxes}\n" if boxes and boxes < 24 else ""
        counted = f"PIT_BOXES={pits}\n" if pits else ""
        self.store.write({
            f"presets/tracks/{t['key']}/server_cfg.ini": f"[SERVER]\nTRACK={folder}\nCONFIG_TRACK={config}\n{limit}\n[PRESET]\nTRACK_TITLE={title}\n{counted}",
            "rotation.yml": yaml_list_add(self.store.read("rotation.yml"), "Tracks", t["key"]) if t["ai"] == "ok" or self.plain else self.store.read("rotation.yml"),
        }, f"New track: {title}")
        return t["key"]

    def forget_tracks(self, folders):
        """Take the tracks of these folders off the list, with their saved races."""
        gone = [t for t in self.tracks() if t["folder"] in folders]
        if any(t["key"] == self.current()[0] for t in gone):
            raise BadRequest("This track is in use. Change to another one first.")
        rot, keys, files = self.store.read("rotation.yml"), {t["key"] for t in gone}, {}
        for e in yaml_list(rot, "Tracks"):
            if split(e)[0] in keys:
                rot = yaml_list_remove(rot, "Tracks", e)
        for k in keys:
            files.update({f"presets/tracks/{k}/{p.name}": None for p in (self.root / "presets/tracks" / k).iterdir() if p.is_file()})
        if gone:
            self.store.write({**files, "rotation.yml": rot}, f"Track removed: {', '.join(t['title'] for t in gone)}")

    # ------------------------------------------------------------ classes

    def _skins(self):
        """Skins known for each car: the ones in the entry lists and, when somebody copied them to the server, the skin folders."""
        pool, extra = {}, {}
        files = ["cfg/entry_list.ini"] + [f"presets/classes/{k}/entry_list.ini" for k in self._folders("classes")]
        for f in files:
            for name, car in ini_read(self.store.read(f)).items():
                if name.upper().startswith("CAR_") and car.get("MODEL"):
                    pool.setdefault(car["MODEL"], {}).setdefault(car.get("SKIN", ""), None)
        return {m: list(dict.fromkeys([s for s in skins if s] + self._skin_folders(m))) for m, skins in pool.items()}

    def _skin_folders(self, car):
        base = self.root / "content/cars" / car / "skins"
        return sorted((p.name for p in base.iterdir() if p.is_dir() and not p.name.startswith(".")), key=str.lower) if car and base.is_dir() else []

    # ------------------------------------------------------------ liveries

    def _entries(self, key):
        if key not in self._folders("classes") and key not in ONCE:
            raise BadRequest("That class no longer exists.")
        text = self.store.read(f"presets/classes/{key}/entry_list.ini")
        return text, [(n, c) for n, c in ini_read(text).items() if n.upper().startswith("CAR_")]

    def liveries(self, key):
        """The livery of every slot of a class, and the ones there are to pick from."""
        cars, known = self._entries(key)[1], self._skins()
        out = {}
        for model in dict.fromkeys(c.get("MODEL", "") for _, c in cars):
            out[model] = []
            for skin in known.get(model, []):
                base = self.root / "content/cars" / model / "skins" / skin
                ui = self._ui(base / "ui_skin.json")
                who = [_json_field(ui, k) for k in ("number", "drivername", "team")]
                out[model].append({"key": skin, "name": _json_field(ui, "skinname") or re.sub(r"[_\s]+", " ", skin).strip(),
                                   "detail": " · ".join(x for x in who if x), "preview": (base / "preview.jpg").is_file()})
        return {"slots": [{"car": c.get("MODEL", ""), "skin": c.get("SKIN", ""), "bot": c.get("AI", "").lower() in ("fixed", "auto")} for _, c in cars], "cars": out}

    def preview(self, car, skin):
        """The picture of a livery. Both names must be real folders, so nothing else can be read."""
        base = self.root / "content/cars"
        if base.is_dir() and car in {p.name for p in base.iterdir()} and skin in self._skin_folders(car):
            p = (base / car / "skins" / skin / "preview.jpg").resolve()
            if base.resolve() in p.parents and p.is_file():
                return p.read_bytes()
        return None

    def save_liveries(self, key, skins):
        text, cars = self._entries(key)
        if not isinstance(skins, list) or len(skins) != len(cars):
            raise BadRequest("The slots of this class changed meanwhile. Open the page again.")
        known = self._skins()
        for (name, car), skin in zip(cars, skins):
            if skin == car.get("SKIN", ""):
                continue
            if not isinstance(skin, str) or skin not in known.get(car.get("MODEL", ""), []):
                raise BadRequest("That livery is not known for this car.")
            text = ini_set(text, name, "SKIN", skin)
        self.store.write({f"presets/classes/{key}/entry_list.ini": text}, f"Liveries: {key}")

    @staticmethod
    def _own(slot):
        """What else somebody wrote in a slot, like the GUID it is kept for."""
        return {k: v for k, v in slot.items() if k.upper() not in ("MODEL", "SKIN", "AI")}

    def _with_cars(self, entries, cfg, cars):
        """An entry list and a server_cfg.ini with other cars and slots. Liveries, ballast and restrictor stay with their cars."""
        known = {c["key"] for c in self.cars()}
        models = cars.get("models")
        models = list(dict.fromkeys(str(m) for m in models)) if isinstance(models, list) else []
        if not models or any(m not in known for m in models):
            raise BadRequest("Pick at least one car that is on the server.")
        people = schema.check({"label": "Slots for people", "type": "int", "key": "P", "min": 1, "max": 60}, cars.get("people"))
        bots = schema.check({"label": "Slots for bots", "type": "int", "key": "B", "min": 0, "max": 60}, cars.get("bots"))
        if people + bots > 60:
            raise BadRequest("The maximum is 60 slots.")
        old = [c for n, c in ini_read(entries).items() if n.upper().startswith("CAR_")]
        keep = {c["MODEL"]: {k: v for k, v in c.items() if k in ("BALLAST", "RESTRICTOR")} for c in reversed(old) if c.get("MODEL")}
        kind = next((c["AI"] for c in old if c.get("AI", "").lower() in ("fixed", "auto")), "fixed")
        skins, used, out = self._skins(), Counter(), []
        for i in range(people + bots):
            m = models[(i if i < people else i - people) % len(models)]
            pool = skins.get(m) or [""]
            same = i < len(old) and old[i].get("MODEL") == m  # this slot keeps the livery somebody picked for it
            car = {"MODEL": m, "SKIN": old[i].get("SKIN", "") if same else pool[used[m] % len(pool)], **keep.get(m, {}), **(self._own(old[i]) if same else {})}
            if i >= people:
                car["AI"] = kind
            used[m] += 1
            out.append(f"[CAR_{i}]\n" + "".join(f"{k}={v}\n" for k, v in car.items()))
        return "\n".join(out), ini_set(cfg, "SERVER", "CARS", ";".join(models))

    def save_class(self, key, title, description, models, people, bots, create, group=None, values=None, source="", track=""):
        if not SLUG.fullmatch(key or "") or key in ONCE:
            raise BadRequest("The code can only have lowercase letters, numbers and hyphens.")
        exists = key in self._folders("classes")
        if create and exists:
            raise BadRequest("There is already a class with that code.")
        if not create and not exists:
            raise BadRequest("That class no longer exists.")
        title = schema.check({"label": "Name", "type": "text", "key": "TITLE"}, title)
        description = schema.check({"label": "Description", "type": "text", "key": "DESCRIPTION"}, description or "")
        if group is not None:
            group = schema.check({"label": "Group", "type": "text", "key": "GROUP"}, group)
        if not title:
            raise BadRequest("The name is missing.")
        base, more = f"presets/classes/{key}/", {}
        start = base
        if create and source in self._folders("classes"):  # a copy: everything but the name comes along
            start = f"presets/classes/{source}/"
            more = {base + p.name: self.store.read(start + p.name) for p in (self.root / start).iterdir() if p.is_file()}
        entries, cfg = self._with_cars(self.store.read(start + "entry_list.ini"), self.store.read(start + "server_cfg.ini") or "[SERVER]\n\n[PRESET]\n",
                                       {"models": list(models), "people": people, "bots": bots})
        for s, k, v in (("PRESET", "CLASS_TITLE", title), ("PRESET", "DESCRIPTION", description or None)):
            cfg = ini_set(cfg, s, k, v)
        if group is not None:
            cfg = ini_set(cfg, "PRESET", "GROUP", group or None)
        cfg = self._with(cfg, "class", values or {}, track)
        self.store.write({**more, base + "entry_list.ini": entries, base + "server_cfg.ini": cfg},
                         ("New class: " if create else "Class: ") + title)

    def add_to_classes(self, models, keys, title=""):
        """Put new cars in classes that exist, and in a new one when there is a title. Returns the names of the classes.

        Every new car gets a slot for people, so that somebody can really drive it, and its share of the bots. The other slots
        and their liveries stay as they are. The total stays the same while there are bots to make room.
        """
        known, classes = {c["key"] for c in self.cars()}, {c["key"]: c for c in self.classes()}
        models, title = list(dict.fromkeys(models)), str(title or "").strip()
        if not models or any(m not in known for m in models):
            raise BadRequest("Pick at least one car that is on the server.")
        if any(k not in classes for k in keys):
            raise BadRequest("That class no longer exists.")
        if not keys and not title:
            raise BadRequest("Pick a class, or write the name of a new one.")
        key = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFD", title).encode("ascii", "ignore").decode().lower()).strip("-")[:60].strip("-")
        if title and (not key or key in classes):
            raise BadRequest("There is already a class with that name." if key else "The name needs letters or numbers.")
        skins, changes, names = self._skins(), {}, []
        for k in dict.fromkeys(keys):
            new = [m for m in models if m not in classes[k]["models"]]
            names.append(classes[k]["title"])
            if not new:
                continue
            slots = [dict(c) for _, c in self._entries(k)[1]]
            bots = [c for c in slots if c.get("AI", "").lower() in ("fixed", "auto")]
            people = [c for c in slots if c not in bots]
            pool, count = {m: skins.get(m) or [""] for m in new}, Counter(c.get("MODEL") for c in slots)

            def spare():
                """The last bot whose car is in another slot too, so that no car leaves the class."""
                n = next((n for n in range(len(bots) - 1, -1, -1) if bots[n]["MODEL"] not in new and count[bots[n]["MODEL"]] > 1), None)
                if n is not None:
                    count[bots[n]["MODEL"]] -= 1
                return n
            share = round((len(bots) - len(new)) / (len(classes[k]["models"]) + len(new)))
            for m in new:
                people.append({"MODEL": m, "SKIN": pool[m][0]})
                n = spare()
                if n is not None:
                    del bots[n]
            for m in new:
                for i in range(share):
                    n = spare()
                    if n is not None:
                        bots[n] = {"MODEL": m, "SKIN": pool[m][(i + 1) % len(pool[m])], "AI": bots[n].get("AI", "fixed")}
            if len(people) + len(bots) > 60:
                raise BadRequest(f"{classes[k]['title']} has no room for another slot.")
            base = f"presets/classes/{k}/"
            changes[base + "entry_list.ini"] = "\n".join(f"[CAR_{i}]\n" + "".join(f"{a}={b}\n" for a, b in c.items()) for i, c in enumerate(people + bots))
            changes[base + "server_cfg.ini"] = ini_set(self.store.read(base + "server_cfg.ini") or "[SERVER]\n\n[PRESET]\n", "SERVER", "CARS", ";".join([*classes[k]["models"], *new]))
        if title:
            people = min(60, max(4, len(models)))
            self.save_class(key, title, "", models, people, max(0, 20 - people), True)
            names.append(title)
        if changes:
            self.store.write(changes, "New cars in classes")
        return names

    def delete_class(self, key):
        if key not in self._folders("classes"):
            raise BadRequest("That class no longer exists.")
        if key in (self.current()[1], self.default_class()):
            raise BadRequest("This class is in use. Change to another one first.")
        rot = self.store.read("rotation.yml")
        for e in yaml_list(rot, "Tracks"):
            if split(e)[1] == key:
                rot = yaml_list_remove(rot, "Tracks", e)
        base = f"presets/classes/{key}/"
        files = {base + p.name: None for p in (self.root / base).iterdir() if p.is_file()}
        self.store.write({**files, "rotation.yml": rot}, f"Class deleted: {key}")

    # ------------------------------------------------------------ settings

    def schema(self):
        """The groups of settings that this server has."""
        return schema.SERVER

    def fields(self):
        return {f"{f['section']}.{f['key']}": f for g in self.schema() for f in g["fields"]}

    def _layer_files(self):
        track, cls = self.preset()
        out = [("base", self.BASE)]
        if track and track != "default":
            out.append(("track", f"presets/tracks/{track}/server_cfg.ini"))
        if cls:
            out.append(("class", f"presets/classes/{cls}/server_cfg.ini"))
        return out

    def _scope_file(self, scope, key):
        if scope == "base":
            return self.BASE
        if scope == "track" and key in self._folders("tracks"):
            return f"presets/tracks/{key}/server_cfg.ini"
        if scope == "class" and (key in self._folders("classes") or key in ONCE):
            return f"presets/classes/{key}/server_cfg.ini"
        raise BadRequest("Choose where to save.")

    @staticmethod
    def _value(ini, field):
        return schema.shown(field, next((v for s, keys in ini.items() if s.upper() == field["section"].upper()
                                         for k, v in keys.items() if k.upper() == field["key"]), None))

    @staticmethod
    def _has_weather(ini):
        return any(s.upper().startswith("WEATHER_") for s in ini)

    def settings(self, scope, key):
        """For every field: its value in this scope, what applies below it, and what the running server really uses."""
        file = self._scope_file(scope, key)
        own = ini_read(self.store.read(file))
        yml = {}
        base = own if scope == "base" else ini_read(self.store.read(self.BASE))
        layers = [(name, ini_read(self.store.read(f))) for name, f in self._layer_files()]
        out = {}
        for ident, f in self.fields().items():
            if f.get("file"):
                if f["type"] == "long":
                    v = self.store.read(f["file"]).lstrip("\ufeff").rstrip()
                else:
                    if f["file"] not in yml:
                        yml[f["file"]] = yaml_read(self.store.read(f["file"]))
                    v = yml[f["file"]].get(f["key"])
                    v = f["default"] if v is None or v == "" else v
                out[ident] = {"own": v, "below": None, "active": None, "origin": None}
                continue
            weather = f["section"].startswith("WEATHER_")
            active, origin = None, None
            for name, ini in layers:
                if weather and self._has_weather(ini):
                    active, origin = None, None  # a layer with weather replaces all the weather below it
                v = self._value(ini, f)
                if v is not None:
                    active, origin = v, name
            row = {"own": self._value(own, f), "below": None if scope == "base" else self._value(base, f), "active": active, "origin": origin}
            if f["type"] == "secret":
                row = {k: (v if k == "origin" else bool(v)) for k, v in row.items()}
            out[ident] = row
        track, cls = self.current()
        return {"values": out, "current": {"track": track, "class": cls}}

    def rules(self, track, cls):
        """What a race on this track with this class is driven by. own: set by the class itself (or, without one, in the base)."""
        layers = [ini_read(self.store.read(self.BASE))]
        if track in self._folders("tracks"):
            layers.append(ini_read(self.store.read(f"presets/tracks/{track}/server_cfg.ini")))
        if cls:
            layers.append(ini_read(self.store.read(self._scope_file("class", cls))))
        out, known = {}, self.fields()
        for ident in schema.RULES:
            f, value, below = known[ident], None, None
            for ini in layers:
                below = value
                if f["section"].startswith("WEATHER_") and self._has_weather(ini):
                    value = None  # a layer with weather replaces all the weather below it
                v = self._value(ini, f)
                value = value if v is None else v
            out[ident] = {"value": value, "below": below if cls else None, "own": self._value(layers[-1], f) is not None if cls else False}
        return out

    def free_key(self, title):
        """A folder name for a new class, from its name."""
        plain = "".join(c for c in unicodedata.normalize("NFD", str(title or "")) if not unicodedata.combining(c)).lower()
        key, taken, n = re.sub(r"[^a-z0-9]+", "-", plain).strip("-")[:50].strip("-"), {*self._folders("classes"), *ONCE}, 2
        if not key:
            raise BadRequest("The name is missing.")
        free = key
        while free in taken:
            free, n = f"{key}-{n}", n + 1
        return free

    def copy_class(self, source, title, values, track="", cars=None):
        """The same cars and rules under another name, with some of them changed."""
        c = next((c for c in self.classes() if c["key"] == source), None)
        if not c:
            raise BadRequest("That class no longer exists.")
        title = schema.check({"label": "Name", "type": "text", "key": "TITLE"}, title)
        key = self.free_key(title)
        files = {p.name: self.store.read(f"presets/classes/{source}/{p.name}") for p in (self.root / "presets/classes" / source).iterdir() if p.is_file()}
        cfg = files["server_cfg.ini"]
        for k, v in (("CLASS_TITLE", title), ("DESCRIPTION", None), ("GROUP", c["group"])):  # the name could mean another group
            cfg = ini_set(cfg, "PRESET", k, v)
        files["server_cfg.ini"] = self._with(cfg, "class", values, track)
        if cars:
            files["entry_list.ini"], files["server_cfg.ini"] = self._with_cars(files["entry_list.ini"], files["server_cfg.ini"], cars)
        self.store.write({f"presets/classes/{key}/{n}": t for n, t in files.items()}, f"New class: {title}")
        return key

    def _with(self, text, scope, values, track=""):
        """A server_cfg.ini with these settings in it. None takes one out."""
        known = self.fields()
        for ident, value in values.items():
            f = known.get(ident)
            if not f or f.get("file"):
                raise BadRequest("Unknown setting.")
            if value is None:
                if scope == "base":
                    raise BadRequest(f"{f['label']}: the base needs a value.")
                text = ini_set(text, f["section"], f["key"], None)
                continue
            value = schema.check(f, value)
            if f["section"].startswith("WEATHER_") and scope != "base" and not self._has_weather(ini_read(text)):
                # the server drops all weather below, so the block has to be complete
                below = ini_read(self.store.read(f"presets/tracks/{track}/server_cfg.ini")) if track in self._folders("tracks") else {}
                below = below if self._has_weather(below) else ini_read(self.store.read(self.BASE))
                for k, v in below.get(f["section"], {}).items():
                    text = ini_set(text, f["section"], k, v)
            text = ini_set(text, f["section"], f["key"], value)
        ini = ini_read(text)
        for s in [s for s in ini if s.upper().startswith("WEATHER_") and not ini[s]]:
            text = re.sub(rf"(?mi)^\[{re.escape(s)}\][ \t]*\r?\n?", "", text)
        wind = [self._value(ini_read(text), schema.SERVER_FIELDS[f"WEATHER_0.WIND_BASE_SPEED_{m}"]) for m in ("MIN", "MAX")]
        if None not in wind and float(wind[0]) > float(wind[1]):
            raise BadRequest("The minimum wind cannot be above the maximum.")
        return text

    def save_settings(self, scope, key, values, track=""):
        file = self._scope_file(scope, key)
        text = self.store.read(file)
        others, inside, fields = {}, {}, self.fields()
        for ident, value in values.items():
            f = fields.get(ident)
            if not f:
                raise BadRequest("Unknown setting.")
            if f.get("file"):
                if scope != "base" or value is None:
                    raise BadRequest(f"{f['label']}: always applies to everything.")
                value = schema.check(f, value)
                other = others.get(f["file"], self.store.read(f["file"]))
                others[f["file"]] = value if f["type"] == "long" else yaml_set(other, f["key"], value)
            else:
                inside[ident] = value
        text = self._with(text, scope, inside, track)
        where = {"base": "base", "track": f"track {key}", "class": f"class {key}"}[scope]
        names = ", ".join(schema.SERVER_FIELDS[i]["label"] for i in values)
        return self.store.write({**({file: text} if len(others) == 0 or text != self.store.read(file) else {}), **others}, f"{names} ({where})"[:180])

    def password(self, admin=False):
        track_layers = [ini_read(self.store.read(f)) for _, f in self._layer_files()]
        f = schema.SERVER_FIELDS["SERVER.ADMIN_PASSWORD" if admin else "SERVER.PASSWORD"]
        return next((v for v in (self._value(i, f) for i in reversed(track_layers)) if v is not None), "")

    # ------------------------------------------------------------ bots

    def bots(self):
        text = self.store.read(BOT_FILE)
        values = {**schema.BOT_DEFAULTS, **{k: v for k, v in yaml_read(text).items() if k in schema.BOT_FIELDS and v is not None}}
        values["Names"] = yaml_list(text, "Names")
        overrides = [f for f in (f"presets/tracks/{self.current()[0]}", f"presets/classes/{self.current()[1]}")
                     if (self.root / f / "plugin_bot_driver_cfg.yml").is_file()]
        return {"values": values, "personalities": self._personalities(text), "overrides": overrides}

    def bots_written(self):
        """The settings that are in the bots' file, whatever their value."""
        return set(yaml_read(self.store.read(BOT_FILE)))

    @staticmethod
    def _personalities(text):
        block = re.search(r"(?ms)^Personalities:[ \t]*\r?\n((?:[ \t-].*?(?:\r?\n|\Z)|\r?\n)*)", text)
        out = []
        for item in re.split(r"(?m)^\s*-\s+(?=Name:)", block[1] if block else "")[1:]:
            name = re.match(r"Name:\s*([^\s#]+)", item)
            share = re.search(r"(?m)^\s+Share:\s*([\d.]+)", item)
            traits = {k: float(v) for k, v in re.findall(r"(?m)^\s+(\w+):\s*(-?[\d.]+)", item) if k in schema.TRAIT_FIELDS}
            out.append({"name": name[1].strip("'\""), "share": float(share[1]) if share else 1.0, "traits": traits})
        return out

    @staticmethod
    def _set_trait(text, name, key, n):
        """Change one number of one personality, or add it under the name."""
        who = rf"['\"]?{re.escape(name)}['\"]?(?=[ \t#\r\n])"
        pat = rf"(?m)(^[ \t]*-[ \t]+Name:[ \t]*{who}[^\n]*\n(?:(?![ \t]*-[ \t]|\S)[^\n]*\n)*?[ \t]+{key}:[ \t]*)-?[\d.]+"
        text, hits = re.subn(pat, lambda m: m[1] + str(n), text, count=1)
        if not hits:
            text = re.sub(rf"(?m)^([ \t]*)-([ \t]+)Name:[ \t]*{who}[^\n]*\n", lambda m: f"{m[0]}{m[1]} {m[2]}{key}: {n}\n", text, count=1)
        return text

    def save_bots(self, values, shares=None, traits=None):
        text = self.store.read(BOT_FILE)
        clean = {}
        for k, v in values.items():
            if k not in schema.BOT_FIELDS:
                raise BadRequest("Unknown setting.")
            clean[k] = schema.check(schema.BOT_FIELDS[k], v)
            text = yaml_list_set(text, k, clean[k]) if schema.BOT_FIELDS[k]["type"] == "names" else yaml_set(text, k, clean[k])
        known = [p["name"] for p in self._personalities(text)]
        share_field = {"type": "float", "key": "Share", "min": 0, "max": 100}
        edits = [(name, {**share_field, "label": name}, v) for name, v in (shares or {}).items()]
        for name, changes in (traits or {}).items():
            for key, v in changes.items():
                if key not in schema.TRAIT_FIELDS:
                    raise BadRequest("Unknown setting.")
                edits.append((name, schema.TRAIT_FIELDS[key], v))
        for name, f, v in edits:
            if name not in known:
                raise BadRequest("Unknown personality.")
            text = self._set_trait(text, name, f["key"], schema.check(f, v))
        names = [schema.BOT_FIELDS[k]["label"] for k in clean] + (["personalities"] if shares or traits else [])
        self.store.write({BOT_FILE: text}, ("Bots: " + ", ".join(names))[:180])
        return clean

    # ------------------------------------------------------------ raw files

    def editable_files(self):
        out = [f"cfg/{p.name}" for p in sorted((self.root / "cfg").glob("*")) if p.suffix in (".ini", ".yml", ".txt")]
        for kind in ("tracks", "classes"):
            out += [str(p.relative_to(self.root)) for p in sorted((self.root / "presets" / kind).glob("*/*")) if p.parent.name not in ONCE and p.suffix in (".ini", ".yml", ".txt")]
        return ["rotation.yml", "admins.txt", "blacklist.txt", "whitelist.txt"] + out
