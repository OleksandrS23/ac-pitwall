"""Edit the server's INI and YAML files without losing comments, and keep an undo history."""
import json
import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

ENC = {"encoding": "utf-8", "errors": "surrogateescape"}
# Only configuration files can be reached: never content, logs or anything outside the data folder.
EDITABLE = re.compile(
    r"(cfg/[\w.+-]+\.(ini|yml|txt)|presets/(tracks|classes)/[\w.+-]+/[\w.+-]+\.(ini|yml|txt)"
    r"|rotation\.yml|(admins|blacklist|whitelist)\.txt|current-preset)"
)
# AssettoServer reads these again when they are written to. It does not notice when another file takes their place.
WATCHED = ("admins.txt", "blacklist.txt", "whitelist.txt")


class BadRequest(Exception):
    """The request makes no sense; the message is shown to the user."""


# ---------------------------------------------------------------- INI

def _section(line):
    m = re.match(r"\s*\[([^\]]+)\]", line)
    return m[1].strip() if m else None


def ini_read(text):
    """{section: {KEY: value}}, comment lines ignored. Keys keep the order of the file."""
    out, cur = {}, None
    for line in text.lstrip("\ufeff").splitlines():
        s = _section(line)
        if s is not None:
            cur = out.setdefault(s, {})
        elif cur is not None and "=" in line and not line.lstrip().startswith((";", "#", "//")):
            k, v = line.split("=", 1)
            cur[k.strip()] = v.strip()
    return out


def ini_set(text, section, key, value):
    """Set one key (value None removes it, so the layer below applies again)."""
    if value is not None and re.search(r"[\r\n]", str(value)):
        raise BadRequest("A value cannot have more than one line.")
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    start = next((i for i, l in enumerate(lines) if (_section(l) or "").upper() == section.upper()), None)
    if start is None:
        if value is None:
            return text
        if lines and lines[-1].strip():
            lines.append("")
        lines += [f"[{section}]", f"{key}={value}"]
        return nl.join(lines) + nl
    end = next((i for i in range(start + 1, len(lines)) if _section(lines[i]) is not None), len(lines))
    at = [i for i in range(start + 1, end) if re.match(rf"\s*{re.escape(key)}\s*=", lines[i], re.I)]
    if value is None:
        for i in reversed(at):
            del lines[i]
    elif at:
        lines[at[0]] = f"{key}={value}"
    else:
        while end > start + 1 and not lines[end - 1].strip():
            end -= 1
        lines.insert(end, f"{key}={value}")
    return nl.join(lines) + nl


# ---------------------------------------------------------------- YAML (top level scalars only)

def _scalar(raw):
    raw = raw.strip()
    if raw[:1] in "'\"" and raw[:1]:
        q = raw[0]
        end = raw.find(q, 1)
        while q == "'" and raw[end:end + 2] == "''":
            end = raw.find(q, end + 2)
        body = raw[1:end]
        return body.replace("''", "'") if q == "'" else body.replace('\\"', '"').replace("\\\\", "\\")
    raw = re.split(r"\s+#", raw, maxsplit=1)[0].strip()
    if raw.startswith("#"):
        return ""
    if raw.lower() in ("true", "false"):
        return raw.lower() == "true"
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if re.fullmatch(r"-?\d*\.\d+", raw):
        return float(raw)
    return raw


def _yaml_end(lines):
    """Where the first document of the file ends: older versions of AssettoServer keep the settings of the plugins below a ---."""
    seen = False
    for i, line in enumerate(lines):
        if re.match(r"(---|\.\.\.)(\s|$)", line) and seen:
            return i
        seen = seen or bool(line.strip("\ufeff \t")) and not line.lstrip().startswith("#")
    return len(lines)


def yaml_read(text):
    """Top level scalar keys; lists and nested blocks are left out."""
    out = {}
    lines = text.lstrip("\ufeff").splitlines()
    lines = lines[:_yaml_end(lines)]
    for i, line in enumerate(lines):
        m = re.match(r"([A-Za-z_]\w*):(?:\s+(.*))?$", line)
        if not m:
            continue
        raw = (m[2] or "").strip()
        if raw[:1] in ("[", "{", "|", ">"):
            continue
        if raw == "" or raw.startswith("#"):
            following = next((l for l in lines[i + 1:] if l.strip() and not l.lstrip().startswith("#")), "")
            if following[:1] in (" ", "-"):
                continue
        out[m[1]] = _scalar(raw)
    return out


def _yaml_value(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return f"{v:g}" if isinstance(v, float) else str(v)
    if re.search(r"[\r\n]", v):
        raise BadRequest("A value cannot have more than one line.")
    return "'" + v.replace("'", "''") + "'"


def yaml_set(text, key, value):
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    end = _yaml_end(lines)
    for i, line in enumerate(lines[:end]):
        if re.match(rf"{re.escape(key)}:(\s|$)", line):
            rest = line.split(":", 1)[1]
            comment = "" if rest.strip()[:1] in ("'", '"') else "".join(re.findall(r"\s+#.*$", rest))
            lines[i] = f"{key}: {_yaml_value(value)}{comment}"
            return nl.join(lines) + nl
    return nl.join([*lines[:end], f"{key}: {_yaml_value(value)}", *lines[end:]]) + nl


def yaml_list(text, key):
    """Items of a simple top level list ("key:" followed by "  - item")."""
    m = re.search(rf"(?m)^{re.escape(key)}:[ \t]*\r?\n((?:[ \t]*(?:-[ \t].*|#.*)?\r?\n)*)", text + "\n")
    return [str(_scalar(x)) for x in re.findall(r"(?m)^\s*-\s+(.+?)\s*$", m[1])] if m else []


def yaml_list_set(text, key, items):
    """Replace a simple top level list as a whole."""
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    new = [f"{key}:"] + [f"  - {_yaml_value(i)}" for i in items] if items else [f"{key}: []"]
    at = next((i for i, l in enumerate(lines) if re.match(rf"{re.escape(key)}:(\s|$)", l)), None)
    if at is None:
        return nl.join(lines + new) + nl
    end = at + 1
    while end < len(lines) and re.match(r"\s*-(\s|$)", lines[end]):
        end += 1
    return nl.join(lines[:at] + new + lines[end:]) + nl


def yaml_list_add(text, key, item):
    if item in yaml_list(text, key):
        return text
    nl = "\r\n" if "\r\n" in text else "\n"
    lines = text.splitlines()
    at = next((i for i, l in enumerate(lines) if re.match(rf"{re.escape(key)}:", l)), None)
    if at is None:
        return nl.join(lines + [f"{key}:", f"  - {item}"]) + nl
    lines[at] = f"{key}:"
    end = at + 1
    for i in range(at + 1, len(lines)):
        if re.match(r"\s*-\s", lines[i]):
            end = i + 1
        elif lines[i].strip() and not lines[i].lstrip().startswith("#"):
            break
    lines.insert(end, f"  - {item}")
    return nl.join(lines) + nl


def yaml_list_remove(text, key, item):
    nl = "\r\n" if "\r\n" in text else "\n"
    out, inside = [], False
    for line in text.splitlines():
        if re.match(r"[A-Za-z_]", line):
            inside = line.startswith(key + ":")
        m = re.match(r"\s*-\s+(.+?)\s*$", line)
        if inside and m and str(_scalar(m[1])) == item:
            continue
        out.append(line)
    return nl.join(out) + nl


# ---------------------------------------------------------------- files with history

def time_id():
    """A name that sorts by time. The clock is read only once: read twice, the second could change in between."""
    now = time.time_ns()
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(now // 1_000_000_000)) + f"-{now % 1_000_000_000:09d}"


class Store:
    KEEP = 200

    def __init__(self, root, backups):
        self.root = Path(root).resolve()
        self.backups = Path(backups)
        self.backups.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()

    def path(self, rel):
        rel = str(rel)
        if not EDITABLE.fullmatch(rel) or ".." in rel:
            raise BadRequest("That file cannot be opened here.")
        p = (self.root / rel)
        if self.root not in p.resolve().parents:
            raise BadRequest("That file cannot be opened here.")
        return p

    def read(self, rel, default=""):
        p = self.path(rel)
        if not p.is_file():
            return default
        with open(p, newline="", **ENC) as f:
            return f.read()

    def live(self, rel):
        """A change in this file counts at once in a running AssettoServer."""
        p = self.path(rel)
        return rel in WATCHED and p.is_file() and os.access(p, os.R_OK | os.W_OK)

    def _put(self, rel, text):
        p = self.path(rel)
        if text is None:
            p.unlink(missing_ok=True)
            if p.parent.parent.name in ("tracks", "classes") and p.parent.is_dir() and not any(p.parent.iterdir()):
                p.parent.rmdir()
            return
        if self.live(rel):
            with open(p, "r+b") as f:
                f.write(text.encode(**ENC))
                f.truncate()
            return
        p.parent.mkdir(parents=True, exist_ok=True)
        mode = p.stat().st_mode & 0o777 if p.exists() else 0o600
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=".pitwall-")
        try:
            with os.fdopen(fd, "w", newline="", **ENC) as f:
                f.write(text)
            os.chmod(tmp, mode)
            os.replace(tmp, p)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def write(self, changes, label):
        """Write several files as one step that can be undone. Returns the id, or None if nothing changed."""
        with self.lock:
            before = {rel: (self.read(rel) if self.path(rel).is_file() else None) for rel in changes}
            changes = {rel: t for rel, t in changes.items() if t != before[rel]}
            if not changes:
                return None
            ident = time_id()
            folder = self.backups / ident
            folder.mkdir(mode=0o700)
            files = []
            for i, rel in enumerate(changes):
                files.append({"path": rel, "existed": before[rel] is not None})
                if before[rel] is not None:
                    with open(folder / str(i), "w", newline="", **ENC) as f:
                        f.write(before[rel])
            (folder / "meta.json").write_text(json.dumps({"label": label, "at": time.time(), "files": files}, ensure_ascii=False), "utf-8")
            done = []
            try:
                for rel, text in changes.items():
                    self._put(rel, text)
                    done.append(rel)
            except BaseException:
                for rel in done:
                    self._put(rel, before[rel])
                shutil.rmtree(folder, ignore_errors=True)
                raise
            for old in sorted(self.backups.iterdir())[:-self.KEEP]:
                shutil.rmtree(old, ignore_errors=True)
            return ident

    def history(self, limit=60):
        out = []
        for d in sorted(self.backups.iterdir(), reverse=True)[:limit]:
            try:
                m = json.loads((d / "meta.json").read_text("utf-8"))
                out.append({"id": d.name, "label": m["label"], "at": m["at"], "files": [f["path"] for f in m["files"]]})
            except (OSError, ValueError, KeyError):
                continue
        return out

    def undo(self, ident):
        folder = self.backups / str(ident)
        if not re.fullmatch(r"\d{8}-\d{6}-\d{9}", str(ident)) or not folder.is_dir():
            raise BadRequest("That copy no longer exists.")
        meta = json.loads((folder / "meta.json").read_text("utf-8"))
        changes = {}
        for i, f in enumerate(meta["files"]):
            if f["existed"]:
                with open(folder / str(i), newline="", **ENC) as fh:
                    changes[f["path"]] = fh.read()
            else:
                changes[f["path"]] = None
        return self.write(changes, "Undone: " + meta["label"])
