#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R9.2: SRT and VTT files from the word timings in timeline.json.   (stdlib only; does NOT import recap.py)

    python captions_export.py                 # writes captions.srt and captions.vtt in the project folder
    python captions_export.py --format srt    # only one of them

The cues are cut with the SAME rules as the captions drawn in the video (remotion/src/captions/Captions.tsx, buildPages):
the look's maximum words and characters, a new cue after a sentence end, after a comma once three words are on screen,
and after a pause longer than half a second. A cue stays up for half a second after its last word, but never past the next
cue; and when the next cue starts less than 0.4 s after this one ends, this one stays up until it starts (Pastecut's rule),
so a player does not flicker. Captions keep the real spelling (pronunciation rules are never applied here).
Segments whose captions are "off" give no cues. Nothing else in the project is touched.
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SENTENCE_END = re.compile(r"[.!?…][\"')\]]*$")
SOFT_BREAK = re.compile(r"[,;:—–][\"')\]]*$")
# keep in sync with Captions.tsx `defaults`
DEFAULTS = {"clean": (7, 44), "bold": (3, 22), "karaoke": (5, 34), "pill": (4, 28), "oneword": (1, 60)}
LINE_CHARS = 42
LINE_CHARS_PORTRAIT = 30          # a 9:16 frame: the captions are about 25% narrower (Captions.tsx maxChars * 0.75)
HOLD = 0.4


def read_json(path, default=None):
    try:
        raw = open(path, "rb").read()
    except OSError:
        return default
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return json.loads(raw.decode(enc))
        except (UnicodeError, ValueError):
            continue
    return default


def build_pages(words, fps, max_words, max_chars, segment_frames):
    """Python twin of buildPages() in Captions.tsx. words: [{word,startFrame,endFrame}] -> [{words,start,end}] (frames)."""
    pages, cur, chars = [], [], 0
    for w in words:
        prev = cur[-1] if cur else None
        gap = (w["startFrame"] - prev["endFrame"]) if prev else 0
        full = len(cur) >= max_words or chars + len(w["word"]) + 1 > max_chars
        after_sentence = bool(prev and SENTENCE_END.search(prev["word"]))
        after_soft = bool(prev and SOFT_BREAK.search(prev["word"]) and len(cur) >= 3)
        if prev and (full or after_sentence or after_soft or gap > fps * 0.5):
            pages.append(cur)
            cur, chars = [], 0
        cur.append(w)
        chars += len(w["word"]) + 1
    if cur:
        pages.append(cur)
    out = []
    for i, ws in enumerate(pages):
        start = ws[0]["startFrame"]
        last_end = ws[-1]["endFrame"] + int(round(fps * 0.5))
        next_start = pages[i + 1][0]["startFrame"] if i + 1 < len(pages) else segment_frames
        out.append({"words": ws, "start": start, "end": max(start + 2, min(last_end, next_start))})
    return out


def limits(style_caps, seg_look, portrait=False):
    """(look, maxWords, maxChars) for the look in force: segment override, else the film's style. portrait=True gives the 9:16
    numbers the Remotion captions use (at most 5 words for clean, 4 for the others; a quarter fewer characters)."""
    look = seg_look if seg_look in DEFAULTS else style_caps.get("style", "karaoke")
    if look not in DEFAULTS:
        look = "karaoke"
    mw, mc = DEFAULTS[look]
    cfg_mw = int(style_caps.get("max_words") or 0)
    if look == "oneword":
        mw = 1
    elif cfg_mw > 0:
        mw = cfg_mw
    elif portrait:
        mw = min(mw, 5 if look == "clean" else 4)
    if portrait:
        mc = int(round(mc * 0.75))
    return look, mw, mc


def is_portrait(tl):
    return (tl.get("width") or 0) < (tl.get("height") or 0)


def cues_from_timeline(tl):
    fps = float(tl.get("fps") or 24)
    caps = ((tl.get("style") or {}).get("captions")) or {}
    if caps.get("enabled") is False:
        return [], "captions are switched off in Settings > Captions (turn them on, then Build timeline.json)"
    upper_cfg = caps.get("uppercase")
    cues = []
    for seg in tl.get("segments") or []:
        ov = seg.get("captions")
        if ov == "off":
            continue
        words = [w for w in (seg.get("words") or []) if isinstance(w, dict) and str(w.get("word", "")).strip()]
        if not words:
            continue
        look, mw, mc = limits(caps, ov, is_portrait(tl))
        upper = (look == "bold") if upper_cfg is None else bool(upper_cfg)
        base = int(seg.get("startFrame") or 0)
        for p in build_pages(words, fps, mw, mc, int(seg.get("durationFrames") or 0)):
            text = " ".join(w["word"] for w in p["words"])
            cues.append({"start": (base + p["start"]) / fps, "end": (base + p["end"]) / fps, "text": text.upper() if upper else text})
    cues.sort(key=lambda c: c["start"])
    for i in range(len(cues) - 1):
        gap = cues[i + 1]["start"] - cues[i]["end"]
        if 0 <= gap < HOLD:
            cues[i]["end"] = cues[i + 1]["start"]
        elif gap < 0:
            cues[i]["end"] = cues[i + 1]["start"]
    return cues, ""


def wrap(text, line_chars=LINE_CHARS):
    if len(text) <= line_chars or " " not in text:
        return text
    mid, best = len(text) // 2, None
    for m in re.finditer(" ", text):
        if best is None or abs(m.start() - mid) < abs(best - mid):
            best = m.start()
    return text[:best] + "\n" + text[best + 1:]


def stamp(t, comma):
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return "%02d:%02d:%02d%s%03d" % (h, m, s, "," if comma else ".", ms)


def to_srt(cues, line_chars=LINE_CHARS):
    return "".join("%d\n%s --> %s\n%s\n\n" % (i, stamp(c["start"], True), stamp(c["end"], True), wrap(c["text"], line_chars))
                   for i, c in enumerate(cues, 1))


def to_vtt(cues, line_chars=LINE_CHARS):
    return "WEBVTT\n\n" + "".join("%s --> %s\n%s\n\n" % (stamp(c["start"], False), stamp(c["end"], False), wrap(c["text"], line_chars)) for c in cues)


def main(argv=None):
    ap = argparse.ArgumentParser(description="SRT / VTT from timeline.json word timings")
    ap.add_argument("--format", default="srt,vtt", help="srt, vtt or both (default)")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    fmts = [f.strip().lower() for f in a.format.replace("+", ",").split(",") if f.strip()]
    if not fmts or any(f not in ("srt", "vtt") for f in fmts):
        print("[ERROR] --format must be srt, vtt or srt,vtt")
        return 2
    tl = read_json(os.path.join(root, "timeline.json"))
    if not tl or not tl.get("segments"):
        print("[ERROR] timeline.json not found or empty. Run Voice-over, then 'Build timeline.json', then this step again.")
        return 2
    cues, why = cues_from_timeline(tl)
    if not cues:
        print("[ERROR] There are no caption words to cut into cues" + (": " + why if why else
              ". timeline.json has no word timings (they come from the voice-over; Build timeline.json writes them)."))
        return 2
    methods = {s.get("wordMethod") for s in tl["segments"] if s.get("words")}
    if "even" in methods:
        print("[!] Some segments have evenly spread word timings ('even'): the cues are right per segment but not per word there.")
    for f in fmts:
        path = os.path.join(root, "captions." + f)
        with open(path, "w", encoding="utf-8", newline="\n") as fh:
            lc = LINE_CHARS_PORTRAIT if is_portrait(tl) else LINE_CHARS
            fh.write(to_srt(cues, lc) if f == "srt" else to_vtt(cues, lc))
        print("[OK] %s: %d cue(s), %.1f s -> %s" % (f.upper(), len(cues), cues[-1]["end"], os.path.basename(path)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
