#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Recap Studio — local web UI.

Run this file (or double-click START_UI.bat) and it opens a browser tab
that drives the whole video pipeline. Standard library only — no new deps.
"""
import glob
import json
import mimetypes
import os
import atexit
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import uuid
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BASE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(BASE, "_template")
PROJECTS = os.path.join(BASE, "Projects")
WEB = os.path.join(BASE, "web")
ENGINE_SRC = os.path.join(TEMPLATE, "recap.py")
PROMPT_AUTHORING = "PASTE_THIS_TO_CLAUDE_scene_authoring.txt"
LAB_DIR = os.path.join(BASE, "_voicelab")      # scratch folder for the Voice Lab (no project needed)
LAB_ENGINES = ("edge", "kokoro", "chatterbox", "pocket", "elevenlabs", "minimax")
LAB_KEYS = ("edge_", "kokoro_", "chatterbox_", "pocket_", "elevenlabs_", "minimax_", "seg_speed", "tts_normalize")
VOICES_DIR = os.path.join(BASE, "voices")        # reference clips for voice cloning (Chatterbox / Pocket TTS)
VOICE_EXTS = (".wav", ".mp3", ".flac", ".m4a", ".ogg")
PY = sys.executable

VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts", ".mts",
              ".m2ts", ".wmv", ".flv", ".mpg", ".mpeg")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff")
MUSIC_EXTS = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac")

MODULES = [
    ("movie_recap", "Movie recap"),
    ("show_recap", "Show recap"),
    ("nba_minidoc", "NBA mini-doc"),
    ("nba_story", "NBA story"),
    ("real_story", "Real story"),
    ("ranking", "Ranking / top-N"),
    ("comic_recap", "Comic / manga recap"),
]
RECAP_MODULES = ("movie_recap", "show_recap", "comic_recap")
COMIC_EXTS = (".cbz", ".cbr", ".cb7", ".zip", ".rar", ".7z", ".pdf", ".epub")
DEFAULT_TARGETS = {"movie_recap": "10:00", "show_recap": "10:00", "nba_minidoc": "8:00",
                   "nba_story": "3:00", "real_story": "6:00", "ranking": "6:00", "comic_recap": "8:00"}

ENGINES = [
    ("edge", "Edge-TTS (free, unlimited)"),
    ("kokoro", "Kokoro (free, local, offline)"),
    ("chatterbox", "Chatterbox (free, local, voice cloning, emotion + [laugh] tags)"),
    ("pocket", "Pocket TTS (free, local, CPU-friendly, voice cloning)"),
    ("elevenlabs", "ElevenLabs (multi-key, premade voices)"),
    ("minimax", "MiniMax (multi-key, speech-2.6-hd)"),
]
EDGE_VOICES = [
    ("en-US-ChristopherNeural", "Christopher (classic recap narrator)"),
    ("en-US-GuyNeural", "Guy (natural / documentary)"),
    ("en-US-EricNeural", "Eric (deep / serious)"),
    ("en-US-JennyNeural", "Jenny (clear female narrator)"),
]
KOKORO_VOICES = [   # every English voice in the Kokoro v1.0 model (same list as the hexgrad demo space)
    ("af_heart", "Heart - US female, warm (default of the demo)"), ("af_bella", "Bella - US female, expressive"),
    ("af_nicole", "Nicole - US female, soft"), ("af_sarah", "Sarah - US female, clear"),
    ("af_aoede", "Aoede - US female"), ("af_kore", "Kore - US female"), ("af_alloy", "Alloy - US female"),
    ("af_nova", "Nova - US female"), ("af_sky", "Sky - US female"), ("af_jessica", "Jessica - US female"),
    ("af_river", "River - US female"),
    ("am_michael", "Michael - US male, narrator"), ("am_fenrir", "Fenrir - US male, deep"),
    ("am_puck", "Puck - US male, lively"), ("am_adam", "Adam - US male"), ("am_echo", "Echo - US male"),
    ("am_eric", "Eric - US male"), ("am_liam", "Liam - US male"), ("am_onyx", "Onyx - US male"),
    ("am_santa", "Santa - US male"),
    ("bf_emma", "Emma - UK female"), ("bf_isabella", "Isabella - UK female"), ("bf_alice", "Alice - UK female"),
    ("bf_lily", "Lily - UK female"),
    ("bm_george", "George - UK male, narrator"), ("bm_fable", "Fable - UK male, storyteller"),
    ("bm_lewis", "Lewis - UK male, calm"), ("bm_daniel", "Daniel - UK male"),
]
ENGINES_FILE = os.path.join(BASE, "models", "engines.json")   # written by SETUP.bat


def installed_engines():
    try:
        with open(ENGINES_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


CHATTERBOX_VARIANTS = [
    ("nano", "Nano 110M - lightest, CPU-friendly, English, [laugh] tags"),
    ("turbo", "Turbo 350M - English, [laugh] [sigh] tags, fastest"),
    ("english", "Original 500M - English, exaggeration + pacing controls"),
    ("multilingual", "Multilingual 500M - 23 languages"),
]
CHATTERBOX_LANGS = [
    ("ar", "Arabic"), ("da", "Danish"), ("de", "German"), ("el", "Greek"), ("en", "English"), ("es", "Spanish"),
    ("fi", "Finnish"), ("fr", "French"), ("he", "Hebrew"), ("hi", "Hindi"), ("it", "Italian"), ("ja", "Japanese"),
    ("ko", "Korean"), ("ms", "Malay"), ("nl", "Dutch"), ("no", "Norwegian"), ("pl", "Polish"), ("pt", "Portuguese"),
    ("ru", "Russian"), ("sv", "Swedish"), ("sw", "Swahili"), ("tr", "Turkish"), ("zh", "Chinese"),
]
CHATTERBOX_TAGS = ["laugh", "chuckle", "cough", "sigh", "gasp", "groan", "yawn", "sniff", "clearing_throat"]
POCKET_VOICES = [
    ("alba", "Alba"), ("marius", "Marius"), ("javert", "Javert"), ("jean", "Jean"),
    ("fantine", "Fantine"), ("cosette", "Cosette"), ("eponine", "Eponine"), ("azelma", "Azelma"),
]
MINIMAX_VOICES = [
    ("male-qn-qingse", "Male Qingse (calm & clear narrator)"),
    ("presenter_male", "Presenter Male (broadcast voice)"),
    ("Wise_Woman", "Wise Woman (mature narrative)"),
    ("audiobook_male_1", "Audiobook Male (deep storyteller)"),
]

DEFAULT_PROJECT = {
    "module": "movie_recap", "topic": "", "style": "retell", "target_length": "",
    "platform": "youtube", "tts_mode": "plain", "voice_card": "",
    "fact_check": "off", "music": False, "captions": True, "reading": "ltr",
}
DEFAULT_CONFIG = {
    "fps": 24, "width": 1920, "height": 1080, "sample_rate": 48000,
    "fill": "pad", "keep_audio_volume": 0.30, "music_volume": 0.12,
    "tts": {
        "engine": "", "edge_voice": "en-US-ChristopherNeural", "edge_rate": "+0%",
        "elevenlabs_voice_id": "", "elevenlabs_model": "eleven_v3",
        "elevenlabs_stability": 0.5, "minimax_voice": "male-qn-qingse",
        "kokoro_voice": "am_michael", "kokoro_speed": 1.0, "kokoro_voice2": "", "kokoro_mix": 0,
        "kokoro_sentence_pause": 0.25, "kokoro_clause_pause": 0.1,
        "chatterbox_variant": "turbo", "chatterbox_voice": "", "chatterbox_language": "en",
        "chatterbox_exaggeration": 0.5, "chatterbox_cfg_weight": 0.5, "chatterbox_temperature": 0.8,
        "chatterbox_seed": 0, "chatterbox_speed": 1.0, "chatterbox_device": "auto",
        "chatterbox_sentence_pause": 0.25,
        "pocket_voice": "alba", "pocket_temperature": 0.7, "pocket_lsd_steps": 1,
        "pocket_eos_threshold": -4.0, "pocket_speed": 1.0, "pocket_sentence_pause": 0.25,
        "tts_normalize": True,
    },
    "tiktok": {"width": 1080, "height": 1920, "fps": 30},
    "subtitles": {"max_chars_per_line": 42, "max_lines": 2},
}

FOLDERS = ["footage", "images", "music", "sheets", "subs", "comic_review", "audio", "audio_preview",
           "clips", "gfx", "audio_trim"]

JOBS = {}
JOBS_LOCK = threading.Lock()
ACTIVE = {}          # project name -> job id (one active job per project)
ACTIVE_LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def has_module(name):
    try:
        __import__(name)
        return True
    except Exception:
        return False


def load_keys():
    """Count API keys in keys.env without ever returning the values."""
    out = {"ELEVENLABS_API_KEY": 0, "MINIMAX_API_KEY": 0, "HF_TOKEN": 0, "FREESOUND_API_KEY": 0}
    paths = [os.path.join(BASE, "keys.env"),
             os.path.join(os.path.dirname(BASE), "keys.env"),
             os.path.join(os.path.dirname(os.path.dirname(BASE)), "keys.env")]
    for p in paths:
        if not os.path.isfile(p):
            continue
        try:
            for line in open(p, "r", encoding="utf-8"):
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k = line.split("=", 1)[0].strip()
                if k in out:
                    v = line.split("=", 1)[1].strip().strip("\"'")
                    out[k] = len([x for x in v.replace(" ", ",").split(",") if x.strip()])
        except Exception:
            pass
    return out


def get_first_key(name):
    paths = [os.path.join(BASE, "keys.env"),
             os.path.join(os.path.dirname(BASE), "keys.env"),
             os.path.join(os.path.dirname(os.path.dirname(BASE)), "keys.env")]
    for p in paths:
        if not os.path.isfile(p):
            continue
        try:
            for line in open(p, "r", encoding="utf-8"):
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == name:
                    vals = [x.strip() for x in v.strip().strip("\"'").replace(" ", ",").split(",") if x.strip()]
                    if vals:
                        return vals[0]
        except Exception:
            pass
    return None


KEY_NAMES = ("ELEVENLABS_API_KEY", "MINIMAX_API_KEY", "HF_TOKEN", "FREESOUND_API_KEY")
KEY_PLACEHOLDER = "paste_your_key_here"
KEY_ALLOWED = re.compile(r"^[A-Za-z0-9_\-\.]+$")


def keys_file():
    return os.path.join(BASE, "keys.env")


def split_keys(v):
    return [x.strip() for x in re.split(r"[,\s]+", (v or "").strip().strip("\"'")) if x.strip()]


def keys_overview():
    """Per key name: how many keys are saved and the LAST 4 characters of each. Never the full key."""
    out = {n: [] for n in KEY_NAMES}
    p = keys_file()
    if os.path.isfile(p):
        try:
            for line in open(p, "r", encoding="utf-8"):
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                k = k.strip()
                if k in out:
                    out[k] = ["\u2022\u2022\u2022\u2022" + x[-4:] for x in split_keys(v)
                              if x != KEY_PLACEHOLDER]
        except Exception:
            pass
    return out


def save_keys(updates):
    """updates: {NAME: "key1, key2"}.  Empty string removes (comments out) that key.
    Only the known names (ElevenLabs, MiniMax, HF_TOKEN) are touched; every other line in keys.env is kept as it was."""
    p = keys_file()
    lines = []
    if os.path.isfile(p):
        with open(p, "r", encoding="utf-8") as f:
            lines = f.read().splitlines()
    for name, raw in updates.items():
        if name not in KEY_NAMES:
            raise ValueError("unknown key name: %s" % name)
        vals = split_keys(raw)
        if name == "HF_TOKEN" and len(vals) > 1:
            raise ValueError("HF_TOKEN: paste just one Hugging Face token.")
        for v in vals:
            if not KEY_ALLOWED.match(v):
                raise ValueError("%s: a key contains characters that are not allowed (spaces, quotes or symbols). "
                                 "Paste only the key itself." % name)
        new = ("%s=%s" % (name, ",".join(vals))) if vals else ("#%s=%s" % (name, KEY_PLACEHOLDER))
        active = [i for i, l in enumerate(lines)
                  if l.strip().startswith(name + "=") or l.strip().startswith(name + " =")]
        commented = [i for i, l in enumerate(lines)
                     if l.strip().startswith("#" + name + "=") or l.strip().startswith("# " + name + "=")]
        if active:
            lines[active[0]] = new
            for i in reversed(active[1:]):
                del lines[i]
        elif commented:
            lines[commented[0]] = new
        else:
            lines.append(new)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(tmp, p)


def venv_python(name):
    base = os.path.join(BASE, "venvs", name)
    for rel in (("Scripts", "python.exe"), ("bin", "python")):
        p = os.path.join(base, *rel)
        if os.path.isfile(p):
            return p
    return None


def to_clean_wav(path):
    """Convert an uploaded reference clip to mono 24 kHz 16-bit WAV next to it (the original is removed).
    Returns (file_name, converted?). A clip that is already a 16-bit WAV is left alone."""
    import wave
    try:
        if path.lower().endswith(".wav"):
            with wave.open(path, "rb") as w:
                if w.getsampwidth() == 2:
                    return os.path.basename(path), False
    except Exception:
        pass
    if not shutil.which("ffmpeg"):
        return os.path.basename(path), False
    out = os.path.splitext(path)[0] + ".wav"
    tmp_out = out + ".conv.wav"
    try:
        r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", path, "-ac", "1", "-ar", "24000",
                            "-c:a", "pcm_s16le", tmp_out], capture_output=True, timeout=120)
        if r.returncode != 0 or not os.path.isfile(tmp_out):
            return os.path.basename(path), False
        if os.path.abspath(out) != os.path.abspath(path):
            os.remove(path)
        os.replace(tmp_out, out)
        return os.path.basename(out), True
    except Exception:
        try:
            if os.path.isfile(tmp_out):
                os.remove(tmp_out)
        except OSError:
            pass
        return os.path.basename(path), False


def voice_files():
    try:
        return sorted(f for f in os.listdir(VOICES_DIR)
                      if f.lower().endswith(VOICE_EXTS) and os.path.isfile(os.path.join(VOICES_DIR, f)))
    except OSError:
        return []


def tools_status():
    return {
        "python": PY,
        "ffmpeg": shutil.which("ffmpeg") is not None,
        "ffprobe": shutil.which("ffprobe") is not None,
        "ytdlp": shutil.which("yt-dlp") is not None or has_module("yt_dlp"),
        "edge_tts": has_module("edge_tts"),
        "requests": has_module("requests"),
        "kokoro": has_module("kokoro_onnx"),
        "chatterbox": venv_python("chatterbox") is not None,
        "pocket": venv_python("pocket") is not None,
        "pillow": has_module("PIL"),
        "numpy": has_module("numpy"),
        "pymupdf": has_module("fitz"),
        "keys": load_keys(),
    }


def safe_name(name):
    name = (name or "").strip()
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")
    return name


def project_dir(name):
    return os.path.join(PROJECTS, name)


def read_json(path, default):
    """Tolerant of a BOM / UTF-16 (files saved by Windows Notepad or PowerShell)."""
    for enc in ("utf-8-sig", "utf-16"):
        try:
            with open(path, "r", encoding=enc) as f:
                return json.load(f)
        except Exception:
            continue
    return default


def write_json(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


def deep_merge(base, update):
    out = json.loads(json.dumps(base))
    for k, v in (update or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k].update(v)
        else:
            out[k] = v
    return out


def list_projects():
    if not os.path.isdir(PROJECTS):
        return []
    out = []
    for d in sorted(os.listdir(PROJECTS)):
        p = os.path.join(PROJECTS, d)
        if os.path.isdir(p) and os.path.exists(os.path.join(p, "recap.py")):
            out.append(d)
    return out


def engine_is_current(name):
    p = os.path.join(project_dir(name), "recap.py")
    if not os.path.isfile(p):
        return False
    try:
        txt = open(p, "r", encoding="utf-8").read()
    except Exception:
        return False
    return ("def step_missing" in txt and "def step_collect_one" in txt
            and "def find_all_videos" in txt and "def step_comic" in txt)


ENGINE_MODULES = ("module_presets.py", "timeline.py", "scenes.py", "sceneassets.py", "wordtimes.py", "authoring.py", "packs.py", "sheets_scenes.py", "revisions.py", "sfx.py", "sfx_cues.py", "sound_pass.py", "r7_bench.py", "r7_cache.py", "caption_preview.py", "pronounce.py", "captions_export.py", "render_presets.py", "r7_budget.py", "r7_theme.py", "portrait_layouts.py", "preview_build.py", "motion_plates.py", "mixpreview.py", "character_kit.py", "character_perf.py", "character_actions.py", "character_pass.py", "character_sheet.py", "character_preview.py", "ass_captions.py", "edit_schema.py", "edit_sources.py", "edit_revisions.py", "edit_compile.py", "edit_tracks.py", "edit_trackops.py", "edit_export.py", "edit_ops.py", "edit_pass.py", "edit_suggest.py", "edit_sheets.py", "edit_voice.py", "freestyle_brief.py", "freestyle_presets.py", "edit_timeline.py", "edit_timeline_ops.py", "edit_undo.py", "freestyle.py")


def sync_engine_files(name):
    """Copy recap.py and its helper modules from _template/ into the project."""
    shutil.copyfile(ENGINE_SRC, os.path.join(project_dir(name), "recap.py"))
    for mod in ENGINE_MODULES + (PROMPT_AUTHORING,):
        src = os.path.join(TEMPLATE, mod)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(project_dir(name), mod))


ENGINE_VERSION_FILE = "engine_version.json"
_ENGINE_SIG = {"key": None, "ver": ""}


def engine_version():
    """A short fingerprint of the engine in _template/ (recap.py, its modules, the authoring prompt). Cached by file size + mtime."""
    files = [ENGINE_SRC] + [os.path.join(TEMPLATE, m) for m in ENGINE_MODULES + (PROMPT_AUTHORING,)]
    key = []
    for f in files:
        try:
            st = os.stat(f)
            key.append((f, st.st_size, int(st.st_mtime)))
        except OSError:
            key.append((f, 0, 0))
    key = tuple(key)
    if _ENGINE_SIG["key"] != key:
        import hashlib
        h = hashlib.sha1()
        for f in files:
            try:
                with open(f, "rb") as fh:
                    h.update(os.path.basename(f).encode() + b"\0" + fh.read() + b"\0")
            except OSError:
                pass
        _ENGINE_SIG["key"], _ENGINE_SIG["ver"] = key, h.hexdigest()[:10]
    return _ENGINE_SIG["ver"]


def auto_sync_engine(name):
    """R9.5: a project older than the engine updates itself when it is opened. Returns a one-line message, or None when nothing
    was done. Skipped while a step runs in the project, when config.json engine.auto_update is false, and when the engine
    source is missing. The files it replaces are kept once in engine_backup/ (last version only), so a hand edit is never lost."""
    d = project_dir(name)
    cfg = read_json(os.path.join(d, "config.json"), {})
    eng = cfg.get("engine") if isinstance(cfg.get("engine"), dict) else {}
    if eng.get("auto_update") is False or not os.path.isfile(ENGINE_SRC) or not os.path.isfile(os.path.join(d, "recap.py")):
        return None
    with ACTIVE_LOCK:
        if ACTIVE.get(name):
            return None
    cur = engine_version()
    vp = os.path.join(d, ENGINE_VERSION_FILE)
    have = read_json(vp, {}).get("version") if os.path.isfile(vp) else None
    if have == cur:
        return None
    bdir = os.path.join(d, "engine_backup")
    try:
        shutil.rmtree(bdir, ignore_errors=True)
        os.makedirs(bdir, exist_ok=True)
        for mod in ("recap.py",) + ENGINE_MODULES + (PROMPT_AUTHORING,):
            old, new = os.path.join(d, mod), os.path.join(TEMPLATE, mod if mod != "recap.py" else "recap.py")
            if os.path.isfile(old) and os.path.isfile(new) and open(old, "rb").read() != open(new, "rb").read():
                shutil.copyfile(old, os.path.join(bdir, mod))
        if not os.listdir(bdir):
            os.rmdir(bdir)
        sync_engine_files(name)
        write_json(vp, {"version": cur, "was": have, "updated": time.strftime("%Y-%m-%d %H:%M")})
    except OSError as e:
        return "The engine could not be updated automatically (%s). Use Settings > Maintenance > Update engine." % e
    return "Engine updated to the newest version (%s)." % cur + (" Your earlier copy is in engine_backup/." if os.path.isdir(bdir) else "")


def engine_has_scenesheet(name):
    """A project made before R3 has neither the step nor the module: the Scenes tab button syncs it first."""
    d = project_dir(name)
    try:
        return os.path.isfile(os.path.join(d, "sheets_scenes.py")) and "def step_scenesheet" in open(os.path.join(d, "recap.py"), encoding="utf-8").read()
    except OSError:
        return False


def engine_has_preview(name):
    """A project made before C1b has neither the step nor the module: Refresh preview syncs it first."""
    d = project_dir(name)
    try:
        return os.path.isfile(os.path.join(d, "preview_build.py")) and "def step_preview_tl" in open(os.path.join(d, "recap.py"), encoding="utf-8").read()
    except OSError:
        return False


def ensure_engine(name):
    """Give a project the current engine (only when it is clearly outdated)."""
    p = os.path.join(project_dir(name), "recap.py")
    if not engine_is_current(name) and os.path.isfile(ENGINE_SRC):
        shutil.copyfile(ENGINE_SRC, p)
        return True
    return False


def preview_kind(fname):
    e = os.path.splitext(fname)[1].lower()
    if e in IMAGE_EXTS:
        return "image"
    if e in VIDEO_EXTS:
        return "video"
    if e in MUSIC_EXTS:
        return "audio"
    if e == ".pdf":
        return "pdf"
    return "other"


def project_detail(name):
    d = project_dir(name)
    if not os.path.isdir(d):
        return None
    proj = read_json(os.path.join(d, "project.json"), dict(DEFAULT_PROJECT))
    cfg = read_json(os.path.join(d, "config.json"), {})
    seg = read_json(os.path.join(d, "segments.json"), {"youtube": [], "tiktok": {}})
    state = ""
    sp = os.path.join(d, "STATE.md")
    if os.path.isfile(sp):
        try:
            state = open(sp, "r", encoding="utf-8").read()
        except Exception:
            pass

    yt = seg.get("youtube", []) if isinstance(seg, dict) else (seg if isinstance(seg, list) else [])
    tt = seg.get("tiktok", {}) if isinstance(seg, dict) else {}
    n_tt = sum(len(v) for v in tt.values()) if isinstance(tt, dict) else (len(tt) if isinstance(tt, list) else 0)

    outputs = {
        "premiere": os.path.exists(os.path.join(d, "premiere_sequence.xml")),
        "videopad": os.path.exists(os.path.join(d, "videopad_project.vpj")),
        "video": os.path.exists(os.path.join(d, "recap_final.mp4")),
        "srt": os.path.exists(os.path.join(d, "recap_subtitles.srt")),
        "onscreen_srt": os.path.exists(os.path.join(d, "recap_onscreen.srt")),
        "chapters": os.path.exists(os.path.join(d, "chapters.txt")),
        "shot_manifest": os.path.exists(os.path.join(d, "shot_manifest.csv")),
        "credits": os.path.exists(os.path.join(d, "credits.txt")),
        "review_csv": os.path.exists(os.path.join(d, "review_sheet.csv")),
    }

    files = {}
    for folder in FOLDERS:
        fp = os.path.join(d, folder)
        if os.path.isdir(fp):
            items = []
            for f in sorted(os.listdir(fp)):
                full = os.path.join(fp, f)
                if os.path.isfile(full):
                    items.append({"name": f, "size": os.path.getsize(full),
                                  "kind": preview_kind(f)})
            files[folder] = items
    root_media = []
    for f in os.listdir(d):
        full = os.path.join(d, f)
        if os.path.isfile(full) and f.lower().endswith(VIDEO_EXTS + IMAGE_EXTS + COMIC_EXTS) \
                and not f.lower().startswith("tiktok_"):
            root_media.append({"name": f, "size": os.path.getsize(full), "kind": preview_kind(f)})

    prompt = ""
    pp = os.path.join(d, "PASTE_THIS_TO_CLAUDE.txt")
    if os.path.isfile(pp):
        try:
            prompt = open(pp, "r", encoding="utf-8").read()
        except Exception:
            pass

    shots = read_json(os.path.join(d, "shots.json"), {})
    tl_stale_ids = _timeline_stale_audio(d, os.path.join(d, "timeline.json"))

    return {
        "name": name,
        "folder": d,
        "project": proj,
        "config": cfg,
        "segment_counts": {"youtube": len(yt) if isinstance(yt, list) else 0, "tiktok": n_tt},
        "outputs": outputs,
        "files": files,
        "root_media": root_media,
        "prompt": prompt,
        "state": state,
        "shots": shots,
        "engine_current": engine_is_current(name),
        "timeline_stale": bool(tl_stale_ids),
        "timeline_stale_ids": tl_stale_ids,
    }


def load_segments(name):
    return read_json(os.path.join(project_dir(name), "segments.json"), {"youtube": [], "tiktok": {}})


def presets_module():
    """_template/module_presets.py (stdlib only): R8 per-module Remotion presets (config values only)."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import module_presets
    return module_presets


def apply_module_preset(d, module):
    """Merge the module's preset into <project>/config.json. Returns the list of changed keys."""
    cp = os.path.join(d, "config.json")
    cfg = read_json(cp, None)
    if not isinstance(cfg, dict):
        return []
    new, changed = presets_module().apply(cfg, module, read_json(os.path.join(TEMPLATE, "config.json"), {}))
    if new != cfg:
        write_json(cp, new)
    return changed


def authoring_module():
    """_template/authoring.py (stdlib only, no recap import): scene briefs, prompt export, reply import, status."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import authoring
    return authoring


def pronounce_module():
    """_template/pronounce.py (stdlib only): the pronunciation dictionary (R9.2)."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import pronounce
    return pronounce


def _project_clip_sets(name):
    """-> (youtube segments, {part: [clips]}) of this project's segments.json."""
    d = project_dir(name)
    data = read_json(os.path.join(d, "segments.json"), {})
    if isinstance(data, list):
        return [s for s in data if isinstance(s, dict)], {}
    yt = [s for s in (data.get("youtube") or []) if isinstance(s, dict)] if isinstance(data, dict) else []
    t = data.get("tiktok") if isinstance(data, dict) else None
    parts = {"tiktok": t} if isinstance(t, list) else (t if isinstance(t, dict) else {})
    return yt, {k: [c for c in (v or []) if isinstance(c, dict)] for k, v in parts.items()}


def render_presets_view(name):
    """R9.3: the presets (built-in values + this project's overrides) and the chosen one.
    Also what the Run steps bar needs: the TikTok parts (the Part dropdown), the Film finish switch and the caption burn switches."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import render_presets as RP
    import ass_captions as AC
    cfg = read_json(os.path.join(project_dir(name), "config.json"), {})
    yt, parts = _project_clip_sets(name)
    return {"presets": RP.all_presets(cfg), "order": list(RP.ORDER), "chosen": str(cfg.get("render_preset") or ""),
            "has_youtube": bool(yt), "tiktok_parts": [k for k, v in parts.items() if v],
            "pick": str(cfg.get("render_pick") or ""),
            "film_finish": cfg.get("film_finish") is not False,
            "burn": {k: AC.settings(cfg)[k] for k in ("video", "tiktok")}}


def render_guard(name, preset_name="", pick=""):
    """What a Remotion render would cost, and whether it is worth a warning first: scenes that are still [NOT WRITTEN]
    (they would be drawn as plain keyword slates) and a long film at full size with the film finish on (the 40 minute render)."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import render_presets as RP
    d = project_dir(name)
    cfg = read_json(os.path.join(d, "config.json"), {})
    yt, parts = _project_clip_sets(name)
    pick = str(pick or "")
    if pick.startswith("tiktok"):
        want = pick.split(":", 1)[1] if ":" in pick else "all"
        clips = [c for k, v in parts.items() if want in ("all", "") or k == want for c in v]
    elif yt:
        clips = yt
    else:
        clips = [c for v in parts.values() for c in v]
    ids = {c.get("id") for c in clips}
    unwritten = []
    try:
        for r in authoring_module().status(d):
            if r.get("id") in ids and r.get("state") == "missing":
                unwritten.append(r["id"])
    except Exception:
        pass
    try:
        preset = RP.resolve(cfg, preset_name)
    except ValueError:
        preset = None
    fps = float(cfg.get("fps") or 24)
    scale = preset["scale"] if preset else 1.0
    finish = preset["finish"] if preset else True
    if cfg.get("film_finish") is False:
        finish = False
    tl = read_json(os.path.join(d, "timeline.json"), {})
    frames = 0
    portrait_tl = (tl.get("width") or 0) < (tl.get("height") or 0)
    if tl.get("totalFrames") and portrait_tl == pick.startswith("tiktok"):
        frames = int(tl["totalFrames"])
        fps = float(tl.get("fps") or fps)
    else:                      # no matching timeline yet: roughly 2.6 spoken words a second
        words = sum(len(str(c.get("text") or c.get("narration") or "").split()) for c in clips)
        frames = int(words / 2.6 * fps)
    if preset:
        frames = RP.total_frames_to_render(preset, frames, fps)
    sec_per_frame = 0.57 * scale * scale * (1.0 if finish else 0.53)       # measured on an i5-8350U, 1080x1920, no graphics card
    minutes = frames * sec_per_frame / 60.0
    reasons = []
    if unwritten:
        reasons.append("%d scene(s) are still not written (%s): they would be drawn as plain keyword slates." %
                       (len(unwritten), ", ".join(unwritten[:8]) + ("..." if len(unwritten) > 8 else "")))
    if frames > 2500 and scale >= 1.0 and finish:
        reasons.append("%d frames at full size with the film finish on: roughly %d minutes on a laptop without a graphics card." % (frames, round(minutes)))
    return {"risky": bool(reasons), "reasons": reasons, "unwritten": unwritten, "frames": frames, "scale": scale,
            "finish": finish, "minutes": round(minutes), "preset": preset["name"] if preset else ""}


def plates_view(name):
    """C2: motion plates status for the Studio card (what is eligible, what was exported, what the user saw in their editor)."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import motion_plates as MP
    return MP.status(project_dir(name))


def plates_update(name, body):
    """C2: remember the layer codec (config.json plates.codec) or what an editor showed for a test overlay."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import motion_plates as MP
    d = project_dir(name)
    body = body or {}
    if body.get("codec") is not None:
        if body["codec"] not in MP.CODECS:
            return {"error": "Unknown codec."}
        cfg = read_json(os.path.join(d, "config.json"), {})
        cfg.setdefault("plates", {})
        if not isinstance(cfg["plates"], dict):
            cfg["plates"] = {}
        cfg["plates"]["codec"] = body["codec"]
        write_json(os.path.join(d, "config.json"), cfg)
    r = body.get("result")
    if isinstance(r, dict):
        try:
            MP.save_result(d, str(r.get("codec")), str(r.get("editor")), str(r.get("result")))
        except ValueError as e:
            return {"error": str(e)}
    return plates_view(name)


def rigchars_modules():
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import character_kit as CK
    import character_perf as CP
    return CK, CP


def rigchars_d3():
    """D3 modules: custom actions, the character pass, and the engine's remotion folder."""
    rigchars_modules()
    import character_actions as CA
    import character_pass as CPASS
    return CA, CPASS


def rigchars_view(name):
    """D1: rig characters for the Characters tab: switch, imported characters, the installed rig, performance.json, the last sheet."""
    CK, CP = rigchars_modules()
    d = project_dir(name)
    cfg = read_json(os.path.join(d, "config.json"), {})
    chars = []
    for c in CK.list_characters(d):
        chars.append({"id": c["id"], "name": c["name"], "hasBandana": c["hasBandana"], "speech": c.get("speech"), "visible": c.get("visible") is not False,
                      "caps": {k: len(v) for k, v in (c.get("caps") or {}).items()}, "imported": (c.get("kit") or {}).get("imported", "")})
    perf_path = os.path.join(d, CP.PERF_FILE)
    text = ""
    if os.path.isfile(perf_path):
        try:
            text = open(perf_path, encoding="utf-8-sig").read()
        except OSError:
            text = ""
    rig = CK.installed_rig(BASE)
    CA, CPASS = rigchars_d3()
    for c, full in zip(chars, CK.list_characters(d)):
        c["capsList"] = full.get("caps") or {}
    tl = read_json(os.path.join(d, "timeline.json"), {}) or {}
    segs = [{"id": sg.get("id"), "text": " ".join(str(sg.get("text") or "").split())[:140], "frames": int(sg.get("durationFrames") or 0),
             "words": bool(sg.get("words")), "estimated": sg.get("wordMethod") in (None, "even")} for sg in tl.get("segments", [])]
    raw = CPASS.load_raw(d)
    acts = []
    rep = CA.check(d, os.path.join(BASE, "remotion")) if CA.list_actions(d) else {}
    for a in CA.list_actions(d):
        r = rep.get(a["name"], {})
        acts.append({"name": a["name"], "ok": bool(r.get("ok")), "errors": r.get("errors", []), "frames": r.get("frames"),
                     "comment": CA.first_comment(CA.read_action(d, a["name"]) or "")})
    prevs = {}
    pdir = os.path.join(d, "character_preview")
    if os.path.isdir(pdir):
        for fn in os.listdir(pdir):
            if fn.endswith(".json"):
                pv = read_json(os.path.join(pdir, fn), None)
                if isinstance(pv, dict) and pv.get("segment"):
                    prevs[pv["segment"]] = pv
    return {"enabled": CK.settings(cfg)["enabled"], "characters": chars,
            "segments": segs, "perfSegments": raw.get("segments", {}), "customActions": acts, "presets": list(CP.ACTIONS), "previews": prevs,
            "looks": sorted(CP.LOOKS), "positions": list(CP.POSITIONS), "sizes": ["s", "m", "l"], "edges": list(CP.EDGES), "rig": ({"hash": rig["hash"], "poses": len(rig["keys"])} if rig else None),
            "performance": text, "actions": list(CP.ACTIONS), "sheet": read_json(os.path.join(d, "character_sheet", "index.json"), None),
            "messages": CP.check(d, cfg) if text.strip() else []}


def rigchars_update(name, body):
    CK, CP = rigchars_modules()
    d = project_dir(name)
    body = body or {}
    act = body.get("action")
    try:
        if act == "enabled":
            cfg = read_json(os.path.join(d, "config.json"), {})
            if not isinstance(cfg.get("rig_characters"), dict):
                cfg["rig_characters"] = {}
            cfg["rig_characters"]["enabled"] = bool(body.get("value"))
            write_json(os.path.join(d, "config.json"), cfg)
        elif act == "update":
            CK.update_character(d, str(body.get("id")), {k: body[k] for k in ("speech", "visible") if k in body})
        elif act == "delete":
            CK.delete_character(d, str(body.get("id")))
        elif act == "performance":
            text = str(body.get("text") or "")
            p = os.path.join(d, CP.PERF_FILE)
            if text.strip():
                try:
                    json.loads(text)
                except ValueError as e:
                    return {"error": "That is not valid JSON: %s" % e}
                os.makedirs(os.path.dirname(p), exist_ok=True)
                if os.path.isfile(p):
                    shutil.copyfile(p, p + ".bak")
                with open(p, "w", encoding="utf-8") as f:
                    f.write(text)
            elif os.path.isfile(p):
                shutil.copyfile(p, p + ".bak")
                os.remove(p)
        elif act == "segment_set":
            CA, CPASS = rigchars_d3()
            sid = str(body.get("segment") or "")
            if not re.match(r"^[A-Za-z0-9_\-]+$", sid):
                return {"error": "Unknown segment."}
            ent = body.get("entries")
            if ent is not None and ent is not False and not isinstance(ent, list):
                return {"error": "entries must be a list, or false for no character."}
            raw = CPASS.load_raw(d)
            if ent is None:
                raw["segments"].pop(sid, None)
            else:
                raw["segments"][sid] = ent
            CPASS.save_raw(d, raw)
        elif act == "prompt":
            CA, CPASS = rigchars_d3()
            scope = str(body.get("scope") or "") or None
            if scope and not re.match(r"^[A-Za-z0-9_\-]+$", scope):
                return {"error": "Unknown segment."}
            cfg = read_json(os.path.join(d, "config.json"), {})
            return {"prompt": CPASS.build_prompt(d, scope, str(body.get("instruction") or ""), cfg)}
        elif act == "apply":
            CA, CPASS = rigchars_d3()
            scope = str(body.get("scope") or "") or None
            res = CPASS.apply_answer(d, os.path.join(BASE, "remotion"), str(body.get("text") or ""), scope)
            if res.get("error"):
                return res
            v = rigchars_view(name)
            v["applied"] = res
            return v
        elif act == "action_get":
            CA, CPASS = rigchars_d3()
            nm = str(body.get("name") or "")
            txt = CA.read_action(d, nm)
            if txt is None:
                return {"name": nm, "text": CA.STARTER, "isNew": True}
            return {"name": nm, "text": txt, "isNew": False}
        elif act == "action_save":
            CA, CPASS = rigchars_d3()
            res = CA.save_action(d, os.path.join(BASE, "remotion"), str(body.get("name") or ""), body.get("text"), presets=CP.ACTIONS)
            if res.get("error"):
                return res
            v = rigchars_view(name)
            v["saved"] = res
            return v
        elif act == "action_delete":
            CA, CPASS = rigchars_d3()
            if not CA.delete_action(d, str(body.get("name") or "")):
                return {"error": "There is no such action."}
        else:
            return {"error": "unknown action"}
    except CK.KitError as e:
        return {"error": str(e)}
    return rigchars_view(name)


def mix_view(name):
    """R9.7: the music mix settings as the engine will use them, plus what the preview player needs."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import sfx
    d = project_dir(name)
    cfg = read_json(os.path.join(d, "config.json"), {})
    sc = sfx.settings(cfg, None)
    tl = read_json(os.path.join(d, "timeline.json"), None)
    last = read_json(os.path.join(d, "preview", "mix_preview.json"), None)
    dd = sc["music_duck_db"]
    if dd is None:
        dd = 20 * __import__("math").log10(max(1.0, sc["music_open_gain"]))
    return {"settings": {"music_duck": bool(sc["music_duck"]), "duck_db": round(dd, 1), "attack": sc["music_attack"],
                         "release": sc["music_release"], "master_lufs": sc["master_lufs"]},
            "defaults": {"music_duck": True, "duck_db": 6.0, "attack": 0.06, "release": 0.35, "master_lufs": -16.0},
            "has_timeline": bool(tl and tl.get("segments")), "has_music": bool(tl and tl.get("music")),
            "seconds": round(tl["totalFrames"] / float(tl["fps"]), 1) if tl and tl.get("totalFrames") else 0,
            "last": last if last and os.path.isfile(os.path.join(d, "preview", "mix_preview.wav")) else None,
            "engine": os.path.isfile(os.path.join(d, "mixpreview.py"))}


def _mix_overrides(body):
    """Validated sfx keys from the card's fields (the same names config.json uses)."""
    out = {}
    b = body or {}
    if "music_duck" in b:
        out["music_duck"] = bool(b["music_duck"])
    for k_in, k_out, lo, hi in (("duck_db", "music_duck_db", 0.0, 12.0), ("attack", "music_attack", 0.005, 2.0), ("release", "music_release", 0.05, 5.0)):
        if b.get(k_in) is not None:
            try:
                out[k_out] = max(lo, min(hi, float(b[k_in])))
            except (TypeError, ValueError):
                pass
    if "sfx_cues" in b:
        out["sfx_cues"] = bool(b["sfx_cues"])
    if "master_lufs" in b:
        v = b["master_lufs"]
        if v in (None, "", False, "off"):
            out["master_lufs"] = False
        else:
            try:
                out["master_lufs"] = max(-30.0, min(-8.0, float(v)))
            except (TypeError, ValueError):
                pass
    return out


def mix_update(name, body):
    """R9.7: save the mix settings into config.json "sfx", reset them, or build the preview (optionally with unsaved values)."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    d = project_dir(name)
    body = body or {}
    cpath = os.path.join(d, "config.json")
    if body.get("reset"):
        cfg = read_json(cpath, {})
        if isinstance(cfg.get("sfx"), dict):
            for k in ("music_duck", "music_duck_db", "music_attack", "music_release", "master_lufs"):
                cfg["sfx"].pop(k, None)
            write_json(cpath, cfg)
        return mix_view(name)
    if isinstance(body.get("save"), dict):
        ov = _mix_overrides(body["save"])
        cfg = read_json(cpath, {})
        if not isinstance(cfg.get("sfx"), dict):
            cfg["sfx"] = {}
        cfg["sfx"].update(ov)
        write_json(cpath, cfg)
    if isinstance(body.get("build"), dict):
        b = body["build"]
        if not os.path.isfile(os.path.join(d, "mixpreview.py")):
            sync_engine_files(name)
        import mixpreview
        cfg = read_json(cpath, {})
        res = mixpreview.build(d, cfg, b.get("start", 0), b.get("length", 15), _mix_overrides(b.get("overrides")), log=lambda *a: None)
        if res.get("error"):
            return {"error": res["error"]}
        v = mix_view(name)
        v["built"] = res
        return v
    return mix_view(name)


def packs_module():
    """_template/packs.py (stdlib only): manual pack, film pack, one-block import (gameplan R2)."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import packs
    return packs


def sheets_module():
    """_template/sheets_scenes.py: contact sheets of the scenes (gameplan R3). Pillow only when a sheet is made."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import sheets_scenes
    return sheets_scenes


def revisions_module():
    """_template/revisions.py (stdlib only): feedback notes, version history, diff, restore (extra)."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import revisions
    return revisions


def theme_module():
    """_template/r7_theme.py (stdlib + authoring.py): theme editor, history and restore."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import r7_theme
    return r7_theme


# ---- E2: the sound cue track (Sound tab, cue half). Files: <project>/sound/sfx_cues.json ----
def cues_modules():
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import sfx_cues, sound_pass
    return sfx_cues, sound_pass


def _cues_undo_path(d):
    return os.path.join(d, "sound", "sfx_cues.undo.json")


def _cues_snapshot(d, label):
    """One undo step: the cue file as it is now (a stack of the last 30)."""
    SC, _SP = cues_modules()
    p = _cues_undo_path(d)
    stack = read_json(p, [])
    if not isinstance(stack, list):
        stack = []
    stack.append({"label": label, "data": SC.load(d), "t": time.strftime("%H:%M:%S")})
    os.makedirs(os.path.dirname(p), exist_ok=True)
    write_json(p, stack[-30:])


def edit_api_module():
    """F1: the Edit tab's backend (_template/edit_api.py)."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import edit_api
    return edit_api


def soundcues_view(name):
    """What the cue editor shows: segments (text, length, words), their cues, the placement result of the last timeline build,
    and the warnings (cues that exist but do not play)."""
    SC, SP = cues_modules()
    d = project_dir(name)
    cfg = read_json(os.path.join(d, "config.json"), {})
    scfg = (cfg.get("sfx") if isinstance(cfg.get("sfx"), dict) else {})
    switch = bool(scfg.get("cues", True))
    tl = read_json(os.path.join(d, "timeline.json"), {})
    fps = tl.get("fps") or 30
    plan = read_json(os.path.join(d, "sfx_plan.json"), {})
    rows = {r.get("key"): r for r in (plan.get("rows") or [])}
    cat = SC.read_catalog(BASE)
    data = SC.load(d)
    cues_file = os.path.join(d, SC.CUES_FILE)
    segs = []
    seen = set()
    for s_ in tl.get("segments", []):
        sid = s_["id"]
        seen.add(sid)
        cl, _p = SC.norm_list(data["segments"].get(sid, []))
        for i, c in enumerate(cl):
            r = rows.get("%s:cue%d" % (sid, i + 1)) or {}
            e = cat.get(c["id"])
            c["name"] = (e or {}).get("name") or c["id"]
            c["known"] = bool(e)
            c["seconds"] = r.get("seconds")
            c["problem"] = r.get("problem") or ("" if e else "unknown sound id (not in the library)")
            c["note"] = r.get("note") or ""
            c["duration"] = (e or {}).get("duration")
        segs.append({"id": sid, "text": s_.get("text", ""), "seconds": round(s_["durationFrames"] / float(fps), 2),
                     "start": round(s_["startFrame"] / float(fps), 2),
                     "words": [{"w": w.get("word"), "s": round(w["startFrame"] / float(fps), 2)} for w in (s_.get("words") or [])][:200],
                     "estimated": s_.get("wordMethod") == "even" or not s_.get("words"), "cues": cl})
    orphans = {k: v for k, v in data["segments"].items() if k not in seen and v}
    total = sum(len(s_["cues"]) for s_ in segs) + sum(len(v) for v in orphans.values())
    audible = sum(1 for s_ in segs for c in s_["cues"] if not c.get("muted") and c["known"])
    tl_cues = len(tl.get("sfx") or [])
    warn = []
    if total and not switch:
        warn.append({"code": "off", "text": "The cue track is switched off, so %d cue(s) will not play." % total, "fix": "switch_on", "fixLabel": "Switch it on"})
    elif not tl:
        warn.append({"code": "notimeline", "text": "There is no timeline.json yet. Cues are saved, but they only play after Build timeline.json.", "fix": "", "fixLabel": ""})
    else:
        stale = False
        try:
            stale = os.path.getmtime(cues_file) > os.path.getmtime(os.path.join(d, "timeline.json")) + 0.5
        except OSError:
            pass
        if audible and (stale or tl_cues == 0):
            warn.append({"code": "stale", "text": "The cues changed after the last film build, so the render does not have them yet." if tl_cues else
                         "%d cue(s) exist but nothing plays them yet." % audible, "fix": "update", "fixLabel": "Update film sound"})
    if orphans:
        warn.append({"code": "orphans", "text": "Cues for segments that are not in timeline.json: %s (kept in the file, not played)." % ", ".join(sorted(orphans)), "fix": "", "fixLabel": ""})
    undo = read_json(_cues_undo_path(d), [])
    def _lvl(k, dflt, lo, hi):
        try:
            return max(lo, min(hi, float(scfg.get(k, dflt))))
        except (TypeError, ValueError):
            return dflt
    return {"enabled": switch, "volume": _lvl("volume", 1.0, 0.0, 2.0), "bus": _lvl("bus", 0.4, 0.0, 1.5), "segments": segs, "total": total, "playing": tl_cues, "warnings": warn,
            "notes": (plan.get("notes") or [])[:12], "undo": (undo[-1]["label"] if isinstance(undo, list) and undo else ""),
            "libraryCount": len(cat), "hasTimeline": bool(tl)}


def soundcues_update(name, body):
    SC, SP = cues_modules()
    d = project_dir(name)
    body = body or {}
    act = body.get("action")
    sid_ok = lambda x: bool(re.match(r"^[A-Za-z0-9_\-]+$", str(x or "")))
    try:
        if act == "switch":
            cfg = read_json(os.path.join(d, "config.json"), {})
            if not isinstance(cfg.get("sfx"), dict):
                cfg["sfx"] = {}
            cfg["sfx"]["cues"] = bool(body.get("value"))
            write_json(os.path.join(d, "config.json"), cfg)
        elif act == "level":                      # E2b: how loud the effects are overall (applies at the next Update film sound)
            cfg = read_json(os.path.join(d, "config.json"), {})
            if not isinstance(cfg.get("sfx"), dict):
                cfg["sfx"] = {}
            for k, lo, hi in (("volume", 0.0, 2.0), ("bus", 0.0, 1.5)):
                if body.get(k) is not None:
                    try:
                        cfg["sfx"][k] = round(max(lo, min(hi, float(body[k]))), 3)
                    except (TypeError, ValueError):
                        return {"error": "That is not a number."}
            write_json(os.path.join(d, "config.json"), cfg)
        elif act == "set":                        # replace one segment's whole list (every editor action goes through this)
            sid = str(body.get("segment") or "")
            if not sid_ok(sid):
                return {"error": "Unknown segment."}
            lst, probs = SC.norm_list(body.get("cues") if body.get("cues") is not None else [])
            _cues_snapshot(d, str(body.get("label") or "edit"))
            data = SC.load(d)
            data["segments"][sid] = lst
            SC.save(d, data)
        elif act == "undo":
            p = _cues_undo_path(d)
            stack = read_json(p, [])
            if not stack:
                return {"error": "Nothing to undo."}
            last = stack.pop()
            SC.save(d, last["data"])
            write_json(p, stack)
        elif act == "prompt":
            scope = str(body.get("scope") or "") or None
            if scope and not sid_ok(scope):
                return {"error": "Unknown segment."}
            return {"prompt": SP.build_prompt(d, BASE, scope, str(body.get("instruction") or ""))}
        elif act == "apply":
            scope = str(body.get("scope") or "") or None
            if scope and not sid_ok(scope):
                return {"error": "Unknown segment."}
            _cues_snapshot(d, "sound pass" + (" (%s)" % scope if scope else ""))
            res = SP.apply_answer(d, BASE, str(body.get("text") or ""), scope)
            if res.get("error"):
                p = _cues_undo_path(d)
                stack = read_json(p, [])
                if stack:
                    stack.pop()
                    write_json(p, stack)
                return res
            v = soundcues_view(name)
            v["applied"] = res
            return v
        elif act == "check":
            return SP.check_text(BASE, str(body.get("text") or ""))
        elif act == "clear":
            _cues_snapshot(d, "clear all cues")
            SC.save(d, SC.empty())
        else:
            return {"error": "Unknown action."}
    except OSError as e:
        return {"error": "Could not write the cue file: %s" % e}
    return soundcues_view(name)



def sfx_module():
    """_template/sfx.py (stdlib only, no recap import): sound library, plan, picks."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import sfx
    return sfx


def soundlib():
    """E1: the shared sound library (_template/sfx_catalog.py). Independent of any project and of the shelved sfx.py engine."""
    if TEMPLATE not in sys.path:
        sys.path.insert(0, TEMPLATE)
    import sfx_catalog
    return sfx_catalog.get_lib(BASE), sfx_catalog


def sfx_overview(name):
    """What the SFX tab shows: the plan rows (already resolved), settings, theme choices, Freesound key status."""
    X = sfx_module()
    d = project_dir(name)
    cfg = read_json(os.path.join(d, "config.json"), {})
    theme = X.load_theme_json(d)
    sc = X.settings(cfg, theme)
    plan = read_json(os.path.join(d, X.PLAN_FILE), None)
    picks = X.load_picks(d)
    for r in (plan or {}).get("rows", []):
        r["pinned"] = bool(picks["pins"].get(r["key"]) or picks["pins"].get(r["event"]))
    try:
        lib_n = len(X.Library(X.library_dir(BASE)).entries)
    except Exception:
        lib_n = 0
    return {"plan": plan, "has_timeline": os.path.isfile(os.path.join(d, "timeline.json")),
            "settings": {k: sc[k] for k in ("enabled", "theme", "volume", "bus", "online", "in_exports", "music_duck", "master_lufs")},
            "theme_effective": sc["theme_name"],
            "themes": [{"id": k, "label": v["label"], "about": v["about"]} for k, v in X.THEMES.items()],
            "auto_rebuild": (cfg.get("r7") if isinstance(cfg.get("r7"), dict) else {}).get("auto_sound_rebuild") is not False,
            "has_key": bool(X.load_key(BASE)), "library_size": lib_n, "picks": {"mute": picks["mute"], "volume": picks["volume"]}}


def _theme_view(d):
    try:
        t = theme_module().current(d)
        return {k: v for k, v in t.items() if not k.startswith("_")}
    except Exception:
        return {}


def _theme_hist(d):
    try:
        return theme_module().list_history(d)
    except Exception:
        return []


def scenes_overview(name):
    A = authoring_module()
    d = project_dir(name)
    theme = A.load_theme(d)
    rows = A.status(d)
    try:
        sh = sheets_module().status(d)
    except Exception:
        sh = {"sheets": {}, "range": []}
    try:
        rv = revisions_module().overview(d)
    except Exception:
        rv = {}
    for r in rows:
        r["sheet"] = sh["sheets"].get(r["id"])
        r["notes"] = rv.get(r["id"], {}).get("notes", [])
        r["versions"] = rv.get(r["id"], {}).get("versions", 0)
    plan = A._read_json(os.path.join(d, packs_module().PLAN_FILE), None)
    return {"rows": rows, "sheet_range": sh["range"], "plan": plan, "theme": (theme.get("name") or "") if theme else "", "has_theme": bool(theme),
            "has_timeline": os.path.isfile(os.path.join(d, "timeline.json")),
            "has_fix_prompt": os.path.isfile(os.path.join(d, A.FIX_PROMPT_FILE)),
            "has_proposed_theme": os.path.isfile(os.path.join(d, A.THEME_PROPOSED_FILE)),
            "theme_data": _theme_view(d), "theme_history": _theme_hist(d),
            "segments": len(A.youtube_segments(d)),
            "source_info": A.source_info(d) if hasattr(A, "source_info") else {"has_youtube": True, "has_tiktok": False, "both": False, "source": "youtube"}}


# ---------------------------------------------------------------------------
# jobs (run engine steps in the background, stream logs)
# ---------------------------------------------------------------------------
STEP_LABELS = {"init": "Project setup", "subs": "Extract subtitles", "index": "Index footage",
               "sheets": "Contact sheets", "comic": "Import comic", "collect": "Collect footage", "collect_one": "Download / attach shot",
               "tts": "Voice-over", "review": "Review sheet", "premiere": "Build Premiere XML", "videopad": "Build VideoPad project",
               "video": "Build full video", "srt": "Build subtitles", "tiktok": "Build TikTok",
               "check": "Status check", "demo": "Demo media",
               "timeline": "Build timeline.json", "remotion": "Render with Remotion",
               "scenes": "Check scenes", "preview": "Preview scenes", "briefs": "Scene prompt", "sfx": "Update film sound", "r7_cache": "Cached render (plate cache)",
               "scenesheet": "Contact sheets of the scenes",
               "caption_preview": "Caption preview", "captions_export": "Export SRT / VTT", "preview_tl": "Refresh preview", "edit": "Build film from edit", "edit_premiere": "Premiere XML of the edit", "edit_videopad": "VideoPad project of the edit", "edit_words": "Time the words (Whisper)", "edit_sheets": "Contact sheets of the edit", "edit_voice": "Make replacement voices", "brief_collect": "Download a picture for a shot", "motion_plates": "Export motion plates", "character_sheet": "Check rig characters", "character_preview": "Preview segment characters"}
_RENDER_LINE = re.compile(r"^\s*(Rendered|Encoded|Stitched)\s+\d+/\d+")
_RENDER_PROG = re.compile(r"^\s*(Rendered|Encoded|Stitched)\s+(\d+)/(\d+)")
_RENDER_WORD = {"Rendered": "frames rendered", "Encoded": "frames encoded", "Stitched": "frames stitched"}
STANDALONE_STEPS = ("r7_bench", "r7_cache", "caption_preview", "captions_export", "motion_plates", "character_sheet", "character_preview")   # run as their own script, not as a recap.py step
PROCS = {}           # job id -> subprocess.Popen (kept out of the JSON payload)
PROGRESS_PREFIX = "@@PROGRESS "


def start_job(project, step, args_list):
    jid = uuid.uuid4().hex[:12]
    label = STEP_LABELS.get(step, step)
    if step == "tts" and "--preview" in args_list:
        label = "Voice preview (3 segments)"
    job = {"id": jid, "project": project, "step": step, "label": label, "status": "running",
           "log": [], "log_start": 0, "exit_code": None, "started": time.time(), "finished": None,
           "progress": None, "stop_requested": False}
    with JOBS_LOCK:
        JOBS[jid] = job
    with ACTIVE_LOCK:
        ACTIVE[project] = jid
    threading.Thread(target=_run_job, args=(jid, project, step, args_list), daemon=True).start()
    return jid


def kill_tree(proc):
    """Stop the engine AND everything it started (ffmpeg, yt-dlp ...)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, timeout=15)
        else:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
            for _ in range(20):
                if proc.poll() is not None:
                    break
                time.sleep(0.1)
            if proc.poll() is None:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


def stop_job(jid):
    """-> True if a running job was asked to stop."""
    with JOBS_LOCK:
        job = JOBS.get(jid)
        proc = PROCS.get(jid)
        if not job or job["status"] != "running" or proc is None:
            return False
        job["stop_requested"] = True
        job["log"].append("[stopping ...]")
    kill_tree(proc)
    return True


def stop_all_jobs():
    for jid in list(PROCS):
        proc = PROCS.get(jid)
        if proc is not None and proc.poll() is None:
            kill_tree(proc)


atexit.register(stop_all_jobs)


def _run_job(jid, project, step, args_list):
    job = JOBS[jid]
    d = project_dir(project)
    # R7: the speed / benchmark tools live in their own scripts so recap.py does not grow
    cmd = [PY, "-u", step + ".py"] + args_list if step in STANDALONE_STEPS else [PY, "-u", "recap.py", step] + args_list
    env = os.environ.copy()
    env["RECAP_NONINTERACTIVE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    kw = {}
    if os.name == "nt":
        kw["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True
    try:
        proc = subprocess.Popen(cmd, cwd=d, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True,
                                encoding="utf-8", errors="replace",
                                bufsize=1, env=env, **kw)
    except Exception as e:
        with JOBS_LOCK:
            job["status"] = "error"
            job["log"].append("[ERROR] could not start: %s" % e)
            job["exit_code"] = -1
            job["finished"] = time.time()
        with ACTIVE_LOCK:
            ACTIVE.pop(project, None)
        return
    PROCS[jid] = proc
    for line in iter(proc.stdout.readline, ""):
        if not line:
            continue
        line = line.rstrip("\n")
        if line.startswith(PROGRESS_PREFIX):
            parts = line[len(PROGRESS_PREFIX):].split(" ", 2)
            try:
                with JOBS_LOCK:
                    job["progress"] = {"done": int(parts[0]), "total": int(parts[1]),
                                       "label": parts[2] if len(parts) > 2 else "",
                                       "at": time.time()}
            except (ValueError, IndexError):
                pass
            continue
        with JOBS_LOCK:
            # F5: Remotion repeats "Rendered n/N" (and "Encoded n/N") lines; keep only the newest one
            # of a run, and drop exact repeats of the previous line.
            m = _RENDER_LINE.match(line)
            mp = _RENDER_PROG.match(line)
            if mp:        # live frame counter for the progress bar (Remotion prints no @@PROGRESS lines)
                job["progress"] = {"done": int(mp.group(2)), "total": int(mp.group(3)),
                                   "label": _RENDER_WORD.get(mp.group(1), mp.group(1)), "at": time.time()}
            log = job["log"]
            if m and log and _RENDER_LINE.match(log[-1]) and _RENDER_LINE.match(log[-1]).group(1) == m.group(1):
                log[-1] = line
                continue
            if log and log[-1] == line and m:
                continue
            job["log"].append(line)
            if len(job["log"]) > 4000:
                cut = len(job["log"]) - 4000
                job["log"] = job["log"][-4000:]
                job["log_start"] += cut          # absolute index of log[0]; the browser tracks lines by it
    proc.wait()
    PROCS.pop(jid, None)
    with JOBS_LOCK:
        job["exit_code"] = proc.returncode
        if job["stop_requested"]:
            job["status"] = "stopped"
            job["log"].append("[stopped by you]")
        else:
            job["status"] = "done" if proc.returncode == 0 else "error"
        job["finished"] = time.time()
    with ACTIVE_LOCK:
        ACTIVE.pop(project, None)


def jobs_summary():
    """Running jobs first, then the most recent finished ones (no logs)."""
    with JOBS_LOCK:
        rows = [{k: v for k, v in j.items() if k != "log"} for j in JOBS.values()]
    now = time.time()
    rows.sort(key=lambda j: (j["status"] != "running", -(j["finished"] or j["started"])))
    out = []
    for j in rows[:12]:
        j = dict(j)
        j["elapsed"] = (j["finished"] or now) - j["started"]
        out.append(j)
    return out


def job_payload(jid, since=None):
    """The job with its log. `since` = absolute index of the first log line the caller still needs
    (it passes the index of the line it last showed, because the newest line of a render is replaced
    in place: "Rendered 12/240" becomes "Rendered 13/240"). Without it the whole log is returned."""
    with JOBS_LOCK:
        j = JOBS.get(jid)
        if not j:
            return None
        out = dict(j)
        start = j.get("log_start", 0)
        rel = 0 if since is None else max(0, min(len(j["log"]), since - start))
        out["log"] = list(j["log"][rel:])
        out["log_from"] = start + rel
        out["log_total"] = start + len(j["log"])
        out["elapsed"] = (j["finished"] or time.time()) - j["started"]
        return out


def run_sync(name, args_list, timeout=600):
    """Run a quick engine command synchronously; return (rc, stdout, stderr)."""
    d = project_dir(name)
    cmd = [PY, "recap.py"] + args_list
    env = os.environ.copy()
    env["RECAP_NONINTERACTIVE"] = "1"
    try:
        p = subprocess.run(cmd, cwd=d, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except subprocess.TimeoutExpired:
        return -1, "", "timed out"
    except Exception as e:
        return -1, "", str(e)


def run_missing(name):
    ensure_engine(name)
    rc, out, err = run_sync(name, ["missing"])
    for line in reversed(out.splitlines()):
        line = line.strip()
        if line.startswith("["):
            try:
                return json.loads(line)
            except Exception:
                pass
    return {"error": (err or out or "could not read segments").strip()[-2000:]}


def extract_json(text):
    decoder = json.JSONDecoder()
    for i, ch in enumerate(text or ""):
        if ch in "{[":
            try:
                obj, _ = decoder.raw_decode(text[i:])
                return obj
            except Exception:
                continue
    return None


def normalize_segments(obj):
    """Coerce whatever Claude pasted into {youtube: [...], tiktok: {...}}."""
    if isinstance(obj, list):
        return {"youtube": obj, "tiktok": {}}
    if isinstance(obj, dict):
        if "youtube" in obj or "tiktok" in obj:
            out = dict(obj)
            if not isinstance(out.get("youtube"), list):
                out["youtube"] = []
            if isinstance(out.get("tiktok"), list):         # "tiktok": [ ...clips ] is one part (it used to be wiped)
                out["tiktok"] = {"tiktok": out["tiktok"]} if out["tiktok"] else {}
            elif not isinstance(out.get("tiktok"), dict):
                out["tiktok"] = {}
            return out
        return {"youtube": [obj], "tiktok": {}}
    return {"youtube": [], "tiktok": {}}


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8", ".json": "application/json; charset=utf-8",
    ".txt": "text/plain; charset=utf-8", ".md": "text/markdown; charset=utf-8",
    ".csv": "text/csv; charset=utf-8", ".srt": "text/plain; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp",
    ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
    ".flac": "audio/flac", ".ogg": "audio/ogg", ".aac": "audio/aac",
    ".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime",
}


def content_type(path):
    e = os.path.splitext(path)[1].lower()
    if e in CONTENT_TYPES:
        return CONTENT_TYPES[e]
    return mimetypes.guess_type(path)[0] or "application/octet-stream"


def serve_file(handler, path, ctype=None, download_name=None, no_cache=False):
    if not os.path.isfile(path):
        handler.send_response(404)
        handler.send_header("Content-Length", "0")
        handler.end_headers()
        return
    size = os.path.getsize(path)
    ctype = ctype or content_type(path)
    rng = handler.headers.get("Range")
    if rng and rng.startswith("bytes="):
        try:
            a, b = rng[6:].split("-", 1)
            start = int(a) if a else 0
            end = int(b) if b else size - 1
        except Exception:
            start, end = 0, size - 1
        end = min(end, size - 1)
        if start > end or start >= size:
            handler.send_response(416)
            handler.send_header("Content-Range", "bytes */%d" % size)
            handler.send_header("Content-Length", "0")
            handler.end_headers()
            return
        handler.send_response(206)
        handler.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
        handler.send_header("Content-Length", str(end - start + 1))
        handler.send_header("Accept-Ranges", "bytes")
        handler.send_header("Content-Type", ctype)
        if no_cache:
            handler.send_header("Cache-Control", "no-store")
        handler.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(65536, remaining))
                if not chunk:
                    break
                handler.wfile.write(chunk)
                remaining -= len(chunk)
        return
    handler.send_response(200)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Length", str(size))
    handler.send_header("Accept-Ranges", "bytes")
    if no_cache:
        handler.send_header("Cache-Control", "no-store")
    if download_name:
        handler.send_header("Content-Disposition",
                            'attachment; filename="%s"' % download_name.replace('"', "_"))
    handler.end_headers()
    with open(path, "rb") as f:
        shutil.copyfileobj(f, handler.wfile)


def parse_path(handler):
    parsed = urllib.parse.urlsplit(handler.path)
    return urllib.parse.unquote(parsed.path), urllib.parse.parse_qs(parsed.query)


def q1(qs, key, default=""):
    v = qs.get(key)
    return v[0] if v else default


_AUDIO_DUR_CACHE = {}


def _audio_duration_cached(path):
    """Cached ffprobe duration in seconds keyed by (path, mtime_ns, size). Returns None on failure."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    ckey = (os.path.abspath(path), st.st_mtime_ns, st.st_size)
    if ckey in _AUDIO_DUR_CACHE:
        return _AUDIO_DUR_CACHE[ckey]
    try:
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", path],
            capture_output=True, text=True, timeout=5,
        )
        dur = float((r.stdout or "").strip())
    except Exception:
        dur = None
    if len(_AUDIO_DUR_CACHE) > 2048:
        _AUDIO_DUR_CACHE.clear()
    _AUDIO_DUR_CACHE[ckey] = dur
    return dur


def _timeline_stale_audio(d, ref_path):
    """Sorted segment ids whose audio/<id>.mp3 is newer than ref_path (empty if ref_path does not exist)."""
    if not os.path.isfile(ref_path):
        return []
    try:
        t0 = os.path.getmtime(ref_path)
    except OSError:
        return []
    ad = os.path.join(d, "audio")
    if not os.path.isdir(ad):
        return []
    stale_ids = []
    for f in sorted(os.listdir(ad)):
        if not f.endswith(".mp3"):
            continue
        p = os.path.join(ad, f)
        try:
            if os.path.isfile(p) and os.path.getmtime(p) > t0:
                stale_ids.append(f[:-4])
        except OSError:
            pass
    return stale_ids


def _preview_cutoffs(d, info, tlp):
    """Segments whose real audio/<id>.mp3 on disk is longer than the segment in timeline_preview.json."""
    if not info or not os.path.isfile(tlp):
        return []
    try:
        t0 = os.path.getmtime(tlp)
    except OSError:
        return []
    fps = info.get("fps") or 24
    trim_cache = read_json(os.path.join(d, "preview", "trim", "_cache.json"), {})
    if not isinstance(trim_cache, dict):
        trim_cache = {}
    out = []
    for row in (info.get("segments") or []):
        sid = row.get("id")
        if not sid:
            continue
        ap = os.path.join(d, "audio", sid + ".mp3")
        if not os.path.isfile(ap):
            continue
        try:
            st = os.stat(ap)
        except OSError:
            continue
        seg_sec = float(row.get("seconds") or 0.0)
        # Only flag when audio is newer than the preview timeline, segment was estimated, or trim cache doesn't match
        ck = trim_cache.get(f"{fps}fps/{sid}")
        cache_match = isinstance(ck, str) and ck.startswith(f"{st.st_mtime_ns}|{st.st_size}|")
        if not (st.st_mtime > t0 or row.get("estimated") or not cache_match):
            continue
        adur = _audio_duration_cached(ap)
        if adur is not None and adur > seg_sec + 0.25:
            out.append({"id": sid, "segment_sec": round(seg_sec, 2), "audio_sec": round(adur, 2)})
    return out


def preview_status(name):
    """What the pane needs to know: is the live preview on, is there a built preview, how stale is it."""
    d = project_dir(name)
    cfg = read_json(os.path.join(d, "config.json"), {})
    pv = cfg.get("preview") if isinstance(cfg.get("preview"), dict) else {}
    info = read_json(os.path.join(d, "preview", "info.json"), None)
    tlp = os.path.join(d, "timeline_preview.json")
    seg = os.path.join(d, "segments.json")
    stale = False
    try:
        t0 = os.path.getmtime(tlp)
        newer = [seg]
        for sub, ext in (("audio", ".mp3"), ("scenes", ".tsx")):
            sd = os.path.join(d, sub)
            if os.path.isdir(sd):
                newer += [os.path.join(sd, f) for f in os.listdir(sd) if f.endswith(ext)]
        stale = bool(info) and any(os.path.getmtime(f) > t0 for f in newer if os.path.isfile(f))
    except OSError:
        pass
    cutoff = _preview_cutoffs(d, info, tlp) if (info and os.path.isfile(tlp)) else []
    if cutoff:
        stale = True
    with ACTIVE_LOCK:
        busy = name in ACTIVE
    draft = os.path.join(d, "preview", "draft.mp4")
    dinfo = {"made": str(int(os.path.getmtime(draft))), "size": os.path.getsize(draft)} if os.path.isfile(draft) else None
    app = os.path.isfile(os.path.join(BASE, "remotion", "preview_app", "app.js"))
    return {"enabled": pv.get("enabled", True) is not False, "built": bool(info) and os.path.isfile(tlp), "info": info,
            "stale": stale, "busy": busy, "cutoff": cutoff,
            "auto": pv.get("auto", True) is not False,
            "auto_retry": pv.get("auto_retry", True) is not False,
            "stale_warnings": pv.get("stale_warnings", True) is not False,
            "app": app, "engine": engine_has_preview(name), "draft": dinfo}


def projects_summary():
    out = []
    for name in list_projects():
        d = project_dir(name)
        proj = read_json(os.path.join(d, "project.json"), {})
        seg = read_json(os.path.join(d, "segments.json"), {"youtube": [], "tiktok": {}})
        yt = seg.get("youtube", []) if isinstance(seg, dict) else []
        tt = seg.get("tiktok", {}) if isinstance(seg, dict) else {}
        n_tt = sum(len(v) for v in tt.values()) if isinstance(tt, dict) else (len(tt) if isinstance(tt, list) else 0)
        mtime = os.path.getmtime(d)
        out.append({
            "name": name,
            "module": proj.get("module", "movie_recap"),
            "topic": proj.get("topic", ""),
            "target_length": proj.get("target_length", ""),
            "platform": proj.get("platform", "youtube"),
            "segments": len(yt) if isinstance(yt, list) else 0,
            "tiktok_parts": n_tt,
            "updated": time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime)),
            "has_video": os.path.exists(os.path.join(d, "recap_final.mp4")),
            "has_premiere": os.path.exists(os.path.join(d, "premiere_sequence.xml")),
            "engine_current": engine_is_current(name),
        })
    return out


class Handler(BaseHTTPRequestHandler):
    server_version = "RecapStudio/2"

    def log_message(self, fmt, *args):
        pass  # keep the console quiet

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_body(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return b""
        return self.rfile.read(n)

    def read_json_body(self):
        try:
            return json.loads(self.read_body().decode("utf-8"))
        except Exception:
            return None

    def origin_ok(self):
        """Block other websites (CSRF) and DNS-rebinding from talking to this local server."""
        port = self.server.server_address[1]
        allowed_hosts = ("127.0.0.1:%d" % port, "localhost:%d" % port)
        if (self.headers.get("Host") or "").lower() not in allowed_hosts:
            self.send_json({"error": "bad host"}, 403)
            return False
        origin = self.headers.get("Origin")
        if origin and origin.lower() not in tuple("http://" + h for h in allowed_hosts):
            self.send_json({"error": "cross-origin request blocked"}, 403)
            return False
        return True

    def require_project(self, name):
        if not os.path.isdir(project_dir(name)):
            self.send_json({"error": "project not found: %s" % name}, 404)
            return False
        return True

    def serve_project_file(self, name, relpath):
        d = project_dir(name)
        if not os.path.isdir(d):
            return self.send_json({"error": "project not found"}, 404)
        full = os.path.realpath(os.path.join(d, relpath))
        root = os.path.realpath(d)
        if full != root and not full.startswith(root + os.sep):
            return self.send_json({"error": "invalid path"}, 403)
        if not os.path.isfile(full):
            return self.send_json({"error": "file not found"}, 404)
        return serve_file(self, full)

    def serve_preview_file(self, name, relpath):
        d = os.path.join(project_dir(name), "remotion_public_preview")
        if not os.path.isdir(project_dir(name)) or not os.path.isdir(d):
            return self.send_json({"error": "no preview built yet"}, 404)
        full = os.path.realpath(os.path.join(d, relpath))
        root = os.path.realpath(d)
        if full != root and not full.startswith(root + os.sep):
            return self.send_json({"error": "invalid path"}, 403)
        if not os.path.isfile(full):
            return self.send_json({"error": "file not found"}, 404)
        return serve_file(self, full, None, None, True)

    # ---- GET --------------------------------------------------------------
    def do_GET(self):
        if not self.origin_ok():
            return
        return self._do_GET()

    def _do_GET(self):
        path, qs = parse_path(self)
        if path in ("/", "/index.html"):
            return serve_file(self, os.path.join(WEB, "index.html"), "text/html; charset=utf-8")
        if path == "/style.css":
            return serve_file(self, os.path.join(WEB, "style.css"), "text/css; charset=utf-8")
        if path == "/app.js":
            return serve_file(self, os.path.join(WEB, "app.js"), "text/javascript; charset=utf-8")
        if path == "/presets.js":
            return serve_file(self, os.path.join(WEB, "presets.js"), "text/javascript; charset=utf-8")
        if path == "/mix.js":
            return serve_file(self, os.path.join(WEB, "mix.js"), "text/javascript; charset=utf-8")
        if path == "/plates.js":
            return serve_file(self, os.path.join(WEB, "plates.js"), "text/javascript; charset=utf-8")
        if path == "/rigchars.js":
            return serve_file(self, os.path.join(WEB, "rigchars.js"), "text/javascript; charset=utf-8")
        if path == "/voice_extras.js":
            return serve_file(self, os.path.join(WEB, "voice_extras.js"), "text/javascript; charset=utf-8")
        if path == "/preview.js":
            return serve_file(self, os.path.join(WEB, "preview.js"), "text/javascript; charset=utf-8")
        if path == "/sounds.js":
            return serve_file(self, os.path.join(WEB, "sounds.js"), "text/javascript; charset=utf-8")
        if path == "/edit.js":
            return serve_file(self, os.path.join(WEB, "edit.js"), "text/javascript; charset=utf-8")
        if path == "/edit_timeline.js":
            return serve_file(self, os.path.join(WEB, "edit_timeline.js"), "text/javascript; charset=utf-8")
        if path == "/freestyle.js":
            return serve_file(self, os.path.join(WEB, "freestyle.js"), "text/javascript; charset=utf-8")
        if path == "/sound_cues.js":
            return serve_file(self, os.path.join(WEB, "sound_cues.js"), "text/javascript; charset=utf-8")
        if path.startswith("/api/soundlib/"):
            return self.api_soundlib_get(path, qs)
        if path == "/motion.js":
            return serve_file(self, os.path.join(WEB, "motion.js"), "text/javascript; charset=utf-8")
        # ---- R9.8 live preview: the Player page (shared by every project) and a project's own preview files, same origin
        m = re.match(r"^/preview-app/(app\.js|preview\.html)$", path)
        if m:
            return serve_file(self, os.path.join(BASE, "remotion", "preview_app", m.group(1)), None, None, True)
        m = re.match(r"^/preview/([^/]+)/public/(.+)$", path)
        if m:
            return self.serve_preview_file(m.group(1), m.group(2))
        m = re.match(r"^/api/projects/([^/]+)/preview$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            return self.send_json(preview_status(m.group(1)))
        m = re.match(r"^/api/voicelab/audio/(lab_[0-9a-f_]+\.mp3)$", path)
        if m:
            full = os.path.join(LAB_DIR, "out", m.group(1))
            if not os.path.isfile(full):
                return self.send_json({"error": "file not found"}, 404)
            return serve_file(self, full, "audio/mpeg", m.group(1) if qs.get("download") else None)
        if path == "/api/bootstrap":
            return self.send_json({
                "modules": MODULES, "engines": ENGINES,
                "edge_voices": EDGE_VOICES, "minimax_voices": MINIMAX_VOICES, "kokoro_voices": KOKORO_VOICES,
                "chatterbox_variants": [v for v in CHATTERBOX_VARIANTS if v[0] in (installed_engines().get("chatterbox") or [v[0] for v in CHATTERBOX_VARIANTS])] or CHATTERBOX_VARIANTS,
                "chatterbox_langs": CHATTERBOX_LANGS if installed_engines().get("languages") == "all" else [l for l in CHATTERBOX_LANGS if l[0] == "en"],
                "setup_state": installed_engines(),
                "chatterbox_tags": CHATTERBOX_TAGS, "pocket_voices": POCKET_VOICES, "voice_files": voice_files(),
                "default_targets": DEFAULT_TARGETS, "default_project": DEFAULT_PROJECT,
                "default_config": DEFAULT_CONFIG, "tools": tools_status(),
            })
        if path == "/api/projects":
            return self.send_json(projects_summary())
        if path == "/api/keys":
            return self.send_json({"keys": keys_overview()})
        if path == "/guide":
            return serve_file(self, os.path.join(WEB, "guide.html"), "text/html; charset=utf-8")
        if path == "/api/tools":
            return self.send_json(tools_status())
        if path == "/api/jobs":
            return self.send_json({"jobs": jobs_summary()})
        m = re.match(r"^/api/jobs/([^/]+)$", path)
        if m:
            try:
                since = int(qs.get("since", [""])[0])
            except (ValueError, IndexError):
                since = None
            p = job_payload(m.group(1), since)
            return self.send_json(p if p is not None else {"error": "no such job"})
        m = re.match(r"^/api/projects/([^/]+)/missing$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            return self.send_json(run_missing(m.group(1)))
        m = re.match(r"^/api/projects/([^/]+)/segments$", path)
        if m:
            return self.send_json(load_segments(m.group(1)))
        m = re.match(r"^/api/projects/([^/]+)/scenes$", path)
        if m:
            return self.api_scenes_get(m.group(1))
        m = re.match(r"^/api/projects/([^/]+)/scenes/fixprompt$", path)
        if m:
            return self.api_scenes_fixprompt(m.group(1))
        m = re.match(r"^/api/projects/([^/]+)/edit$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            EA = edit_api_module()
            if q1(qs, "timeline", ""):
                res = EA.timeline(project_dir(m.group(1)))
                return self.send_json(res, 400 if res.get("error") else 200)
            if q1(qs, "transcript", ""):
                res = EA.transcript(project_dir(m.group(1)), q1(qs, "transcript", ""))
                return self.send_json(res, 400 if res.get("error") else 200)
            return self.send_json(EA.view(project_dir(m.group(1))))
        m = re.match(r"^/api/projects/([^/]+)/soundcues$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            return self.send_json(soundcues_view(m.group(1)))
        m = re.match(r"^/api/projects/([^/]+)/sfx$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            return self.send_json(sfx_overview(m.group(1)))
        if path == "/api/sfx/search":
            return self.api_sfx_search(qs)
        m = re.match(r"^/api/sfx/audio/([A-Za-z0-9_\-]+)$", path)
        if m:
            return self.api_sfx_audio(m.group(1))
        m = re.match(r"^/api/projects/([^/]+)/caption_state$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            d = project_dir(m.group(1))
            return self.send_json({"preview": read_json(os.path.join(d, "caption_preview", "index.json"), None),
                                   "files": [f for f in ("captions.srt", "captions.vtt") if os.path.isfile(os.path.join(d, f))]})
        m = re.match(r"^/api/projects/([^/]+)/render_presets$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            return self.send_json(render_presets_view(m.group(1)))
        m = re.match(r"^/api/projects/([^/]+)/render_guard$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            return self.send_json(render_guard(m.group(1), (qs.get("preset") or [""])[0], (qs.get("pick") or [""])[0]))
        m = re.match(r"^/api/projects/([^/]+)/plates$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            ensure_engine(m.group(1))
            if not os.path.isfile(os.path.join(project_dir(m.group(1)), "motion_plates.py")) and os.path.isfile(ENGINE_SRC):
                sync_engine_files(m.group(1))
            return self.send_json(plates_view(m.group(1)))
        m = re.match(r"^/api/projects/([^/]+)/rigchars$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            return self.send_json(rigchars_view(m.group(1)))
        m = re.match(r"^/api/projects/([^/]+)/pronunciation$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            P = pronounce_module()
            d = P.load(project_dir(m.group(1)))
            return self.send_json({"global": d["global"], "project": d["project"]})
        m = re.match(r"^/api/projects/([^/]+)/file/(.+)$", path)
        if m:
            return self.serve_project_file(m.group(1), m.group(2))
        m = re.match(r"^/api/projects/([^/]+)/mix$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            return self.send_json(mix_view(m.group(1)))
        m = re.match(r"^/api/projects/([^/]+)$", path)
        if m:
            note = None
            if project_detail(m.group(1)):
                try:
                    note = auto_sync_engine(m.group(1))
                except Exception as e:                       # opening a project must never fail because of this
                    note = None
                    print("auto engine sync skipped: %s" % e)
            d = project_detail(m.group(1))
            if d and note:
                d["engine_note"] = note
            return self.send_json(d if d else {"error": "project not found"}, 200 if d else 404)
        return self.send_json({"error": "not found"}, 404)

    # ---- POST -------------------------------------------------------------
    def do_POST(self):
        if not self.origin_ok():
            return
        return self._do_POST()

    def _do_POST(self):
        path, qs = parse_path(self)
        if path == "/api/projects":
            return self.create_project(self.read_json_body())
        if path == "/api/elevenlabs/voices":
            return self.api_elevenlabs_voices()
        if path == "/api/voicelab/say":
            return self.api_voicelab_say(self.read_json_body())
        if path == "/api/voices/upload":
            return self.api_voice_upload(qs)
        if path == "/api/keys":
            return self.api_save_keys(self.read_json_body())
        if path.startswith("/api/soundlib/"):
            return self.api_soundlib_post(path, qs)
        m = re.match(r"^/api/jobs/([^/]+)/stop$", path)
        if m:
            ok = stop_job(m.group(1))
            return self.send_json({"ok": ok} if ok else {"error": "That job is not running."}, 200 if ok else 404)
        m = re.match(r"^/api/projects/([^/]+)/mix$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            res = mix_update(m.group(1), self.read_json_body())
            return self.send_json(res, 400 if res.get("error") else 200)
        m = re.match(r"^/api/projects/([^/]+)/rigchars/import$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            return self.api_rigchars_import(m.group(1), qs)
        m = re.match(r"^/api/projects/([^/]+)/rigchars$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            res = rigchars_update(m.group(1), self.read_json_body())
            return self.send_json(res, 400 if res.get("error") else 200)
        m = re.match(r"^/api/projects/([^/]+)/edit$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            res = edit_api_module().update(project_dir(m.group(1)), self.read_json_body())
            return self.send_json(res, 400 if res.get("error") else 200)
        m = re.match(r"^/api/projects/([^/]+)/soundcues$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            res = soundcues_update(m.group(1), self.read_json_body())
            return self.send_json(res, 400 if res.get("error") else 200)
        m = re.match(r"^/api/projects/([^/]+)/plates$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            res = plates_update(m.group(1), self.read_json_body())
            return self.send_json(res, 400 if res.get("error") else 200)
        m = re.match(r"^/api/projects/([^/]+)/render_presets$", path)
        if m:
            if not self.require_project(m.group(1)):
                return
            if (self.read_json_body() or {}).get("reset"):
                d = project_dir(m.group(1))
                cfg = read_json(os.path.join(d, "config.json"), {})
                cfg.pop("render_presets", None)
                write_json(os.path.join(d, "config.json"), cfg)
            return self.send_json(render_presets_view(m.group(1)))
        m = re.match(r"^/api/projects/([^/]+)/pronunciation(/suggest)?$", path)
        if m:
            return self.api_pronunciation(m.group(1), self.read_json_body(), bool(m.group(2)))
        m = re.match(r"^/api/projects/([^/]+)/settings$", path)
        if m:
            return self.api_settings(m.group(1), self.read_json_body())
        m = re.match(r"^/api/projects/([^/]+)/config$", path)
        if m:
            return self.api_config(m.group(1), self.read_json_body())
        m = re.match(r"^/api/projects/([^/]+)/segments$", path)
        if m:
            return self.api_segments(m.group(1), self.read_json_body())
        m = re.match(r"^/api/projects/([^/]+)/paste$", path)
        if m:
            return self.api_paste(m.group(1), self.read_json_body())
        m = re.match(r"^/api/projects/([^/]+)/theme$", path)
        if m:
            return self.api_theme(m.group(1), self.read_json_body())
        m = re.match(r"^/api/projects/([^/]+)/sfx/(pick|demo)$", path)
        if m:
            return (self.api_sfx_pick if m.group(2) == "pick" else self.api_sfx_demo)(m.group(1), self.read_json_body())
        m = re.match(r"^/api/projects/([^/]+)/scenes/(prompt|import|action|demo|pack|manual|plan|notes|versions)$", path)
        if m:
            fn = {"prompt": self.api_scenes_prompt, "import": self.api_scenes_import, "action": self.api_scenes_action,
                  "pack": self.api_scenes_pack, "manual": self.api_scenes_manual, "plan": self.api_scenes_plan,
                  "notes": self.api_scenes_notes, "versions": self.api_scenes_versions}.get(m.group(2))
            return fn(m.group(1), self.read_json_body()) if fn else self.api_scenes_demo(m.group(1))
        m = re.match(r"^/api/projects/([^/]+)/run$", path)
        if m:
            return self.api_run(m.group(1), self.read_json_body())
        m = re.match(r"^/api/projects/([^/]+)/upload$", path)
        if m:
            return self.api_upload(m.group(1), qs)
        m = re.match(r"^/api/projects/([^/]+)/download$", path)
        if m:
            return self.api_collect(m.group(1), self.read_json_body())
        m = re.match(r"^/api/projects/([^/]+)/skip$", path)
        if m:
            return self.api_skip(m.group(1), self.read_json_body())
        m = re.match(r"^/api/projects/([^/]+)/sync$", path)
        if m:
            return self.api_sync(m.group(1))
        m = re.match(r"^/api/projects/([^/]+)/open$", path)
        if m:
            return self.api_open(m.group(1))
        return self.send_json({"error": "not found"}, 404)

    # ---- actions ----------------------------------------------------------
    def create_project(self, body):
        name = safe_name((body or {}).get("name", ""))
        if not name:
            return self.send_json({"error": "Project name is required."}, 400)
        dest = project_dir(name)
        if os.path.exists(dest):
            return self.send_json({"error": "A project with that name already exists."}, 409)
        if not os.path.isdir(TEMPLATE):
            return self.send_json({"error": "The _template folder is missing."}, 500)
        try:
            shutil.copytree(TEMPLATE, dest)
        except Exception as e:
            return self.send_json({"error": "Could not create project: %s" % e}, 500)
        proj = deep_merge(DEFAULT_PROJECT, (body or {}).get("project") or {})
        write_json(os.path.join(dest, "project.json"), proj)
        apply_module_preset(dest, proj.get("module", "movie_recap"))
        chosen = "PASTE_THIS_TO_CLAUDE_%s.txt" % proj.get("module", "movie_recap")
        chosen_path = os.path.join(dest, chosen)
        if os.path.isfile(chosen_path):
            shutil.copyfile(chosen_path, os.path.join(dest, "PASTE_THIS_TO_CLAUDE.txt"))
        for f in os.listdir(dest):
            if f.startswith("PASTE_THIS_TO_CLAUDE_") and f.endswith(".txt"):
                try:
                    os.remove(os.path.join(dest, f))
                except OSError:
                    pass
        for d in ("footage", "images", "music"):
            os.makedirs(os.path.join(dest, d), exist_ok=True)
        return self.send_json(project_detail(name))

    def api_settings(self, name, body):
        if not self.require_project(name):
            return
        d = project_dir(name)
        existing = read_json(os.path.join(d, "project.json"), dict(DEFAULT_PROJECT))
        new = deep_merge(existing, (body or {}).get("project") or {})
        write_json(os.path.join(d, "project.json"), new)
        if new.get("module") != existing.get("module"):
            apply_module_preset(d, new.get("module", "movie_recap"))
        # refresh the module-specific Claude prompt if it changed
        chosen = "PASTE_THIS_TO_CLAUDE_%s.txt" % new.get("module", "movie_recap")
        chosen_path = os.path.join(d, chosen)
        if not os.path.isfile(chosen_path):          # project was made as another module: take it from _template
            chosen_path = os.path.join(TEMPLATE, chosen)
        if os.path.isfile(chosen_path):
            shutil.copyfile(chosen_path, os.path.join(d, "PASTE_THIS_TO_CLAUDE.txt"))
        return self.send_json({"ok": True})

    def api_pronunciation(self, name, body, suggest=False):
        """R9.2: save the global / project rules, or list words worth a rule. Saving marks changed segments stale by itself
        (the voice-over compares the text it sends to the voice, which the rules change)."""
        if not self.require_project(name):
            return
        P = pronounce_module()
        d = project_dir(name)
        if suggest:
            have = list((body or {}).get("have") or [])
            narr = [str(s.get("narration") or "") for s in authoring_module().youtube_segments(d)]
            return self.send_json({"words": P.suggest(narr, have)})
        paths = P.paths(d)
        for scope in ("global", "project"):
            if isinstance((body or {}).get(scope), dict):
                try:
                    P.save(paths[scope], body[scope])
                except OSError as e:
                    return self.send_json({"error": "Could not save the %s rules: %s" % (scope, e)}, 500)
        cur = P.load(d)
        return self.send_json({"ok": True, "global": cur["global"], "project": cur["project"]})

    def api_config(self, name, body):
        if not self.require_project(name):
            return
        d = project_dir(name)
        existing = read_json(os.path.join(d, "config.json"), {})
        new = deep_merge(existing, (body or {}).get("config") or {})
        write_json(os.path.join(d, "config.json"), new)
        return self.send_json({"ok": True})

    def api_segments(self, name, body):
        if not self.require_project(name):
            return
        seg = (body or {}).get("segments")
        if seg is None:
            return self.send_json({"error": "No segments provided."}, 400)
        p = os.path.join(project_dir(name), "segments.json")
        if os.path.exists(p):
            shutil.copyfile(p, p + ".bak")
        write_json(p, normalize_segments(seg))
        return self.send_json({"ok": True})

    def api_paste(self, name, body):
        if not self.require_project(name):
            return
        text = (body or {}).get("text") or ""
        obj = extract_json(text)
        if obj is None:
            return self.send_json({"error": "No JSON found in the pasted text."}, 400)
        seg = normalize_segments(obj)
        p = os.path.join(project_dir(name), "segments.json")
        if os.path.exists(p):
            shutil.copyfile(p, p + ".bak")
        write_json(p, seg)
        yt = len(seg["youtube"])
        tt = sum(len(v) for v in seg["tiktok"].values())
        out = {"ok": True, "youtube": yt, "tiktok": tt}
        try:  # Phase 3: plain-language check of motion briefs / transitions, and theme.json from the script's "theme"
            A = authoring_module()
            v = A.validate_script(seg)
            out.update(motion=v["motion"], errors=v["errors"], warnings=v["warnings"],
                       theme_messages=A.apply_theme(project_dir(name), seg))
        except Exception as e:  # never let the extra check break the import
            out["check_failed"] = str(e)
        return self.send_json(out)

    # ---- scenes (Phase 3) -------------------------------------------------
    def api_scenes_get(self, name):
        if not self.require_project(name):
            return
        return self.send_json(scenes_overview(name))

    def api_scenes_prompt(self, name, body):
        if not self.require_project(name):
            return
        A = authoring_module()
        b = body or {}
        only = [str(x) for x in b.get("only")] if isinstance(b.get("only"), list) else None
        res = A.build_prompt(project_dir(name), BASE, only=only, force=bool(b.get("force")))
        return self.send_json(res)

    def api_scenes_import(self, name, body):
        """Paste box and drop zone (R2): {"text": ...} and / or {"files": [{"name", "text" | "b64"}]}."""
        if not self.require_project(name):
            return
        b = body or {}
        if not str(b.get("text") or "").strip() and not b.get("files"):
            return self.send_json({"error": "Paste the chat's reply first, or drop the saved file(s)."}, 400)
        P = packs_module()
        res = P.import_payload(project_dir(name), BASE, b)
        res["summary"] = P.summary_lines(res)
        res["has_timeline"] = os.path.isfile(os.path.join(project_dir(name), "timeline.json"))
        return self.send_json(res)

    def api_scenes_pack(self, name, body):
        """Film pack: {"include": "auto" | "all" | "none", "ids": [scene ids to include code for]}."""
        if not self.require_project(name):
            return
        b = body or {}
        inc = b.get("include") if b.get("include") in ("auto", "all", "none") else "auto"
        ids = [str(x) for x in b.get("ids")] if isinstance(b.get("ids"), list) else []
        res = packs_module().build_film_pack(project_dir(name), BASE, include=inc, ids=ids, plan_gate=bool(b.get("plan_gate")))
        if res.get("error"):
            return self.send_json(res, 400)
        res["abs_dir"] = os.path.abspath(res.pop("dir"))
        if res.get("bytes", 0) > 600000:
            res["text"] = ""          # too big to ship through the browser: the file in the folder is the pack
        return self.send_json(res)

    def api_scenes_plan(self, name, body):
        """Storyboard (plan gate): {"rows": [{"id", "text"}], "approved": bool} saves the edited table, {"clear": true} drops it."""
        if not self.require_project(name):
            return
        b = body or {}
        P = packs_module()
        if b.get("clear"):
            P.clear_plan(project_dir(name))
            return self.send_json({"ok": True, "plan": None})
        if not isinstance(b.get("rows"), list):
            return self.send_json({"error": "rows is missing"}, 400)
        plan = P.save_plan(project_dir(name), b["rows"], approved=bool(b.get("approved")))
        return self.send_json({"ok": True, "plan": plan})

    def api_scenes_notes(self, name, body):
        """Feedback on a scene (extra): {"add": {"id", "text"}} | {"set": {"n", "state": open|addressed|done|dismissed|delete}}."""
        if not self.require_project(name):
            return
        b = body or {}
        RV = revisions_module()
        d = project_dir(name)
        if isinstance(b.get("add"), dict):
            res = RV.add_note(d, b["add"].get("id"), b["add"].get("text"))
        elif isinstance(b.get("set"), dict):
            try:
                res = RV.set_note(d, int(b["set"].get("n")), str(b["set"].get("state") or ""))
            except (TypeError, ValueError):
                res = {"error": "bad note number"}
        else:
            res = {"error": "nothing to do"}
        return self.send_json(res, 400 if res.get("error") else 200)

    def api_scenes_versions(self, name, body):
        """Version history of one scene (extra): {"id", "what": "list" | "diff" | "restore", "version"}."""
        if not self.require_project(name):
            return
        b = body or {}
        RV, d, sid = revisions_module(), project_dir(name), str(b.get("id") or "")
        what = b.get("what")
        if what == "list":
            res = {"versions": RV.versions(d, sid)}
        elif what == "diff":
            res = RV.diff(d, sid, str(b.get("version") or ""))
        elif what == "restore":
            res = RV.restore(d, sid, str(b.get("version") or ""))
        else:
            res = {"error": "unknown request"}
        return self.send_json(res, 400 if res.get("error") else 200)

    def api_scenes_manual(self, name, body):
        if not self.require_project(name):
            return
        res = packs_module().build_manual(project_dir(name), BASE)
        if res.get("error"):
            return self.send_json(res, 400)
        res["abs_dir"] = os.path.abspath(res.pop("dir"))
        return self.send_json(res)

    def api_scenes_action(self, name, body):
        if not self.require_project(name):
            return
        b = body or {}
        if b.get("what") not in ("fallback", "unfallback", "retry", "discard"):
            return self.send_json({"error": "unknown action"}, 400)
        msg = authoring_module().action(project_dir(name), str(b.get("id") or ""), b["what"])
        return self.send_json({"ok": True, "message": msg})

    # ---- sound effects (Phase 4) -------------------------------------------
    def api_sfx_search(self, qs):
        """Library (and, with ?online=1 and a key, Freesound) results for a typed cue: used by the Swap dialog."""
        X = sfx_module()
        q = (qs.get("q", [""])[0] if isinstance(qs.get("q"), list) else qs.get("q", "")).strip()
        online = str(qs.get("online", ["0"])[0] if isinstance(qs.get("online"), list) else qs.get("online", "0")) == "1"
        if not q:
            return self.send_json({"results": [], "notes": []})
        lib = X.Library(X.library_dir(BASE))
        out, notes = [], []
        for c in X.LocalProvider(lib).search(q, limit=12):
            out.append(dict(c, where="library"))
        if online:
            key = X.load_key(BASE)
            if not key:
                notes.append("No FREESOUND_API_KEY in keys.env (Settings > API keys).")
            else:
                prov = X.FreesoundProvider(key, lib.root)
                try:
                    for c in prov.search(q, limit=8):
                        out.append(dict(c, where="freesound"))
                except X.ProviderError as e:
                    notes.append(str(e))
        return self.send_json({"results": out, "notes": notes})

    # ---- E1: the sound library (Sound tab, library half). Routes: /api/soundlib/* ----
    def api_soundlib_get(self, path, qs):
        lib, C = soundlib()
        try:
            if path == "/api/soundlib/state":
                return self.send_json(lib.state())
            if path == "/api/soundlib/status":
                return self.send_json({"job": lib.job})
            if path.startswith("/api/soundlib/file/"):
                p = lib.file_path(urllib.parse.unquote(path[len("/api/soundlib/file/"):]))
                if not p:
                    return serve_file(self, "")
                return serve_file(self, p, no_cache=True)
        except C.LibError as e:
            return self.send_json({"error": str(e)}, e.status)
        return self.send_json({"error": "unknown sound library route"}, 404)

    def api_soundlib_post(self, path, qs):
        lib, C = soundlib()
        act = path[len("/api/soundlib/"):]
        try:
            if act == "upload":
                return self.api_soundlib_upload(lib, C, qs)
            b = self.read_json_body() or {}
            if act == "llm-text":
                return self.send_json({"text": lib.llm_text(b.get("categories"))})
            if act == "llm-file":
                lib.save()
                folder = lib.root
                try:
                    os.startfile(folder)
                except Exception:
                    pass
                return self.send_json({"ok": True, "path": os.path.join(folder, "SOUNDS.md")})
            if act == "find-packs":
                return self.send_json(lib.find_packs())
            if act == "import-path":
                paths = b.get("paths") if isinstance(b.get("paths"), list) else [b.get("path")]
                paths = [p for p in paths if p]
                if not paths:
                    raise C.LibError("Paste a folder or zip path first.")
                return self.send_json({"ok": True, "packs": lib.import_paths(paths, license=b.get("license"))})
            if act == "import-batch":
                return self.send_json({"ok": True, "packs": lib.import_batch(b.get("batch"), license=b.get("license"))})
            if act == "rescan":
                lib.rescan()
                return self.send_json({"ok": True})
            if act == "starter":
                lib.starter_job()
                return self.send_json({"ok": True})
            if act == "open-folder":
                sub = b.get("folder") if b.get("folder") in ("packs", "mine", "starter") else "packs"
                d = os.path.join(lib.root, sub)
                os.makedirs(d, exist_ok=True)
                try:
                    os.startfile(d)
                except Exception as e:
                    return self.send_json({"error": "Could not open the folder: %s" % e, "path": d}, 500)
                return self.send_json({"ok": True, "path": d})
            if act == "update":
                return self.send_json({"ok": True, "s": lib.update(str(b.get("id", "")), b)})
            if act == "delete":
                ids = b.get("ids") if isinstance(b.get("ids"), list) else ([b["id"]] if b.get("id") else None)
                return self.send_json({"ok": True, "removed": lib.delete(ids=ids, pack=b.get("pack"))})
            if act == "waveform":
                return self.send_json(lib.waveform(str(b.get("id", "")), b.get("points", 600)))
            if act == "trim":
                r = lib.trim(str(b.get("id", "")), b.get("start", 0), b.get("end"), b.get("fadeIn", 3), b.get("fadeOut", 10), b.get("gain", 1), b.get("name"))
                return self.send_json(dict(ok=True, **r))
            if act == "check-ids":
                return self.send_json(lib.check_ids(b.get("text", "")))
        except C.LibError as e:
            return self.send_json({"error": str(e)}, e.status)
        return self.send_json({"error": "unknown sound library route"}, 404)

    def api_soundlib_upload(self, lib, C, qs):
        """Raw body = one file (streamed to disk). With ?batch=&rel= it is staged for a dropped folder; otherwise a zip is a pack and a sound is a single sound."""
        fname = safe_name(os.path.basename(q1(qs, "name", "") or "sound.wav"))
        ext = os.path.splitext(fname)[1].lower()
        if ext != ".zip" and ext not in C.AUDIO_EXT:
            return self.send_json({"error": "Supported: zip packs, WAV, MP3, M4A, OGG, FLAC, AAC, or a video file."}, 400)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return self.send_json({"error": "no file data received"}, 400)
        if n > C.MAX_UPLOAD:
            self.rfile.read(0)
            return self.send_json({"error": "%s is larger than 120 MB." % fname}, 413)
        batch = q1(qs, "batch", "")
        lib.ensure()
        if batch:
            dest = lib.stage_path(batch, q1(qs, "rel", "") or fname)
        else:
            dest = os.path.join(lib.root, "incoming", "up-%d-%s" % (int(time.time() * 1000) % 100000000, fname))
        tmp = dest + ".part"
        left = n
        with open(tmp, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left > 0:
            os.remove(tmp)
            return self.send_json({"error": "upload was cut off - try again"}, 400)
        os.replace(tmp, dest)
        if batch:
            return self.send_json({"ok": True, "staged": os.path.basename(dest)})
        r = lib.import_upload(dest, fname, license=q1(qs, "license", "") or None, category=q1(qs, "category", "") or None)
        return self.send_json(dict(ok=True, **r))

    def api_sfx_audio(self, sid):
        """A library sound for auditioning (Freesound hits that are not imported yet play straight from their preview URL)."""
        X = sfx_module()
        lib = X.Library(X.library_dir(BASE))
        e = lib.get(sid)
        if not e or not lib.usable(e):
            return self.send_json({"error": "sound not found"}, 404)
        return serve_file(self, lib.path(e))

    def api_theme(self, name, body):
        """Theme editor: {"action": "save", "theme": {...}} or {"action": "restore", "file": "theme_....json"}."""
        if not self.require_project(name):
            return
        T = theme_module()
        d = project_dir(name)
        b = body or {}
        if b.get("action") == "save":
            ok, msg = T.save_edit(d, b.get("theme"))
        elif b.get("action") == "restore":
            ok, msg = T.restore(d, b.get("file"))
        else:
            return self.send_json({"error": "unknown action"}, 400)
        if not ok:
            return self.send_json({"error": msg}, 400)
        return self.send_json({"ok": True, "message": msg, "theme": _theme_view(d), "history": _theme_hist(d)})

    def api_sfx_pick(self, name, body):
        """Swap / mute / volume from the SFX tab. Writes sfx_picks.json; the next 'Sound effects plan' applies it."""
        if not self.require_project(name):
            return
        X = sfx_module()
        d = project_dir(name)
        b = body or {}
        key = str(b.get("key") or "")
        what = b.get("what")
        picks = X.load_picks(d)
        if what == "reset":
            picks = {"pins": {}, "mute": [], "volume": {}, "range": {}}
        elif not key:
            return self.send_json({"error": "no cue given"}, 400)
        elif what == "pin":
            sid = str(b.get("sound") or "")
            lib = X.Library(X.library_dir(BASE))
            if b.get("fetch") and b.get("candidate"):       # a Freesound result chosen in the Swap dialog: import it now
                cand = b["candidate"]
                try:
                    prov = X.FreesoundProvider(X.load_key(BASE), lib.root)
                    cand = dict(cand, preview=cand.get("preview"))
                    entry = prov.fetch(cand, lib, max_len=30.0)   # keep up to 30 s so you can pick the part you want
                    sid = entry["id"]
                except Exception as e:
                    return self.send_json({"error": "could not fetch that sound: %s" % e}, 400)
            if not lib.get(sid):
                return self.send_json({"error": "that sound is not in the library"}, 400)
            picks["pins"][key] = sid
        elif what == "unpin":
            picks["pins"].pop(key, None)
        elif what == "mute":
            if key not in picks["mute"]:
                picks["mute"].append(key)
        elif what == "unmute":
            picks["mute"] = [k for k in picks["mute"] if k != key]
        elif what == "range":
            try:
                a, z = float(b.get("start")), float(b.get("end"))
            except (TypeError, ValueError):
                return self.send_json({"error": "start and end must be numbers (seconds)"}, 400)
            if z - a < 0.05:
                return self.send_json({"error": "the chosen part must be at least 0.05 s long"}, 400)
            picks["range"][key] = {"start": round(max(0.0, a), 3), "end": round(z, 3)}
        elif what == "unrange":
            picks["range"].pop(key, None)
        elif what == "volume":
            try:
                v = max(0.0, min(1.5, float(b.get("volume"))))
            except (TypeError, ValueError):
                return self.send_json({"error": "volume must be a number from 0 to 1.5"}, 400)
            picks["volume"][key] = v
        else:
            return self.send_json({"error": "unknown action"}, 400)
        X.save_picks(d, picks)
        return self.send_json({"ok": True})

    def api_sfx_demo(self, name, body):
        if not self.require_project(name):
            return
        A = authoring_module()
        return self.send_json({"ok": True, "message": A.demo_sfx_cues(project_dir(name))})

    def api_scenes_demo(self, name):
        if not self.require_project(name):
            return
        return self.send_json({"ok": True, "message": authoring_module().demo_briefs(project_dir(name))})

    def api_scenes_fixprompt(self, name):
        if not self.require_project(name):
            return
        return self.send_json({"text": authoring_module().fix_prompt_text(project_dir(name))})

    def api_run(self, name, body):
        if not self.require_project(name):
            return
        ensure_engine(name)
        step = (body or {}).get("step")
        if step == "scenesheet" and not engine_has_scenesheet(name) and os.path.isfile(ENGINE_SRC):
            sync_engine_files(name)
        if step == "preview_tl" and not engine_has_preview(name) and os.path.isfile(ENGINE_SRC):
            sync_engine_files(name)
        if step in STANDALONE_STEPS and not os.path.isfile(os.path.join(project_dir(name), step + ".py")) and os.path.isfile(ENGINE_SRC):
            sync_engine_files(name)          # R7: a project made before R7 gets the benchmark module the first time
        if step not in ("init", "subs", "index", "sheets", "comic", "collect", "tts", "review",
                        "premiere", "videopad", "video", "srt", "tiktok", "check", "demo",
                        "timeline", "remotion", "scenes", "preview", "sfx", "scenesheet", "r7_bench", "r7_cache", "caption_preview", "captions_export", "preview_tl", "motion_plates", "character_sheet", "character_preview", "edit", "edit_premiere", "edit_videopad", "edit_words", "edit_sheets", "edit_voice", "brief_collect"):
            return self.send_json({"error": "unknown step: %s" % step}, 400)
        flags = (body or {}).get("flags") or {}
        args = []
        for f in ("preview", "force", "yes", "retry", "pick", "simple", "demo", "portrait", "all", "draft", "plan", "sample", "test_overlay", "captions", "no_captions", "whisper", "no_whisper"):
            if flags.get(f):
                args.append("--" + (f.replace("_", "-") if f in ("no_captions", "no_whisper") else f))
        if flags.get("import"):
            args.append("--import")
        for k, flag in (("engine", "--engine"), ("only", "--only"), ("range", "--range"),
                        ("video", "--video"), ("json", "--json"),
                        ("seconds", "--seconds"), ("concurrency", "--concurrency"),
                        ("styles", "--styles"), ("aspects", "--aspects"), ("format", "--format"), ("preset", "--preset"), ("codec", "--codec"), ("source", "--source"), ("part", "--part"), ("segment", "--segment")):
            if flags.get(k):
                args += [flag, str(flags[k])]
        with ACTIVE_LOCK:
            if ACTIVE.get(name):
                return self.send_json({"error": "This project already has a step running.",
                                       "job": ACTIVE.get(name)}, 409)
        jid = start_job(name, step, args)
        return self.send_json({"job": jid})

    def _start_collect_job(self, name, args):
        ensure_engine(name)
        with ACTIVE_LOCK:
            if ACTIVE.get(name):
                return self.send_json({"error": "This project already has a step running.",
                                       "job": ACTIVE.get(name)}, 409)
        jid = start_job(name, "collect_one", args)
        return self.send_json({"job": jid})

    def api_collect(self, name, body):
        if not self.require_project(name):
            return
        sid = (body or {}).get("id")
        url = (body or {}).get("url")
        rng = (body or {}).get("range")
        if not sid:
            return self.send_json({"error": "Segment id is required."}, 400)
        if not url:
            return self.send_json({"error": "URL is required."}, 400)
        args = ["--id", sid, "--url", url]
        if rng:
            args += ["--range", rng]
        return self._start_collect_job(name, args)

    def api_skip(self, name, body):
        if not self.require_project(name):
            return
        sid = (body or {}).get("id")
        if not sid:
            return self.send_json({"error": "Segment id is required."}, 400)
        return self._start_collect_job(name, ["--id", sid, "--skip"])

    def api_upload(self, name, qs):
        if not self.require_project(name):
            return
        folder = q1(qs, "folder", "footage")
        if folder not in ("footage", "images", "music", "root", "edit"):
            return self.send_json({"error": "folder must be footage, images, music, root or edit"}, 400)
        fname = os.path.basename(q1(qs, "name", "") or "upload.bin")
        attach_id = q1(qs, "id", "")
        d = project_dir(name)
        if not attach_id:
            return self._stream_upload(d, folder, fname)
        if attach_id:
            ensure_engine(name)
            ext = os.path.splitext(fname)[1].lower()
            tmp_dir = os.path.join(d, "_uploads")
            os.makedirs(tmp_dir, exist_ok=True)
            tmp = os.path.join(tmp_dir, uuid.uuid4().hex + ext)
            got = self._body_to_file(tmp)          # chunked: a dropped multi-GB clip is never held in memory
            if got <= 0:
                for junk in (tmp,):
                    try:
                        os.remove(junk)
                    except OSError:
                        pass
                try:
                    os.rmdir(tmp_dir)
                except OSError:
                    pass
                return self.send_json({"error": "no file data received" if got == 0 else "upload was cut off - try again"}, 400)
            rc, out, err = run_sync(name, ["collect_one", "--id", attach_id, "--file", tmp])
            try:
                os.remove(tmp)
                os.rmdir(tmp_dir)
            except OSError:
                pass
            return self.send_json({"ok": rc == 0, "stdout": out[-1500:], "stderr": err[-1500:]})

    def api_rigchars_import(self, name, qs):
        """D1: a rig kit zip (one character or a cast) straight from the rig HTML's export. The body is the zip."""
        CK, _CP = rigchars_modules()
        d = project_dir(name)
        tmp_dir = os.path.join(d, "_uploads")
        os.makedirs(tmp_dir, exist_ok=True)
        tmp = os.path.join(tmp_dir, uuid.uuid4().hex + ".zip")
        got = self._body_to_file(tmp)
        try:
            if got <= 0:
                return self.send_json({"error": "no file data received" if got == 0 else "upload was cut off - try again"}, 400)
            try:
                rep = CK.import_kit(d, BASE, tmp, source=os.path.basename(q1(qs, "name", "") or "upload.zip"))
            except CK.KitError as e:
                return self.send_json({"error": str(e)}, 400)
            return self.send_json({"ok": True, "report": rep, "view": rigchars_view(name)})
        finally:
            for junk in (tmp,):
                try:
                    os.remove(junk)
                except OSError:
                    pass
            try:
                os.rmdir(tmp_dir)
            except OSError:
                pass

    def _body_to_file(self, dest):
        """Write the request body to `dest` in 1 MB chunks. -> bytes written, 0 = empty body, -1 = cut off."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return 0
        left = n
        with open(dest, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        return n if left == 0 else -1

    def _stream_upload(self, d, folder, fname):
        """Write the upload to disk in chunks so multi-GB films don't fill memory."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return self.send_json({"error": "no file data received"}, 400)
        if folder == "root":
            # the film itself: "Extract subtitles" and single-film recaps look in the project root
            if not fname.lower().endswith(VIDEO_EXTS + COMIC_EXTS):
                return self.send_json({"error": "Only video files or comic files (.cbz .cbr .pdf) can go in the project root."}, 400)
            dest = os.path.join(d, fname)
        else:
            sub = os.path.join("edit", "sources") if folder == "edit" else folder      # F1: Edit sources
            os.makedirs(os.path.join(d, sub), exist_ok=True)
            dest = os.path.join(d, sub, fname)
        tmp = dest + ".part"
        left = n
        with open(tmp, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left > 0:
            os.remove(tmp)
            return self.send_json({"error": "upload was cut off - try again"}, 400)
        os.replace(tmp, dest)
        return self.send_json({"ok": True, "file": fname if folder == "root" else os.path.join(folder, fname)})

    def api_sync(self, name):
        if not self.require_project(name):
            return
        if not os.path.isfile(ENGINE_SRC):
            return self.send_json({"error": "No engine source at _template/recap.py"}, 500)
        sync_engine_files(name)
        return self.send_json({"ok": True})

    def api_open(self, name):
        if not self.require_project(name):
            return
        sub = ""
        try:
            sub = str((self.read_json_body() or {}).get("sub") or "")
        except Exception:
            sub = ""
        target = os.path.abspath(project_dir(name))
        if sub in ("film_pack", "manual_pack", "scenes", "sheets", "sheets/review", "motion_plates", "motion_plates/test_overlays") and os.path.isdir(os.path.join(target, sub)):
            target = os.path.join(target, sub)
        try:
            os.startfile(target)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)
        return self.send_json({"ok": True})

    def api_save_keys(self, body):
        updates = {k: v for k, v in (body or {}).items() if k in KEY_NAMES and isinstance(v, str)}
        if not updates:
            return self.send_json({"error": "nothing to save"}, 400)
        try:
            save_keys(updates)
        except ValueError as e:
            return self.send_json({"error": str(e)}, 400)
        except Exception as e:
            return self.send_json({"error": "Could not write keys.env: %s" % e}, 500)
        return self.send_json({"ok": True, "keys": keys_overview(), "tools": tools_status()})

    def api_voicelab_say(self, body):
        engine = str(body.get("engine") or "edge")
        text = str(body.get("text") or "").strip()
        if engine not in LAB_ENGINES:
            return self.send_json({"error": "unknown engine"}, 400)
        if not text:
            return self.send_json({"error": "Type some text first."}, 400)
        if len(text) > 5000:
            return self.send_json({"error": "Too long for a preview (max 5000 characters)."}, 400)
        tts = {k: v for k, v in (body.get("tts") or {}).items()
               if isinstance(k, str) and k.startswith(LAB_KEYS) and isinstance(v, (str, int, float, bool))}
        try:
            os.makedirs(os.path.join(LAB_DIR, "out"), exist_ok=True)
            dst = os.path.join(LAB_DIR, "recap.py")
            if not os.path.isfile(dst) or os.path.getsize(dst) != os.path.getsize(ENGINE_SRC):
                shutil.copyfile(ENGINE_SRC, dst)
            pj = os.path.join(LAB_DIR, "project.json")
            if not os.path.isfile(pj):
                with open(pj, "w", encoding="utf-8") as f:
                    json.dump({"module": "movie_recap"}, f)
            proj = str(body.get("project") or "")
            if proj and not body.get("raw") and os.sep not in proj and "/" not in proj and os.path.isdir(project_dir(proj)):
                # per-segment audition: say the line the way the project's voice-over will (project dictionary over global)
                try:
                    text = pronounce_module().apply(text, project_dir(proj), engine)
                except Exception:
                    pass
            uid = "%d_%s" % (int(time.time() * 1000), uuid.uuid4().hex[:6])
            tf, cf = os.path.join(LAB_DIR, uid + ".txt"), os.path.join(LAB_DIR, uid + ".json")
            out = os.path.join(LAB_DIR, "out", "lab_%s.mp3" % uid)
            with open(tf, "w", encoding="utf-8") as f:
                f.write(text)
            with open(cf, "w", encoding="utf-8") as f:
                json.dump(tts, f)
            env = dict(os.environ)
            env["PYTHONUNBUFFERED"] = "1"
            env["PYTHONIOENCODING"] = "utf-8"
            env["RECAP_NONINTERACTIVE"] = "1"
            if body.get("raw") or proj:
                env["RECAP_NO_PRONOUNCE"] = "1"      # R9.2 Test word: speak the typed respelling as it is (an audition is already respelled above)
            r = subprocess.run([PY, "recap.py", "say", "--engine", engine, "--text-file", tf,
                                "--tts-file", cf, "--out", out], cwd=LAB_DIR, env=env, timeout=1500,
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            for x in (tf, cf):
                try:
                    os.remove(x)
                except OSError:
                    pass
            log = r.stdout.decode("utf-8", "replace")
            if r.returncode != 0 or not os.path.isfile(out):
                lines = [l.strip() for l in log.splitlines() if l.strip() and "@@" not in l]
                err = [l for l in lines if "ERROR" in l or "[!]" in l] or lines[-3:]
                return self.send_json({"error": " ".join(err)[:500] or "The voice engine failed."}, 502)
            olds = sorted(glob.glob(os.path.join(LAB_DIR, "out", "lab_*.mp3")), key=os.path.getmtime)[:-40]
            for x in olds:
                try:
                    os.remove(x)
                except OSError:
                    pass
            return self.send_json({"url": "/api/voicelab/audio/" + os.path.basename(out),
                                   "name": os.path.basename(out), "bytes": os.path.getsize(out)})
        except subprocess.TimeoutExpired:
            return self.send_json({"error": "Timed out (the first Kokoro / Chatterbox / Pocket run downloads its model - try again)."}, 504)
        except Exception as e:
            return self.send_json({"error": str(e)}, 500)

    def api_voice_upload(self, qs):
        """Save a reference clip into voices/ (used for voice cloning)."""
        fname = safe_name(os.path.basename(q1(qs, "name", "") or "voice.wav"))
        if not fname.lower().endswith(VOICE_EXTS):
            return self.send_json({"error": "Use a .wav .mp3 .flac .m4a or .ogg file."}, 400)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except Exception:
            n = 0
        if n <= 0:
            return self.send_json({"error": "no file data received"}, 400)
        if n > 100 * 1024 * 1024:
            return self.send_json({"error": "That file is too big for a reference clip (max 100 MB). "
                                            "5-15 seconds is all the model needs."}, 400)
        os.makedirs(VOICES_DIR, exist_ok=True)
        dest = os.path.join(VOICES_DIR, fname)
        tmp = dest + ".part"
        left = n
        with open(tmp, "wb") as f:
            while left > 0:
                chunk = self.rfile.read(min(1 << 20, left))
                if not chunk:
                    break
                f.write(chunk)
                left -= len(chunk)
        if left > 0:
            os.remove(tmp)
            return self.send_json({"error": "upload was cut off - try again"}, 400)
        os.replace(tmp, dest)
        note = ""
        # Pocket TTS reads plain 16-bit WAV most reliably: convert anything else to WAV right here.
        wav_name, converted = to_clean_wav(dest)
        if converted:
            fname = wav_name
            note = "Converted to WAV automatically."
        elif not dest.lower().endswith(".wav"):
            note = ("Saved, but ffmpeg could not convert it to WAV. Pocket TTS may need a WAV: see "
                    "voices/README.txt for the one-line ffmpeg command.")
        return self.send_json({"ok": True, "file": fname, "voice_files": voice_files(), "note": note})

    def api_elevenlabs_voices(self):
        key = get_first_key("ELEVENLABS_API_KEY")
        if not key:
            return self.send_json({"error": "No ELEVENLABS_API_KEY in keys.env"}, 400)
        try:
            import requests
            r = requests.get("https://api.elevenlabs.io/v1/voices",
                             headers={"xi-api-key": key}, timeout=30)
            if r.status_code != 200:
                return self.send_json({"error": "HTTP %d" % r.status_code,
                                       "detail": r.text[:200]}, 502)
            voices = [v for v in r.json().get("voices", []) if v.get("category") == "premade"]
            out = []
            for v in voices:
                lb = v.get("labels") or {}
                desc = ", ".join(x for x in (lb.get("gender"), lb.get("accent"),
                                             lb.get("description")) if x)
                out.append({"voice_id": v["voice_id"],
                            "name": v["name"] + (("  (" + desc + ")") if desc else "")})
            return self.send_json({"voices": out})
        except Exception as e:
            return self.send_json({"error": str(e)}, 502)


def main():
    port = 7860
    server = None
    while port < 7900:
        try:
            server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            port += 1
    if server is None:
        print("Could not find a free port.")
        sys.exit(1)
    url = "http://127.0.0.1:%d" % port
    print("=" * 60)
    print("  Recap Studio")
    print("  Open your browser at:  %s" % url)
    print("  Press Ctrl+C here (or close this window) to stop.")
    print("=" * 60)
    if "--no-browser" not in sys.argv:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()







