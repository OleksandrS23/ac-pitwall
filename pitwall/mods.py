"""Mods: receive a zip, rar or 7z, say what is inside and whether it is complete, and put it on the server, with a way back.

Nothing from the archive runs or is trusted: only the files a server needs are taken out, one by one, by their exact name.
"""
import hashlib
import json
import mmap
import os
import re
import shutil
import struct
import subprocess
import threading
import time
import zipfile
from pathlib import Path, PurePosixPath

from . import acd
from .files import BadRequest, ini_read

try:
    import resource
except ImportError:  # Windows
    resource = None

GB = 1024 ** 3
MAX_FILE = 6 * GB       # the archive
SPARE = 3 * GB          # always left free on the disk
MAX_PART = 16 * 1024 ** 2
MAX_DATA = 24 * 1024 ** 2  # an open data folder, which is packed in memory
KEEP = 5                # installs that can be undone
STALE = 6 * 3600        # an upload nobody finished
FOLDER = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_ .\-]{0,79}")
KINDS = (".zip", ".rar", ".7z")
PROGRAMS = (".exe", ".dll", ".bat", ".cmd", ".ps1", ".vbs", ".js", ".scr", ".msi", ".lnk", ".com", ".jar", ".hta", ".reg")
LINE = re.compile(r"(\S)\S+\s+\d+\s+\S+\s+\S+\s+(\d+)\s+\S+\s+\S+\s+\S+\s(.+)")
TRACK_FILES = (".kn5", ".ini", ".ai", ".json", ".csv", ".png", ".jpg", ".bin", ".lut")
NOT_FOR_THE_SERVER = ("extension", "skins", "sfx")


def note(level, text):
    """One line of the report. bad: cannot be installed. warn: worth knowing. ok: checked and fine."""
    return {"level": level, "text": text}


def _tool():
    return shutil.which("bsdtar") or ("/usr/bin/tar" if os.uname().sysname == "Darwin" else None)


def _env():
    return {"PATH": os.environ.get("PATH", ""), "LC_ALL": os.environ.get("PITWALL_LOCALE", "en_US.UTF-8" if os.uname().sysname == "Darwin" else "C.UTF-8")}


def listing(archive):
    """[(path, size)] of the plain files inside. Links and strange names are left out."""
    tool = _tool()
    if not tool:
        raise BadRequest("This Pitwall has no program to open zip, rar and 7z files.")
    r = subprocess.run([tool, "--numeric-owner", "-tvf", str(archive)], capture_output=True, env=_env(), timeout=300)
    files = []
    for line in r.stdout.decode("utf-8", "replace").splitlines():
        m = LINE.fullmatch(line)
        if not m or m[1] != "-":
            continue
        path = m[3].removeprefix("./")
        if path.startswith("/") or "\\" in path or ".." in path.split("/") or "\ufffd" in path:
            continue
        files.append((path, int(m[2])))
    if not files:
        said = r.stderr.decode("utf-8", "replace").lower()
        if "passphrase" in said or "encrypt" in said:
            raise BadRequest("The file has a password. Open it on your PC and make a new zip without one.")
        raise BadRequest("The file cannot be opened. It may be incomplete: download it again.")
    return files


def extract(archive, wanted, out):
    """Take out only these files, by their exact name."""
    out.mkdir(parents=True)
    names = out.parent / "names"
    names.write_bytes(b"\0".join(re.sub(r"([\\*?\[\]])", r"\\\1", p).encode() for p in wanted) + b"\0")
    biggest = max(wanted.values(), default=0) + 1024 ** 2

    def limits():
        if resource:
            resource.setrlimit(resource.RLIMIT_FSIZE, (biggest, biggest))
        try:  # if memory runs out, this process goes and not the page
            Path("/proc/self/oom_score_adj").write_text("1000")
        except OSError:
            pass

    r = subprocess.run([_tool(), "-x", "-f", str(archive), "-C", str(out), "--no-same-owner", "--no-same-permissions", "--null", "-T", str(names)],
                       capture_output=True, env=_env(), timeout=3600, preexec_fn=limits)
    for base, dirs, files in os.walk(out):
        for d in dirs:
            os.chmod(os.path.join(base, d), 0o755)
        for f in files:
            os.chmod(os.path.join(base, f), 0o644)
    for p, size in wanted.items():
        f = out / p
        if f.is_symlink() or not f.is_file() or f.stat().st_size != size:
            if r.returncode < 0:
                raise BadRequest("There was not enough memory to open this file. Give the Pitwall container more (mem_limit) or make a normal zip of it.")
            if "encrypt" in r.stderr.decode("utf-8", "replace").lower() or "passphrase" in r.stderr.decode("utf-8", "replace").lower():
                raise BadRequest("The file has a password. Open it on your PC and make a new zip without one.")
            raise BadRequest("The file is damaged or incomplete. Download it again.")


# ---------------------------------------------------------------- what is inside

class Tree:
    """The files of the archive as folders."""

    def __init__(self, files):
        self.files = dict(files)
        self.dirs = {}
        for p in self.files:
            parts = PurePosixPath(p).parts
            for i in range(len(parts)):
                self.dirs.setdefault("/".join(parts[:i]), set()).add(parts[i])

    def has(self, *parts):
        return "/".join(x for x in parts if x) in self.files

    def subs(self, folder):
        return sorted(n for n in self.dirs.get(folder, ()) if f"{folder}/{n}".lstrip("/") in self.dirs)

    def under(self, folder):
        start = folder + "/" if folder else ""
        return {p: s for p, s in self.files.items() if p.startswith(start)}

    def kind(self, folder):
        names = self.dirs[folder]
        if "data.acd" in names or self.has(folder, "ui/ui_car.json") or self.has(folder, "data/car.ini"):
            return "car"
        if not any(n.lower().endswith(".kn5") or re.fullmatch(r"models(_.+)?\.ini", n) for n in names):
            return None
        inside = lambda *p: self.has(folder, *p)  # noqa: E731
        if inside("data/surfaces.ini") or inside("ui/ui_track.json") or any(inside(d, "data/surfaces.ini") or inside("ui", d, "ui_track.json") for d in [*self.subs(folder), *self.subs(f"{folder}/ui".lstrip("/"))]):
            return "track"
        return None

    def mods(self):
        """[(kind, folder)], without looking for mods inside mods."""
        found, queue = [], [""]
        while queue:
            folder = queue.pop(0)
            kind = self.kind(folder) if folder in self.dirs else None
            if kind:
                found.append((kind, folder))
            else:
                queue += [f"{folder}/{n}".lstrip("/") for n in self.subs(folder)]
        return found


def is_open(tree, folder):
    """The data of the car is in a folder, as its author works on it, and not packed in data.acd."""
    return not tree.has(folder, "data.acd") and tree.has(folder, "data/car.ini")


def wanted(tree, kind, folder):
    """What a server uses of a mod. The rest (pictures of the track, sounds, programs) is only for the players' PCs."""
    out, loose = {}, kind == "car" and is_open(tree, folder)
    for p, size in tree.under(folder).items():
        rel = p[len(folder):].lstrip("/")
        parts, low = rel.split("/"), rel.lower()
        if kind == "car":
            if low in ("data.acd", "collider.kn5", "ui/ui_car.json") or (parts[0] == "skins" and len(parts) == 3 and parts[2].lower() in ("preview.jpg", "ui_skin.json")) or (loose and parts[0] == "data" and len(parts) == 2):
                out[p] = size
        elif low.endswith(TRACK_FILES) and parts[0].lower() not in NOT_FOR_THE_SERVER:
            out[p] = size
    return out


def spots(paths):
    """How many pit boxes and starting places the 3D files of a track really have."""
    pits, starts = set(), set()
    for p in paths:
        try:
            if p.stat().st_size == 0:
                continue
            with open(p, "rb") as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as m:
                pits.update(re.findall(rb"AC_PIT_(\d{1,3})(?!\d)", m))
                starts.update(re.findall(rb"AC_START_(\d{1,3})(?!\d)", m))
        except OSError:
            continue
    return len(pits), len(starts)


def line_state(p):
    try:
        with open(p, "rb") as f:
            return "ok" if struct.unpack("<i", f.read(4))[0] == 7 else "old"
    except (OSError, struct.error):
        return "missing"


class Mods:
    def __init__(self, game, on_change=lambda: None, friends=None):
        """friends: where the whole files go for the friends to download (feed.py). Without it they are thrown away."""
        self.game, self.on_change, self.friends = game, on_change, friends
        self.base = game.root / ".pitwall-mods"
        self.old = self.base / "undo"
        self.lock = threading.RLock()
        self.job = None
        self._sweep()

    # ------------------------------------------------------------ receiving

    @property
    def can_keep(self):
        return bool(self.friends and self.friends.writable)

    @property
    def _work(self):
        return self.base / "now"

    def _sweep(self):
        shutil.rmtree(self._work, ignore_errors=True)

    def _mine(self, ident, *states):
        if not self.job or self.job["id"] != ident or self.job["state"] not in states:
            raise BadRequest("That upload is no longer here. Start again.")
        return self.job

    def start(self, name, size):
        name = re.sub(r"[\x00-\x1f/\\]", "", str(name))[:200]
        if not name.lower().endswith(KINDS):
            raise BadRequest("Only zip, rar and 7z files.")
        if not isinstance(size, int) or isinstance(size, bool) or not 0 < size <= MAX_FILE:
            raise BadRequest("The file is too large.")
        with self.lock:
            if self.job and self.job["state"] == "reading":
                raise BadRequest("Pitwall is still reading another mod. Wait a moment.")
            self._sweep()
            self.job = None
            try:
                self._work.mkdir(parents=True)
                (self._work / "file").touch()
            except OSError:
                raise BadRequest("Pitwall cannot write in the server's folder. Check the user in docker-compose.yml.") from None
            if shutil.disk_usage(self._work).free < size * 2 + SPARE:
                self._sweep()
                raise BadRequest("There is not enough free space on the server.")
            self.job = {"id": os.urandom(8).hex(), "name": name, "size": size, "got": 0, "state": "sending", "at": time.time()}
            return self.job["id"]

    def part(self, ident, at, stream, length):
        """The next piece of the file. A piece sent again (the reply got lost) takes the place of the first one."""
        with self.lock:
            job = self._mine(ident, "sending")
            if not 0 <= at <= job["got"] or at + length > job["size"]:
                raise BadRequest("The upload got out of step. Start again.")
            with open(self._work / "file", "r+b") as f:
                f.seek(at)
                f.truncate()
                left = length
                while left:
                    piece = stream.read(min(left, 262144))
                    if not piece:
                        break
                    f.write(piece)
                    left -= len(piece)
            job["got"], job["at"] = at + length - left, time.time()
            return {"got": job["got"]}

    def check(self, ident):
        with self.lock:
            job = self._mine(ident, "sending")
            if job["got"] != job["size"]:
                raise BadRequest("The file did not arrive whole. Start again.")
            job["state"] = "reading"
            threading.Thread(target=self._read, args=(job,), daemon=True).start()

    def discard(self, ident):
        with self.lock:
            if self.job and self.job["id"] == ident:
                if self.job["state"] == "reading":
                    raise BadRequest("Pitwall is still reading another mod. Wait a moment.")
                self._sweep()
                self.job = None

    def state(self):
        with self.lock:
            if self.job and self.job["state"] != "reading" and time.time() - self.job["at"] > STALE:
                self._sweep()
                self.job = None
            return {"job": None if not self.job else {k: v for k, v in self.job.items() if k != "at"}, "done": self.history(),
                    "friends": bool(self.friends and self.friends.active), "share": self.can_keep}

    # ------------------------------------------------------------ the report

    def _read(self, job):
        try:
            result = self._report(self._work / "file")
            result["state"] = "ready"
        except BadRequest as e:
            result = {"state": "failed", "error": str(e)}
        except Exception as e:  # a strange file must not leave the page waiting forever
            print("mod:", type(e).__name__, e, flush=True)
            result = {"state": "failed", "error": "The file is damaged or incomplete. Download it again."}
        with self.lock:
            if result["state"] == "failed" or not self.can_keep:
                (self._work / "file").unlink(missing_ok=True)
            job.update(result, at=time.time())

    def _report(self, archive):
        with open(archive, "rb") as f:
            sha = hashlib.file_digest(f, "sha256").hexdigest()
        tree = Tree(listing(archive))
        found = tree.mods()
        programs = sorted(PurePosixPath(p).name for p in tree.files if p.lower().endswith(PROGRAMS))
        if not found:
            raise BadRequest("There is no car or track in this file. It may be an app, liveries or a patch, and those only go on your PC.")
        take = {}
        for kind, folder in found:
            take.update(wanted(tree, kind, folder))
        if shutil.disk_usage(self._work).free < sum(take.values()) + SPARE:
            raise BadRequest("There is not enough free space on the server.")
        extract(archive, take, self._work / "out")
        items, seen = [], set()
        for i, (kind, folder) in enumerate(found):
            item = {"key": i, "kind": kind, "path": folder, "folder": PurePosixPath(folder).name, "size": sum(wanted(tree, kind, folder).values()), "checks": []}
            (self._car if kind == "car" else self._track)(tree, item)
            if not FOLDER.fullmatch(item["folder"]):
                item["checks"].insert(0, note("bad", "The files are loose in the zip, or its folder has a strange name. The name of the folder matters: it has to be the same on the server and on everybody's PC."))
            else:
                self._already(item)
            item["ok"] = not any(c["level"] == "bad" for c in item["checks"])
            same = (kind, item["folder"].lower())
            item["pick"] = item["ok"] and same not in seen
            if item["ok"]:
                seen.add(same)
            items.append(item)
        return {"sha256": sha, "items": items, "programs": programs[:20]}

    def _already(self, item):
        base = self.game.root / "content" / (item["kind"] + "s")
        same = [p.name for p in base.iterdir() if p.name.lower() == item["folder"].lower()] if base.is_dir() else []
        item["exists"] = item["folder"] in same
        if same and not item["exists"]:
            item["checks"].append(note("bad", f"The server already has {same[0]}, the same name with other capital letters."))
        elif item["exists"]:
            if item.get("joins"):
                item["checks"].append(note("warn", "It adds to a track that is already on the server. What is there stays, and you can undo it."))
            else:
                item["checks"].append(note("warn", "It is already on the server. This one takes its place, and you can undo it."))
            if item["kind"] == "track":
                lost = [x["title"] for x in item["layouts"] if x["ai"] != "ok" and self.game._ai_state(item["folder"], x["config"]) == "ok"]
                if lost:
                    item["checks"].append(note("warn", f"The one on the server has a line for the bots and this one does not: {', '.join(lost)}."))

    def _car(self, tree, item):
        folder, say = item["path"], lambda level, text: item["checks"].append(note(level, text))
        here = self._work / "out" / folder
        item["name"] = self.game.ui_field(here / "ui/ui_car.json", "name") or item["folder"]
        item["brand"] = self.game.ui_field(here / "ui/ui_car.json", "brand")
        names = tree.dirs[folder]
        models = [n for n in names if n.lower().endswith(".kn5") and n.lower() != "collider.kn5"]
        skins = tree.subs(f"{folder}/skins".lstrip("/"))
        if tree.files.get(f"{folder}/data.acd".lstrip("/")):
            say("ok", "Has its data file (data.acd), which the server compares with everybody's.")
        elif is_open(tree, folder):
            self._pack(item, here, say)
        else:
            say("bad", "The data file (data.acd) is missing. This may be only an update or liveries for a car.")
        if models:
            say("ok", "Has the 3D model of the car.")
        else:
            say("bad", "The 3D model of the car is missing. Whoever installs it cannot join.")
        say("ok", f"{len(skins)} liveries.") if skins else say("warn", "It has no liveries. The car may look white or not load.")
        if "collider.kn5" not in names:
            say("warn", "The file for collisions (collider.kn5) is missing.")
        if "sfx" not in names:
            say("warn", "It has no sound of its own.")
        if tree.has(folder, "extension/ext_config.ini"):
            say("warn", "It uses Custom Shaders Patch. Everybody needs it to see the car as it should be.")

    def _pack(self, item, here, say):
        """The server refuses a car without data.acd. Make it, if the players can get the same one from here."""
        files = [p for p in (here / "data").iterdir() if p.is_file()]
        if not self.can_keep:
            return say("bad", "The data of the car is in an open folder and not in data.acd, which the server asks for. Pitwall can make it, but then everybody needs the file from here: set up the friends' page with its folder for the downloads first.")
        if sum(p.stat().st_size for p in files) > MAX_DATA:
            return say("bad", "The data of the car is in an open folder and it is too large to pack.")
        made = acd.pack(item["folder"], {p.name: p.read_bytes() for p in files})
        (here / "data.acd").write_bytes(made)
        shutil.rmtree(here / "data")
        item["packed"], item["size"] = True, sum(p.stat().st_size for p in here.rglob("*") if p.is_file())
        say("ok", "The data of the car came in an open folder. Pitwall packed it in data.acd, which the server asks for.")
        say("warn", "Everybody, you too, needs the file from your friends' page. With the one of the author nobody can join with this car.")

    def _track(self, tree, item):
        folder, say = item["path"], lambda level, text: item["checks"].append(note(level, text))
        here = self._work / "out" / folder
        names = tree.dirs[folder]
        named = {m[1] for n in names if (m := re.fullmatch(r"models_(.+)\.ini", n))}
        layouts = [d for d in tree.subs(folder) if d in named or tree.has(folder, d, "data/surfaces.ini") or (d not in ("ai", "data", "ui", *NOT_FOR_THE_SERVER) and tree.has(folder, d, "ai/fast_lane.ai"))]
        if not layouts or tree.has(folder, "data/surfaces.ini"):
            layouts.insert(0, "")
        listed = {(t["folder"], t["config"]) for t in self.game.tracks()}
        item["layouts"], gone = [], set()
        for lay in layouts:
            ini = f"models_{lay}.ini" if lay else "models.ini"
            # only the models: the DYNAMIC_OBJECT ones (balloons, planes) are decoration and the game does without them
            files = [s["FILE"] for n, s in ini_read((here / ini).read_text("utf-8-sig", "replace")).items() if n.upper().startswith("MODEL_") and s.get("FILE")] if tree.has(folder, ini) else [f"{item['folder']}.kn5"]
            files = [f.replace("\\", "/").strip() for f in files]
            gone.update(f for f in files if not tree.has(folder, f))
            pits, starts = spots([here / f for f in files if tree.has(folder, f)])
            ui = here / "ui" / lay / "ui_track.json"
            says = re.match(r"\d+", self.game.ui_field(ui, "pitboxes"))
            item["layouts"].append({
                "config": lay, "title": self.game.ui_field(ui, "name") or lay or item["folder"], "listed": (item["folder"], lay) in listed,
                "pits": pits, "starts": starts, "says": int(says[0]) if says else None,
                "ai": line_state(here / lay / "ai/fast_lane.ai"), "pitlane": line_state(here / lay / "ai/pit_lane.ai"),
                "surfaces": tree.has(folder, lay, "data/surfaces.ini"),
            })
        L = item["layouts"]
        item["name"] = L[0]["title"] if len(L) == 1 else item["folder"]
        there = self.game.root / "content/tracks" / item["folder"]
        # an addition to a track that is on the server (Spa 2022 on top of the game's Spa) joins it instead of taking its place
        item["joins"] = all((there / f).is_file() for f in gone) if gone else any(t["folder"] == item["folder"] and t["config"] not in layouts and t["installed"] for t in self.game.tracks())
        if gone and item["joins"]:
            say("ok", "Has the 3D files it asks for, together with the ones of the track on the server.")
        elif gone:
            say("bad", f"3D files are missing: {', '.join(sorted(gone)[:5])}. It may be an addition to another track, which has to be on the server first.")
        else:
            say("ok", "Has all the 3D files it asks for.")
        if any(not x["surfaces"] for x in L):
            say("bad", "The file with the surfaces (data/surfaces.ini) is missing.")
        if any(x["pits"] == 0 for x in L) and not gone:
            say("warn", "The pit boxes could not be counted in the 3D files. They may be protected.")
        if any(x["pits"] and x["says"] and x["pits"] < x["says"] for x in L):
            say("warn", "It says it has more pit boxes than it really has. Pitwall uses the real number.")
        if all(x["ai"] == "ok" for x in L):
            say("ok", "Has the line the bots follow.")
        elif any(x["ai"] == "old" for x in L):
            say("warn", "The line for the bots is in an old format, so it only works without bots.")
        else:
            say("warn", "It has no line for the bots, so it only works with people.")
        if any(x["ai"] == "ok" and x["pitlane"] != "ok" for x in L):
            say("warn", "It has no line for the pit lane, so the bots may not stop well in the pits.")
        if tree.has(folder, "extension/ext_config.ini"):
            say("warn", "It uses Custom Shaders Patch. Everybody needs it to see the track as it should be.")

    # ------------------------------------------------------------ installing

    def _keep_file(self, name, packed=()):
        """Copy the file as it came to the friends' folder. Returns its name there. It is another disk or mount, so it is a real copy, made aside and renamed at the end.
        packed: the cars whose data.acd was made here. It goes in the copy, which is then a zip with a name of its own."""
        name = re.sub(r"[^\w .()\-]", "_", name).strip(". ") or "mod"
        source, folder = self._work / "file", self.friends.folder
        plain = name.lower().endswith(".zip")
        if packed:
            name = name.rsplit(".", 1)[0] + " (Pitwall).zip"
        part = folder / f".{name}.part"
        try:
            if packed and not plain:
                subprocess.run([_tool(), "-c", "-f", str(part), "--format", "zip", "@" + str(source)], capture_output=True, env=_env(), timeout=3600, check=True)
            else:
                shutil.copyfile(source, part)
            if packed:
                self._put_data(part, packed)
            os.replace(part, folder / name)
            return name
        except (OSError, subprocess.SubprocessError, zipfile.BadZipFile, ValueError) as e:
            part.unlink(missing_ok=True)
            print("mod: could not keep the file for the friends:", e, flush=True)
            return ""

    def _put_data(self, file, items):
        with zipfile.ZipFile(file, "a", zipfile.ZIP_DEFLATED) as z:
            names = z.namelist()
            for x in items:
                inside = f"{x['path']}/data/car.ini"
                there = next((n for n in names if n.removeprefix("./") == inside), None)
                if not there:
                    raise ValueError(f"{x['folder']} is not where it was")
                info = zipfile.ZipInfo(there.removesuffix("data/car.ini") + "data.acd", (2020, 1, 1, 0, 0, 0))
                info.compress_type, info.external_attr = zipfile.ZIP_DEFLATED, 0o644 << 16
                z.writestr(info, (self._work / "out" / x["path"] / "data.acd").read_bytes())

    def install(self, ident, picks, offer="", url=""):
        """offer: what the friends get to see, "file", "link" (with the url of the author) or nothing.
        Returns False when it was installed but the file could not be kept for them."""
        if offer == "link":
            url = self.friends.link(url)
        with self.lock:
            job = self._mine(ident, "ready")
            items = {x["key"]: x for x in job["items"]}
            if not isinstance(picks, list) or not picks or any(not isinstance(p, dict) or p.get("key") not in items for p in picks):
                raise BadRequest("Pick at least one mod.")
            chosen = [(items[p["key"]], p) for p in picks]
            if any(not x["ok"] for x, _ in chosen):
                raise BadRequest("One of the mods you picked is not complete.")
            if len({(x["kind"], x["folder"].lower()) for x, _ in chosen}) != len(chosen):
                raise BadRequest("Two of the mods you picked have the same name. Pick one.")
            packed, ready = [x for x, _ in chosen if x.get("packed")], ""
            if packed:
                if offer != "file":
                    raise BadRequest("Pitwall packed this car, so your friends need the file from here. Pick the file to download.")
                ready = self._keep_file(job["name"], packed)
                if not ready:
                    raise BadRequest("The file for your friends could not be made, and without it nobody could join. Nothing was installed.")
            stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns() % 1_000_000_000:09d}"
            keep, done = self.old / stamp, []
            keep.mkdir(parents=True)
            try:
                for x, _ in chosen:
                    rel = f"{x['kind']}s/{x['folder']}"
                    dest = self.game.root / "content" / rel
                    if dest.is_symlink() or (dest.exists() and not dest.is_dir()):
                        raise BadRequest("That folder on the server is not a normal folder. Pitwall leaves it alone.")
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    had = dest.is_dir()
                    if had:
                        (keep / rel).parent.mkdir(exist_ok=True)
                        os.rename(dest, keep / rel)
                    done.append((dest, keep / rel, had))
                    os.rename(self._work / "out" / x["path"], dest)
                    if had and x.get("joins"):
                        self._join(keep / rel, dest)
                meta = {"at": time.time(), "file": job["name"], "items": [{"kind": x["kind"], "folder": x["folder"], "name": x["name"], "had": h[2]} for (x, _), h in zip(chosen, done)]}
                (keep / "meta.json").write_text(json.dumps(meta, ensure_ascii=False), "utf-8")
            except BaseException:
                for dest, saved, had in reversed(done):
                    if dest.exists():
                        shutil.rmtree(dest, ignore_errors=True)
                    if had:
                        os.rename(saved, dest)
                shutil.rmtree(keep, ignore_errors=True)
                raise
            for x, p in chosen:
                for lay in x.get("layouts", []):
                    want = (p.get("layouts") or {}).get(lay["config"])
                    if want is None or lay["listed"]:
                        continue
                    try:
                        self.game.add_track(x["folder"], lay["config"], str(want), lay["pits"] or None)
                    except BadRequest:
                        pass  # it stays under "Found on the server, not added yet"
            for old in sorted(self.old.iterdir())[:-KEEP]:
                shutil.rmtree(old, ignore_errors=True)
            kept, mods = True, [(x["kind"], x["folder"]) for x, _ in chosen]
            title = ", ".join(x["name"] for x, _ in chosen) if len(chosen) < 4 else job["name"].rsplit(".", 1)[0]
            if offer == "link":
                self.friends.add(title, url=url, mods=mods)
            elif offer == "file" and self.can_keep:
                file = ready or self._keep_file(job["name"])
                if file:
                    self.friends.add(title, file=file, mods=mods)
                kept = bool(file)
            self._sweep()
            self.job = None
            track, cls = self.game.current()
            now = {("track", t["folder"]) for t in self.game.tracks() if t["key"] == track} | {("car", m) for c in self.game.classes() if c["key"] == cls for m in c["models"]}
            if any((x["kind"], x["folder"]) in now for x, _ in chosen):
                self.on_change()
            return kept

    @staticmethod
    def _join(old, new):
        """Bring over what only the old folder had. Links to the same data, so it takes no space and the old copy stays whole."""
        for p in old.rglob("*"):
            q = new / p.relative_to(old)
            if p.is_file() and not p.is_symlink() and not q.exists():
                q.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.link(p, q)
                except OSError:
                    shutil.copy2(p, q)

    # ------------------------------------------------------------ the way back

    def history(self):
        out = []
        for d in sorted(self.old.iterdir(), reverse=True) if self.old.is_dir() else []:
            try:
                out.append({"id": d.name, **json.loads((d / "meta.json").read_text("utf-8"))})
            except (OSError, ValueError):
                continue
        return out

    def undo(self, ident):
        with self.lock:
            past = self.history()
            here = next((x for x in past if x["id"] == ident), None)
            if not here:
                raise BadRequest("That copy no longer exists.")
            mine = {(x["kind"], x["folder"]) for x in here["items"]}
            if any((y["kind"], y["folder"]) in mine for x in past if x["id"] > ident for y in x["items"]):
                raise BadRequest("The same mod was installed again after this. Undo that one first.")
            fresh = [x for x in here["items"] if not x["had"]]
            for x in fresh:
                if x["kind"] == "car":
                    using = [c["title"] for c in self.game.classes() if x["folder"] in c["models"]]
                    if using:
                        raise BadRequest(f"The car {x['name']} is in use in: {', '.join(using)}. Take it out of there first.")
            self.game.forget_tracks([x["folder"] for x in fresh if x["kind"] == "track"])
            saved, gone = self.old / ident, self._work / "gone"
            gone.mkdir(parents=True, exist_ok=True)
            for n, x in enumerate(here["items"]):
                rel = f"{x['kind']}s/{x['folder']}"
                dest = self.game.root / "content" / rel
                if dest.is_dir() and not dest.is_symlink():
                    os.rename(dest, gone / f"{ident}-{n}")
                if x["had"]:
                    os.rename(saved / rel, dest)
            shutil.rmtree(gone, ignore_errors=True)
            shutil.rmtree(saved, ignore_errors=True)
            if self.friends and fresh:
                self.friends.hide([(x["kind"], x["folder"]) for x in fresh])
            self.on_change()
