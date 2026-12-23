#!/usr/bin/env python3
"""F4: the replacement voice of the Edit module (gameplan section 36.13).

A picture item (V1) plays the ORIGINAL voice of its source by default. Give it another voice and the item speaks new audio while the
picture stays:

    "voice": "original"                      the source's own sound (default)
             "tts:edge:en-US-GuyNeural"      a Recap voice engine (tone | edge | kokoro | chatterbox | pocket | elevenlabs | minimax); the
                                             voice part is optional ("tts:edge" = the project's voice for that engine)
             "file:s4"                       an audio file (or the sound of a video) imported as source s4 (voice_in / voice_out trim it)
    "say": "..."                             the words to speak; empty = the words the item has in its source transcript
    "voice_fit": "auto" | "grow" | "fit"     see edit_schema.voice_slot (auto: close to the picture's length -> stretched to fit,
                                             otherwise the picture follows the voice; grow: always follows; fit: picture length is law)
    "voice_dur", "voice_key"                 written by `make()`: the made voice's natural length and what it was made from

Nothing is spoken until `make()` ("Make voices" in the Edit tab, step `edit_voice`) has made it; a build refuses stale or missing voices
with a plain message. The natural audio and its word timings live in edit/voice/<id>.wav and <id>.words.json; the compile fits them to
the picture (edit/voice/<id>.fit.wav). The ORIGINAL sound is kept: pieces of a replaced item get `orig_file`, which the exports put on
their own audio lane, switched off.

Word anchors and caption words follow the NEW voice: the original words of the item and the new words are matched (difflib on the
words, like wordtimes.align) and a moment on an original word lands where the matching new word is spoken; moments between matches are
interpolated. So a scene put "on the word budget" stays on it after the voice was replaced.

Stdlib only (the engines and ffmpeg are reached through the `rc` module only inside make() / fitted audio).
"""
import hashlib
import json
import math
import os
import re
import struct
import wave
from bisect import bisect_right
from difflib import SequenceMatcher

import edit_schema as S
import edit_sources as ES

VOICE_DIR = os.path.join(S.EDIT_DIR, "voice")
FIT_CACHE_VERSION = "f4v1"
TONE_RATE = 24000

# which config.json tts key a voice id overrides, per engine (chatterbox clones from the project's reference: no per-item voice id)
VOICE_KEY = {"edge": "edge_voice", "kokoro": "kokoro_voice", "pocket": "pocket_voice", "elevenlabs": "elevenlabs_voice_id", "minimax": "minimax_voice"}


def _norm(w):
    return re.sub(r"[\W_]+", "", str(w).lower())


def _read_cfg(root):
    try:
        with open(os.path.join(root, "config.json"), encoding="utf-8-sig") as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def settings(root_or_cfg):
    cfg = root_or_cfg if isinstance(root_or_cfg, dict) else _read_cfg(root_or_cfg)
    e = cfg.get("edit") if isinstance(cfg.get("edit"), dict) else {}
    v = e.get("voice") if isinstance(e.get("voice"), dict) else {}
    return {"enabled": bool(v.get("enabled", True)), "whisper": bool(v.get("whisper", True))}


def voice_path(root, iid, kind="wav"):
    ext = {"wav": ".wav", "words": ".words.json", "fit": ".fit.wav"}[kind]
    return os.path.join(root, VOICE_DIR, iid + ext)


def replaced(edit):
    """The V1 items that have a replacement voice (tts or file)."""
    return [i for i in edit.get("items", []) if i.get("track") == "V1" and S.voice_kind(i) in ("tts", "file")]


# ------------------------------------------------------------------------------------------------------------ text and key
def item_text(root, edit, it):
    """The words this item speaks: `say`, else the words of its source transcript between in and out."""
    if (it.get("say") or "").strip():
        return str(it["say"]).strip()
    src = S.source_by_id(edit, it.get("src"))
    if not src or src.get("kind") == "image" or "in" not in it:
        return ""
    a, b = float(it["in"]), float(it["out"])
    return " ".join(w["w"] for w in ES.load_words(root, src["id"]) if a <= (w["s"] + w["e"]) / 2.0 < b)


def _file_sig(path):
    try:
        st = os.stat(path)
        return "%d:%d" % (st.st_size, st.st_mtime_ns)
    except OSError:
        return "missing"


def make_key(root, edit, it):
    kind, eng, voice = S.voice_parts(it)
    parts = [kind, eng, voice, item_text(root, edit, it)]
    if kind == "tts":
        t = _read_cfg(root).get("tts")
        parts.append(json.dumps(t, sort_keys=True) if isinstance(t, dict) else "")
    elif kind == "file":
        fs = S.source_by_id(edit, voice)
        parts += [_file_sig(os.path.join(root, *fs["file"].split("/"))) if fs else "nofile", it.get("voice_in"), it.get("voice_out")]
    return hashlib.sha1(json.dumps(parts, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:12]


def status(root, edit):
    """-> {item id: {"state": ready | missing | stale | off, "dur", "text"}} for every replaced item."""
    out = {}
    for it in replaced(edit):
        have = os.path.isfile(voice_path(root, it["id"])) and float(it.get("voice_dur") or 0) > 0
        if not have:
            st = "missing"
        elif it.get("voice_key") != make_key(root, edit, it):
            st = "stale"
        else:
            st = "ready"
        out[it["id"]] = {"state": st, "dur": float(it.get("voice_dur") or 0), "text": item_text(root, edit, it)}
    return out


def problems(root, edit):
    """Plain lines for a build: voices that are not made or out of date."""
    lines = []
    sw = settings(root)
    rep = replaced(edit)
    if rep and not sw["enabled"]:
        lines.append("Replacement voices are switched off (config.json edit.voice.enabled), but %s %s one. Switch them on, or use the original voice." % (
            ", ".join(i["id"] for i in rep[:6]), "has" if len(rep) == 1 else "have"))
        return lines
    for iid, st in status(root, edit).items():
        if st["state"] == "missing":
            lines.append("%s: its replacement voice is not made yet." % iid)
        elif st["state"] == "stale":
            lines.append("%s: its replacement voice is out of date (the text, the voice or the project voice settings changed)." % iid)
    if lines:
        lines.append("Click Make voices in the Edit tab (or run the step edit_voice), then build again.")
    return lines


# ------------------------------------------------------------------------------------------------------------ making the voice
def tone_voice(text, out_wav):
    """The offline stand-in engine: one short beep per word (pitch from the word), pauses after punctuation. For checking timing and
    cuts without a real voice or a network. -> bounds [[start, end, word], ...]."""
    words = [w for w in str(text).split() if w.strip()]
    bounds, samples, t = [], [], 0.0
    amp = 0.3 * 32767
    lead = 0.05
    samples.extend([0] * int(lead * TONE_RATE))
    t = lead
    for w in words:
        n = _norm(w)
        dur = 0.12 + 0.035 * len(n)
        freq = 200 + (int(hashlib.md5(n.encode("utf-8")).hexdigest()[:4], 16) % 7) * 30
        ns = int(dur * TONE_RATE)
        fade = max(1, int(0.01 * TONE_RATE))
        for k in range(ns):
            env = min(1.0, k / fade, (ns - k) / fade)
            samples.append(int(amp * env * math.sin(2 * math.pi * freq * k / TONE_RATE)))
        bounds.append([round(t, 4), round(t + dur, 4), w])
        t += dur
        gap = 0.06 + (0.25 if w[-1:] in ".!?" else 0.12 if w[-1:] in ",;:" else 0.0)
        samples.extend([0] * int(gap * TONE_RATE))
        t += gap
    if not samples:
        samples = [0] * int(0.2 * TONE_RATE)
    with wave.open(out_wav, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(TONE_RATE)
        f.writeframes(struct.pack("<%dh" % len(samples), *samples))
    return bounds


def _write_words(root, iid, key, method, words):
    os.makedirs(os.path.join(root, VOICE_DIR), exist_ok=True)
    with open(voice_path(root, iid, "words"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "key": key, "method": method, "words": words}, f, ensure_ascii=False)


def load_voice_words(root, iid):
    try:
        with open(voice_path(root, iid, "words"), encoding="utf-8-sig") as f:
            w = json.load(f).get("words")
        if isinstance(w, list):
            return [x for x in w if isinstance(x, dict) and "w" in x and "s" in x and "e" in x]
    except (OSError, ValueError):
        pass
    return []


def _timed_words(display, timed, dur, method):
    """display tokens + engine / Whisper times -> [{"w","s","e"}]. timed None -> even spread (method 'even')."""
    import wordtimes as WT
    res = WT.align(display, timed) if timed else None
    if res is None:
        res, method = WT.even_times(display, dur), "even"
    res = WT._finish(res, dur)
    return [{"w": w, "s": round(s, 3), "e": round(e, 3)} for w, (s, e) in zip(display, res)], method


def _make_tts(rc, root, it, text, wav, iid, key, cfg, log):
    """Natural-length wav + word timings through a Recap engine (or the tone stand-in). -> (words, method)."""
    kind, eng, voice = S.voice_parts(it)
    if not text.strip():
        raise RuntimeError("there is nothing to say (no `say` text and no transcript words in this item).")
    display = text.split()
    if eng == "tone":
        bounds = tone_voice(text, wav + ".tone.wav")
        tmp = wav + ".tone.wav"
        rc.ffrun(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-ar", str(rc.SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", wav], wav)
        os.remove(tmp)
        words, method = _timed_words(display, [tuple(b) for b in bounds], rc.get_duration(wav), "tone")
        return words, method
    maker = {"edge": getattr(rc, "make_edge", None), "kokoro": getattr(rc, "make_kokoro", None), "chatterbox": getattr(rc, "make_chatterbox", None),
             "pocket": getattr(rc, "make_pocket", None), "elevenlabs": getattr(rc, "make_elevenlabs", None), "minimax": getattr(rc, "make_minimax", None)}.get(eng)
    if maker is None:
        raise RuntimeError("the voice engine '%s' is not available in this project." % eng)
    cfg2 = json.loads(json.dumps(cfg))
    cfg2.setdefault("tts", {})
    if voice and eng in VOICE_KEY:
        cfg2["tts"][VOICE_KEY[eng]] = voice
    elif voice:
        log("    [i] %s: this engine has no per-item voice id; the project's %s voice is used." % (iid, eng))
    spoken = rc.engine_text(rc.pronounce_text(text, eng), eng, cfg2)
    gen = maker(cfg2, False)
    raw_id = "editvoice_%s" % key
    mp3 = wav + ".raw.mp3"
    old_id = getattr(rc, "CUR_SEG_ID", None)
    rc.CUR_SEG_ID = raw_id
    try:
        gen(spoken, mp3)
    finally:
        rc.CUR_SEG_ID = old_id
    if not os.path.isfile(mp3) or os.path.getsize(mp3) < 100:
        raise RuntimeError("the engine made no audio.")
    rc.ffrun(["ffmpeg", "-y", "-loglevel", "error", "-i", mp3, "-vn", "-ar", str(rc.SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", wav], wav)
    os.remove(mp3)
    dur = rc.get_duration(wav)
    timed, method = None, "even"
    try:
        with open(os.path.join(root, "words", "_raw", raw_id + ".json"), encoding="utf-8") as f:
            b = json.load(f).get("bounds")
        if b:
            timed, method = [tuple(x) for x in b], "edge"
    except (OSError, ValueError):
        pass
    if timed is None and settings(cfg)["whisper"]:
        try:
            import wordtimes as WT
            ecfg = cfg.get("edit") if isinstance(cfg.get("edit"), dict) else {}
            model = str(ecfg.get("whisper_model") or (cfg.get("captions") or {}).get("whisper_model") or "base")
            if model != "off":
                timed = WT.whisper_words(wav, model, str((cfg.get("captions") or {}).get("language") or ""))
                method = "whisper" if timed else "even"
        except Exception:
            timed = None
    return _timed_words(display, timed, dur, method)


def _make_file(rc, root, edit, it, text, wav, cfg):
    fs = S.source_by_id(edit, S.voice_parts(it)[2])
    full = os.path.join(root, *fs["file"].split("/"))
    a = float(it.get("voice_in") or 0.0)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", "%.3f" % a]
    if it.get("voice_out") and float(it["voice_out"]) > a:
        cmd += ["-t", "%.3f" % (float(it["voice_out"]) - a)]
    rc.ffrun(cmd + ["-i", full, "-vn", "-ar", str(rc.SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", wav], wav)
    dur = rc.get_duration(wav)
    b = float(it["voice_out"]) if it.get("voice_out") else a + dur
    sw = [w for w in ES.load_words(root, fs["id"]) if a <= (w["s"] + w["e"]) / 2.0 < b] if fs.get("words") and not (it.get("say") or "").strip() else []
    if sw:
        return [{"w": w["w"], "s": round(max(0.0, w["s"] - a), 3), "e": round(min(dur, w["e"] - a), 3)} for w in sw], "source"
    display = text.split()
    if not display:
        return [], "none"
    timed = None
    if settings(cfg)["whisper"]:
        try:
            import wordtimes as WT
            timed = WT.whisper_words(wav, "base", "")
        except Exception:
            timed = None
    return _timed_words(display, timed, dur, "whisper" if timed else "even")


def make(rc, root=None, ids=None, force=False, log=print):
    """Makes the voice of every replaced item that is missing or out of date (`ids`: only those; `force`: all of them).
    -> {"made": [...], "kept": [...], "failed": [(id, why)], "lines": [...]}. The new lengths are saved as a revision (not locked)."""
    import edit_revisions as R
    root = root or rc.ROOT
    cfg = rc.CFG
    fps = int(rc.FPS)
    edit = S.load(root, fps)
    res = {"made": [], "kept": [], "failed": [], "lines": []}
    sw = settings(cfg)
    if not sw["enabled"]:
        rc.die("Replacement voices are switched off (config.json edit.voice.enabled).")
    todo = [i for i in replaced(edit) if not ids or i["id"] in ids]
    if not todo:
        log("No item has a replacement voice (set one in the Edit tab or let the LLM do it), so there is nothing to make.")
        return res
    os.makedirs(os.path.join(root, VOICE_DIR), exist_ok=True)
    lines = []
    for n, it in enumerate(todo, 1):
        iid = it["id"]
        key = make_key(root, edit, it)
        wav = voice_path(root, iid)
        if not force and it.get("voice_key") == key and os.path.isfile(wav) and float(it.get("voice_dur") or 0) > 0:
            res["kept"].append(iid)
            log("[%d/%d] %s: already made, kept." % (n, len(todo), iid))
            continue
        text = item_text(root, edit, it)
        kind, eng, voice = S.voice_parts(it)
        log("[%d/%d] %s: %s%s ..." % (n, len(todo), iid, "voice file " + voice if kind == "file" else "%s %s" % (eng, voice or "(project voice)"),
                                         "" if kind == "file" else ", %d words" % len(text.split())))
        try:
            words, method = _make_file(rc, root, edit, it, text, wav, cfg) if kind == "file" else _make_tts(rc, root, it, text, wav, iid, key, cfg, log)
            dur = rc.get_duration(wav)
        except Exception as e:                      # one bad item never stops the others
            res["failed"].append((iid, str(e).strip().splitlines()[-1][:300] if str(e).strip() else "failed"))
            log("    [!] %s: %s" % (iid, res["failed"][-1][1]))
            continue
        _write_words(root, iid, key, method, words)
        old = float(it.get("voice_dur") or 0)
        it["voice_key"], it["voice_dur"] = key, round(dur, 3)
        res["made"].append(iid)
        lines.append("%s %.1fs%s" % (iid, dur, " (was %.1fs)" % old if old > 0 and abs(old - dur) > 0.05 else ""))
        log("    made %.2fs, words timed by %s." % (dur, method))
    if res["made"]:
        got = R.commit(root, edit, by="you", desc="voices made: " + ", ".join(lines), fps_default=fps, autolock=False)
        res["lines"] = lines
        log("Saved as revision %s. Next: Build film from edit." % got["rev"])
    if res["failed"]:
        log("[!] Not made: " + "; ".join("%s (%s)" % f for f in res["failed"]))
    return res


def step(rc, args):
    """Step `edit_voice`: make the replacement voices (--only i_003,i_004; --force redoes them)."""
    only = [x.strip() for x in str(getattr(args, "only", "") or "").split(",") if x.strip()]
    res = make(rc, ids=only or None, force=bool(getattr(args, "force", False)))
    if res["failed"]:
        rc.die("%d voice(s) could not be made: %s" % (len(res["failed"]), "; ".join("%s: %s" % f for f in res["failed"])))


# ------------------------------------------------------------------------------------------------------------ fitting (compile)
def fitted_words(root, it, slot):
    """The made voice's words in ITEM time after fitting: natural times divided by the tempo, cut at the slot length."""
    out = []
    tempo = slot["tempo"] or 1.0
    for w in load_voice_words(root, it["id"]):
        s, e = float(w["s"]) / tempo, float(w["e"]) / tempo
        if s >= slot["seconds"]:
            continue
        out.append({"w": w["w"], "s": round(s, 3), "e": round(min(slot["seconds"], max(e, s + 0.02)), 3)})
    return out


def fit_audio(rc, root, it, slot, out):
    """edit/voice/<id>.fit.wav: the natural voice at the slot's tempo and the item's volume, padded with silence to the slot length."""
    import edit_compile as EC
    nat = voice_path(root, it["id"])
    vol = float(it.get("vol", 1.0))
    af = []
    if abs(slot["tempo"] - 1.0) > 1e-4:
        af.append(EC.atempo_chain(slot["tempo"]))
    if abs(vol - 1.0) > 1e-6:
        af.append("volume=%.3f" % vol)
    af.append("apad=whole_dur=%.6f" % slot["seconds"])
    rc.ffrun(["ffmpeg", "-y", "-loglevel", "error", "-i", nat, "-vn", "-af", ",".join(af), "-t", "%.6f" % slot["seconds"],
              "-c:a", "pcm_s16le", "-ar", str(rc.SAMPLE_RATE), "-ac", "2", out], out)


def slot_for(edit, row):
    it = row["item"]
    return S.voice_slot(it, S.picture_seconds(it, row["src"]))


# ------------------------------------------------------------------------------------------------------------ word mapping
def control_points(root, row):
    """Pairs (picture seconds of the ORIGINAL, film seconds in the item) that map original moments onto the new voice, or None when
    the item has no made voice (identity)."""
    it, src = row["item"], row["src"] or {}
    if S.voice_kind(it) not in ("tts", "file") or float(it.get("voice_dur") or 0) <= 0:
        return None
    pic = S.picture_seconds(it, src)
    slot = S.voice_slot(it, pic)
    eff = slot["seconds"]
    pts = [(0.0, 0.0), (pic, eff)]
    if src.get("kind") == "image" or "in" not in it:
        return pts
    sp = max(S.SPEED_MIN, float(it.get("speed") or 1.0))
    a, b = float(it["in"]), float(it["out"])
    ow = [((((w["s"] + w["e"]) / 2.0) - a) / sp, _norm(w["w"])) for w in ES.load_words(root, src["id"]) if a <= (w["s"] + w["e"]) / 2.0 < b]
    nw = [((w["s"] + w["e"]) / 2.0, _norm(w["w"])) for w in fitted_words(root, it, slot)]
    if not ow or not nw:
        return pts
    sm = SequenceMatcher(None, [x[1] for x in ow], [x[1] for x in nw], autojunk=False)
    mid = []
    for blk in sm.get_matching_blocks():
        for k in range(blk.size):
            if ow[blk.a + k][1]:
                mid.append((ow[blk.a + k][0], nw[blk.b + k][0]))
    mid.sort()
    clean, last = [], (0.0, 0.0)
    for p, q in mid:
        if p > last[0] + 1e-6 and q > last[1] + 1e-6 and p < pic and q < eff:
            clean.append((p, q))
            last = (p, q)
    return [pts[0]] + clean + [pts[1]]


def attach(rows, root):
    """Puts row["vmap"] (control points or None) on every row; edit_tracks.source_to_film uses it."""
    for r in rows:
        r["vmap"] = control_points(root, r)
    return rows


def interp(vmap, x):
    """Piecewise-linear map of picture seconds `x` through control points (extends past the ends with slope 1)."""
    xs = [p for p, _ in vmap]
    if x <= xs[0]:
        return vmap[0][1] + (x - xs[0])
    if x >= xs[-1]:
        return vmap[-1][1] + (x - xs[-1])
    i = bisect_right(xs, x) - 1
    (x0, y0), (x1, y1) = vmap[i], vmap[i + 1]
    return y0 + (y1 - y0) * (x - x0) / (x1 - x0) if x1 > x0 else y0


# ------------------------------------------------------------------------------------------------------------ operations
def parse_voice(v):
    """'edge:en-US-GuyNeural' / 'tts:edge' / 'file:s3' / 'original' -> normalised voice string, or None."""
    v = str(v or "").strip()
    if not v:
        return None
    if v.lower() in ("original", "orig", "none"):
        return "original"
    if v.lower().startswith("file:"):
        return "file:" + v.split(":", 1)[1].strip()
    if v.lower().startswith("tts:"):
        v = v[4:]
    eng, _, rest = v.partition(":")
    eng = eng.strip().lower()
    return "tts:" + eng + (":" + rest.strip() if rest.strip() else "") if eng else None


def set_voice(edit, targets, voice=None, say=None, fit=None, voice_in=None, voice_out=None):
    """Sets the replacement voice fields on `targets` (item dicts). -> (changed ids, problems). Locked items are the caller's business."""
    changed, probs = [], []
    pv = None
    if voice is not None:
        pv = parse_voice(voice)
        if pv is None:
            return [], ['the voice must look like "tts:edge:en-US-GuyNeural", "tts:tone", "file:s3" or "original".']
        if pv.startswith("tts:") and S.voice_parts({"voice": pv})[1] not in S.VOICE_ENGINES:
            return [], ["the voice engine '%s' is not one of %s." % (S.voice_parts({"voice": pv})[1], ", ".join(S.VOICE_ENGINES))]
    if fit is not None and fit not in S.VOICE_FITS:
        return [], ["fit must be one of %s." % ", ".join(S.VOICE_FITS)]
    for it in targets:
        before = json.dumps({k: it.get(k) for k in ("voice", "say", "voice_fit", "voice_in", "voice_out")}, sort_keys=True)
        if pv is not None:
            it["voice"] = pv
            if pv == "original":
                it.pop("voice_fit", None)
        if pv != "original":
            if say is not None:
                it["say"] = str(say).strip()
            if fit is not None:
                it["voice_fit"] = fit
            for k, v in (("voice_in", voice_in), ("voice_out", voice_out)):
                if v is not None:
                    it[k] = max(0.0, float(v))
            if S.voice_kind(it) == "original":
                probs.append("%s: give a voice first (the item still has its original voice)." % it["id"])
                continue
            it.setdefault("voice_fit", "auto")
        if before != json.dumps({k: it.get(k) for k in ("voice", "say", "voice_fit", "voice_in", "voice_out")}, sort_keys=True):
            changed.append(it["id"])
    return changed, probs


def after_split(a, b):
    """An item was cut in two: the typed `say` text belongs to neither half any more (each half speaks its own transcript words)."""
    for it in (a, b):
        for k in ("say", "voice_dur", "voice_key"):
            it.pop(k, None)


def apply_op(root, edit, op, kind, applied, bad, prev=None):
    """LLM operations {"op":"voice", ...} and {"op":"original", ...}. -> id of the last item changed (or None)."""
    ref = str(op.get("id") or "")
    if op.get("all"):
        targets = [i for i in edit["items"] if i.get("track") == "V1" and not i.get("lock")]
        if kind == "voice":
            targets = [i for i in targets if (S.source_by_id(edit, i["src"]) or {}).get("kind") != "image" or (i.get("say") or op.get("say"))]
        locked = [i["id"] for i in edit["items"] if i.get("track") == "V1" and i.get("lock")]
        if locked:
            applied.append("(locked, left as they are: %s)" % ", ".join(locked))
    else:
        it = S.item_by_id(edit, prev if ref == "prev" and prev else ref)
        if it is None or it.get("track") != "V1":
            bad('there is no picture item "%s".' % op.get("id"))
            return None
        if it.get("lock"):
            bad("%s is locked, so its voice stays as it is." % it["id"])
            return None
        targets = [it]
    if not targets:
        bad("no picture item to change.")
        return None
    if kind == "original":
        changed, probs = set_voice(edit, targets, voice="original")
    else:
        if op.get("voice") is None and op.get("say") is None and op.get("fit") is None:
            bad('give "voice" (like "tts:edge:en-US-GuyNeural"), and/or "say" (the text), and/or "fit".')
            return None
        changed, probs = set_voice(edit, targets, voice=op.get("voice"), say=op.get("say"), fit=op.get("fit"))
    for p in probs:
        bad(p)
    if not changed:
        if not probs:
            bad("nothing changed (it already has that voice).")
        return None
    for iid in changed:
        S.item_by_id(edit, iid)["by"] = "llm"
    if kind == "original":
        applied.append("original voice back on %s" % ", ".join(changed))
    else:
        applied.append("voice on %s: %s (the user must click Make voices before it can be built)" % (", ".join(changed), op.get("voice") or "same voice, new text"))
    return changed[-1]
