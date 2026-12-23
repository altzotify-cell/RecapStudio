#!/usr/bin/env python3
"""E2: the sound CUE TRACK (Pastecut's cue design, with word anchors).

Cues live in their own file, never inside scene files or segments.json:

    <project>/sound/sfx_cues.json
    {"version": 1, "segments": {"d_03": [{"id": "impact/hit-01", "at": 1.5, "vol": 1.0, "muted": false, "lock": false},
                                          {"id": "ui/pop-02", "at": {"word": 4, "offset": -0.1}}]}}

  id     a sound id of the shared library (<main folder>/sfx_library/catalog.json)
  at     seconds from the START OF THE SEGMENT at which the sound's LOUDEST MOMENT lands (peak_s of the catalog),
         or {"word": N, "offset": s}: the start of word N of the segment (0-based, from the word timings) plus s seconds
  vol    0..2 (default 1). The final level is vol x the sound's own level-matching gain x sfx.bus (0.4) x sfx.volume
  muted  the cue stays in the file and in the editor but makes no sound
  lock   the sound pass (LLM) never changes or removes a locked cue

`place_all` turns the cues into timeline.json "sfx" entries (the schema Remotion's SfxTrack already plays). Each cue gets its
own small wav in remotion_public/sfx/ that is already cut (peak aligned), levelled and limited, so the render and the exports
(Premiere XML, VideoPad) use the very same file and the very same start time. A project with no cues changes nothing.
Stdlib + ffmpeg only; reads the library catalog as plain JSON (the library module is studio-level and is not copied into projects).
"""
import array
import hashlib
import json
import os
import shutil
import subprocess
import sys
import wave

CUES_FILE = os.path.join("sound", "sfx_cues.json")
LIB_DIRNAME = "sfx_library"
PUBLIC_SUB = "sfx"
SR = 48000
MAX_CUES_PER_SEGMENT = 12
VOL_MAX = 2.0
CUE_FILE_PREFIX = "c_"


# ---------------------------------------------------------------- file
def _ffmpeg():
    return shutil.which("ffmpeg") or "ffmpeg"


def _ff(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + (r.stderr or "").strip()[-200:])


def empty():
    return {"version": 1, "segments": {}}


def load(root):
    """The cue file as written ({"version": 1, "segments": {...}}); empty when missing or unreadable."""
    p = os.path.join(root, CUES_FILE)
    try:
        with open(p, encoding="utf-8-sig") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("segments"), dict):
            return d
    except (OSError, ValueError):
        pass
    return empty()


def save(root, data, backup=True):
    p = os.path.join(root, CUES_FILE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if backup and os.path.isfile(p):
        try:
            shutil.copyfile(p, p + ".bak")
        except OSError:
            pass
    data = {"version": 1, "segments": {k: v for k, v in (data.get("segments") or {}).items() if v}}
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, p)


def has_cues(root):
    return any(load(root)["segments"].values())


def read_catalog(base):
    """{id: entry} from the shared library (empty when there is none)."""
    p = os.path.join(base, LIB_DIRNAME, "catalog.json")
    try:
        with open(p, encoding="utf-8") as f:
            x = json.load(f)
        return {s["id"]: s for s in (x.get("sounds") or []) if isinstance(s, dict) and s.get("id")}
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- one cue
def norm_at(v):
    """number (seconds) | {"word": N, "offset": s} | 'word:N'  ->  float | {"word": int, "offset": float} | None (invalid)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return round(float(v), 3) if v == v and v >= 0 else None
    if isinstance(v, dict) and "word" in v:
        try:
            w = int(v["word"])
            off = float(v.get("offset", 0) or 0)
        except (TypeError, ValueError):
            return None
        if w < 0:
            return None
        return {"word": w, "offset": round(max(-5.0, min(5.0, off)), 3)}
    if isinstance(v, str):
        s = v.strip().lower().replace("s", "") if v.strip().lower().endswith("s") else v.strip().lower()
        if s.startswith("word"):
            digits = "".join(ch for ch in s[4:] if ch.isdigit())
            return {"word": int(digits), "offset": 0.0} if digits else None
        try:
            f = float(s)
            return round(f, 3) if f >= 0 else None
        except ValueError:
            return None
    return None


def norm_cue(c):
    """-> (cue or None, [plain problems]). Keeps unknown ids (the editor shows them as missing)."""
    probs = []
    if isinstance(c, str):
        c = {"id": c, "at": 0}
    if not isinstance(c, dict):
        return None, ["a cue must be an object like {\"id\": \"impact/hit-01\", \"at\": 1.5}"]
    sid = str(c.get("id") or c.get("sound") or "").strip().lower()
    if not sid:
        return None, ["a cue has no sound id"]
    at = norm_at(c.get("at", 0))
    if at is None:
        probs.append(f"{sid}: 'at' must be seconds (1.5) or {{\"word\": 4, \"offset\": -0.1}}; using 0")
        at = 0.0
    try:
        vol = float(c.get("vol", c.get("volume", 1.0)))
    except (TypeError, ValueError):
        probs.append(f"{sid}: 'vol' must be a number from 0 to {VOL_MAX:g}; using 1")
        vol = 1.0
    if not 0 <= vol <= VOL_MAX:
        probs.append(f"{sid}: 'vol' {vol:g} is outside 0 to {VOL_MAX:g}; clamped")
        vol = max(0.0, min(VOL_MAX, vol))
    out = {"id": sid, "at": at, "vol": round(vol, 3)}
    if c.get("muted"):
        out["muted"] = True
    if c.get("lock"):
        out["lock"] = True
    return out, probs


def norm_list(raw):
    """A segment's list -> (clean list, problems). More than MAX_CUES_PER_SEGMENT are cut."""
    if isinstance(raw, dict):
        raw = [raw]
    if not isinstance(raw, list):
        return [], ["cues of a segment must be a list"]
    out, probs = [], []
    for c in raw:
        n, p = norm_cue(c)
        probs += p
        if n:
            out.append(n)
    if len(out) > MAX_CUES_PER_SEGMENT:
        probs.append(f"{len(out)} cues on one segment is a lot; only the first {MAX_CUES_PER_SEGMENT} are kept")
        out = out[:MAX_CUES_PER_SEGMENT]
    return out, probs


# ---------------------------------------------------------------- placing
def resolve_seconds(cue, seg, fps):
    """Seconds from the segment start at which the cue's PEAK should land, plus a note ('' when exact).
    A word anchor uses the segment's word timings; with no timings it is placed by position among the words."""
    at = cue["at"]
    dur = seg["durationFrames"] / fps
    if isinstance(at, dict):
        words = seg.get("words") or []
        w = at["word"]
        if 0 <= w < len(words):
            sec = words[w]["startFrame"] / fps + at.get("offset", 0.0)
            note = ""
        else:
            n = len((seg.get("text") or "").split()) or max(1, len(words)) or 1
            sec = dur * min(w, n - 1) / n + at.get("offset", 0.0)
            note = f"word {w} has no timing; placed by position"
    else:
        sec, note = float(at), ""
    if sec < 0:
        sec, note = 0.0, (note or "") + (" " if note else "") + "before the segment start; moved to its start"
    if sec > dur:
        sec, note = max(0.0, dur - 1.0 / fps), (note or "") + (" " if note else "") + f"after the end of the {dur:.1f}s segment; moved to its end"
    return sec, note


def _settings(cfg):
    s = (cfg or {}).get("sfx") if isinstance(cfg, dict) else None
    s = s if isinstance(s, dict) else {}

    def f(k, d, lo, hi):
        try:
            return max(lo, min(hi, float(s.get(k, d))))
        except (TypeError, ValueError):
            return d
    return {"bus": f("bus", 0.4, 0.0, 1.5), "volume": f("volume", 1.0, 0.0, 2.0)}


def _stage_one(src, dst, trim_s, length_s, gain):
    """Cut `src` to [trim, trim+length], apply gain with a peak limiter, write a 48 kHz mono 16-bit wav."""
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    tmp = dst + ".tmp.wav"
    cmd = [_ffmpeg(), "-y", "-v", "error", "-nostdin"]
    if trim_s > 0:
        cmd += ["-ss", f"{trim_s:.4f}"]
    cmd += ["-i", src, "-t", f"{length_s:.4f}", "-vn", "-ac", "1", "-ar", str(SR),
            "-af", f"volume={gain:.4f},alimiter=limit=0.97", "-c:a", "pcm_s16le", tmp]
    try:
        _ff(cmd)
        os.replace(tmp, dst)
    finally:
        if os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def place_all(root, base, tl, cfg, public_dir="remotion_public", log=print, data=None):
    """Resolve every cue of sound/sfx_cues.json against `tl` (modifies tl["sfx"] and tl["segments"][i]["sfx"]).
    Returns {"cues": n, "rows": [...], "notes": [...], "skipped": [...]}. Never raises for ordinary problems."""
    report = {"cues": 0, "rows": [], "notes": [], "skipped": []}
    data = data if data is not None else load(root)         # F3: an edit passes its own cues; the project file is left alone
    if not any(data["segments"].values()):
        _clean_stage(os.path.join(root, public_dir), set())
        return report
    cat = read_catalog(base)
    st = _settings(cfg)
    fps, total = tl["fps"], tl["totalFrames"]
    segs = {s["id"]: s for s in tl["segments"]}
    pub = os.path.join(root, public_dir)
    keep, out = set(), []
    for sid, raw in data["segments"].items():
        seg = segs.get(sid)
        cues, probs = norm_list(raw)
        report["notes"] += [f"{sid}: {p}" for p in probs]
        if not seg:
            report["skipped"].append(f"{sid}: no such segment in timeline.json (cues kept in the file, not played)")
            continue
        S = seg["startFrame"]
        for n, c in enumerate(cues):
            key = f"{sid}:cue{n + 1}"
            row = {"key": key, "segment": sid, "index": n, "id": c["id"], "at": c["at"], "vol": c["vol"],
                   "muted": bool(c.get("muted")), "seconds": None, "problem": "", "note": ""}
            report["rows"].append(row)
            e = cat.get(c["id"])
            if not e:
                row["problem"] = "unknown sound id (not in the library)"
                report["skipped"].append(f"{key}: unknown sound id '{c['id']}'")
                continue
            srcf = os.path.join(base, LIB_DIRNAME, *str(e["file"]).split("/"))
            if not os.path.isfile(srcf):
                row["problem"] = "the sound file is missing"
                report["skipped"].append(f"{key}: file of '{c['id']}' is missing")
                continue
            sec, note = resolve_seconds(c, seg, fps)
            row["seconds"], row["note"] = round(sec, 3), note
            if note:
                report["notes"].append(f"{key}: {note}")
            if c.get("muted"):
                continue
            dur_f = max(1, int(round(float(e.get("duration") or 0) * fps)))
            peak_f = int(round(float(e.get("peak_s") or 0) * fps))
            at_abs = S + int(round(sec * fps))
            start = at_abs - peak_f
            trim = 0
            if start < 0:
                trim, start = -start, 0
                if trim > 0.6 * dur_f:
                    row["problem"] = "would start before the video does"
                    report["skipped"].append(f"{key}: would start before the video does (most of it would be cut off)")
                    continue
            length = dur_f - trim
            fade = 0
            if start + length > total:
                length = total - start
                fade = min(length, 4)
            if length < 2:
                row["problem"] = "falls outside the video"
                report["skipped"].append(f"{key}: falls outside the video")
                continue
            gain = max(0.0, c["vol"] * st["bus"] * st["volume"] * (float(e.get("gain") or 1.0)))
            sig = hashlib.sha1(json.dumps([c["id"], e.get("file"), os.path.getsize(srcf), int(os.path.getmtime(srcf)),
                                           trim, length, round(gain, 4), fade, fps],
                                          sort_keys=True).encode()).hexdigest()[:14]
            name = f"{CUE_FILE_PREFIX}{sig}.wav"
            dst = os.path.join(pub, PUBLIC_SUB, name)
            keep.add(name)
            if not os.path.isfile(dst):
                try:
                    _stage_one(srcf, dst, trim / fps, length / fps, gain)
                except RuntimeError as ex:
                    row["problem"] = "could not prepare the sound"
                    report["skipped"].append(f"{key}: could not prepare the sound ({ex})")
                    keep.discard(name)
                    continue
            out.append({"id": key, "event": "cue", "segment": sid, "sound": c["id"], "file": f"{PUBLIC_SUB}/{name}",
                        "startFrame": int(start), "trimFrames": int(trim), "durationFrames": int(length),
                        "volume": 1.0, "fadeOutFrames": int(fade), "label": e.get("name") or c["id"],
                        "license": e.get("license") or "", "author": e.get("author") or "",
                        "source": e.get("source") or e.get("pack") or ""})
    out.sort(key=lambda c: (c["startFrame"], c["id"]))
    tl["sfx"] = out
    for c in out:
        seg = segs.get(c["segment"])
        if seg is not None:
            seg.setdefault("sfx", []).append(c["id"])
    _clean_stage(pub, keep)
    report["cues"] = len(out)
    return report


def _clean_stage(pub, keep):
    """Remove staged cue files nobody uses any more (only ours: names that start with c_)."""
    d = os.path.join(pub, PUBLIC_SUB)
    if not os.path.isdir(d):
        return
    for n in os.listdir(d):
        if n.startswith(CUE_FILE_PREFIX) and n.endswith(".wav") and n not in keep:
            try:
                os.remove(os.path.join(d, n))
            except OSError:
                pass


# ---------------------------------------------------------------- exports
def export_items(root, tl, public_dir="remotion_public"):
    """The staged cues as export items: [{path, start (frames), n (frames), id, name, license, author, source}], sorted by start.
    Overlapping cues get a `lane` (0, 1, 2 ...) so an editor can put them on separate tracks."""
    items, lane_end = [], []
    for c in sorted(tl.get("sfx") or [], key=lambda c: (c["startFrame"], c["id"])):
        p = os.path.join(root, public_dir, *c["file"].split("/"))
        if not os.path.isfile(p):
            continue
        lane = next((i for i, e in enumerate(lane_end) if e <= c["startFrame"]), None)
        if lane is None:
            lane = len(lane_end)
            lane_end.append(0)
        lane_end[lane] = c["startFrame"] + c["durationFrames"]
        items.append({"path": os.path.abspath(p), "start": c["startFrame"], "n": c["durationFrames"], "id": c["id"],
                      "name": c.get("label") or c["sound"], "lane": lane, "license": c.get("license", ""),
                      "author": c.get("author", ""), "source": c.get("source", "")})
    return items


def export_clips(root, total_frames, fps, public_dir="remotion_public", log=print, timeline_name="timeline.json"):
    """E2b: one editor clip per cue (Pastecut's way), for the Premiere / VideoPad export. Same staged files and start times the
    render uses, so nothing is mixed again. Returns export_items() (each with a `lane`), or None when there is nothing to add or
    timeline.json is out of date. Cues that overlap in time go to the next lane (A4, A5 ...)."""
    try:
        with open(os.path.join(root, timeline_name), encoding="utf-8") as f:
            tl = json.load(f)
    except (OSError, ValueError):
        return None
    if not tl.get("sfx"):
        return None
    if tl.get("totalFrames") != total_frames or tl.get("fps") != fps:
        log("[i] SFX clips not added: timeline.json is out of date. Run 'Build timeline.json' first, then export again.")
        return None
    items = export_items(root, tl, public_dir)
    if not items:
        return None
    lanes = 1 + max(i["lane"] for i in items)
    log(f"[+] SFX clips for the export: {len(items)} cue(s), one clip each, on {lanes} lane(s)")
    return items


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


def export_bed(root, total_frames, fps, public_dir="remotion_public", log=print, timeline_name="timeline.json"):
    """Mixes the staged cues into <project>/sfx_bed.wav (stereo, 48 kHz, as long as the video) for the Premiere / VideoPad export.
    Returns the path, or None when there is nothing to add or timeline.json is out of date."""
    try:
        with open(os.path.join(root, timeline_name), encoding="utf-8") as f:
            tl = json.load(f)
    except (OSError, ValueError):
        return None
    if not tl.get("sfx"):
        return None
    if tl.get("totalFrames") != total_frames or tl.get("fps") != fps:
        log("[i] SFX track not added: timeline.json is out of date. Run 'Build timeline.json' first, then export again.")
        return None
    items = export_items(root, tl, public_dir)
    if not items:
        return None
    sig = hashlib.sha1(json.dumps([[i["path"], i["start"], i["n"], os.path.getmtime(i["path"])] for i in items]).encode()).hexdigest()[:12] + f"_{total_frames}_{fps}"
    out = os.path.join(root, "sfx_bed.wav")
    sigf = out + ".sig"
    try:
        if os.path.isfile(out) and os.path.isfile(sigf) and open(sigf).read() == sig:
            return os.path.abspath(out)
    except OSError:
        pass
    n_total = int(round(total_frames / fps * SR))
    mix = array.array("i", bytes(4 * n_total))
    for it in items:
        data = _read_wav_mono(it["path"])
        pos = int(round(it["start"] / fps * SR))
        for i, v in enumerate(data):
            if pos + i >= n_total:
                break
            mix[pos + i] += v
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
    log(f"[+] SFX track for the export: {len(items)} cue(s) -> {os.path.basename(out)}")
    return os.path.abspath(out)
