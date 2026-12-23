#!/usr/bin/env python3
"""F1: the sources of an edit: footage of ANY kind (video in any container / codec / size / frame rate / orientation, still images,
audio files), their word timings (Whisper) and the transcript view with word indexes (gameplan sections 36.1, 36.9).

Originals are never touched: a file is COPIED into `edit/sources/` (unless it already lives there) and described in `edit.json`
`sources`. Word timings are cached in `edit/transcripts/<id>.words.json`:

    {"version": 1, "source": "s1", "method": "whisper", "model": "base", "key": "<file signature|model|language>",
     "words": [{"w": "hello", "s": 0.52, "e": 0.81}, ...]}

A word is addressed as "<source id>:<index>" (e.g. "s1:231"); the index is its position in that list. Sources without speech
(images, silent clips) have no words. Stdlib + ffprobe / ffmpeg; Whisper (faster-whisper) is optional.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess

import edit_revisions as R
import edit_schema as S

VIDEO_EXTS = (".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".ts", ".mts", ".m2ts", ".wmv", ".flv", ".mpg", ".mpeg", ".3gp", ".ogv", ".mxf", ".vob")
IMAGE_EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff")
AUDIO_EXTS = (".mp3", ".wav", ".m4a", ".flac", ".ogg", ".aac", ".opus", ".wma", ".aiff", ".aif")


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def probe(path):
    """-> {kind, dur, w, h, fps, has_audio} from ffprobe, or None when the file is not media. Rotation is applied to w / h."""
    r = _run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path])
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        return None
    vs = [s for s in d.get("streams", []) if s.get("codec_type") == "video"]
    au = [s for s in d.get("streams", []) if s.get("codec_type") == "audio"]
    if not vs and not au:
        return None
    info = {"w": 0, "h": 0, "fps": 0.0, "has_audio": bool(au), "dur": 0.0}
    try:
        info["dur"] = float((d.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        pass
    if vs:
        v = vs[0]
        info["w"], info["h"] = int(v.get("width") or 0), int(v.get("height") or 0)
        rot = 0
        try:
            rot = int(float((v.get("tags") or {}).get("rotate") or 0))
            for sd in (v.get("side_data_list") or []):
                if "rotation" in sd:
                    rot = int(float(sd["rotation"]))
        except (TypeError, ValueError):
            rot = 0
        if abs(rot) % 180 == 90:                      # ffmpeg turns the picture upright; the frame size we report must match
            info["w"], info["h"] = info["h"], info["w"]
        for k in ("avg_frame_rate", "r_frame_rate"):
            try:
                a, _, b = str(v.get(k) or "0/1").partition("/")
                f = float(a) / float(b or 1)
                if f > 0:
                    info["fps"] = round(f, 3)
                    break
            except (ValueError, ZeroDivisionError):
                continue
    return info


def kind_of(path, info=None):
    ext = os.path.splitext(path)[1].lower()
    if ext in IMAGE_EXTS:
        return "image"
    if ext in VIDEO_EXTS:
        return "video"
    if ext in AUDIO_EXTS:
        return "audio"
    info = info or probe(path)                         # unknown extension: ffprobe decides
    if not info:
        return None
    return "video" if info["w"] else "audio"


def _safe_name(name):
    base = re.sub(r"[^\w.\- ]+", "_", os.path.basename(name), flags=re.UNICODE).strip(" .") or "file"
    return base


def _sig(path):
    st = os.stat(path)
    return "%d|%d" % (st.st_size, st.st_mtime_ns)


def _unique(folder, name):
    stem, ext = os.path.splitext(name)
    out, n = os.path.join(folder, name), 2
    while os.path.exists(out):
        out = os.path.join(folder, "%s_%d%s" % (stem, n, ext))
        n += 1
    return out


def _describe(root, rel_file, edit):
    """A source record for a file already inside the project (rel_file uses /)."""
    full = os.path.join(root, *rel_file.split("/"))
    info = probe(full)
    kind = kind_of(full, info)
    if kind is None:
        return None, "%s is not a video, an image or an audio file that ffprobe can read." % os.path.basename(full)
    if kind == "image" and not info:
        return None, "%s could not be read as an image." % os.path.basename(full)
    s = {"id": S.new_source_id(edit), "file": rel_file, "name": os.path.basename(full), "kind": kind,
         "dur": round((info or {}).get("dur", 0.0), 3) if kind != "image" else 0.0,
         "w": (info or {}).get("w", 0), "h": (info or {}).get("h", 0), "fps": (info or {}).get("fps", 0.0),
         "has_audio": bool((info or {}).get("has_audio")) and kind != "image", "words": None, "sig": _sig(full)}
    return s, ""


def register(root, path, fps_default=24, copy=True):
    """Adds one file as a source. `path` may be absolute (copied in, original untouched) or already under edit/sources/.
    -> (source or None, message). Saves edit.json + a revision entry."""
    edit = S.load(root, fps_default)
    src_dir = os.path.join(root, S.SOURCES_DIR)
    os.makedirs(src_dir, exist_ok=True)
    full = path if os.path.isabs(path) else os.path.join(root, path)
    if not os.path.isfile(full):
        return None, "That file does not exist: %s" % path
    inside = os.path.abspath(full).startswith(os.path.abspath(src_dir) + os.sep)
    if not inside:
        # the same file twice (same name, size and time as a copy we already hold) is not imported again
        sig = _sig(full)
        for s in edit["sources"]:
            if s.get("sig") == sig and s.get("name") == _safe_name(full):
                return s, "%s is already a source (%s)." % (s["name"], s["id"])
        dest = _unique(src_dir, _safe_name(full))
        shutil.copy2(full, dest)
        full = dest
    rel = os.path.relpath(full, root).replace(os.sep, "/")
    for s in edit["sources"]:
        if s["file"] == rel:
            return s, "%s is already a source (%s)." % (s["name"], s["id"])
    s, why = _describe(root, rel, edit)
    if s is None:
        if not inside:
            try:
                os.remove(full)
            except OSError:
                pass
        return None, why
    edit["sources"].append(s)
    res = R.commit(root, edit, by="you", desc="imported %s as %s (%s)" % (s["name"], s["id"], s["kind"]), fps_default=fps_default)
    return S.source_by_id(res["edit"], s["id"]), ""


def scan(root, fps_default=24):
    """Registers every file in edit/sources/ that is not a source yet. -> (added sources, messages)."""
    src_dir = os.path.join(root, S.SOURCES_DIR)
    added, msgs = [], []
    if not os.path.isdir(src_dir):
        return added, msgs
    known = {s["file"] for s in S.load(root, fps_default)["sources"]}
    for name in sorted(os.listdir(src_dir)):
        full = os.path.join(src_dir, name)
        rel = S.SOURCES_DIR.replace(os.sep, "/") + "/" + name
        if not os.path.isfile(full) or name.startswith(".") or name.endswith((".part", ".tmp")) or rel in known:
            continue
        s, why = register(root, full, fps_default)
        if s:
            added.append(s)
        elif why:
            msgs.append(why)
    return added, msgs


# ------------------------------------------------------------------------------------------------------- words
def words_path(root, sid):
    return os.path.join(root, S.WORDS_DIR, "%s.words.json" % sid)


def load_words(root, sid):
    try:
        with open(words_path(root, sid), encoding="utf-8-sig") as f:
            d = json.load(f)
        w = d.get("words")
        if isinstance(w, list):
            return [x for x in w if isinstance(x, dict) and "w" in x and "s" in x and "e" in x]
    except (OSError, ValueError):
        pass
    return []


def _write_words(root, sid, method, model, key, words):
    p = words_path(root, sid)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "source": sid, "method": method, "model": model, "key": key, "words": words}, f, ensure_ascii=False)


def _attach_words(root, sid, fps_default=24):
    edit = S.load(root, fps_default)
    s = S.source_by_id(edit, sid)
    if s is None:
        return
    rel = S.WORDS_DIR.replace(os.sep, "/") + "/%s.words.json" % sid
    if s.get("words") != rel:
        s["words"] = rel
        R.commit(root, edit, by="you", desc="word timings added to %s" % sid, fps_default=fps_default)


def transcribe(root, sid, model="base", language="", force=False, hook=None, fps_default=24):
    """Whisper word timings for one source. `hook(path, model, language)` -> [(start, end, text)] replaces Whisper (tests).
    -> (word count or None, message)."""
    edit = S.load(root, fps_default)
    s = S.source_by_id(edit, sid)
    if s is None:
        return None, "There is no source %s." % sid
    if s["kind"] == "image" or not s.get("has_audio"):
        return 0, "%s (%s) has no speech to transcribe." % (sid, s.get("name"))
    full = os.path.join(root, *s["file"].split("/"))
    key = hashlib.sha1(("%s|%s|%s|v1" % (_sig(full), model, language)).encode()).hexdigest()[:12]
    try:
        with open(words_path(root, sid), encoding="utf-8-sig") as f:
            cached = json.load(f)
        if not force and cached.get("key") == key and cached.get("words"):
            _attach_words(root, sid, fps_default)
            return len(cached["words"]), "%s: word timings already up to date (%d words)." % (sid, len(cached["words"]))
    except (OSError, ValueError):
        pass
    if hook is None:
        import wordtimes
        timed = wordtimes.whisper_words(full, model, language)
    else:
        timed = hook(full, model, language)
    if not timed:
        return None, ("%s: no word timings. Whisper is not installed or heard no speech. Install it with: pip install faster-whisper "
                      "(or import a transcript as a words list)." % sid)
    words = [{"w": t.strip(), "s": round(float(a), 3), "e": round(float(b), 3)} for a, b, t in timed if str(t).strip()]
    _write_words(root, sid, "whisper", model, key, words)
    _attach_words(root, sid, fps_default)
    return len(words), "%s: %d words timed." % (sid, len(words))


def import_words(root, sid, text, fps_default=24):
    """A transcript you already have: JSON [{"w","s","e"}, ...] (seconds). -> (word count or None, message)."""
    edit = S.load(root, fps_default)
    if S.source_by_id(edit, sid) is None:
        return None, "There is no source %s." % sid
    try:
        d = json.loads(text)
        if isinstance(d, dict):
            d = d.get("words")
        words = [{"w": str(x["w"]).strip(), "s": round(float(x["s"]), 3), "e": round(float(x["e"]), 3)} for x in d if str(x["w"]).strip()]
    except (ValueError, KeyError, TypeError):
        return None, 'That is not a words list. Expected JSON like [{"w": "hello", "s": 0.5, "e": 0.8}, ...] (seconds).'
    if not words:
        return None, "The list has no words."
    prev = -1.0
    for x in words:
        if x["e"] < x["s"] or x["s"] < prev - 0.001:
            return None, "The words must be in time order (problem near '%s' at %.2fs)." % (x["w"], x["s"])
        prev = x["s"]
    _write_words(root, sid, "imported", "", "imported", words)
    _attach_words(root, sid, fps_default)
    return len(words), "%s: %d words imported." % (sid, len(words))


def transcript_lines(words, gap=0.7, max_words=16):
    """Words -> readable lines: a new line at a pause longer than `gap` seconds, after `max_words` words, or after . ! ?"""
    lines, cur = [], []
    for i, w in enumerate(words):
        if cur and (w["s"] - words[i - 1]["e"] > gap or len(cur) >= max_words or re.search(r"[.!?…]$", words[i - 1]["w"])):
            lines.append(cur)
            cur = []
        cur.append(i)
    if cur:
        lines.append(cur)
    out = []
    for idxs in lines:
        out.append({"i0": idxs[0], "i1": idxs[-1], "s": words[idxs[0]]["s"], "e": words[idxs[-1]]["e"],
                    "text": " ".join(words[i]["w"] for i in idxs)})
    return out


def transcript_text(root, sid, words=None):
    """The transcript as the LLM gets it: one line per phrase, with its first word index and its times, e.g.
       s1 #231-247 12.40-15.10s: so the budget was about a million dollars  (word k of the line has index first + k)."""
    words = words if words is not None else load_words(root, sid)
    return "\n".join("%s #%d-%d %.2f-%.2fs: %s" % (sid, ln["i0"], ln["i1"], ln["s"], ln["e"], ln["text"]) for ln in transcript_lines(words))


def word_at(root, ref):
    """'s1:231' -> {"w","s","e"} or None."""
    try:
        sid, _, n = str(ref).partition(":")
        return load_words(root, sid)[int(n)]
    except (ValueError, IndexError):
        return None


def step_words(rc, args):
    """Step `edit_words`: Whisper word timings for every source with speech (or --only s1,s2). --force redoes them."""
    root = rc.ROOT
    edit = S.load(root, rc.FPS)
    ccfg = rc.CFG.get("captions") if isinstance(rc.CFG.get("captions"), dict) else {}
    ecfg = rc.CFG.get("edit") if isinstance(rc.CFG.get("edit"), dict) else {}
    model = str(ecfg.get("whisper_model") or ccfg.get("whisper_model") or "base")
    if model == "off":
        model = "base"
    lang = str(ccfg.get("language") or "")
    only = [x.strip() for x in str(getattr(args, "only", "") or "").split(",") if x.strip()]
    todo = [s for s in edit["sources"] if s["kind"] != "image" and s.get("has_audio") and (not only or s["id"] in only)]
    if not todo:
        print("No source with speech to transcribe. Import a video or audio file first.")
        return
    for n, s in enumerate(todo, 1):
        print("[%d/%d] %s (%s)..." % (n, len(todo), s["id"], s["name"]))
        _cnt, msg = transcribe(root, s["id"], model, lang, force=bool(getattr(args, "force", False)), fps_default=rc.FPS)
        print("    " + msg)
