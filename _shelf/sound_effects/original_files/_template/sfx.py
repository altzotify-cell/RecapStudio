"""SFX engine (gameplan Phase 4): sounds for transitions, titles, scripted cues and scene hits, mixed under the voice.

Standard library only (plus ffmpeg, which Recap Studio already needs). Takes plain folders, never imports recap,
so recap.py, timeline.py and studio.py can all use it.

What lives where
  <main folder>/sfx_library/            ONE library shared by every project
      index.json                        every known sound: tags, duration, licence, loudness, where the peak is
      starter/*.wav                     ~70 synthesised CC0 sounds that ship with Recap Studio (work fully offline)
      fetched/*.wav                     sounds fetched from Freesound (normalised copies), added to the index
      cache/                            Freesound search results and preview downloads (never fetched twice)
  <project>/sfx_picks.json              your choices from the SFX tab (swap a sound, mute a cue, change a volume)
  <project>/sfx_plan.json               the resolved plan: every cue, frame, sound, licence (what the SFX tab shows)
  <project>/credits.txt                 CC-BY attributions are written between two marker lines

How a sound is chosen (see Resolver): your pin  >  an explicit "id:..."  >  the best match in the library  >
Freesound (only with a key in keys.env AND config sfx.online = auto/prefer AND a weak local match for a scripted
cue). Licences: only CC0 and CC-BY are ever accepted. Freesound facts used here (checked against freesound.org's
API docs): search needs only an API key; previews (mp3) need no OAuth2, original downloads do; limits are 60
requests per minute and 2000 per day.

Timing: every sound is analysed once; the time of its loudest moment (peak_s) is stored. Cues are placed so that
PEAK lands on the beat (the whoosh peaks exactly at the cut, a riser peaks at its end), which is what makes it
feel tied to the picture.
"""

import array
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import wave

LIB_DIRNAME = "sfx_library"
INDEX_FILE = "index.json"
PLAN_FILE = "sfx_plan.json"
PICKS_FILE = "sfx_picks.json"
AUTO_MAX_S = 6.0      # a long Freesound source is auto-cut to its first 6 s unless you pick a range
CREDITS_FILE = "credits.txt"
PUBLIC_SUB = "sfx"
SR = 48000
TARGET_DB = -20.0          # active (non-silent) RMS every library sound is normalised to
PEAK_CAP_DB = -1.5         # ...but never louder than this peak
CREDIT_BEGIN = "=== SFX CREDITS (written by Recap Studio; this block is rewritten on every timeline build) ==="
CREDIT_END = "=== END SFX CREDITS ==="
FREESOUND_BASE = "https://freesound.org/apiv2"

DEFAULTS = {
    "enabled": True,
    "theme": "auto",           # auto | cinematic | minimal | punchy | silent   (auto: theme.json "sound", then its energy)
    "volume": 1.0,             # master multiplier for every sound effect
    "bus": 0.4,                # sound effects sit this far under the voice (1.0 = as loud as the narration)
    "online": "auto",          # off | auto | prefer   (needs FREESOUND_API_KEY in keys.env)
    "max_seconds": 6.0,        # longest sound taken from Freesound
    "max_online_per_run": 25,  # safety limit on Freesound sounds fetched in one run
    "in_exports": True,        # add the SFX track to the Premiere XML / VideoPad project
    "music_duck": True,        # music dips under the voice and opens up where nobody speaks
    "music_open_gain": 2.0,    # how much louder the music is where there is no voice (2.0 = +6 dB)
    "master_lufs": -16.0,      # final loudness of recap_remotion.mp4 (false / null = leave as rendered)
}


# --------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------
def _read_json(path, default):
    """Reads JSON tolerantly: UTF-8 with or without a BOM (Windows Notepad), UTF-16 (PowerShell). A missing file gives
    the default silently; a file that exists but cannot be parsed prints one plain warning (it used to fail silently)."""
    if not os.path.exists(path):
        return default
    last = None
    for enc in ("utf-8-sig", "utf-16"):
        try:
            with open(path, "r", encoding=enc) as f:
                return json.load(f)
        except (UnicodeError, ValueError) as e:
            last = e
        except OSError as e:
            last = e
            break
    print(f"[!] {os.path.basename(path)} exists but could not be read ({last}); using the defaults. "
          "Open it in an editor, check for a typo (a trailing comma, a missing quote) and save it as UTF-8.")
    return default


def _write_json(path, data):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def settings(cfg, theme=None):
    """config.json "sfx" block over the defaults. Bad values fall back (never raises)."""
    s = dict(DEFAULTS)
    raw = cfg.get("sfx") if isinstance(cfg, dict) else None
    if isinstance(raw, dict):
        s.update({k: v for k, v in raw.items() if k in DEFAULTS})
    for k in ("volume", "bus", "max_seconds", "music_open_gain"):
        try:
            s[k] = float(s[k])
        except (TypeError, ValueError):
            s[k] = DEFAULTS[k]
    s["volume"] = max(0.0, min(2.0, s["volume"]))
    s["bus"] = max(0.0, min(1.5, s["bus"]))
    s["music_open_gain"] = max(1.0, min(4.0, s["music_open_gain"]))
    s["max_seconds"] = max(0.5, min(15.0, s["max_seconds"]))
    s["enabled"] = bool(s["enabled"])
    s["in_exports"] = bool(s["in_exports"])
    s["music_duck"] = bool(s["music_duck"])
    if str(s["online"]).lower() not in ("off", "auto", "prefer"):
        s["online"] = "auto"
    s["online"] = str(s["online"]).lower()
    ml = s["master_lufs"]
    s["master_lufs"] = None if ml in (None, False, "", "off") else _num(ml, -16.0)
    s["theme_name"] = resolve_theme_name(s["theme"], theme or {})
    return s


def _num(v, default):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def library_dir(base):
    return os.path.join(base, LIB_DIRNAME)


def load_key(base=None):
    """FREESOUND_API_KEY from the environment or keys.env (here, the Projects folder, the main folder)."""
    k = os.environ.get("FREESOUND_API_KEY", "").strip()
    if k:
        return k
    dirs = []
    if base:
        dirs += [base, os.path.join(base, "Projects")]
    for d in dirs:
        p = os.path.join(d, "keys.env")
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if line.startswith("FREESOUND_API_KEY") and "=" in line:
                            v = line.split("=", 1)[1].strip().strip("\"'")
                            if v:
                                return v
            except OSError:
                pass
    return ""


def classify_license(lic):
    """Freesound gives a licence URL (or name). Returns 'cc0', 'cc-by' or None (anything else is refused)."""
    s = str(lic or "").lower()
    if "publicdomain/zero" in s or s.strip() in ("cc0", "creative commons 0", "cc-0"):
        return "cc0"
    if "nc" in re.findall(r"/licenses/([a-z\-]+)/", s) or "noncommercial" in s.replace(" ", "").replace("-", "") or "/by-nc" in s:
        return None
    if re.search(r"/licenses/by/", s) or s.strip() in ("attribution", "cc-by", "cc by"):
        return "cc-by"
    return None


# --------------------------------------------------------------------
# audio analysis (ffmpeg decodes, python measures)
# --------------------------------------------------------------------
def _ffmpeg():
    return shutil.which("ffmpeg") or "ffmpeg"


def decode_pcm(path, rate=16000):
    """File -> array('h') of mono samples at `rate` (via ffmpeg). Raises RuntimeError with a plain message."""
    try:
        r = subprocess.run([_ffmpeg(), "-v", "error", "-nostdin", "-i", path, "-vn", "-ac", "1", "-ar", str(rate),
                            "-f", "s16le", "-"], capture_output=True)
    except FileNotFoundError:
        raise RuntimeError("ffmpeg was not found. Run SETUP.bat (it installs ffmpeg), then try again.")
    if r.returncode != 0 or not r.stdout:
        raise RuntimeError("ffmpeg could not read " + os.path.basename(path) + ": " + r.stderr.decode("utf-8", "replace").strip()[-160:])
    a = array.array("h")
    a.frombytes(r.stdout[: len(r.stdout) // 2 * 2])
    if sys.byteorder == "big":
        a.byteswap()
    return a


def analyze(path):
    """{duration, peak_s, peak_db, active_db}. active_db is the RMS over the parts that are not near-silent."""
    rate = 16000
    pcm = decode_pcm(path, rate)
    n = len(pcm)
    if not n:
        raise RuntimeError(os.path.basename(path) + " has no audio.")
    dur = n / rate
    peak_i = max(range(n), key=lambda i: abs(pcm[i]))
    peak = abs(pcm[peak_i]) / 32768.0
    win = max(1, int(rate * 0.02))
    powers = []
    for s in range(0, n - win + 1, win):
        seg = pcm[s:s + win]
        powers.append(sum(v * v for v in seg) / win / (32768.0 ** 2))
    if not powers:
        powers = [sum(v * v for v in pcm) / n / (32768.0 ** 2)]
    top = max(powers)
    active = [p for p in powers if p >= top * 0.1] or powers
    mean_p = sum(active) / len(active)
    return {"duration": round(dur, 3), "peak_s": round(peak_i / rate, 3),
            "peak_db": round(20 * math.log10(max(peak, 1e-6)), 2),
            "active_db": round(10 * math.log10(max(mean_p, 1e-12)), 2)}


def _ff(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + (r.stderr or "").strip()[-200:])


# --------------------------------------------------------------------
# the library
# --------------------------------------------------------------------
_STOP = {"a", "an", "the", "of", "sound", "sfx", "effect", "effects", "with", "and", "or", "in", "on", "to", "for", "fx"}
_SYN = {"swoosh": "whoosh", "woosh": "whoosh", "bang": "hit", "smack": "hit", "boom": "boom",
        "crash": "crash", "shot": "gunshot", "gun": "gunshot", "knocking": "knock", "rise": "riser", "rising": "riser",
        "buildup": "riser", "build": "riser", "ring": "ring", "ringing": "ring", "footstep": "footsteps",
        "step": "footsteps", "steps": "footsteps", "slammed": "slam", "slamming": "slam"}


def _stem(t):
    t = _SYN.get(t, t)
    if len(t) > 5 and t.endswith("ing"):
        t = t[:-3]
        if len(t) > 2 and t[-1] == t[-2]:
            t = t[:-1]
    elif len(t) > 4 and t.endswith("ed"):
        t = t[:-2]
        if len(t) > 2 and t[-1] == t[-2]:
            t = t[:-1]
    elif len(t) > 4 and t.endswith("es"):
        t = t[:-2]
    elif len(t) > 3 and t.endswith("s") and not t.endswith("ss"):
        t = t[:-1]
    return _SYN.get(t, t)


def tokens(text):
    return [_stem(t) for t in re.findall(r"[a-z0-9]+", str(text).lower()) if t not in _STOP]


class Library:
    def __init__(self, root):
        self.root = root                      # the sfx_library folder
        self.entries = []
        self.load()

    # -- index --------------------------------------------------------
    @property
    def index_path(self):
        return os.path.join(self.root, INDEX_FILE)

    def load(self):
        d = _read_json(self.index_path, {})
        self.entries = d.get("sounds", []) if isinstance(d, dict) else []
        return self

    def save(self):
        self.entries.sort(key=lambda e: e["id"])
        _write_json(self.index_path, {"version": 1, "sounds": self.entries})

    def get(self, sid):
        for e in self.entries:
            if e["id"] == sid:
                return e
        if "__r" in str(sid):
            return self._range_entry(sid)
        return None

    # -- manual range ("use only 1.2 s .. 2.9 s of this sound") ---------
    @staticmethod
    def range_id(sid, start, end):
        return f"{sid}__r{int(round(start * 1000))}_{int(round(end * 1000))}"

    def range_of(self, entry, start, end):
        """A derived library entry that plays only start..end seconds of `entry` (None when the range is not usable).
        The cut file is written once into <library>/_ranges/."""
        try:
            start, end = float(start), float(end)
        except (TypeError, ValueError):
            return None
        dur = float(entry["duration"])
        start, end = max(0.0, start), min(dur, end)
        if end - start < 0.05 or (start <= 0.001 and end >= dur - 0.001):
            return None if end - start < 0.05 else entry
        return self._range_entry(self.range_id(entry["id"], start, end), parent=entry)

    def _range_entry(self, rid, parent=None):
        m = re.match(r"^(.+)__r(\d+)_(\d+)$", str(rid))
        if not m:
            return None
        parent = parent or next((e for e in self.entries if e["id"] == m.group(1)), None)
        if not parent or not self.usable(parent):
            return None
        s0, s1 = int(m.group(2)) / 1000.0, int(m.group(3)) / 1000.0
        rel = f"_ranges/{rid}.wav"
        dest = os.path.join(self.root, *rel.split("/"))
        if not os.path.isfile(dest):
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            fade = min(0.02, (s1 - s0) / 4)
            _ff([_ffmpeg(), "-y", "-v", "error", "-nostdin", "-ss", f"{s0:.3f}", "-t", f"{s1 - s0:.3f}", "-i",
                 self.path(parent), "-af",
                 f"afade=t=in:d=0.003,afade=t=out:st={max(0.0, s1 - s0 - fade):.3f}:d={fade:.3f}",
                 "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", dest])
        e = dict(parent)
        e.update({"id": rid, "file": rel, "duration": round(s1 - s0, 3),
                  "peak_s": round(min(max(0.0, parent["peak_s"] - s0), s1 - s0), 3)})
        return e

    def path(self, entry):
        return os.path.join(self.root, *entry["file"].split("/"))

    def usable(self, entry):
        return os.path.isfile(self.path(entry))

    # -- search -------------------------------------------------------
    def search(self, cue, limit=10):
        """Ranked [(score, entry)] for a free-text cue. Score counts how many cue words hit the name, tags and category."""
        want = tokens(cue)
        if not want:
            return []
        out = []
        for e in self.entries:
            if not self.usable(e):
                continue
            name = set(tokens(e.get("name", "")))
            tags = set(_stem(t) for t in e.get("tags", []))
            cat = set(tokens(e.get("category", "")))
            hit, total = 0, 0.0
            for t in want:
                s = 3.0 if t in name else 0.0
                s = max(s, 2.0 if t in tags else 0.0)
                s = max(s, 1.2 if t in cat else 0.0)
                if s:
                    hit += 1
                    total += s
            if not hit:
                continue
            coverage = hit / len(want)
            out.append((round(total * (0.5 + 0.5 * coverage), 3), coverage, e))
        out.sort(key=lambda x: (-x[0], x[2]["id"]))
        return [(s, c, e) for s, c, e in out[:limit]]

    # -- import -------------------------------------------------------
    def import_file(self, src, id, name, category, tags, license, source, author="", url="", source_id="",
                    dest_dir="fetched", max_len=6.0, trim_start=True):
        """Normalise a sound (mono 48 kHz wav, active RMS about -20 dB, peak <= -1.5 dB, short fades) and index it."""
        dest_rel = f"{dest_dir}/{id}.wav"
        dest = os.path.join(self.root, *dest_rel.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tmp = dest + ".stage.wav"
        pre = []
        if trim_start:
            pre.append("silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.01")
        af = ",".join(pre) if pre else "anull"
        _ff([_ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", src, "-vn", "-t", f"{max_len:.3f}", "-af", af,
             "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", tmp])
        a = analyze(tmp)
        gain = TARGET_DB - a["active_db"]
        gain = min(gain, PEAK_CAP_DB - a["peak_db"])
        gain = max(-30.0, min(30.0, gain))
        fade_out = min(0.02, a["duration"] / 4)
        _ff([_ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", tmp, "-af",
             f"volume={gain:.2f}dB,afade=t=in:d=0.002,afade=t=out:st={max(0.0, a['duration'] - fade_out):.3f}:d={fade_out:.3f}",
             "-ac", "1", "-ar", str(SR), "-c:a", "pcm_s16le", dest])
        os.remove(tmp)
        b = analyze(dest)
        entry = {"id": id, "name": name, "file": dest_rel, "category": category, "tags": list(tags),
                 "duration": b["duration"], "peak_s": b["peak_s"], "peak_db": b["peak_db"], "active_db": b["active_db"],
                 "license": license, "source": source, "source_id": str(source_id), "author": author, "url": url,
                 "added": time.strftime("%Y-%m-%d")}
        self.entries = [e for e in self.entries if e["id"] != id] + [entry]
        return entry

    def used_credit_rows(self, ids):
        rows = []
        for i in sorted(set(ids)):
            e = self.get(i)
            if e and e.get("source") != "starter":
                rows.append(e)
        return rows


def ensure_library(base):
    """Opens the library; refuses with a plain message when the shipped starter pack is missing."""
    lib = Library(library_dir(base))
    if not lib.entries:
        raise RuntimeError(f"The SFX library is missing or empty ({library_dir(base)}). Re-download Recap Studio, or run "
                           "python sfx_library/make_starter.py to rebuild the starter pack.")
    return lib


# --------------------------------------------------------------------
# providers: one interface for every source of sounds
# --------------------------------------------------------------------
class ProviderError(Exception):
    pass


class RateLimited(ProviderError):
    pass


class KeyRejected(ProviderError):
    pass


class Provider:
    name = "base"

    def search(self, cue, max_dur=6.0, limit=8):
        raise NotImplementedError

    def fetch(self, cand, lib, max_len=6.0):
        raise NotImplementedError


class LocalProvider(Provider):
    name = "local"

    def __init__(self, lib):
        self.lib = lib

    def search(self, cue, max_dur=6.0, limit=8):
        out = []
        for score, cov, e in self.lib.search(cue, limit):
            out.append({"provider": "local", "id": e["id"], "name": e["name"], "duration": e["duration"],
                        "license": e["license"], "author": e.get("author", ""), "url": e.get("url", ""),
                        "tags": e.get("tags", []), "score": score, "coverage": cov, "source": e.get("source", "")})
        return out

    def fetch(self, cand, lib, max_len=6.0):
        return lib.get(cand["id"])


class FreesoundProvider(Provider):
    name = "freesound"
    FIELDS = "id,name,tags,username,license,duration,previews,avg_rating,num_ratings,url"

    def __init__(self, key, lib_root, base_url=None, log=print, min_interval=1.1):
        self.key = key
        self.base = (base_url or os.environ.get("FREESOUND_BASE") or FREESOUND_BASE).rstrip("/")
        self.root = lib_root
        self.log = log
        self.min_interval = min_interval
        self._last = 0.0
        self.requests = 0
        self.dead = ""            # set to a plain reason once the provider must stop (bad key, rate limit)

    # -- plumbing -----------------------------------------------------
    def _usage_path(self):
        return os.path.join(self.root, "cache", "usage.json")

    def _bump_usage(self):
        u = _read_json(self._usage_path(), {})
        today = time.strftime("%Y-%m-%d")
        if u.get("day") != today:
            u = {"day": today, "n": 0}
        if u["n"] >= 1800:
            raise RateLimited("Freesound's daily limit (2000 requests) is nearly used up; try again tomorrow.")
        u["n"] += 1
        _write_json(self._usage_path(), u)

    def _http(self, url, binary=False):
        if self.dead:
            raise ProviderError(self.dead)
        wait = self.min_interval - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        self._bump_usage()
        req = urllib.request.Request(url, headers={"User-Agent": "RecapStudio/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=25) as r:
                data = r.read()
        except urllib.error.HTTPError as e:
            self._last = time.time()
            if e.code == 429:
                self.dead = "Freesound says too many requests (limit 60 per minute, 2000 per day). Using the local library for the rest of this run."
                raise RateLimited(self.dead)
            if e.code in (401, 403):
                self.dead = "Freesound rejected the API key (FREESOUND_API_KEY in keys.env). Using the local library."
                raise KeyRejected(self.dead)
            raise ProviderError(f"Freesound answered HTTP {e.code}")
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            self._last = time.time()
            raise ProviderError("could not reach Freesound (" + str(getattr(e, "reason", e)) + ")")
        self._last = time.time()
        self.requests += 1
        return data if binary else data.decode("utf-8", "replace")

    # -- search -------------------------------------------------------
    def _cache_file(self, query, max_dur):
        h = hashlib.sha1(f"{query.lower()}|{max_dur}".encode()).hexdigest()[:16]
        return os.path.join(self.root, "cache", f"search_{h}.json")

    def search(self, cue, max_dur=6.0, limit=8):
        query = " ".join(re.findall(r"[A-Za-z0-9]+", cue))
        if not query:
            return []
        cf = self._cache_file(query, max_dur)
        cached = _read_json(cf, None)
        if cached and time.time() - cached.get("t", 0) < 30 * 86400:
            results = cached["results"]
        else:
            if not self.key:
                raise KeyRejected("no Freesound API key")
            results = self._search_api(query, max_dur)
            _write_json(cf, {"t": time.time(), "query": query, "results": results})
        want = set(tokens(cue))
        cands = []
        n = max(1, len(results))
        for rank, r in enumerate(results):
            lic = classify_license(r.get("license"))
            dur = _num(r.get("duration"), 0.0)
            prev = (r.get("previews") or {})
            url = prev.get("preview-hq-mp3") or prev.get("preview-lq-mp3")
            if lic is None or not url or dur < 0.05 or dur > max_dur:
                continue
            tagset = set(_stem(t) for t in r.get("tags") or [])
            overlap = len(want & tagset) / max(1, len(want))
            rating = _num(r.get("avg_rating"), 0.0) if int(_num(r.get("num_ratings"), 0)) >= 2 else 0.0
            score = (1 - rank / n) + 0.35 * overlap + 0.3 * rating / 5.0 + (0.05 if lic == "cc0" else 0.0)
            cands.append({"provider": "freesound", "id": f"fs_{r['id']}", "source_id": str(r["id"]),
                          "name": str(r.get("name") or "sound")[:80], "duration": round(dur, 2), "license": lic,
                          "author": str(r.get("username") or ""), "url": str(r.get("url") or f"https://freesound.org/s/{r['id']}/"),
                          "tags": list(r.get("tags") or [])[:20], "preview": url, "score": round(score, 3),
                          "rating": rating})
        cands.sort(key=lambda c: -c["score"])
        return cands[:limit]

    def _search_api(self, query, max_dur):
        dur = f"duration:[0.05 TO {max_dur:g}]"
        tries = [dur + ' license:("Creative Commons 0" OR "Attribution")', dur]
        last = None
        for flt in tries:
            q = urllib.parse.urlencode({"query": query, "filter": flt, "fields": self.FIELDS, "page_size": 40,
                                        "token": self.key})
            try:
                data = json.loads(self._http(f"{self.base}/search/?{q}"))
                return data.get("results", [])
            except RateLimited:
                raise
            except KeyRejected:
                raise
            except ProviderError as e:
                last = e
                if "HTTP 400" not in str(e):
                    raise
        raise last or ProviderError("Freesound search failed")

    # -- fetch --------------------------------------------------------
    def fetch(self, cand, lib, max_len=6.0):
        have = lib.get(cand["id"])
        if have and lib.usable(have):
            return have
        host = urllib.parse.urlsplit(str(cand.get("preview") or "")).hostname or ""
        base_host = urllib.parse.urlsplit(self.base).hostname or ""
        if not (host == "freesound.org" or host.endswith(".freesound.org") or (host and host == base_host)):
            raise ProviderError("refusing to download from " + (host or "an unknown address") + " (only freesound.org is allowed)")
        pdir = os.path.join(self.root, "cache", "previews")
        os.makedirs(pdir, exist_ok=True)
        raw = os.path.join(pdir, cand["id"] + ".mp3")
        if not os.path.isfile(raw) or os.path.getsize(raw) < 500:
            data = self._http(cand["preview"], binary=True)
            with open(raw, "wb") as f:
                f.write(data)
        cat = "freesound"
        entry = lib.import_file(raw, id=cand["id"], name=cand["name"], category=cat,
                                tags=[t.lower() for t in cand.get("tags", [])] + tokens(cand["name"]),
                                license=cand["license"], source="freesound", author=cand.get("author", ""),
                                url=cand.get("url", ""), source_id=cand.get("source_id", ""),
                                dest_dir="fetched", max_len=max_len, trim_start=True)
        lib.save()
        return entry


# --------------------------------------------------------------------
# sound themes: which sound goes with which event
# --------------------------------------------------------------------
# event -> (lane, priority). Lanes stop the same kind of sound firing twice too close together.
EVENT_INFO = {
    "open": ("hit", 80), "chapter:hit": ("hit", 70), "rank_stamp": ("hit", 65), "chapter:riser": ("riser", 60),
    "transition:whip": ("whoosh", 52), "transition:zoom": ("whoosh", 51), "transition:flash": ("whoosh", 53),
    "transition:glitch": ("whoosh", 54), "transition:fade": ("whoosh", 40),
    "lower_third": ("swish", 30), "caption_badge": ("tick", 20),
}

THEMES = {
    "cinematic": {
        "label": "Cinematic",
        "about": "A low boom on the cold open, riser + impact on chapter cards, whooshes on transitions, a stamp on ranks.",
        "per_min": 14, "lanes": {"hit": 0.8, "whoosh": 0.6, "riser": 2.5, "swish": 1.2, "tick": 1.5},
        "events": {
            "open": [("id:st_impact_low", 0.9)],
            "chapter:riser": [("id:st_riser_short", 0.55)],
            "chapter:hit": [("id:st_impact_soft", 0.8)],
            "rank_stamp": [("id:st_stamp", 0.85)],
            "transition:whip": [("id:st_whoosh_medium", 0.7), ("id:st_whoosh_short", 0.65)],
            "transition:zoom": [("id:st_whoosh_fast", 0.7)],
            "transition:flash": [("id:st_flash_zap", 0.6)],
            "transition:glitch": [("id:st_glitch_short", 0.6)],
            "transition:fade": [("id:st_whoosh_soft", 0.45)],
            "lower_third": [("id:st_swish_light", 0.5)],
            "caption_badge": [("id:st_pop", 0.35)],
        },
    },
    "minimal": {
        "label": "Minimal",
        "about": "Only the big beats: the cold open, chapter cards and whip transitions. Calm films, documentaries.",
        "per_min": 6, "lanes": {"hit": 1.5, "whoosh": 1.5, "riser": 4.0, "swish": 3.0, "tick": 3.0},
        "events": {
            "open": [("id:st_impact_soft", 0.8)],
            "chapter:hit": [("id:st_impact_soft", 0.7)],
            "transition:whip": [("id:st_whoosh_soft", 0.55)],
            "transition:zoom": [("id:st_whoosh_soft", 0.5)],
        },
    },
    "punchy": {
        "label": "Punchy",
        "about": "Everything, louder and snappier: boom, risers, hard hits, glitches, ticks on caption badges.",
        "per_min": 22, "lanes": {"hit": 0.6, "whoosh": 0.45, "riser": 2.0, "swish": 0.9, "tick": 1.0},
        "events": {
            "open": [("id:st_boom_trailer", 1.0)],
            "chapter:riser": [("id:st_riser_medium", 0.65)],
            "chapter:hit": [("id:st_impact_hard", 0.9)],
            "rank_stamp": [("id:st_stamp", 1.0), ("id:st_impact_hard", 0.85)],
            "transition:whip": [("id:st_whoosh_short", 0.8), ("id:st_whoosh_fast", 0.8)],
            "transition:zoom": [("id:st_whoosh_fast", 0.85)],
            "transition:flash": [("id:st_camera_shutter", 0.7)],
            "transition:glitch": [("id:st_glitch_long", 0.7), ("id:st_glitch_short", 0.7)],
            "transition:fade": [("id:st_whoosh_soft", 0.5)],
            "lower_third": [("id:st_swish_light", 0.6)],
            "caption_badge": [("id:st_tick", 0.5)],
        },
    },
    "silent": {
        "label": "Silent",
        "about": "No automatic sound effects. Scripted cues and scene hits still play.",
        "per_min": 0, "lanes": {}, "events": {},
    },
}
ENERGY_TO_THEME = {"calm": "minimal", "punchy": "cinematic", "chaotic": "punchy"}


def resolve_theme_name(choice, theme_json):
    c = str(choice or "auto").lower()
    if c in THEMES:
        return c
    snd = str((theme_json or {}).get("sound") or "").lower()
    if snd in THEMES:
        return snd
    en = str((theme_json or {}).get("energy") or "").lower()
    return ENERGY_TO_THEME.get(en, "cinematic")


# --------------------------------------------------------------------
# cues from segments.json  ("sfx" field) and from scenes ("export const hits")
# --------------------------------------------------------------------
MAX_CUES_PER_SEGMENT = 6


def _parse_at(v):
    """'start' | 'mid' | 'end' | seconds | '1.5s' | 'word:5' | {'word': 5}  ->  (kind, value) or None."""
    if v is None or v == "":
        return ("start", 0)
    if isinstance(v, dict) and "word" in v:
        try:
            return ("word", int(v["word"]))
        except (TypeError, ValueError):
            return None
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return ("sec", float(v)) if v >= 0 else None
    s = str(v).strip().lower()
    if s in ("start", "begin", "beginning", "in"):
        return ("start", 0)
    if s in ("mid", "middle", "center", "centre"):
        return ("mid", 0)
    if s in ("end", "out", "finish"):
        return ("end", 0)
    m = re.fullmatch(r"word\s*[:=]?\s*(\d+)", s)
    if m:
        return ("word", int(m.group(1)))
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*s?", s)
    if m:
        return ("sec", float(m.group(1)))
    return None


def parse_cues(seg):
    """Returns (cues, problems). cue = {cue, at:(kind,value), vol, id}."""
    raw = seg.get("sfx")
    cues, problems = [], []
    if raw in (None, "", []):
        return cues, problems
    if isinstance(raw, (str, dict)):
        raw = [raw]
    if not isinstance(raw, list):
        return cues, ["'sfx' must be a list of cues"]
    for i, c in enumerate(raw):
        if isinstance(c, str):
            c = {"cue": c}
        if not isinstance(c, dict):
            problems.append(f"sfx #{i + 1} must be a cue name or an object like {{\"cue\": \"door slam\", \"at\": \"start\"}}")
            continue
        text = str(c.get("cue") or c.get("name") or c.get("sound") or "").strip()
        sid = str(c.get("id") or "").strip()
        if not text and not sid:
            problems.append(f"sfx #{i + 1} has no 'cue' text")
            continue
        at = _parse_at(c.get("at"))
        if at is None:
            problems.append(f"sfx #{i + 1} ('{text}'): 'at' must be start, mid, end, seconds (2.5), or word:N; using start")
            at = ("start", 0)
        vol = c.get("vol", c.get("volume", 0.8))
        try:
            vol = float(vol)
        except (TypeError, ValueError):
            problems.append(f"sfx #{i + 1} ('{text}'): 'vol' must be a number from 0 to 1.5; using 0.8")
            vol = 0.8
        if not 0 <= vol <= 1.5:
            problems.append(f"sfx #{i + 1} ('{text}'): 'vol' {vol} is outside 0 to 1.5; clamped")
            vol = max(0.0, min(1.5, vol))
        cues.append({"cue": ("id:" + sid) if sid and not text else text, "at": at, "vol": vol})
    if len(cues) > MAX_CUES_PER_SEGMENT:
        problems.append(f"{len(cues)} cues on one segment is a lot; only the first {MAX_CUES_PER_SEGMENT} are used")
        cues = cues[:MAX_CUES_PER_SEGMENT]
    return cues, problems


def check_cues(seg):
    """Plain-English problems for authoring.validate_script (errors that block nothing: sfx never fails a render)."""
    return parse_cues(seg)[1]


_HIT_RE = re.compile(r"\{[^{}]*\}")


def parse_scene_hits(text):
    """Reads  export const hits = [{at: 1.2, cue: "impact", vol: 0.8}, ...]  from a scene file WITHOUT running it.
    `at` is seconds from the start of the scene (fps independent); `frame` (project fps) is also accepted."""
    m = re.search(r"export\s+const\s+hits\s*(?::[^=]+)?=\s*\[(.*?)\]\s*;?", text, re.S)
    if not m:
        return [], []
    hits, problems = [], []
    for obj in _HIT_RE.findall(m.group(1))[:12]:
        cue = re.search(r"\bcue\s*:\s*(['\"`])(.+?)\1", obj)
        at = re.search(r"\bat\s*:\s*(-?\d+(?:\.\d+)?)", obj)
        fr = re.search(r"\bframe\s*:\s*(-?\d+)", obj)
        vol = re.search(r"\bvol(?:ume)?\s*:\s*(\d+(?:\.\d+)?)", obj)
        if not cue or not (at or fr):
            problems.append("a scene hit needs a cue string and an `at` (seconds): " + " ".join(obj.split())[:70])
            continue
        hits.append({"cue": cue.group(2).strip(), "at": float(at.group(1)) if at else None,
                     "frame": int(fr.group(1)) if fr else None, "vol": float(vol.group(1)) if vol else 0.8})
    return hits, problems


# --------------------------------------------------------------------
# events: what should make a sound, and when (frames in the finished video)
# --------------------------------------------------------------------
def _event(key, event, seg_id, cue, frame, anchor, vol, prio, lane, scripted=False, kind="auto", note=""):
    return {"key": key, "event": event, "segment": seg_id, "cue": cue, "frame": int(frame), "anchor": anchor,
            "vol": float(vol), "prio": prio, "lane": lane, "scripted": scripted, "kind": kind, "note": note}


def plan_events(tl, segs_by_id, scfg, root, log=print):
    """All candidate events for this timeline, unresolved. Returns (events, notes)."""
    fps = tl["fps"]
    st = tl.get("style") or {}
    ov = st.get("overlays") or {}
    tr_on = (st.get("transitions") or {}).get("enabled", True)
    theme = THEMES[scfg["theme_name"]]
    ev = theme["events"]
    events, notes, counters = [], [], {}

    def pick(name):
        """The (cue, vol) for an auto event, rotating through the theme's alternatives."""
        opts = ev.get(name)
        if not opts:
            return None
        i = counters.get(name, 0)
        counters[name] = i + 1
        return opts[i % len(opts)]

    for idx, seg in enumerate(tl["segments"]):
        sid, S, dur = seg["id"], seg["startFrame"], seg["durationFrames"]
        src = segs_by_id.get(sid) or {}

        def auto(name, frame, anchor="peak", suffix=""):
            p = pick(name)
            if not p:
                return
            lane, prio = EVENT_INFO[name]
            events.append(_event(f"{sid}:{name}{suffix}", name, sid, p[0], frame, anchor, p[1], prio, lane))

        if idx == 0:
            auto("open", S + 2)
        if seg.get("chapterStart") and seg.get("chapter") and ov.get("chapter_cards", True):
            if idx > 0:
                auto("chapter:riser", S)
            auto("chapter:hit", S + 6)
        if idx > 0 and tr_on and seg.get("transition") and seg["transition"] != "cut":
            auto("transition:" + seg["transition"], S)
        if seg.get("lowerThird") and ov.get("lower_thirds", True):
            auto("lower_third", S + int(round(fps * 0.6)) + 2)
        if seg.get("caption") and ov.get("caption_badge", True):
            auto("caption_badge", S + 5)
        if seg.get("rank") not in (None, "") and ov.get("rank_stamp", True):
            auto("rank_stamp", S + 1)

        # scripted cues from segments.json
        cues, problems = parse_cues(src)
        for p in problems:
            notes.append(f"{sid}: {p}")
        for n, c in enumerate(cues):
            kind, val = c["at"]
            anchor = "peak"
            if kind == "start":
                frame = S + 1
            elif kind == "mid":
                frame = S + dur // 2
            elif kind == "end":
                frame, anchor = S + dur, "end"
            elif kind == "sec":
                frame = S + int(round(val * fps))
                if frame >= S + dur:
                    notes.append(f"{sid}: cue '{c['cue']}' is placed at {val:g}s but the segment is only {dur / fps:.1f}s long; moved to its end")
                    frame = S + dur - 1
            else:  # word
                words = seg.get("words") or []
                if 0 <= val < len(words):
                    frame = S + int(words[val]["startFrame"])
                else:
                    nwords = len((src.get("narration") or seg.get("text") or "").split()) or 1
                    frame = S + int(dur * min(val, nwords - 1) / nwords)
                    notes.append(f"{sid}: cue '{c['cue']}' is on word {val}; no exact timing for it, so it is placed by position")
            events.append(_event(f"{sid}:cue{n + 1}", "cue", sid, c["cue"], frame, anchor, c["vol"], 100, "cue",
                                 scripted=True, kind="cue"))

        # hits declared by a generated scene
        sc = seg.get("scene") or {}
        if sc.get("type") == "generated":
            rel = (src.get("scene") or {}).get("file") if isinstance(src.get("scene"), dict) else None
            rel = rel or f"scenes/{sid}.tsx"
            p = os.path.abspath(os.path.join(root, rel.replace("\\", "/")))
            if p.startswith(os.path.abspath(root) + os.sep) and os.path.isfile(p):
                try:
                    with open(p, "r", encoding="utf-8", errors="replace") as f:
                        hits, probs = parse_scene_hits(f.read())
                except OSError:
                    hits, probs = [], []
                for pr in probs:
                    notes.append(f"{sid} scene: {pr}")
                for n, h in enumerate(hits):
                    t = h["at"] * fps if h["at"] is not None else h["frame"]
                    f = int(round(t))
                    if not 0 <= f < dur:
                        notes.append(f"{sid} scene: hit '{h['cue']}' is outside the segment; skipped")
                        continue
                    events.append(_event(f"{sid}:hit{n + 1}", "hit", sid, h["cue"], S + f, "peak",
                                         max(0.0, min(1.5, h["vol"])), 90, "scene", scripted=True, kind="hit"))
    return events, notes


def thin_auto_events(events, scfg, fps):
    """Rationing: same-lane events keep a minimum gap, and automatic ones obey the theme's per-minute cap
    (highest priority wins). Scripted cues and scene hits are never dropped. Returns (kept, dropped)."""
    theme = THEMES[scfg["theme_name"]]
    lanes = theme["lanes"]
    cap = theme["per_min"]
    kept, dropped = [], []
    scripted = [e for e in events if e["scripted"]]
    auto = sorted([e for e in events if not e["scripted"]], key=lambda e: (-e["prio"], e["frame"]))
    accepted = []
    for e in auto:
        gap = int(lanes.get(e["lane"], 0.5) * fps)
        if any(a["lane"] == e["lane"] and abs(a["frame"] - e["frame"]) < gap for a in accepted):
            dropped.append((e, "too close to a similar sound"))
            continue
        window = int(30 * fps)
        if cap and sum(1 for a in accepted if abs(a["frame"] - e["frame"]) <= window) >= cap:
            dropped.append((e, "too many sound effects in this minute (theme limit)"))
            continue
        accepted.append(e)
    kept = sorted(accepted + scripted, key=lambda e: (e["frame"], -e["prio"]))
    return kept, dropped


# --------------------------------------------------------------------
# resolving: event -> a concrete sound
# --------------------------------------------------------------------
def load_picks(root):
    p = _read_json(os.path.join(root, PICKS_FILE), {})
    if not isinstance(p, dict):
        p = {}
    for k in ("pins", "volume", "range"):
        if not isinstance(p.get(k), dict):
            p[k] = {}
    if not isinstance(p.get("mute"), list):
        p["mute"] = []
    return p


def save_picks(root, picks):
    _write_json(os.path.join(root, PICKS_FILE), picks)


class Resolver:
    def __init__(self, base, lib, scfg, picks, log=print, key=None, provider=None):
        self.base, self.lib, self.scfg, self.picks, self.log = base, lib, scfg, picks, log
        self.key = load_key(base) if key is None else key
        self.local = LocalProvider(lib)
        self.online = provider
        self.fetched = 0
        self.online_notes = []
        self._memo = {}
        mode = scfg["online"]
        self.mode = mode
        if mode != "off" and not self.key:
            self.mode = "off"
            self.online_notes.append("Freesound is off: no FREESOUND_API_KEY in keys.env (the built-in library is used).")
        elif self.mode != "off" and self.online is None:
            self.online = FreesoundProvider(self.key, lib.root, log=log)

    def _pinned(self, key, event, cue):
        pins = self.picks["pins"]
        for k in (key, event, str(cue).lower()):
            sid = pins.get(k)
            if sid:
                e = self.lib.get(sid)
                if e and self.lib.usable(e):
                    return e
        return None

    def resolve(self, ev):
        """Returns (entry | None, note)."""
        cue = ev["cue"]
        e = self._pinned(ev["key"], ev["event"], cue)
        if e:
            return e, "your pick"
        if cue.startswith("id:"):
            e = self.lib.get(cue[3:])
            return (e, "") if e and self.lib.usable(e) else (None, f"sound '{cue[3:]}' is not in the library")
        memo = self._memo.get(cue.lower())
        if memo:
            return memo
        res = self._search(cue, ev)
        self._memo[cue.lower()] = res
        return res

    def _local_best(self, cue):
        r = self.lib.search(cue, 1)
        return r[0] if r else None

    def _search(self, cue, ev):
        local = self._local_best(cue)
        strong = bool(local and local[1] >= 0.99)
        weak_ok = bool(local and local[1] >= 0.5)
        want_online = (self.mode == "prefer" and ev["scripted"]) or (self.mode == "auto" and ev["scripted"] and not strong)
        if want_online and self.online and not getattr(self.online, "dead", "") and \
                self.fetched < int(self.scfg["max_online_per_run"]):
            try:
                cands = self.online.search(cue, max_dur=self.scfg["max_seconds"], limit=5)
                if cands:
                    entry = self.online.fetch(cands[0], self.lib, max_len=self.scfg["max_seconds"])
                    self.fetched += 1
                    return entry, "Freesound"
                self.online_notes.append(f"Freesound had no CC0/CC-BY sound for '{cue}'.")
            except ProviderError as e:
                self.online_notes.append(f"Freesound problem for '{cue}': {e}")
            except RuntimeError as e:
                self.online_notes.append(f"Could not import a Freesound sound for '{cue}': {e}")
        if local and (strong or weak_ok):
            return local[2], ("" if strong else "closest match in the library")
        if local:
            return local[2], "weak match: swap it in the SFX tab"
        return None, "no sound matches this cue (add a Freesound key, or word it like: whoosh, impact, riser, tick, glitch ...)"


# --------------------------------------------------------------------
# placing sounds on the timeline
# --------------------------------------------------------------------
def place(ev, entry, fps, total, volume, scfg, picks):
    """Concrete cue dict for the timeline, or (None, why)."""
    dur_f = max(1, int(round(entry["duration"] * fps)))
    if ev["anchor"] == "peak":
        start = ev["frame"] - int(round(entry["peak_s"] * fps))
    elif ev["anchor"] == "end":
        start = ev["frame"] - dur_f
    else:
        start = ev["frame"]
    trim = 0
    if start < 0:
        trim = -start
        start = 0
        if trim > 0.4 * dur_f:
            return None, "would start before the video does (most of it would be cut off)"
    length = dur_f - trim
    fade = 0
    if start + length > total:
        length = total - start
        fade = min(length, 4)
    if length < 2:
        return None, "falls outside the video"
    return {"id": ev["key"], "event": ev["event"], "segment": ev["segment"], "sound": entry["id"],
            "file": f"{PUBLIC_SUB}/{entry['id']}.wav", "startFrame": int(start), "trimFrames": int(trim),
            "durationFrames": int(length), "volume": round(max(0.0, min(1.0, volume)), 3), "fadeOutFrames": int(fade),
            "label": entry["name"]}, ""


def _link(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


# --------------------------------------------------------------------
# music: ducking envelope + the "open" bed
# --------------------------------------------------------------------
def voice_activity(pub, tl, floor_db=-42.0):
    """Per-frame booleans: is anybody speaking? Read from the staged voice files (frame-exact, one per segment)."""
    fps, total = tl["fps"], tl["totalFrames"]
    act = [False] * total
    for seg in tl["segments"]:
        p = os.path.join(pub, *seg["audio"].split("/"))
        if not os.path.isfile(p):
            continue
        try:
            rate = 8000
            pcm = decode_pcm(p, rate)
        except RuntimeError:
            continue
        step = rate / fps
        for f in range(seg["durationFrames"]):
            a, b = int(f * step), int((f + 1) * step)
            chunk = pcm[a:b]
            if not chunk:
                continue
            ms = sum(v * v for v in chunk) / len(chunk) / (32768.0 ** 2)
            if ms > 0 and 10 * math.log10(ms) > floor_db:
                g = seg["startFrame"] + f
                if g < total:
                    act[g] = True
    return act


def duck_envelope(active, fps, open_gain):
    """Keyframes [[frame, gain], ...] for the music: low under speech, 1.0 where it is quiet."""
    n = len(active)
    if not n:
        return [[0, 1.0]]
    low = 1.0 / open_gain
    # bridge short pauses so the music does not pump between words
    gap = int(0.35 * fps)
    a = list(active)
    i = 0
    while i < n:
        if not a[i]:
            j = i
            while j < n and not a[j]:
                j += 1
            if 0 < i and j < n and (j - i) <= gap:
                for k in range(i, j):
                    a[k] = True
            i = j
        else:
            i += 1
    look = int(0.12 * fps)
    c_down = 1 - math.exp(-1.0 / max(1.0, fps * 0.06))
    c_up = 1 - math.exp(-1.0 / max(1.0, fps * 0.35))
    g = 1.0
    gains = []
    ahead = 0
    # sliding "any speech in the next `look` frames"
    prefix = [0]
    for v in a:
        prefix.append(prefix[-1] + (1 if v else 0))
    for f in range(n):
        hi = min(n, f + look + 1)
        target = low if prefix[hi] - prefix[f] > 0 else 1.0
        g += (target - g) * (c_down if target < g else c_up)
        gains.append(g)
    keys = [[0, round(gains[0], 3)]]
    last_f, last_g = 0, gains[0]
    for f in range(1, n):
        if abs(gains[f] - last_g) >= 0.02 or f == n - 1:
            if f - 1 > last_f and abs(gains[f - 1] - last_g) < 0.02:
                keys.append([f - 1, round(last_g, 3)])
            keys.append([f, round(gains[f], 3)])
            last_f, last_g = f, gains[f]
    return keys


def apply_music(pub, tl, scfg, log=print):
    """Adds music.envelope to the timeline and re-bakes the bed at the 'open' level (so the envelope only ever lowers it)."""
    m = tl.get("music")
    if not m:
        return None
    if not scfg["music_duck"] or scfg["music_open_gain"] <= 1.0001:
        m["envelope"] = None
        return {"ducked": False}
    bed = os.path.join(pub, *m["file"].split("/"))
    if not os.path.isfile(bed):
        return None
    act = voice_activity(pub, tl)
    env = duck_envelope(act, tl["fps"], scfg["music_open_gain"])
    tmp = bed + ".open.wav"
    try:
        _ff([_ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", bed, "-af",
             f"volume={scfg['music_open_gain']:.3f},alimiter=limit=0.97", "-c:a", "pcm_s16le", tmp])
    except RuntimeError as e:
        log(f"[!] music ducking skipped: {e}")
        m["envelope"] = None
        if os.path.exists(tmp):
            os.remove(tmp)
        return None
    if os.path.exists(bed):
        os.remove(bed)                      # it is a hard link to the project's own bed: never edit that in place
    os.replace(tmp, bed)
    m["envelope"] = env
    voiced = sum(1 for v in act if v) / max(1, len(act))
    return {"ducked": True, "voice_share": round(voiced, 3), "keyframes": len(env)}


# --------------------------------------------------------------------
# the orchestrator
# --------------------------------------------------------------------
def apply(root, base, tl, segs_by_id, cfg, theme=None, log=print):
    """Plans, resolves, stages and records every sound effect for this timeline (modifies `tl`). Never raises for
    ordinary problems: a cue that cannot be resolved is skipped and listed in sfx_plan.json."""
    scfg = settings(cfg, theme)
    pub = os.path.join(root, "remotion_public")
    tl["sfx"] = []
    for s in tl["segments"]:
        s["sfx"] = []
    report = {"enabled": scfg["enabled"], "theme": scfg["theme_name"], "cues": 0, "skipped": [], "notes": [],
              "online": "off", "music": None}
    if not scfg["enabled"]:
        _write_plan(root, tl, scfg, [], [], report)
        merge_credits(root, [])
        return report
    try:
        lib = ensure_library(base)
    except RuntimeError as e:
        report["notes"].append(str(e))
        _write_plan(root, tl, scfg, [], [], report)
        return report
    picks = load_picks(root)
    events, notes = plan_events(tl, segs_by_id, scfg, root, log)
    report["notes"] += notes
    events, dropped = thin_auto_events(events, scfg, tl["fps"])
    resolver = Resolver(base, lib, scfg, picks, log)
    report["online"] = resolver.mode
    rows, cues = [], []
    master = scfg["volume"] * scfg["bus"]
    for ev in events:
        muted = ev["key"] in picks["mute"]
        entry, how = resolver.resolve(ev)
        row = {"key": ev["key"], "event": ev["event"], "kind": ev["kind"], "segment": ev["segment"], "cue": ev["cue"],
               "frame": ev["frame"], "seconds": round(ev["frame"] / tl["fps"], 2), "muted": muted, "note": how,
               "sound": None, "volume": None, "problem": ""}
        if not entry:
            row["problem"] = how
            rows.append(row)
            report["skipped"].append(f"{ev['key']}: {how}")
            continue
        full = entry
        rng = picks["range"].get(ev["key"])
        try:
            if isinstance(rng, dict):                                   # your own start / end from the Sound tab
                entry = lib.range_of(entry, rng.get("start"), rng.get("end")) or entry
            elif entry.get("source") == "freesound" and float(entry["duration"]) > AUTO_MAX_S:
                entry = lib.range_of(entry, 0.0, AUTO_MAX_S) or entry   # long source, no pick: the first seconds, as before
        except Exception as ex:                                         # a failed cut must not stop the plan
            report["notes"].append(f"{ev['key']}: could not use the chosen range ({ex}); using the whole sound")
        mult = picks["volume"].get(ev["key"])
        base_vol = _num(mult, ev["vol"]) if mult is not None else ev["vol"]
        placed, why = place(ev, entry, tl["fps"], tl["totalFrames"], base_vol * master, scfg, picks)
        row["sound"] = {"id": entry["id"], "name": entry["name"], "source": entry.get("source", ""),
                        "license": entry.get("license", ""), "author": entry.get("author", ""),
                        "url": entry.get("url", ""), "duration": entry["duration"],
                        "base": full["id"], "full_duration": full["duration"], "range": rng if isinstance(rng, dict) else None}
        row["volume"] = round(base_vol, 3)
        if not placed:
            row["problem"] = why
            report["skipped"].append(f"{ev['key']}: {why}")
            rows.append(row)
            continue
        if muted:
            rows.append(row)
            continue
        cues.append(placed)
        rows.append(row)
    for ev, why in dropped:
        rows.append({"key": ev["key"], "event": ev["event"], "kind": ev["kind"], "segment": ev["segment"],
                     "cue": ev["cue"], "frame": ev["frame"], "seconds": round(ev["frame"] / tl["fps"], 2),
                     "muted": False, "note": "", "sound": None, "volume": None, "problem": "dropped: " + why})
    rows.sort(key=lambda r: (r["frame"], r["key"]))
    cues.sort(key=lambda c: (c["startFrame"], c["id"]))
    # stage the sound files next to the clips. A sound that starts before the video does (a riser leading into the
    # first beat) is pre-trimmed here, so Remotion never needs a trim option.
    used = {}
    for c in cues:
        e = lib.get(c["sound"])
        if c["trimFrames"] > 0:
            name = f"{c['sound']}_t{c['trimFrames']}"
            dst = os.path.join(pub, PUBLIC_SUB, name + ".wav")
            if name not in used:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                try:
                    _ff([_ffmpeg(), "-y", "-v", "error", "-nostdin", "-ss", f"{c['trimFrames'] / tl['fps']:.4f}", "-i",
                         lib.path(e), "-c:a", "pcm_s16le", dst])
                except RuntimeError as ex:
                    report["skipped"].append(f"{c['id']}: could not trim the sound ({ex})")
                    c["durationFrames"] = 0
                used[name] = True
            c["file"] = f"{PUBLIC_SUB}/{name}.wav"
        else:
            dst = os.path.join(pub, PUBLIC_SUB, c["sound"] + ".wav")
            if c["sound"] not in used:
                _link(lib.path(e), dst)
                used[c["sound"]] = True
    cues = [c for c in cues if c["durationFrames"] > 0]
    tl["sfx"] = cues
    for c in cues:
        for s in tl["segments"]:
            if s["id"] == c["segment"]:
                s["sfx"].append(c["id"])
    report["cues"] = len(cues)
    report["online_notes"] = resolver.online_notes
    report["fetched"] = resolver.fetched
    report["music"] = apply_music(pub, tl, scfg, log)
    credit_ids = [c["sound"] for c in cues]
    merge_credits(root, lib.used_credit_rows(credit_ids))
    _write_plan(root, tl, scfg, rows, lib.used_credit_rows(credit_ids), report)
    return report


def _write_plan(root, tl, scfg, rows, credits, report):
    _write_json(os.path.join(root, PLAN_FILE), {
        "version": 1, "fps": tl["fps"], "totalFrames": tl["totalFrames"], "theme": scfg["theme_name"],
        "theme_label": THEMES[scfg["theme_name"]]["label"], "enabled": scfg["enabled"], "online": report.get("online"),
        "bus": scfg["bus"], "volume": scfg["volume"], "rows": rows,
        "credits": [{"id": e["id"], "name": e["name"], "author": e.get("author", ""), "url": e.get("url", ""),
                     "license": e.get("license", "")} for e in credits],
        "notes": report.get("notes", []) + report.get("online_notes", []), "generated": time.strftime("%Y-%m-%d %H:%M:%S")})


def validate(tl, pub):
    """Plain problems for timeline.validate_timeline."""
    problems = []
    total = tl["totalFrames"]
    for c in tl.get("sfx") or []:
        p = os.path.join(pub, *c["file"].split("/"))
        if not os.path.isfile(p):
            problems.append(f"sfx {c['id']}: sound file is missing ({c['file']})")
        if c["startFrame"] < 0 or c["startFrame"] >= total or c["startFrame"] + c["durationFrames"] > total:
            problems.append(f"sfx {c['id']}: placed outside the video")
        if not 0 <= c["volume"] <= 1:
            problems.append(f"sfx {c['id']}: volume {c['volume']} is not between 0 and 1")
    m = tl.get("music") or {}
    env = m.get("envelope")
    if env:
        if any(not (0 <= g <= 1.0001) for _f, g in env):
            problems.append("music ducking envelope has a gain outside 0 to 1")
        fr = [f for f, _g in env]
        if any(b <= a for a, b in zip(fr, fr[1:])):
            problems.append("music ducking envelope frames are not strictly increasing")
    return problems


# --------------------------------------------------------------------
# credits.txt
# --------------------------------------------------------------------
LICENSE_TEXT = {"cc0": "CC0 (public domain, no credit required)", "cc-by": "CC BY (credit required)"}


def credits_block(rows):
    by = [e for e in rows if e.get("license") == "cc-by"]
    zero = [e for e in rows if e.get("license") == "cc0"]
    if not by and not zero:
        return ""
    L = [CREDIT_BEGIN]
    if by:
        L.append("Sound effects licensed CC BY (put these credits in the video description):")
        for e in by:
            L.append(f'  "{e["name"]}" by {e.get("author") or "unknown"} - {e.get("url") or "freesound.org"} - Creative Commons Attribution (CC BY)')
    if zero:
        L.append("Sound effects from Freesound under CC0 (no credit required, listed for your records):")
        for e in zero:
            L.append(f'  "{e["name"]}" by {e.get("author") or "unknown"} - {e.get("url") or "freesound.org"}')
    L.append(CREDIT_END)
    return "\n".join(L) + "\n"


def split_credits(text):
    """(text without the SFX block, the block or '')."""
    m = re.search(re.escape(CREDIT_BEGIN) + r".*?" + re.escape(CREDIT_END) + r"\n?", text, re.S)
    if not m:
        return text, ""
    return text[:m.start()] + text[m.end():], m.group(0)


def merge_credits(root, rows):
    path = os.path.join(root, CREDITS_FILE)
    old = ""
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                old = f.read()
        except OSError:
            old = ""
    rest, _ = split_credits(old)
    block = credits_block(rows)
    if not block and not old:
        return
    new = rest.rstrip("\n")
    if block:
        new = (new + "\n\n" if new else "") + block
    elif new:
        new += "\n"
    if new != old:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)


# --------------------------------------------------------------------
# the SFX track for Premiere / VideoPad exports (one mixed wav, pure python)
# --------------------------------------------------------------------
def _read_wav_mono(path):
    with wave.open(path, "rb") as w:
        n, ch, width = w.getnframes(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(n)
    if width != 2:
        raise RuntimeError(f"{path}: expected 16-bit audio")
    a = array.array("h")
    a.frombytes(raw)
    if sys.byteorder == "big":
        a.byteswap()
    return a if ch == 1 else a[::ch]


def export_bed(root, base, total_frames, fps, cfg, log=print):
    """Mixes sfx_plan.json's cues into <project>/sfx_bed.wav (stereo, 48 kHz, as long as the video).
    Returns the path, or None (with a plain reason printed) when there is nothing to add or the plan is stale."""
    scfg = settings(cfg)
    if not (scfg["enabled"] and scfg["in_exports"]):
        return None
    tl_path = os.path.join(root, "timeline.json")
    plan = _read_json(os.path.join(root, PLAN_FILE), None)
    tl = _read_json(tl_path, None)
    if not plan or not tl or not tl.get("sfx"):
        return None
    if plan.get("totalFrames") != total_frames or plan.get("fps") != fps or tl.get("totalFrames") != total_frames:
        log("[i] SFX track not added: the sound-effects plan is out of date. Run 'Build timeline.json' first, then export again.")
        return None
    lib = Library(library_dir(base))
    sig = hashlib.sha1(json.dumps(tl["sfx"], sort_keys=True).encode()).hexdigest()[:12] + f"_{total_frames}_{fps}"
    out = os.path.join(root, "sfx_bed.wav")
    sigf = out + ".sig"
    if os.path.isfile(out) and os.path.isfile(sigf) and open(sigf).read() == sig:
        return os.path.abspath(out)
    n_total = int(round(total_frames / fps * SR))
    mix = array.array("i", bytes(4 * n_total))
    cache = {}
    for c in tl["sfx"]:
        e = lib.get(c["sound"])
        if not e or not lib.usable(e):
            continue
        if c["sound"] not in cache:
            cache[c["sound"]] = _read_wav_mono(lib.path(e))
        data = cache[c["sound"]]
        s0 = int(round(c["trimFrames"] / fps * SR))
        cnt = int(round(c["durationFrames"] / fps * SR))
        seg = data[s0:s0 + cnt]
        pos = int(round(c["startFrame"] / fps * SR))
        vol = c["volume"]
        fade_n = int(round(c.get("fadeOutFrames", 0) / fps * SR))
        for i, v in enumerate(seg):
            if pos + i >= n_total:
                break
            g = vol
            if fade_n and i >= len(seg) - fade_n:
                g *= (len(seg) - i) / fade_n
            mix[pos + i] += int(v * g)
    mono = array.array("h", (max(-32768, min(32767, v)) for v in mix))
    if sys.byteorder == "big":
        mono.byteswap()
    tmp = out + ".mono.wav"
    with wave.open(tmp, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(mono.tobytes())
    try:
        _ff([_ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", tmp, "-ac", "2", "-c:a", "pcm_s16le", out])
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    with open(sigf, "w") as f:
        f.write(sig)
    log(f"[+] SFX track for the export: {len(tl['sfx'])} cue(s) -> {os.path.basename(out)}")
    return os.path.abspath(out)


# --------------------------------------------------------------------
# final loudness of the rendered video
# --------------------------------------------------------------------
def measure_lufs(path):
    """Integrated loudness (LUFS) and loudnorm's measurements as a dict, or None when ffmpeg cannot tell."""
    r = subprocess.run([_ffmpeg(), "-hide_banner", "-nostats", "-nostdin", "-i", path, "-vn", "-af",
                        "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr, re.S)
    if not m:
        return None
    try:
        d = json.loads(m.group(0))
        return {k: float(v) for k, v in d.items() if k in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset")}
    except (ValueError, TypeError):
        return None


def master_audio(path, target_lufs, log=print):
    """Two-pass linear loudnorm on the audio of a finished mp4 (picture is copied untouched). Returns (before, after)."""
    before = measure_lufs(path)
    if not before:
        log("[i] Loudness check skipped (ffmpeg could not measure the audio).")
        return None
    tmp = path + ".master.mp4"
    flt = (f"loudnorm=I={target_lufs:g}:TP=-1.5:LRA=11:measured_I={before['input_i']}:measured_TP={before['input_tp']}:"
           f"measured_LRA={before['input_lra']}:measured_thresh={before['input_thresh']}:offset={before['target_offset']}:linear=true")
    try:
        _ff([_ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", path, "-map", "0:v", "-map", "0:a", "-c:v", "copy",
             "-af", flt, "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), tmp])
    except RuntimeError as e:
        log(f"[!] Loudness pass failed, the video is left as rendered: {e}")
        if os.path.exists(tmp):
            os.remove(tmp)
        return None
    os.replace(tmp, path)
    after = measure_lufs(path)
    return before["input_i"], (after["input_i"] if after else target_lufs)


# --------------------------------------------------------------------
# project-level entry points
# --------------------------------------------------------------------
def load_theme_json(root):
    t = _read_json(os.path.join(root, "theme.json"), {})
    return t if isinstance(t, dict) else {}


def rebuild_from_disk(root, base, cfg, segments, log=print):
    """The `sfx` step: re-plan everything from timeline.json + segments.json + theme.json (no rebuild of clips).
    segments: list of segment dicts. Returns the report (and rewrites timeline.json)."""
    tl_path = os.path.join(root, "timeline.json")
    tl = _read_json(tl_path, None)
    if not tl or "segments" not in tl:
        raise RuntimeError("There is no timeline.json yet. Run 'Build timeline.json' first.")
    pub = os.path.join(root, "remotion_public")
    if not os.path.isdir(pub):
        raise RuntimeError("remotion_public/ is missing. Run 'Build timeline.json' again.")
    # the music bed was re-baked at the 'open' level last time: re-link the original so ducking is not applied twice
    m = tl.get("music")
    if m:
        bed_src = os.path.join(root, *str(m.get("source") or "").replace("\\", "/").split("/")) if m.get("source") else None
        if bed_src and os.path.isfile(bed_src):
            _link(bed_src, os.path.join(pub, *m["file"].split("/")))
    old = tl.get("sfx") or []
    for c in old:                      # stale sound files from a previous plan
        p = os.path.join(pub, *c["file"].split("/"))
        if os.path.isfile(p):
            os.remove(p)
    by = {s.get("id"): s for s in segments}
    theme = load_theme_json(root)
    report = apply(root, base, tl, by, cfg, theme, log)
    _write_json(tl_path, tl)
    return report


def summary_lines(report):
    L = []
    if not report.get("enabled"):
        return ["Sound effects are off (config.json sfx.enabled)."]
    L.append(f"Sound effects: theme '{report['theme']}', {report['cues']} cue(s), Freesound: {report.get('online', 'off')}"
             + (f", {report.get('fetched', 0)} fetched" if report.get("fetched") else ""))
    m = report.get("music")
    if m and m.get("ducked"):
        L.append(f"Music: ducks under the voice (speech in {m['voice_share'] * 100:.0f}% of the video)")
    for n in report.get("online_notes", []):
        L.append("  [i] " + n)
    for n in report.get("notes", [])[:12]:
        L.append("  [!] " + n)
    for n in report.get("skipped", [])[:12]:
        L.append("  [skipped] " + n)
    return L


# --------------------------------------------------------------------
# small CLI for poking at the library:  python sfx.py list | search "door slam" [--online]
# --------------------------------------------------------------------
def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    here = os.path.dirname(os.path.abspath(__file__))
    base = here if os.path.isdir(library_dir(here)) else os.path.dirname(here)
    if os.path.isdir(os.path.join(os.path.dirname(os.path.dirname(here)), LIB_DIRNAME)):
        base = os.path.dirname(os.path.dirname(here))
    if not argv or argv[0] not in ("list", "search"):
        print("usage: python sfx.py list | search \"door slam\" [--online]")
        return 1
    lib = ensure_library(base)
    if argv[0] == "list":
        for e in lib.entries:
            print(f"{e['id']:<26} {e['duration']:5.2f}s  {e['license']:<5} {e['source']:<9} {e['name']}")
        print(f"{len(lib.entries)} sounds")
        return 0
    q = " ".join(a for a in argv[1:] if not a.startswith("--"))
    for s, c, e in lib.search(q, 8):
        print(f"{s:6.2f}  {e['id']:<26} {e['name']}")
    if "--online" in argv:
        key = load_key(base)
        if not key:
            print("No FREESOUND_API_KEY in keys.env.")
            return 1
        for c in FreesoundProvider(key, lib.root).search(q, limit=8):
            print(f"[freesound] {c['license']:<5} {c['duration']:5.1f}s  {c['name']}  ({c['author']})  {c['url']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
