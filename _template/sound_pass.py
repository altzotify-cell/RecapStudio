#!/usr/bin/env python3
"""E2: the sound pass. A small, separate LLM job that writes the cues in sound/sfx_cues.json (like the character pass writes the
performance). build_prompt() gives the text to paste (whole film or one segment, with an optional one-line instruction);
apply_answer() merges the answer back so that
  * only the asked segments change (a whole-film answer leaves segments it does not mention alone; send [] to clear one),
  * a cue you LOCKED or MUTED by hand always survives,
  * a sound id that is not in the library is dropped and named in the messages (never invented, never fatal).
Cue format and rules are described once, in CUE_FORMAT below; the library list is the shared SOUNDS.md of the Sound tab.
"""
import json
import os
import re

import sfx_cues as sc

CUE_FORMAT = """== THE CUE FORMAT ==
{"segments": {
  "d_03": [ {"id": "impact/hit-01", "at": 1.5, "vol": 1.0},
            {"id": "ui/pop-02", "at": {"word": 4, "offset": -0.1}, "vol": 0.8} ],
  "d_04": [] }}
- id: a sound id from the list above, written exactly. Never invent an id, never ask the user to download sounds. If nothing fits, leave the cue out.
- at: seconds from the START OF THE SEGMENT at which the sound's LOUDEST MOMENT should land (the tool aligns the sound to it), or
  {"word": N, "offset": s}: the start of word N of the segment (0 = first word, counted as in the word list below) plus s seconds
  (negative = a little earlier, which usually feels better for a hit). Prefer word anchors for hits on a spoken word.
- vol: 0 to 2 (default 1). The tool already keeps effects well under the voice; use 0.5-0.8 for subtle, 1-1.4 for a real hit.
- At most 3 cues per segment, about one segment in three. Silence is a choice. No sound on every cut, no constant whooshes.
- Cues the user has LOCKED or MUTED are kept by the tool whatever you write: do not repeat or contradict them."""


def _timeline(root):
    try:
        with open(os.path.join(root, "timeline.json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def library_text(base):
    """The shared sound list for the LLM (SOUNDS.md, rewritten by the library on every change)."""
    p = os.path.join(base, sc.LIB_DIRNAME, "SOUNDS.md")
    try:
        with open(p, encoding="utf-8") as f:
            t = f.read().strip()
        if t:
            return t
    except OSError:
        pass
    cat = sc.read_catalog(base)
    if not cat:
        return "SOUND EFFECTS: the library is empty. Say that no sound is available instead of naming an id."
    by = {}
    for s in cat.values():
        by.setdefault(s.get("category") or "other", []).append(s["id"])
    return "SOUND EFFECTS (ids, use exactly)\n" + "\n".join("%s: %s" % (c, ", ".join(sorted(v))) for c, v in sorted(by.items()))


def _seg_line(s):
    words = s.get("words") or []
    fps_note = ""
    est = s.get("wordMethod") == "even" or not words
    txt = " ".join(str(s.get("text") or "").split())
    out = '%s  (%.1f s)  "%s"' % (s["id"], s["durationFrames"] / float(s.get("_fps") or 30), txt)
    if words:
        ws = " ".join("%d:%s@%.2f" % (i, w.get("word"), w["startFrame"] / float(s.get("_fps") or 30)) for i, w in enumerate(words[:90]))
        out += "\n    words (index:word@seconds from segment start%s): %s%s" % (", ESTIMATED timing" if est else "", ws, fps_note)
    else:
        out += "\n    (no word timing yet: use seconds, spread by the length of the text)"
    return out


def build_prompt(root, base, scope=None, instruction=""):
    tl = _timeline(root)
    fps = tl.get("fps") or 30
    segs = [dict(s, _fps=fps) for s in tl.get("segments", [])]
    if scope:
        segs = [s for s in segs if s.get("id") == scope]
    cur = sc.load(root)["segments"]
    L = []
    A = L.append
    A("You are the SOUND DESIGNER for a narrated video. Your only job: decide where a sound effect hits and which library sound it is.")
    A("You do not write the script and you do not edit the picture. Answer with JSON only.")
    A("")
    A(library_text(base))
    A("")
    A(CUE_FORMAT)
    A("")
    A("== THE SEGMENTS ==")
    if not segs:
        A("(no timeline.json yet: ask the user to run Build timeline.json, then paste this again)")
    for s in segs:
        A(_seg_line(s))
    if scope:
        A("")
        A("== THE CURRENT CUES FOR %s (change them as asked; keep what is not mentioned) ==" % scope)
        A(json.dumps(cur.get(scope, []), ensure_ascii=False))
    elif cur:
        A("")
        A("== THE CURRENT CUES (improve them; keep locked and muted ones; a segment you leave out stays as it is) ==")
        A(json.dumps(cur, ensure_ascii=False))
    if instruction.strip():
        A("")
        A("== THE USER'S INSTRUCTION ==")
        A(instruction.strip())
    A("")
    A("== YOUR ANSWER ==")
    if scope:
        A('Reply with JSON only, no commentary: {"segments": {"%s": [ ...cues... ]}}  (an empty list clears the segment).' % scope)
    else:
        A('Reply with JSON only, no commentary: {"segments": { ...only the segments you want cues in or want cleared... }}.')
    return "\n".join(L)


def _json_blob(text):
    t = (text or "").strip()
    blocks = re.findall(r"```(?:json|JSON)?\s*\n(.*?)```", t, re.S)
    cands = [b for b in blocks if b.strip().startswith(("{", "["))] or [t]
    for c in cands:
        c = c.strip()
        try:
            return json.loads(c)
        except ValueError:
            m = re.search(r"\{.*\}", c, re.S)
            if m:
                try:
                    return json.loads(m.group(0))
                except ValueError:
                    pass
    return None


def _kept(c):
    return bool(c.get("lock") or c.get("muted"))


def _same(a, b):
    if a["id"] != b["id"]:
        return False
    x, y = a["at"], b["at"]
    if isinstance(x, dict) and isinstance(y, dict):
        return x["word"] == y["word"] and abs(x["offset"] - y["offset"]) < 0.05
    if isinstance(x, dict) or isinstance(y, dict):
        return False
    return abs(x - y) < 0.05


def merge_segment(old, new):
    """Locked and muted old cues stay (first, in their old order); new cues follow, minus duplicates of kept ones."""
    keep = [c for c in old if _kept(c)]
    out = list(keep)
    for c in new:
        if _kept(c):                       # the LLM may not lock / mute by itself
            c = {k: v for k, v in c.items() if k not in ("lock", "muted")}
        if any(_same(c, k) for k in keep):
            continue
        out.append(c)
    return out[:sc.MAX_CUES_PER_SEGMENT]


def apply_answer(root, base, text, scope=None):
    data = _json_blob(text)
    if data is None:
        return {"error": "I could not find JSON in that text. Paste the LLM's whole answer (a block starting with { is enough)."}
    if isinstance(data, list):
        if not scope:
            return {"error": 'That answer is a list of cues, but it is not for one segment. Use "Regenerate this segment", or ask for {"segments": {...}}.'}
        data = {"segments": {scope: data}}
    segs = data.get("segments") if isinstance(data, dict) else None
    if not isinstance(segs, dict):
        if isinstance(data, dict) and data and all(isinstance(v, (list, bool)) or v is None for v in data.values()):
            segs = data
        else:
            return {"error": 'The answer must look like {"segments": {"d_03": [ {"id": "impact/hit-01", "at": 1.5} ], "d_04": []}}.'}
    msgs = []
    if scope:
        extra = [k for k in segs if k != scope]
        if extra:
            msgs.append("Only %s was asked for; ignored: %s." % (scope, ", ".join(extra)))
        segs = {scope: segs.get(scope) or []}
    cat = sc.read_catalog(base)
    tl_ids = {s.get("id") for s in _timeline(root).get("segments", [])}
    cur = sc.load(root)
    changed = 0
    for sid, raw in segs.items():
        if raw is False or raw is None:
            raw = []
        new, probs = sc.norm_list(raw)
        msgs += ["%s: %s" % (sid, p) for p in probs]
        if tl_ids and sid not in tl_ids:
            msgs.append("%s: there is no such segment; its cues were not added." % sid)
            continue
        good = []
        for c in new:
            if cat and c["id"] not in cat:
                msgs.append("%s: unknown sound id '%s' was dropped (it is not in the library)." % (sid, c["id"]))
                continue
            good.append(c)
        merged = merge_segment(cur["segments"].get(sid, []), good)
        if merged != cur["segments"].get(sid, []):
            changed += 1
        cur["segments"][sid] = merged
    sc.save(root, cur)
    return {"ok": True, "messages": msgs, "changed": changed}


def check_text(base, text):
    """Ids written in a pasted reply that are not in the library -> {found, unknown}."""
    cat = sc.read_catalog(base)
    found = sorted(set(re.findall(r"\b(?:impact|ui|scifi|foley|transition|stinger|ambience|other)/[a-z0-9][a-z0-9-]*-\d{2,3}\b", str(text or "").lower())))
    return {"found": found, "unknown": [i for i in found if i not in cat]}
