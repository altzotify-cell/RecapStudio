#!/usr/bin/env python3
"""F1: the Edit module's edit decision list, `edit/edit.json` (gameplan section 36.1).

`edit.json` is the ONE source of truth of an edit. `edit_compile.py` turns it into the ordinary `timeline.json`, so Remotion,
the live preview and the exports keep reading what they read today.

    {"version": 1, "fps": 30, "rev": 12, "next_item": 15, "next_source": 3,
     "sources": [{"id": "s1", "file": "edit/sources/raw1.mp4", "name": "raw1.mp4", "kind": "video", "dur": 63.2,
                  "w": 1920, "h": 1080, "fps": 29.97, "has_audio": true, "words": "edit/transcripts/s1.words.json"}],
     "voice": {"mode": "original", "options": []},
     "tracks": ["V1", "V2", "A1", "A2", "A3", "G1", "C1"],
     "items": [{"id": "i_014", "track": "V1", "src": "s1", "in": 12.4, "out": 18.9, "speed": 1, "vol": 1,
                "fit": "blur-fill", "lock": false, "by": "llm", "anchor": null, "voice": "original"}]}

* Every item has a STABLE id (never reused), so diffs and locks survive edits.
* In F1 only the picture track V1 is compiled. V1 is a SEQUENCE: items play one after the other in list order (ripple), so an
  item's start on the film is derived (`rows()`), never stored. The other tracks are reserved in the schema for F3.
* An image item has `dur` (seconds) instead of in / out. Audio files can be sources but cannot sit on V1.
* `anchor` {"word": "s1:231", "offset": -0.1} places an item of another track on a word; it is resolved at compile time (F3).
* `voice.mode` is "original" (the source audio is the voice). `voice.options` and per-item `voice` are reserved for F4.

F3 (section 36.12): every item has a `kind` (default from its track) and the other tracks are compiled.
  V2  clip       b-roll: the picture of a source (video / still) shown OVER the V1 picture; the V1 voice goes on.
  G1  scene      a motion plate: {"brief", "composition", "data"}; the scene code is written like any scene (scenes/<id>.tsx)
  G1  captions   {"look": karaoke | bold | clean | pill | oneword | off} for that span (`edit["captions"]["look"]` = whole film)
  C1  character  {"character": "skater", "pos", "size", "speaker", "cues": [{"action": "wave", "at": 1.2}]}
  A2  music      {"src": audio source, "in", "at", "dur", "vol", "fade_in", "fade_out", "loop"}
  A3  sfx        {"sound": "impact/hit-01", "vol", "mute"}
  Timing of V2 / G1 / C1 / A3 items: `at` (film seconds) or `anchor` (a word), `dur` seconds, or `until` (an anchor for the end).
  A1 is reserved for the replacement voice (F4).
G1 (section 37) adds kind `layout` on track G1: screen_face | screen_zoom | split | face_only over the facecam (see freestyle.py); sources may carry `role`.
Stdlib only. Plain-English problems, never a traceback.
"""
import json
import os
import re
import shutil
import tempfile

VERSION = 1
EDIT_DIR = "edit"
EDIT_FILE = os.path.join(EDIT_DIR, "edit.json")
SOURCES_DIR = os.path.join(EDIT_DIR, "sources")
WORDS_DIR = os.path.join(EDIT_DIR, "transcripts")
TRACKS = ("V1", "V2", "A1", "A2", "A3", "G1", "C1")
COMPILED_TRACKS = ("V1", "V2", "A2", "A3", "G1", "C1")      # F1: V1; F3: the rest (A1 = replacement voice, F4)
ITEM_KINDS = ("clip", "scene", "captions", "character", "sfx", "music", "layout")
TRACK_KINDS = {"V1": ("clip",), "V2": ("clip",), "G1": ("scene", "captions", "layout"), "C1": ("character",), "A2": ("music",), "A3": ("sfx",), "A1": ()}
DEFAULT_KIND = {"V1": "clip", "V2": "clip", "G1": "scene", "C1": "character", "A2": "music", "A3": "sfx", "A1": "clip"}
CAPTION_LOOKS = ("karaoke", "bold", "clean", "pill", "oneword", "off")
COMPOSITIONS = ("overlay", "inset", "replace")
POSITIONS = ("left", "center", "right")
SIZES = ("s", "m", "l")
SCENE_DEFAULT_SECONDS = 4.0
SFX_MAX_SECONDS = 1e5
KINDS = ("video", "image", "audio")
FIT_MODES = ("fill", "fit", "blur-fill")
SPEED_MIN, SPEED_MAX = 0.25, 4.0
IMAGE_DEFAULT_SECONDS = 4.0
KNOWN_ITEM_KEYS = ("id", "track", "kind", "src", "in", "out", "dur", "speed", "vol", "fit", "lock", "by", "anchor", "voice", "at", "until",
                   "brief", "composition", "data", "look", "character", "pos", "size", "speaker", "cues", "sound", "mute", "fade_in",
                   "fade_out", "loop", "layout", "screen", "screen_in", "screen_speed", "shape", "corner", "bubble", "border", "face_x", "hide_silent", "zoom", "zoom_to", "highlight", "clicks", "say", "voice_fit", "voice_dur", "voice_key", "voice_in", "voice_out", "shot")
VOICE_ENGINES = ("tone", "edge", "kokoro", "chatterbox", "pocket", "elevenlabs", "minimax")   # F4: tone = a beep per word (offline timing check)
VOICE_FITS = ("auto", "grow", "fit")
VOICE_TOL = 0.15                # auto: a voice within 15% of the picture's length is stretched to fit it, otherwise the picture follows the voice
VOICE_TEMPO_MIN, VOICE_TEMPO_MAX = 0.5, 2.0


def empty(fps=24):
    return {"version": VERSION, "fps": int(fps), "rev": 0, "next_item": 1, "next_source": 1, "sources": [],
            "voice": {"mode": "original", "options": []}, "captions": {"look": ""}, "tracks": list(TRACKS), "items": []}


def fmt_t(s):
    """12.4 -> '0:12.4', 75.25 -> '1:15.2' (plain words in revision lines)."""
    try:
        s = float(s)
    except (TypeError, ValueError):
        return "?"
    m, sec = divmod(max(0.0, s), 60)
    return "%d:%04.1f" % (int(m), sec)


def _num(v, default, lo, hi, notes=None, label=""):
    try:
        x = float(v)
        if x != x:                                   # NaN
            raise ValueError
    except (TypeError, ValueError):
        if notes is not None and v is not None:
            notes.append("%s '%s' is not a number; using %s." % (label, v, default))
        return default
    if x < lo or x > hi:
        if notes is not None:
            notes.append("%s %s is outside %s to %s; using %s." % (label, x, lo, hi, min(hi, max(lo, x))))
        return min(hi, max(lo, x))
    return x


def norm_anchor(a, notes, lbl, what="anchor"):
    if a is None:
        return None
    if isinstance(a, dict) and re.match(r"^[A-Za-z0-9_\-]+:\d+$", str(a.get("word") or "")):
        return {"word": str(a["word"]), "offset": round(_num(a.get("offset", 0.0), 0.0, -30.0, 30.0, notes, lbl + " " + what + " offset"), 3)}
    notes.append("%s: %s must look like {\"word\": \"s1:231\", \"offset\": -0.1}; dropped." % (lbl, what))
    return None


def _norm_other(out, it, notes, lbl):
    """Fields of the F3 item kinds (everything that is not a plain clip)."""
    kind = out["kind"]
    if "at" in it and it["at"] is not None:
        out["at"] = round(_num(it["at"], 0.0, 0.0, 1e6, notes, lbl + " at"), 3)
    if "until" in it:
        out["until"] = norm_anchor(it.get("until"), notes, lbl, "until")
    if kind in ("scene", "captions", "character", "layout"):
        out["dur"] = round(_num(it.get("dur", SCENE_DEFAULT_SECONDS), SCENE_DEFAULT_SECONDS, 0.2, 3600.0, notes, lbl + " dur"), 3)
    if kind == "scene":
        out["brief"] = str(it.get("brief") or "").strip()
        comp = str(it.get("composition") or "").strip().lower()
        out["composition"] = comp if comp in COMPOSITIONS or comp == "" else ""
        if comp and comp not in COMPOSITIONS:
            notes.append("%s: composition '%s' is not one of %s; using the default." % (lbl, comp, ", ".join(COMPOSITIONS)))
        out["data"] = it.get("data") if isinstance(it.get("data"), dict) else {}
    elif kind == "captions":
        look = str(it.get("look") or "").strip().lower()
        out["look"] = look
        if look and look not in CAPTION_LOOKS:
            notes.append("%s: caption look '%s' is not one of %s." % (lbl, look, ", ".join(CAPTION_LOOKS)))
    elif kind == "character":
        out["character"] = str(it.get("character") or "").strip()
        pos = it.get("pos")
        out["pos"] = pos if pos in POSITIONS else None
        size = str(it.get("size") or "m").lower()
        out["size"] = size if size in SIZES else "m"
        out["speaker"] = bool(it.get("speaker", False))
        cues = []
        for c in (it.get("cues") or []):
            if isinstance(c, dict) and c.get("action"):
                cues.append({"action": str(c["action"]), "at": round(_num(c.get("at", 0.0), 0.0, 0.0, 3600.0, notes, lbl + " cue at"), 3)})
        out["cues"] = cues
    elif kind == "layout":                              # G1 Freestyle (freestyle.py)
        import freestyle
        freestyle.norm_layout(out, it, notes, lbl)
    elif kind == "sfx":
        out["sound"] = str(it.get("sound") or it.get("id_sound") or "").strip().lower()
        out["mute"] = bool(it.get("mute", False))
    elif kind == "music":
        out["fade_in"] = round(_num(it.get("fade_in", 0.0), 0.0, 0.0, 60.0, notes, lbl + " fade_in"), 3)
        out["fade_out"] = round(_num(it.get("fade_out", 0.0), 0.0, 0.0, 60.0, notes, lbl + " fade_out"), 3)
        out["loop"] = bool(it.get("loop", False))
        if "dur" in it and it["dur"] is not None:
            out["dur"] = round(_num(it["dur"], 0.0, 0.1, 36000.0, notes, lbl + " dur"), 3)


def norm_item(it, notes):
    """One item with defaults filled in and values clamped. Unknown keys are kept (later jobs add item kinds)."""
    if not isinstance(it, dict):
        notes.append("an item that is not an object was dropped.")
        return None
    out = dict(it)
    out["id"] = str(it.get("id") or "").strip()
    tr = str(it.get("track") or "V1")
    if tr not in TRACKS:
        notes.append("%s: unknown track '%s'; using V1." % (out["id"] or "?", tr))
        tr = "V1"
    out["track"] = tr
    out["src"] = str(it.get("src") or "").strip()
    lbl = out["id"] or "?"
    kind = str(it.get("kind") or DEFAULT_KIND.get(tr, "clip"))
    if kind not in ITEM_KINDS:
        notes.append("%s: unknown kind '%s'; using %s." % (lbl, kind, DEFAULT_KIND.get(tr, "clip")))
        kind = DEFAULT_KIND.get(tr, "clip")
    out["kind"] = kind
    if "in" in it or "out" in it:
        out["in"] = round(_num(it.get("in"), 0.0, 0.0, 1e6, notes, lbl + " in"), 3)
        out["out"] = round(_num(it.get("out"), 0.0, 0.0, 1e6, notes, lbl + " out"), 3)
    if "dur" in it:
        out["dur"] = round(_num(it.get("dur"), IMAGE_DEFAULT_SECONDS, 0.1, 3600.0, notes, lbl + " dur"), 3)
    out["speed"] = round(_num(it.get("speed", 1.0), 1.0, SPEED_MIN, SPEED_MAX, notes, lbl + " speed"), 4)
    out["vol"] = round(_num(it.get("vol", 1.0), 1.0, 0.0, 2.0, notes, lbl + " vol"), 3)
    fit = it.get("fit", "")
    out["fit"] = fit if fit in FIT_MODES or fit == "" else ""
    if fit not in FIT_MODES and fit not in ("", None):
        notes.append("%s: fit '%s' is not one of %s; using the project default." % (lbl, fit, ", ".join(FIT_MODES)))
    out["lock"] = bool(it.get("lock", False))
    out["by"] = it.get("by") if it.get("by") in ("llm", "you") else "llm"
    out["anchor"] = norm_anchor(it.get("anchor"), notes, lbl)
    out["voice"] = str(it.get("voice") or "original").strip() or "original"
    if tr == "V1":                                     # F4: replacement voice fields
        if out["voice"] != "original":
            out["voice_fit"] = str(it.get("voice_fit") or "auto").lower() if str(it.get("voice_fit") or "auto").lower() in VOICE_FITS else "auto"
        elif "voice_fit" in out:
            out["voice_fit"] = str(it.get("voice_fit") or "") if it.get("voice_fit") in VOICE_FITS else ""
        if "say" in it:
            out["say"] = str(it.get("say") or "").strip()
        for k in ("voice_dur", "voice_in", "voice_out"):
            if it.get(k) is not None:
                out[k] = round(_num(it.get(k), 0.0, 0.0, 1e5, notes, lbl + " " + k), 3)
        if it.get("voice_key") is not None:
            out["voice_key"] = str(it.get("voice_key"))
        if it.get("shot"):                               # G2: the brief's shot this picture was built from
            out["shot"] = re.sub(r"[^A-Za-z0-9_\-]", "", str(it["shot"]))[:12]
    if kind != "clip" or tr == "V2":
        _norm_other(out, it, notes, lbl)
    elif "at" in it and it["at"] is not None:
        out["at"] = round(_num(it["at"], 0.0, 0.0, 1e6, notes, lbl + " at"), 3)
    return out


def norm(edit, fps_default=24):
    """-> (edit, notes). Fills defaults, clamps numbers, hands out ids to items that have none. Never raises on bad data."""
    notes = []
    if not isinstance(edit, dict):
        return empty(fps_default), ["edit.json was not an object; started a new edit."]
    e = dict(edit)
    e["version"] = VERSION
    try:
        e["fps"] = max(1, min(120, int(e.get("fps") or fps_default)))
    except (TypeError, ValueError):
        e["fps"] = int(fps_default)
    e["rev"] = int(e.get("rev") or 0) if str(e.get("rev") or 0).lstrip("-").isdigit() else 0
    srcs = []
    for s in (e.get("sources") or []):
        if isinstance(s, dict) and s.get("id") and s.get("file"):
            s = dict(s)
            s["id"] = str(s["id"])
            if s.get("kind") not in KINDS:
                s["kind"] = "video"
            if s.get("role") is not None:                  # G1: informational roles, "facecam,voice"
                rl = [r for r in re.split(r"[,\s]+", str(s.get("role")).lower()) if r in ("voice", "facecam", "screen", "broll", "music")]
                if rl:
                    s["role"] = ",".join(dict.fromkeys(rl))
                else:
                    s.pop("role", None)
            srcs.append(s)
        else:
            notes.append("a source without an id or file was dropped.")
    e["sources"] = srcs
    v = e.get("voice") if isinstance(e.get("voice"), dict) else {}
    e["voice"] = {"mode": str(v.get("mode") or "original"), "options": list(v.get("options") or [])}
    for k in ("enabled", "last"):                      # F4: switch for replacement voices, the voice last picked in the Edit tab
        if k in v:
            e["voice"][k] = v[k]
    e["tracks"] = list(TRACKS)
    cp = e.get("captions") if isinstance(e.get("captions"), dict) else {}
    look = str(cp.get("look") or "").strip().lower()
    if look and look not in CAPTION_LOOKS:
        notes.append("the caption look '%s' is not one of %s; the film's own style is used." % (look, ", ".join(CAPTION_LOOKS)))
        look = ""
    e["captions"] = {"look": look}
    items = []
    for it in (e.get("items") or []):
        ni = norm_item(it, notes)
        if ni is not None:
            items.append(ni)
    # counters: never below the highest number in use, so an id is never handed out twice
    top_i = max([int(m.group(1)) for it in items for m in [re.match(r"^i_(\d+)$", it["id"])] if m] + [0])
    top_s = max([int(m.group(1)) for s in srcs for m in [re.match(r"^s(\d+)$", s["id"])] if m] + [0])
    try:
        ni_, ns_ = int(e.get("next_item") or 1), int(e.get("next_source") or 1)
    except (TypeError, ValueError):
        ni_, ns_ = 1, 1
    e["next_item"], e["next_source"] = max(ni_, top_i + 1), max(ns_, top_s + 1)
    for it in items:
        if not it["id"]:
            it["id"] = "i_%03d" % e["next_item"]
            e["next_item"] += 1
    e["items"] = items
    return e, notes


def source_by_id(edit, sid):
    for s in edit.get("sources", []):
        if s["id"] == sid:
            return s
    return None


def item_by_id(edit, iid):
    for it in edit.get("items", []):
        if it["id"] == iid:
            return it
    return None


def new_item_id(edit):
    n = max(int(edit.get("next_item") or 1), 1)
    edit["next_item"] = n + 1
    return "i_%03d" % n


def new_source_id(edit):
    n = max(int(edit.get("next_source") or 1), 1)
    edit["next_source"] = n + 1
    return "s%d" % n


def picture_seconds(it, src):
    """Length of the PICTURE part of an item (what in/out/speed or dur say), in seconds."""
    if src and src.get("kind") == "image":
        return float(it.get("dur") or IMAGE_DEFAULT_SECONDS)
    return max(0.0, (float(it.get("out", 0)) - float(it.get("in", 0))) / max(SPEED_MIN, float(it.get("speed") or 1.0)))


def voice_kind(it):
    """'original' | 'tts' | 'file' | 'bad' for the item's voice string."""
    v = str(it.get("voice") or "original").strip()
    if v in ("", "original"):
        return "original"
    if v.startswith("tts:"):
        return "tts"
    if v.startswith("file:"):
        return "file"
    return "bad"


def voice_parts(it):
    """-> (kind, engine, voice): 'tts:edge:en-US-GuyNeural' -> ('tts','edge','en-US-GuyNeural'); 'file:s4' -> ('file','','s4')."""
    k = voice_kind(it)
    v = str(it.get("voice") or "")
    if k == "tts":
        parts = v.split(":", 2)
        return "tts", parts[1].strip().lower() if len(parts) > 1 else "", parts[2].strip() if len(parts) > 2 else ""
    if k == "file":
        return "file", "", v.split(":", 1)[1].strip()
    return k, "", ""


def voice_slot(it, pic):
    """F4: how a MADE replacement voice sits in the item. -> {"seconds": film length, "tempo": speed-up of the voice (1 = natural),
    "grow": the picture follows the voice, "cut": seconds of voice that do not fit (only with fit 'fit' and a tempo limit hit)}.
    No made voice (voice_dur 0) or an original voice: the picture's own length."""
    vd = float(it.get("voice_dur") or 0.0)
    if voice_kind(it) in ("original", "bad") or vd <= 0 or pic <= 0:
        return {"seconds": pic, "tempo": 1.0, "grow": False, "cut": 0.0}
    fit = it.get("voice_fit") or "auto"
    if fit == "grow" or (fit == "auto" and abs(vd / pic - 1.0) > VOICE_TOL):
        return {"seconds": vd, "tempo": 1.0, "grow": True, "cut": 0.0}
    want = vd / pic
    tempo = max(VOICE_TEMPO_MIN, min(VOICE_TEMPO_MAX, want))
    cut = max(0.0, vd / tempo - pic)
    return {"seconds": pic, "tempo": tempo, "grow": False, "cut": cut}


def item_seconds(it, src):
    """Length of an item on the film, in seconds (F4: a made replacement voice can decide it)."""
    pic = picture_seconds(it, src)
    if it.get("track") == "V1" and voice_kind(it) in ("tts", "file"):
        return voice_slot(it, pic)["seconds"]
    return pic


def rows(edit, fps=None):
    """The picture track V1 as a sequence: [{item, src, start, seconds, frames, start_frame}] in list order (ripple: no gaps)."""
    fps = int(fps or edit.get("fps") or 24)
    out, cur = [], 0
    for it in edit.get("items", []):
        if it.get("track") != "V1":
            continue
        src = source_by_id(edit, it["src"])
        secs = item_seconds(it, src)
        frames = max(1, int(round(secs * fps)))
        out.append({"item": it, "src": src, "start": cur / float(fps), "seconds": frames / float(fps), "frames": frames, "start_frame": cur})
        cur += frames
    return out


def validate(edit, root=None):
    """Plain-English problems (empty list = fine). With `root`, also checks that the source files exist."""
    p = []
    seen = set()
    sids = {}
    for s in edit.get("sources", []):
        if s["id"] in sids:
            p.append("source id %s appears twice." % s["id"])
        sids[s["id"]] = s
        if root and not os.path.isfile(os.path.join(root, *s["file"].split("/"))):
            p.append("source %s: the file %s is missing." % (s["id"], s["file"]))
    for it in edit.get("items", []):
        iid = it.get("id") or "?"
        if iid in seen:
            p.append("item id %s appears twice." % iid)
        seen.add(iid)
        kind = it.get("kind") or DEFAULT_KIND.get(it.get("track"), "clip")
        if kind not in TRACK_KINDS.get(it.get("track"), ()):
            p.append("%s: a '%s' item cannot sit on track %s (that track takes: %s)." % (iid, kind, it.get("track"), ", ".join(TRACK_KINDS.get(it.get("track"), ())) or "nothing yet"))
            continue
        a_ = it.get("anchor")
        for an, what in ((a_, "anchor"), (it.get("until"), "until")):
            if an and str(an["word"]).split(":")[0] not in sids:
                p.append("%s: %s points at source '%s' which is not in this edit." % (iid, what, str(an["word"]).split(":")[0]))
        if kind != "clip":
            p += _validate_other(it, kind, iid, sids)
            continue
        s = sids.get(it.get("src"))
        if s is None:
            p.append("%s uses source '%s' which is not in this edit." % (iid, it.get("src")))
            continue
        if it.get("track") in ("V1", "V2") and s["kind"] == "audio":
            p.append("%s: an audio file cannot sit on a picture track (put it on the music track A2)." % iid)
            continue
        if it.get("track") == "V1":
            vk = voice_kind(it)
            if vk == "bad":
                p.append('%s: the voice "%s" is not "original", "tts:<engine>[:<voice>]" or "file:<audio source id>".' % (iid, it.get("voice")))
            elif vk == "tts":
                eng = voice_parts(it)[1]
                if eng not in VOICE_ENGINES:
                    p.append("%s: voice engine '%s' is not one of %s." % (iid, eng, ", ".join(VOICE_ENGINES)))
                if s["kind"] == "image" and not it.get("say"):
                    p.append("%s: a still image with a computer voice needs the text to say." % iid)
            elif vk == "file":
                fs = sids.get(voice_parts(it)[2])
                if fs is None or fs["kind"] == "image" or (fs["kind"] == "video" and not fs.get("has_audio")):
                    p.append("%s: the voice file '%s' is not an audio source (or a video with sound) of this edit." % (iid, voice_parts(it)[2]))
        if s["kind"] == "image":
            if float(it.get("dur") or 0) <= 0:
                p.append("%s: a still image needs a length in seconds (dur)." % iid)
        else:
            a, b = float(it.get("in", 0)), float(it.get("out", 0))
            if b <= a:
                p.append("%s: out (%.2fs) must be after in (%.2fs)." % (iid, b, a))
            elif s.get("dur") and b > float(s["dur"]) + 0.1:
                p.append("%s: ends at %.2fs but source %s is only %.2fs long." % (iid, b, s["id"], float(s["dur"])))
        if it.get("track") == "V2" and it.get("at") is None and not a_:
            p.append("%s: b-roll needs a start: \"at\" (film seconds) or an \"anchor\" (a word)." % iid)
    return p


def _validate_other(it, kind, iid, sids):
    p = []
    if kind in ("scene", "captions", "character", "sfx", "layout") and it.get("at") is None and not it.get("anchor"):
        p.append("%s: needs a start: \"at\" (film seconds) or an \"anchor\" (a word)." % iid)
    if kind == "scene" and not it.get("brief"):
        p.append("%s: a scene needs a brief (what should appear and move)." % iid)
    if kind == "captions" and it.get("look") not in CAPTION_LOOKS:
        p.append("%s: captions need a look: %s." % (iid, ", ".join(CAPTION_LOOKS)))
    if kind == "character" and not it.get("character"):
        p.append("%s: a character item needs the character id (Characters tab)." % iid)
    if kind == "layout":
        import freestyle
        p.extend(freestyle.validate_layout(it, iid, sids))
    if kind == "sfx" and not it.get("sound"):
        p.append("%s: a sound-effect item needs a sound id from the sound library (like impact/hit-01)." % iid)
    if kind == "music":
        s = sids.get(it.get("src"))
        if s is None:
            p.append("%s: music uses source '%s' which is not in this edit." % (iid, it.get("src")))
        elif s["kind"] == "image" or (s["kind"] == "video" and not s.get("has_audio")):
            p.append("%s: source %s has no sound, so it cannot be music." % (iid, it.get("src")))
    return p


def load(root, fps_default=24):
    """The edit as saved (normalised). Missing or unreadable file = an empty edit; an unreadable one is kept as edit.json.bad."""
    path = os.path.join(root, EDIT_FILE)
    if not os.path.isfile(path):
        return empty(fps_default)
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        try:
            shutil.copyfile(path, path + ".bad")
        except OSError:
            pass
        print("[!] edit/edit.json could not be read (%s); it is kept as edit.json.bad and a new edit is started." % e)
        return empty(fps_default)
    e, _notes = norm(d, fps_default)
    return e


def save(root, edit):
    """Atomic write; the previous file is kept as edit.json.bak."""
    path = os.path.join(root, EDIT_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.isfile(path):
        try:
            shutil.copyfile(path, path + ".bak")
        except OSError:
            pass
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(edit, f, indent=1, ensure_ascii=False)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass
    return path
