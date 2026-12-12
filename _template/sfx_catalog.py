"""E1: the sound-effects LIBRARY (Pastecut's design, in Python).

Stdlib + ffmpeg only. Imports nothing from recap.py; studio.py talks to it through `SoundLib(base)`.
Nothing here touches a render, a timeline or an export: the old engine (`sfx.py`) stays shelved until E2.

Where things live (one library shared by every project, like the old one):
  <main folder>/sfx_library/catalog.json     entries {id, file, pack, name, category, tags, duration, peak_s, loudness,
                                              gain, license, author, source, added, favorite, src_key}
                                              = Pastecut's catalog shape, so the folder can be copied between the tools
  <main folder>/sfx_library/SOUNDS.md        the list the LLM reads, rewritten on every catalog change
  packs/<pack>/...                           imported packs, kept as they came (no re-encoding, no vetting)
  starter/*.wav                              the 65 starter sounds that ship with Recap Studio (registered in place)
  mine/*.wav                                 single sounds and trims: 48 kHz wav
  incoming/                                  upload staging, emptied after every import
Ids are "<category>/<name>-NN", handed out in sorted order so they stay stable.
"""

import array
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor

LIB_DIRNAME = "sfx_library"
CATALOG_FILE = "catalog.json"
AUDIO_EXT = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac", ".mp4", ".mov", ".mkv", ".webm", ".m4v"}   # one sound / a clip to take sound from
PACK_EXT = [".wav", ".flac", ".ogg", ".mp3", ".m4a", ".aac"]    # order = preference when a pack ships the same sound twice
CATEGORIES = ["impact", "ui", "scifi", "foley", "transition", "stinger", "ambience", "other"]
MAX_UPLOAD = 120 * 1024 * 1024
# E2: the one line of the LLM list that describes cues (the full format is in sound_pass.CUE_FORMAT)
CUE_HINT = ("Cues name one of these ids exactly: {\"id\": \"impact/hit-01\", \"at\": 1.5, \"vol\": 1} where at = seconds from the segment start "
            "(the sound's loudest moment lands there) or {\"word\": N, \"offset\": s}. If nothing fits, say what is missing; never invent an id.")

ID_RE = re.compile(r"\b(?:%s)/[a-z0-9][a-z0-9-]*-\d{2,3}\b" % "|".join(CATEGORIES))


class LibError(Exception):
    """A plain-language error the UI shows as it is. `status` is the HTTP code."""

    def __init__(self, msg, status=400):
        Exception.__init__(self, msg)
        self.status = status


# ------------------------------------------------------------------ names
def slug(s):
    s = re.sub(r"\.[^.]+$", "", str(s or "sound")).lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")[:48] or "sound"


def words(s):
    s = re.sub(r"\.[^.]+$", "", str(s or ""))
    s = re.sub(r"([a-z])([A-Z])", r"\1 \2", s)
    s = re.sub(r"([a-zA-Z])(\d)", r"\1 \2", s).lower()
    return [w for w in re.split(r"[^a-z0-9]+", s) if w]


def pack_slug(s):
    s = re.sub(r"\.zip$", "", str(s), flags=re.I)
    s = re.sub(r"^kenney[_\s-]+", "", s, flags=re.I)
    return slug(s) if slug(s) != "sound" or s else "pack"


def make_id(category, base, taken):
    stem = re.sub(r"\.[^.]+$", "", str(base or "sound"))
    stem = re.sub(r"([a-z])([A-Z])", r"\1-\2", stem)
    stem = re.sub(r"([a-zA-Z])(\d)", r"\1-\2", stem).lower()
    stem = re.sub(r"[^a-z0-9]+", "-", stem).strip("-") or "sound"
    if stem.startswith(category + "-"):
        stem = stem[len(category) + 1:]
    if not stem or stem == category:
        stem = "sound"
    m = re.search(r"-(\d{1,3})$", stem)
    n = max(1, int(m.group(1)) % 100) if m else 1
    if m:
        stem = stem[:-len(m.group(0))] or "sound"
    stem = stem[:40]
    while True:
        sid = "%s/%s-%02d" % (category, stem, n)
        if sid not in taken:
            return sid
        n += 1


def categorize(name, pack):
    t = " " + " ".join(words(name)) + " "
    p = " " + " ".join(words(pack)) + " "

    def has(rx, s):
        return re.search(rx, s) is not None
    dflt = None
    if has(r" interface | ui ", p):
        dflt = "ui"
    elif has(r" jingles? | stingers? ", p):
        dflt = "stinger"
    elif has(r" sci | scifi | digital ", p):
        dflt = "scifi"
    elif has(r" rpg ", p):
        dflt = "foley"
    elif has(r" impact ", p):
        dflt = "impact"
    if dflt == "scifi" and has(r" explosion | crunch | impact | crash ", t):
        return "impact"
    if (dflt in ("impact", "foley", None)) and has(r" foot | footstep | footsteps | step | cloth | leather | book | coin | coins | creak | door | knife | chop | belt | drawer | pot | latch ", t):
        return "foley"
    if dflt:
        return dflt
    if has(r" impact | hit | punch | slam | crash | break | smash | thud | explosion | boom ", t):
        return "impact"
    if has(r" click | button | toggle | notification | menu | beep | select | tick | pop | ding | confirm ", t):
        return "ui"
    if has(r" laser | engine | robot | space | zap | phaser | power | tech ", t):
        return "scifi"
    if has(r" whoosh | sweep | riser | downlifter | swell | transition | glitch | swish ", t):
        return "transition"
    if has(r" jingle | stinger | logo | intro | outro ", t):
        return "stinger"
    if has(r" ambience | ambient | wind | rain | crowd | room | forest | loop ", t):
        return "ambience"
    return "other"


def safe_rel(rel):
    parts = [x for x in str(rel).replace("\\", "/").split("/") if x and x not in (".", "..") and not re.match(r"^[A-Za-z]:$", x)]
    return "/".join(re.sub(r'[<>:"|?*]', "_", x) for x in parts)


def expand_path(p):
    """'"C:\\Users\\me\\Downloads"', '~/Downloads', '%USERPROFILE%\\Downloads' -> absolute path."""
    s = str(p or "").strip().strip("\"'")
    s = re.sub(r"%([^%]+)%", lambda m: os.environ.get(m.group(1), m.group(0)), s)
    return os.path.abspath(os.path.expanduser(s))


# ------------------------------------------------------------------ audio
def _ffmpeg():
    return shutil.which("ffmpeg") or "ffmpeg"


def _run(cmd, **kw):
    if os.name == "nt":
        kw["creationflags"] = 0x08000000   # no console window
    try:
        return subprocess.run(cmd, capture_output=True, **kw)
    except FileNotFoundError:
        raise LibError("ffmpeg was not found. Run SETUP.bat (it installs ffmpeg), then try again.", 500)


def decode(path, rate=8000):
    """File -> array('h') of mono samples (first 300 s)."""
    r = _run([_ffmpeg(), "-v", "error", "-nostdin", "-i", path, "-t", "300", "-vn", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-"])
    if r.returncode != 0 or len(r.stdout) < 4:
        msg = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        raise LibError(msg[-1] if msg else "could not decode " + os.path.basename(path))
    a = array.array("h")
    a.frombytes(r.stdout[: len(r.stdout) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    return a


def analyze(path):
    """One decode pass: duration, the loudest 20 ms (peak_s = where a cue's `at` lands), loudness, a level-matching gain."""
    a = decode(path)
    n = len(a)
    if not n:
        raise LibError("empty audio")
    rate = 8000
    peak = max(max(a), -min(a)) / 32768.0
    sq = sum(v * v for v in a) / (32768.0 ** 2)
    win = min(160, n)
    e = sum(v * v for v in a[:win])
    best, at = e, 0
    for i in range(win, n):
        e += a[i] * a[i] - a[i - win] * a[i - win]
        if e > best:
            best, at = e, i - win + 1
    dur = n / rate
    return {"duration": round(dur, 3), "peak_s": round(min(dur, (at + win / 2) / rate), 3),
            "loudness": round(20 * math.log10(max(math.sqrt(sq / n), 1e-6)), 1),
            "gain": round(min(3.0, max(0.25, 0.6 / (peak or 1))), 2)}


# ------------------------------------------------------------------ gathering (folders, zips, single files)
def _zip_group(path, display=None):
    name = os.path.basename(display or path)
    pack = pack_slug(name)
    items, lic = [], ""
    with zipfile.ZipFile(path) as z:
        for info in z.infolist():
            if info.is_dir() or "__MACOSX" in info.filename or "/._" in info.filename:
                continue
            base = os.path.basename(info.filename)
            if re.search(r"licen[sc]e", base, re.I) and base.lower().endswith((".txt", ".md")) and len(lic) < 20000:
                try:
                    lic += z.read(info).decode("utf-8", "replace") + "\n"
                except Exception:
                    pass
            if os.path.splitext(info.filename)[1].lower() in PACK_EXT:
                items.append({"rel": safe_rel(info.filename), "zip": path, "member": info.filename})
    return {"pack": pack, "items": items, "license_text": lic, "kenney": bool(re.match(r"^kenney", name, re.I))}


def gather(path):
    """A file, a folder or a zip -> list of pack groups. Loose audio in a folder = one pack named after the folder;
    every sub-folder = a pack; a zip (at any depth) = a pack."""
    groups = []
    skip = re.compile(r"^(node_modules|\.git|__MACOSX)$")
    if os.path.isfile(path):
        ext = os.path.splitext(path)[1].lower()
        if ext == ".zip":
            groups.append(_zip_group(path))
        elif ext in PACK_EXT:
            groups.append({"pack": "imported", "items": [{"rel": os.path.basename(path), "file": path}], "license_text": "", "kenney": False})
        return groups
    zips = []

    def add_dir(d, pack):
        files, seen = [], [0]

        def walk(x, depth):
            if depth > 6 or seen[0] > 20000:
                return
            try:
                ents = sorted(os.scandir(x), key=lambda e: e.name.lower())
            except OSError:
                return
            for e in ents:
                seen[0] += 1
                if e.is_dir(follow_symlinks=False):
                    if not skip.match(e.name):
                        walk(e.path, depth + 1)
                elif e.name.lower().endswith(".zip"):
                    zips.append(e.path)
                else:
                    files.append(e.path)
        walk(d, 0)
        lic = ""
        for f in [f for f in files if re.search(r"licen[sc]e", os.path.basename(f), re.I) and f.lower().endswith((".txt", ".md"))][:3]:
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    lic += fh.read(20000) + "\n"
            except OSError:
                pass
        items = [{"rel": safe_rel(os.path.relpath(f, d)), "file": f} for f in files if os.path.splitext(f)[1].lower() in PACK_EXT]
        if items:
            groups.append({"pack": pack, "items": items, "license_text": lic, "kenney": bool(re.match(r"^kenney", os.path.basename(d), re.I))})

    try:
        top = sorted(os.scandir(path), key=lambda e: e.name.lower())
    except OSError as e:
        raise LibError("Could not read that folder: %s" % e)
    loose = [e for e in top if e.is_file() and os.path.splitext(e.name)[1].lower() in PACK_EXT]
    base = pack_slug(os.path.basename(os.path.normpath(path)))
    if loose:
        groups.append({"pack": base, "items": [{"rel": e.name, "file": e.path} for e in loose], "license_text": "",
                       "kenney": bool(re.match(r"^kenney", os.path.basename(path), re.I))})
    for e in top:
        if e.is_dir(follow_symlinks=False):
            if not skip.match(e.name):
                add_dir(e.path, pack_slug(e.name))
        elif e.name.lower().endswith(".zip"):
            zips.append(e.path)
    for z in zips:
        try:
            g = _zip_group(z)
            if g["items"]:
                groups.append(g)
        except Exception:
            pass          # a broken zip is skipped; the others still import
    return groups


# ------------------------------------------------------------------ the library
class SoundLib:
    def __init__(self, base):
        self.base = base
        self.root = os.path.join(base, LIB_DIRNAME)
        self.lock = threading.RLock()
        self._cat = None
        self.job = self._new_job()
        self.job_lock = threading.Lock()

    # -- storage ------------------------------------------------------
    @property
    def catalog_path(self):
        return os.path.join(self.root, CATALOG_FILE)

    def ensure(self):
        for d in ("packs", "starter", "mine", "incoming"):
            os.makedirs(os.path.join(self.root, d), exist_ok=True)

    def catalog(self):
        with self.lock:
            if self._cat is None:
                self.ensure()
                try:
                    with open(self.catalog_path, encoding="utf-8") as f:
                        x = json.load(f)
                    self._cat = {"version": 1, "sounds": x.get("sounds", []) if isinstance(x, dict) else [],
                                 "starter_done": bool(isinstance(x, dict) and x.get("starter_done"))}
                except (OSError, ValueError):
                    self._cat = {"version": 1, "sounds": [], "starter_done": False}
            return self._cat

    def save(self):
        with self.lock:
            c = self.catalog()
            os.makedirs(self.root, exist_ok=True)
            tmp = self.catalog_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(c, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.catalog_path)
            try:
                with open(os.path.join(self.root, "SOUNDS.md"), "w", encoding="utf-8") as f:
                    f.write(self.llm_text(for_file=True))
            except OSError:
                pass

    def sounds(self):
        return self.catalog()["sounds"]

    def find(self, sid):
        for s in self.sounds():
            if s["id"] == sid:
                return s
        return None

    def abs(self, s):
        return os.path.join(self.root, *s["file"].split("/"))

    def file_path(self, rel):
        """A library file for playing: the path must be inside the library (no .. tricks)."""
        p = os.path.abspath(os.path.join(self.root, *safe_rel(rel).split("/")))
        if not p.startswith(os.path.abspath(self.root) + os.sep) or not os.path.isfile(p):
            return None
        return p

    # -- jobs ---------------------------------------------------------
    @staticmethod
    def _new_job(**kw):
        j = {"running": False, "total": 0, "done": 0, "added": 0, "skipped": 0, "failed": 0, "label": "", "message": "", "error": "", "id": 0}
        j.update(kw)
        return j

    def run_job(self, label, fn):
        with self.job_lock:
            if self.job["running"]:
                raise LibError("An import is already running. Wait for it to finish.", 409)
            self.job = self._new_job(running=True, label=label, id=self.job["id"] + 1)

        def go():
            j = self.job
            try:
                fn(j)
                j["message"] = "Added %d sound%s" % (j["added"], "" if j["added"] == 1 else "s") + \
                    (", %d already in the library" % j["skipped"] if j["skipped"] else "") + \
                    (", %d could not be read" % j["failed"] if j["failed"] else "") + "."
            except LibError as e:
                j["error"] = str(e)
            except Exception as e:      # never leave the UI waiting on a crashed thread
                j["error"] = "Import failed: %s" % e
            j["running"] = False
            j["label"] = ""
        threading.Thread(target=go, daemon=True).start()

    def wait(self, timeout=120):
        t = time.time()
        while self.job["running"] and time.time() - t < timeout:
            time.sleep(0.02)
        return self.job

    # -- import -------------------------------------------------------
    def ingest(self, groups, job, license=None, category=None, in_place=False, hints=None, cleanup=None):
        """Imports pack groups. Never raises for one bad file. `hints`: {stem: {name, category, tags, idbase}}."""
        hints = hints or {}
        with self.lock:
            cat = self.catalog()
            known = {s.get("src_key") for s in cat["sounds"] if s.get("src_key")}
            todo, taken = [], {s["id"] for s in cat["sounds"]}
            for g in groups:
                # the same sound as wav and ogg (or in a folder AND a zip): keep one, in PACK_EXT order
                best = {}
                for it in g["items"]:
                    k = g["pack"] + "/" + os.path.splitext(os.path.basename(it["rel"]))[0].lower()
                    cur = best.get(k)
                    if cur is None or PACK_EXT.index(os.path.splitext(it["rel"])[1].lower()) < PACK_EXT.index(os.path.splitext(cur["rel"])[1].lower()):
                        best[k] = it
                cc0 = bool(re.search(r"creative commons zero|\bcc0\b|public domain", g.get("license_text") or "", re.I)) or g.get("kenney")
                lic = "CC0" if cc0 else (license or "unknown")
                author = "Kenney" if (g.get("kenney") or re.search(r"kenney", g.get("license_text") or "", re.I)) else ""
                for k, it in sorted(best.items(), key=lambda kv: _natural(kv[1]["rel"])):
                    if k in known:
                        job["skipped"] += 1
                        continue
                    known.add(k)
                    stem = os.path.splitext(os.path.basename(it["rel"]))[0]
                    h = hints.get(stem, {})
                    name = h.get("name") or stem
                    c = h.get("category") or (category if category in CATEGORIES else categorize(name, g["pack"]))
                    sid = make_id(c, h.get("idbase") or stem, taken)
                    taken.add(sid)
                    todo.append({"g": g, "it": it, "key": k, "license": lic, "author": author, "name": name, "category": c, "id": sid,
                                 "tags": h.get("tags") or []})
            job["total"] = len(todo)
            job["done"] = 0
        results = []

        def one(t):
            g, it = t["g"], t["it"]
            try:
                if in_place:
                    dest = it["file"]
                else:
                    dest = os.path.join(self.root, "packs", g["pack"], *it["rel"].split("/"))
                    os.makedirs(os.path.dirname(dest), exist_ok=True)
                    if "zip" in it:
                        with zipfile.ZipFile(it["zip"]) as z, z.open(it["member"]) as src, open(dest, "wb") as out:
                            shutil.copyfileobj(src, out)
                    elif os.path.abspath(it["file"]) != os.path.abspath(dest):
                        shutil.copyfile(it["file"], dest)
                info = analyze(dest)
                rel = os.path.relpath(dest, self.root).replace(os.sep, "/")
                tags = sorted({w for w in words(t["name"]) + words(g["pack"]) + [x.lower() for x in t["tags"]] if len(w) > 2 and not w.isdigit()})
                entry = {"id": t["id"], "file": rel, "src_key": t["key"], "pack": g["pack"], "name": " ".join(words(t["name"])) or t["name"],
                         "category": t["category"], "tags": tags, **info, "license": t["license"], "author": t["author"],
                         "source": "kenney.nl" if g.get("kenney") else g["pack"], "added": time.strftime("%Y-%m-%dT%H:%M:%S"), "favorite": False}
                with self.lock:
                    results.append(entry)
                job["added"] += 1
            except Exception as e:
                job["failed"] += 1
                job.setdefault("errors", []).append("%s: %s" % (it["rel"], e))
            job["done"] += 1
            job["label"] = it["rel"]
        with ThreadPoolExecutor(4) as ex:
            list(ex.map(one, todo))
        with self.lock:
            cat = self.catalog()
            cat["sounds"].extend(results)
            cat["sounds"].sort(key=lambda s: s["id"])
            self.save()
        for p in cleanup or []:
            _rm(p)

    def import_paths(self, paths, license=None):
        """Folders, zips or files on this PC. Starts a job; returns the packs it found."""
        inputs = []
        for p in paths:
            ip = expand_path(p)
            if not os.path.exists(ip):
                raise LibError("That folder or file was not found: " + ip)
            inputs.append(ip)
        groups = []
        for ip in inputs:
            try:
                groups.extend(gather(ip))
            except LibError:
                raise
            except Exception as e:
                raise LibError("Could not read it: %s" % e)
        groups = [g for g in groups if g["items"]]
        if not groups:
            raise LibError("No audio files or sound zips found there (looked for wav, ogg, mp3, flac, m4a, and zips of them).")
        self.run_job("Reading packs", lambda j: self.ingest(groups, j, license=license))
        return [{"pack": g["pack"], "files": len(g["items"])} for g in groups]

    def stage_path(self, batch, rel):
        """Where an uploaded file of a batch goes while it waits for import_batch (inside incoming/, no .. tricks)."""
        b = re.sub(r"[^A-Za-z0-9_-]", "", str(batch))[:40]
        if not b:
            raise LibError("Missing batch id")
        r = safe_rel(rel)
        if not r:
            raise LibError("Missing file name")
        self.ensure()
        p = os.path.join(self.root, "incoming", b, *r.split("/"))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        return p

    def import_batch(self, batch, license=None):
        """Files staged with stage_path (a dropped folder) -> packs. A sub-folder is a pack; zips inside are opened."""
        b = re.sub(r"[^A-Za-z0-9_-]", "", str(batch))[:40]
        d = os.path.join(self.root, "incoming", b)
        if not b or not os.path.isdir(d):
            raise LibError("Nothing was uploaded for that drop.")
        groups = [g for g in gather(d) if g["items"]]
        if not groups:
            _rm(d)
            raise LibError("No audio files or sound zips found in what you dropped.")
        self.run_job("Reading the dropped folder", lambda j: self.ingest(groups, j, license=license, cleanup=[d]))
        return [{"pack": g["pack"], "files": len(g["items"])} for g in groups]

    def import_upload(self, tmp_path, filename, license=None, name=None, category=None):
        """One uploaded file already on disk (tmp_path, removed afterwards). A zip = a pack (job); a sound = a single sound."""
        ext = os.path.splitext(filename)[1].lower()
        if ext != ".zip" and ext not in AUDIO_EXT:
            _rm(tmp_path)
            raise LibError("Supported: zip packs, WAV, MP3, M4A, OGG, FLAC, AAC, or a video file.")
        if ext == ".zip":
            try:
                g = _zip_group(tmp_path, filename)
            except Exception as e:
                _rm(tmp_path)
                raise LibError("That zip could not be read: %s" % e)
            if not g["items"]:
                _rm(tmp_path)
                raise LibError("No audio found inside that zip.")
            self.run_job("Reading " + filename, lambda j: self.ingest([g], j, license=license, cleanup=[tmp_path]))
            return {"kind": "pack", "pack": g["pack"], "files": len(g["items"])}
        try:
            r = self.add_mine(tmp_path, name=name or os.path.splitext(filename)[0], category=category, license=license or "own / unknown", source_file=filename)
        except LibError as e:
            raise LibError("Could not read that file: %s" % e)
        finally:
            _rm(tmp_path)
        return dict(kind="sound", **r)

    def add_mine(self, src, name=None, category=None, license="unknown", author="", source="mine", start=None, length=None, flt=None,
                 source_file=None, from_id=None):
        """Any audio/video file -> a 48 kHz wav in mine/, registered. The level is kept."""
        with self.lock:
            cat = self.catalog()
            nm = re.sub(r"[_-]+", " ", str(name or os.path.splitext(os.path.basename(src))[0]))[:100]
            c = category if category in CATEGORIES else categorize(nm, "mine")
            sid = make_id(c, nm, {s["id"] for s in cat["sounds"]})
            out = os.path.join(self.root, "mine", sid.replace("/", "-") + ".wav")
            os.makedirs(os.path.dirname(out), exist_ok=True)
        args = [_ffmpeg(), "-y", "-v", "error", "-nostdin"]
        if start:
            args += ["-ss", "%.4f" % start]
        args += ["-i", src]
        if length:
            args += ["-t", "%.4f" % length]
        args += ["-vn"]
        if flt:
            args += ["-af", flt]
        args += ["-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", out]
        r = _run(args)
        if r.returncode != 0 or not os.path.isfile(out):
            _rm(out)
            msg = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
            raise LibError(msg[-1] if msg else "ffmpeg could not read it")
        try:
            info = analyze(out)
        except LibError:
            _rm(out)
            raise
        with self.lock:
            cat = self.catalog()
            e = {"id": sid, "file": "mine/" + os.path.basename(out), "pack": "mine", "name": nm, "category": c,
                 "tags": sorted({w for w in words(nm) if len(w) > 2}), **info,
                 "license": str(license or "unknown")[:120], "author": str(author or "")[:100], "source": source,
                 "added": time.strftime("%Y-%m-%dT%H:%M:%S"), "favorite": False}
            if from_id:
                e["from"] = from_id
            if source_file:
                e["from_file"] = source_file
            cat["sounds"].append(e)
            cat["sounds"].sort(key=lambda s: s["id"])
            self.save()
        return {"id": sid, "duration": info["duration"], "long": info["duration"] > 10}

    # -- starter set --------------------------------------------------
    def starter_hints(self):
        """The 65 shipped starter sounds: names and tags from the old index.json, categories mapped to the new list."""
        old = {"whoosh": "transition", "riser": "transition", "glitch": "transition", "tech": "scifi", "tension": "ambience"}
        hints = {}
        try:
            with open(os.path.join(self.root, "index.json"), encoding="utf-8") as f:
                for e in json.load(f).get("sounds", []):
                    stem = os.path.splitext(os.path.basename(e.get("file", "")))[0]
                    c = old.get(e.get("category"), e.get("category"))
                    hints[stem] = {"name": e.get("name") or stem, "category": c if c in CATEGORIES else None,
                                   "tags": e.get("tags") or [], "idbase": re.sub(r"^st[_-]", "", stem)}
        except (OSError, ValueError):
            pass
        return hints

    def add_starter(self, job=None):
        d = os.path.join(self.root, "starter")
        files = sorted(f for f in (os.listdir(d) if os.path.isdir(d) else []) if os.path.splitext(f)[1].lower() == ".wav")
        if not files:
            raise LibError("The starter folder is empty.")
        g = {"pack": "starter", "items": [{"rel": f, "file": os.path.join(d, f)} for f in files], "license_text": "CC0 generated locally", "kenney": False}
        j = job or self._new_job()
        self.ingest([g], j, license="CC0", in_place=True, hints=self.starter_hints())
        with self.lock:
            self.catalog()["starter_done"] = True
            self.save()
        return j

    def starter_job(self):
        self.run_job("Adding starter sounds", lambda j: self.add_starter(j))

    def sweep_incoming(self, max_age=86400):
        """Staged uploads that were never imported (a closed tab, a refused import) are removed after a day."""
        base = os.path.join(self.root, "incoming")
        if not os.path.isdir(base):
            return
        for e in os.scandir(base):
            try:
                if time.time() - e.stat().st_mtime > max_age and not self.job["running"]:
                    _rm(e.path)
            except OSError:
                pass

    def first_run(self):
        """Once, on a library that never had a catalog: register the shipped starter sounds (a short job)."""
        self.sweep_incoming()
        with self.lock:
            c = self.catalog()
            need = not c["starter_done"] and not c["sounds"] and os.path.isdir(os.path.join(self.root, "starter")) \
                and any(f.lower().endswith(".wav") for f in os.listdir(os.path.join(self.root, "starter")))
        if need and not self.job["running"]:
            try:
                self.starter_job()
            except LibError:
                pass

    def rescan(self):
        """Register files that are in packs/ or starter/ but not in the catalog (e.g. copied in by hand)."""
        groups = []
        for top in ("packs", "starter"):
            base = os.path.join(self.root, top)
            if not os.path.isdir(base):
                continue
            for e in sorted(os.scandir(base), key=lambda e: e.name.lower()):
                if e.is_dir():
                    for g in gather(e.path):
                        g["pack"] = "starter" if top == "starter" else pack_slug(e.name)
                        groups.append(g)
            loose = [f for f in os.listdir(base) if os.path.splitext(f)[1].lower() in PACK_EXT]
            if loose:
                groups.append({"pack": "starter" if top == "starter" else "loose", "items": [{"rel": f, "file": os.path.join(base, f)} for f in loose],
                               "license_text": "", "kenney": False})
        # files already in packs/ are used where they are, never copied onto themselves
        self.run_job("Scanning the library folder", lambda j: self.ingest(groups, j, in_place=True, hints=self.starter_hints()))

    # -- find Kenney packs / sound folders ----------------------------
    def find_packs(self):
        home = os.path.expanduser("~")
        bases = [home] + [os.path.join(home, x) for x in os.listdir(home) if x.lower().startswith("onedrive")] if os.path.isdir(home) else []
        roots = []
        for b in bases:
            for n in ("Downloads", "Desktop", "Documents"):
                p = os.path.join(b, n)
                if os.path.isdir(p) and p not in roots:
                    roots.append(p)
        kenney, folders = {}, {}
        seen = [0]
        looks = re.compile(r"(^|[\s_.-])(audio|sounds?|sfx|sound[\s_-]?effects?)($|[\s_.-])", re.I)

        def walk(d, depth):
            if depth > 3 or seen[0] > 4000:
                return
            try:
                ents = list(os.scandir(d))
            except OSError:
                return
            for e in ents:
                seen[0] += 1
                if re.match(r"^(node_modules|\.git|AppData)$", e.name):
                    continue
                isdir = e.is_dir(follow_symlinks=False)
                if re.search("kenney", e.name, re.I) and (isdir or e.name.lower().endswith(".zip")):
                    kenney.setdefault(d, []).append(e.path)
                elif isdir:
                    if looks.search(e.name):
                        folders[e.path] = 1
                    walk(e.path, depth + 1)
        for r in roots:
            walk(r, 0)
        out = [{"path": d, "packs": len(items), "items": sorted(items), "kind": "kenney"} for d, items in kenney.items()]
        out.sort(key=lambda c: -c["packs"])
        for p in sorted(folders):
            if not any(p.startswith(c["path"] + os.sep) or p == c["path"] for c in out):
                out.append({"path": p, "packs": 0, "items": [p], "kind": "folder"})
        return {"candidates": out, "searched": roots}

    # -- edit / delete ------------------------------------------------
    def update(self, sid, b):
        with self.lock:
            s = self.find(sid)
            if not s:
                raise LibError("Sound not found", 404)
            if isinstance(b.get("name"), str) and b["name"].strip():
                s["name"] = b["name"].strip()[:100]
            if b.get("category") in CATEGORIES:
                s["category"] = b["category"]           # the id keeps its old prefix on purpose: ids never change
            for k in ("license", "author"):
                if isinstance(b.get(k), str):
                    s[k] = b[k][:120]
            if isinstance(b.get("tags"), list):
                s["tags"] = sorted({str(x).lower().strip() for x in b["tags"] if str(x).strip()})[:30]
            if isinstance(b.get("favorite"), bool):
                s["favorite"] = b["favorite"]
            self.save()
            return s

    def delete(self, ids=None, pack=None):
        with self.lock:
            cat = self.catalog()
            if pack:
                ids = [s["id"] for s in cat["sounds"] if s["pack"] == pack]
            gone = {str(i) for i in (ids or [])}
            if not gone:
                raise LibError("Nothing selected")
            removed = [s for s in cat["sounds"] if s["id"] in gone]
            cat["sounds"] = [s for s in cat["sounds"] if s["id"] not in gone]
            keep_files = {s["file"] for s in cat["sounds"]}
            packs_dir = os.path.join(self.root, "packs")
            for s in removed:
                if s["file"] in keep_files or s["file"].startswith("starter/"):
                    continue          # the shipped starter files stay on disk so "Add starter sounds" can bring them back
                _rm(self.abs(s))
                d = os.path.dirname(self.abs(s))
                while os.path.abspath(d).startswith(os.path.abspath(packs_dir) + os.sep):
                    try:
                        os.rmdir(d)
                    except OSError:
                        break
                    d = os.path.dirname(d)
            self.save()
            return len(removed)

    # -- waveform / trim ----------------------------------------------
    def waveform(self, sid, points=600):
        s = self.find(sid)
        if not s:
            raise LibError("Sound not found", 404)
        a = decode(self.abs(s))
        n = max(100, min(2000, int(points)))
        step = max(1, -(-len(a) // n))
        peaks = [round(max(max(a[i:i + step]), -min(a[i:i + step])) / 32768.0, 3) for i in range(0, len(a), step)]
        return {"duration": round(len(a) / 8000.0, 3), "peaks": peaks, "peak_s": s.get("peak_s", 0)}

    def trim(self, sid, start=0.0, end=None, fade_in=3, fade_out=10, gain=1.0, name=None):
        """Saves a NEW sound in mine/ (the original is untouched). Fades in ms, gain 0.1..4."""
        s = self.find(sid)
        if not s:
            raise LibError("Sound not found", 404)
        dur = float(s["duration"])
        start = min(max(0.0, _f(start, 0)), max(0.0, dur - 0.02))
        end = min(max(_f(end, dur), start + 0.02), dur + 0.05)
        ln = end - start
        fi = min(min(max(_f(fade_in, 3), 0), 5000) / 1000.0, ln / 2)
        fo = min(min(max(_f(fade_out, 10), 0), 5000) / 1000.0, ln / 2)
        g = min(max(_f(gain, 1), 0.1), 4.0)
        parts = []
        if fi or fo:
            parts.append("volume='%s*%s':eval=frame" % ("min(1,t/%g)" % fi if fi else "1", "min(1,(%.4f-t)/%g)" % (ln, fo) if fo else "1"))
        if g != 1:
            parts.append("volume=%g" % g)
        nm = str(name or (s["name"] + " trim"))[:100]
        return self.add_mine(self.abs(s), name=nm, category=s["category"], license=s.get("license"), author=s.get("author"),
                             source=s.get("source", "mine"), start=start, length=ln, flt=",".join(parts) or None, from_id=s["id"])

    # -- the list the LLM reads ---------------------------------------
    def llm_text(self, categories=None, for_file=False):
        allv = self.sounds()
        want = set(categories) if categories else None
        sounds = [s for s in allv if not want or s["category"] in want]
        head = ["SOUND EFFECTS (local library, %d sounds). Use ids exactly as written; never search for or download sounds, never invent ids." % len(sounds),
                CUE_HINT,
                'An id is "<category>/<name>". Each line below is a category followed by its names; [n] = length in seconds when over 1.5 s. '
                "Names ending in a number are variations."]
        if not sounds:
            return head[0].replace("(local library, 0 sounds)", "(none yet)") + "\nNo sounds are in the library yet. Say what is missing instead of naming an id."
        lines = []
        favs = [s for s in sounds if s.get("favorite")]
        if favs and not for_file:
            lines.append("Favorites (preferred): " + ", ".join(s["id"] for s in favs))
        too_big = not for_file and not want and len(sounds) > 1500
        for c in CATEGORIES:
            inc = [s for s in sounds if s["category"] == c]
            if not inc:
                continue
            if too_big:
                lines.append("%s/ (%d sounds; only favorites are listed)" % (c, len(inc)))
                continue
            lines.append("%s/ " % c + ", ".join(s["id"][len(c) + 1:] + ("[%.1f]" % s["duration"] if s["duration"] > 1.5 else "") for s in inc))
        return "\n".join(head) + "\n" + "\n".join(lines)

    def check_ids(self, text):
        """Ids written in a pasted reply that are not in the library -> {found, unknown}."""
        have = {s["id"] for s in self.sounds()}
        found = sorted(set(ID_RE.findall(str(text or "").lower())))
        return {"found": found, "unknown": [i for i in found if i not in have]}

    # -- what the tab shows -------------------------------------------
    def state(self):
        self.first_run()
        sounds = self.sounds()
        packs = {}
        for s in sounds:
            packs[s["pack"]] = packs.get(s["pack"], 0) + 1
        text = self.llm_text()
        return {"sounds": sounds, "categories": CATEGORIES, "packs": packs, "job": self.job,
                "llm": {"chars": len(text), "tokens": round(len(text) / 4)},
                "credits": [{"id": s["id"], "name": s["name"], "license": s["license"], "source": s["source"], "author": s["author"]}
                            for s in sounds if s.get("license") and not re.match(r"^CC0", s["license"], re.I)][:200]}


# ------------------------------------------------------------------ helpers
def _natural(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def _f(v, d):
    try:
        x = float(v)
        return x if math.isfinite(x) else d
    except (TypeError, ValueError):
        return d


def _rm(p):
    try:
        if os.path.isdir(p):
            shutil.rmtree(p, ignore_errors=True)
        elif os.path.exists(p):
            os.remove(p)
    except OSError:
        pass


_LIBS = {}


def get_lib(base):
    k = os.path.abspath(base)
    if k not in _LIBS:
        _LIBS[k] = SoundLib(k)
    return _LIBS[k]
