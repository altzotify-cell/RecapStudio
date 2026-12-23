#!/usr/bin/env python3
"""F5b: the timeline's gestures (gameplan section 36.3). Every drag, trim, split, delete and pin of the timeline view ends here, as numbers.

    move    {"id", "start", "snap"?}        V1: the item takes a new place in the sequence (ripple closes the gap). Others: a new film start (`at`).
    trim    {"id", "edge": "start"|"end", "to", "snap"?}   film seconds of the new edge. V1 / V2 change in / out (or dur), the rest change at / dur.
    split   {"id", "at", "snap"?}           one block becomes two; the second gets a new id.
    delete  {"id"}                          V1 ripples; word anchors of other items follow their words (or snap, and the notes say so).
    pin     {"id", "at"?}                   pin the block to the word nearest to `at` (default: its start); it then follows that word.
    unpin   {"id"}                          back to a plain time.

`apply(root, body, fps)` -> {"ok", "message", "notes"} or {"error"}. It changes a copy of the edit, checks the placement with the build's own
`edit_tracks.place`, REFUSES (never silently clamps) what cannot work, and saves through `edit_revisions.commit` only (auto-lock, a revision
entry, an undo step; a drag within 2 s is one revision). Lock protects against the LLM, not against you: a locked item can be moved by hand.
Speed, volume, lock, text fields keep using the Edit tab's `set_item`. Stdlib only. Plain-English messages.
"""
import copy

import edit_revisions as R
import edit_schema as S
import edit_sources as ES
import edit_timeline as TL
import edit_tracks as T
import edit_voice as V

MIN_SEC = 0.1                 # no block shorter than this by hand
SNAP_TOL = 0.25               # the server snaps to a word edge only within this many seconds
MAX_SNAPS = 6000
OPS = ("move", "trim", "split", "delete", "pin", "unpin")
VOICE_LANES = ("A1", "A1o")


def _r3(x):
    return round(float(x), 3)


def _num(v):
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def _fmt(s):
    return S.fmt_t(s)


def _cap(t):
    t = str(t or "").strip()
    return t[:1].upper() + t[1:] + ("" if t.endswith((".", "!", "?")) else ".")


# --------------------------------------------------------------------------------------------------------------- words
def word_edges(edit, root, fps):
    """Film times of the word edges that are on the film: [{"t", "w": "s1:231", "edge": "s"|"e"}] sorted by time (placed the way the build places anchors)."""
    rows = V.attach(S.rows(edit, fps), root)
    out, cache = [], {}
    for r in rows:
        it, src = r["item"], r["src"] or {}
        sid = it.get("src")
        if src.get("kind") == "image" or not src.get("words"):
            continue
        if sid not in cache:
            cache[sid] = ES.load_words(root, sid)
        a, b = float(it.get("in", 0)), float(it.get("out", 0))
        for i, w in enumerate(cache[sid]):
            if w["s"] < a:
                continue
            if w["s"] >= b:
                break
            t0, n0 = T.source_to_film(rows, sid, float(w["s"]))
            if t0 is None or n0:
                continue
            out.append({"t": _r3(t0), "w": "%s:%d" % (sid, i), "edge": "s"})
            if w["e"] <= b:
                t1, n1 = T.source_to_film(rows, sid, float(w["e"]) - 1e-4)
                if t1 is not None and not n1:
                    out.append({"t": _r3(t1 + 1e-4), "w": "%s:%d" % (sid, i), "edge": "e"})
    out.sort(key=lambda x: (x["t"], x["edge"]))
    return out


def _nearest(edges, t, tol=None, only=None):
    best = None
    for e in edges:
        if only and e["edge"] != only:
            continue
        d = abs(e["t"] - t)
        if (tol is None or d <= tol) and (best is None or d < best[0]):
            best = (d, e)
    return best[1] if best else None


def snap_source(root, sid, t, tol=SNAP_TOL):
    """Nearest word start / end of source `sid` to source second `t` (within tol), else t."""
    best = None
    for w in ES.load_words(root, sid):
        for x in (float(w["s"]), float(w["e"])):
            d = abs(x - t)
            if d <= tol and (best is None or d < best[0]):
                best = (d, x)
    return best[1] if best else t


# ------------------------------------------------------------------------------------------------------------- helpers
def _block(m, iid, lane=None):
    for l in m["lanes"]:
        if l["id"] in VOICE_LANES:
            continue
        for b in l["blocks"]:
            if b["id"] == iid and (not lane or b["lane"] == lane):
                return b
    return None


def _label(it):
    k = it.get("kind") or S.DEFAULT_KIND.get(it.get("track"), "clip")
    return {"clip": "clip", "scene": "scene", "captions": "captions", "character": "character", "music": "music", "sfx": "sound effect", "layout": "layout"}.get(k, k)


def _own_notes(notes, iid):
    return [n for n in notes if n.startswith(iid + ":")]


def _round_to_frame(t, fps):
    return _r3(round(float(t) * fps) / float(fps))


def _find_src(edit, it):
    return S.source_by_id(edit, it.get("src")) if it.get("src") else None


def _is_still(edit, it):
    s = _find_src(edit, it)
    return bool(s and s.get("kind") == "image")


def _clip_len(edit, it):
    return S.picture_seconds(it, _find_src(edit, it))


def _movable_edge(b):
    return b["kind"] not in ("original", "voice")


# --------------------------------------------------------------------------------------------------------------- gestures
def _move(edit, root, fps, b, it, body, edges, m=None):
    start = _num(body.get("start"))
    if start is None:
        return "Say where to put it: start (film seconds)."
    start = max(0.0, start)
    if body.get("snap"):
        e = _nearest(edges, start, SNAP_TOL)
        if e:
            start = e["t"]
    if it["track"] == "V1":
        v1 = [i for i in edit["items"] if i["track"] == "V1"]
        rows = [r for r in S.rows(edit, fps)]
        others = [r for r in rows if r["item"]["id"] != it["id"]]
        idx = sum(1 for r in others if r["start"] + r["seconds"] / 2.0 <= start)
        old_idx = v1.index(it)
        edit["items"].remove(it)
        rest = [i for i in edit["items"] if i["track"] == "V1"]
        if idx >= len(rest):
            at = edit["items"].index(rest[-1]) + 1 if rest else len(edit["items"])
        else:
            at = edit["items"].index(rest[idx])
        edit["items"].insert(at, it)
        if idx == old_idx:
            return "nothing_to_do"
        it["lock"], it["by"] = True, "you"                # a pure reorder changes no field, so the auto-lock must be set here
        return {"desc": "moved picture %s from position %d to %d" % (it["id"], old_idx + 1, idx + 1)}
    if it["track"] == "A1":
        return "The voice moves with its picture block: drag the picture block (V1)."
    old = b["start"]
    length = b["end"] - b["start"]
    start = _round_to_frame(start, fps)
    if abs(start - old) < 0.5 / fps:
        return "nothing_to_do"
    it["at"] = start
    it["anchor"] = None                                  # a hand-placed block goes where you put it; use Pin to tie it to a word again
    if it.get("until"):
        it["until"] = None
        if (it.get("kind") or "clip") != "clip" and not b["point"]:
            it["dur"] = _r3(max(MIN_SEC, length))
    return {"desc": "moved %s %s from %s to %s" % (_label(it), it["id"], _fmt(old), _fmt(start))}


def _trim(edit, root, fps, b, it, body, edges, m):
    edge = str(body.get("edge") or "")
    to = _num(body.get("to"))
    if edge not in ("start", "end") or to is None:
        return 'A trim needs edge ("start" or "end") and to (film seconds).'
    if b["point"]:
        return "A sound effect is a point in time: it has no edges to trim. Move it instead."
    if body.get("snap"):
        e = _nearest(edges, to, SNAP_TOL)
        if e:
            to = e["t"]
    kind = it.get("kind") or S.DEFAULT_KIND.get(it["track"], "clip")
    start, end = b["start"], b["end"]
    if edge == "start":
        if to >= end - MIN_SEC:
            return "The start cannot go past the end (a block is at least %.1f s long)." % MIN_SEC
        to = max(0.0, to)
    else:
        if to <= start + MIN_SEC:
            return "The end cannot go before the start (a block is at least %.1f s long)." % MIN_SEC
    delta = to - (start if edge == "start" else end)
    if abs(delta) < 0.5 / fps:
        return "nothing_to_do"
    src = _find_src(edit, it)
    word = "start" if edge == "start" else "end"
    if kind == "clip":
        sp = max(S.SPEED_MIN, float(it.get("speed") or 1.0))
        if it["track"] == "V1" and S.voice_kind(it) in ("tts", "file"):
            slot = S.voice_slot(it, S.picture_seconds(it, src))
            if slot["grow"]:
                return ("The length of this block follows its replacement voice (%.1f s). Change the length with the Voice box (the text, or "
                        "voice fit), or put the original voice back, then trim." % slot["seconds"])
        if src and src.get("kind") == "image":
            cur = float(it.get("dur") or S.IMAGE_DEFAULT_SECONDS)
            new = cur + (-delta if edge == "start" else delta)
            it["dur"] = _r3(max(MIN_SEC, new))
        else:
            a, c = float(it.get("in", 0)), float(it.get("out", 0))
            if edge == "start":
                na = a + delta * sp
                if na < 0:
                    return "The source starts at 0:00, so this block cannot start earlier (it would need %.1f s before the start of %s)." % (-na, it["src"])
                if body.get("snap"):
                    na = snap_source(root, it["src"], na)
                it["in"] = _r3(min(na, c - MIN_SEC * sp))
            else:
                nc = c + delta * sp
                dur = float((src or {}).get("dur") or 0)
                if dur and nc > dur + 0.01:
                    return "The source %s ends at %s, so this block cannot run longer (%.1f s are left)." % (it["src"], _fmt(dur), max(0.0, dur - c))
                if body.get("snap"):
                    nc = snap_source(root, it["src"], nc)
                it["out"] = _r3(max(a + MIN_SEC * sp, nc))
        if it["track"] == "V2":
            if edge == "start":
                it["at"], it["anchor"] = _r3(to), None
            elif it.get("at") is None and it.get("anchor"):
                pass                                     # an anchored b-roll keeps its anchor; only the length changed
    elif kind in ("scene", "captions", "character", "layout"):
        if edge == "start":
            if it.get("anchor"):
                a = dict(it["anchor"])
                a["offset"] = _r3(float(a.get("offset") or 0.0) + delta)
                it["anchor"] = a
            else:
                it["at"] = _r3(to)
            if it.get("until"):
                pass                                    # the end stays on its word
            else:
                it["dur"] = _r3(end - to)
        else:
            it["until"] = None
            it["dur"] = _r3(to - start)
    elif kind == "music":
        if edge == "start":
            it["at"] = _r3(to)
            it["anchor"] = None
            it["in"] = _r3(max(0.0, float(it.get("in") or 0.0) + delta))
            it["dur"] = _r3(end - to)
            it["fade_in"] = 0.0 if delta > 0 else it.get("fade_in", 0.0)
        else:
            it["dur"] = _r3(to - start)
    else:
        return "This kind of block cannot be trimmed."
    return {"desc": "trimmed the %s of %s %s to %s" % (word, _label(it), it["id"], _fmt(to))}


def _split(edit, root, fps, b, it, body, edges, m):
    at = _num(body.get("at"))
    if at is None:
        return "Say where to cut: at (film seconds)."
    if b["point"]:
        return "A sound effect is a point in time: there is nothing to split."
    if body.get("snap"):
        e = _nearest(edges, at, SNAP_TOL)
        if e:
            at = e["t"]
    start, end = b["start"], b["end"]
    if at <= start + MIN_SEC or at >= end - MIN_SEC:
        return "Cut inside the block, at least %.1f s from each edge." % MIN_SEC
    kind = it.get("kind") or S.DEFAULT_KIND.get(it["track"], "clip")
    local = at - start
    nb = copy.deepcopy(it)
    nb["id"] = S.new_item_id(edit)
    nb["lock"], nb["by"] = False, "you"
    pos = edit["items"].index(it)
    note = ""
    if kind == "clip":
        src = _find_src(edit, it)
        if it["track"] == "V1" and S.voice_kind(it) in ("tts", "file"):
            V.after_split(it, nb)
            note = " Both halves need their replacement voice made again."
        if src and src.get("kind") == "image":
            tot = float(it.get("dur") or S.IMAGE_DEFAULT_SECONDS)
            it["dur"], nb["dur"] = _r3(local), _r3(tot - local)
        else:
            sp = max(S.SPEED_MIN, float(it.get("speed") or 1.0))
            cut = float(it["in"]) + local * sp
            if body.get("snap"):
                cut = snap_source(root, it["src"], cut)
            cut = _r3(min(max(cut, float(it["in"]) + MIN_SEC * sp), float(it["out"]) - MIN_SEC * sp))
            nb["in"], it["out"] = cut, cut
        nb["anchor"] = None
        if it["track"] == "V2":
            nb["at"], nb["until"] = _r3(at), None
    elif kind in ("scene", "captions", "layout"):
        nb["anchor"], nb["until"] = None, None
        nb["at"] = _r3(at)
        if it.get("until"):
            nb["until"] = it["until"]
            it["until"] = None
        else:
            nb["dur"] = _r3(end - at)
        it["dur"] = _r3(local)
    elif kind == "music":
        it["dur"] = _r3(local)
        it["fade_out"] = 0.0
        nb["at"], nb["anchor"] = _r3(at), None
        nb["in"] = _r3(float(it.get("in") or 0.0) + local)
        nb["dur"] = _r3(end - at)
        nb["fade_in"] = 0.0
    else:
        return "A character block has its own timed actions, so it is not split. Trim it, or ask the LLM for two characters."
    edit["items"].insert(pos + 1, nb)
    return {"desc": "split %s %s at %s into %s and %s" % (_label(it), it["id"], _fmt(at), it["id"], nb["id"]), "message": "Split into %s and %s.%s" % (it["id"], nb["id"], note)}


def _delete(edit, root, fps, b, it, body, edges, m):
    edit["items"].remove(it)
    return {"desc": "deleted %s %s (%s)" % (_label(it), it["id"], _fmt(b["start"]))}


def _pin(edit, root, fps, b, it, body, edges, m):
    if it["track"] == "V1":
        return "Picture items are in a sequence; pin the graphics, b-roll, characters, music and sounds that sit on it."
    at = _num(body.get("at"))
    at = b["start"] if at is None else at
    e = _nearest(edges, at, None, only="s")
    if not e:
        return "There is no word to pin to: no source on the picture track has word timings yet (Edit tab, Time words)."
    off = 0.0 if body.get("exact") else _r3(b["start"] - e["t"])
    if abs(off) > 30:
        return "The nearest word is %.0f s away; pin it closer to speech." % abs(off)
    it["anchor"] = {"word": e["w"], "offset": off}
    return {"desc": "pinned %s %s to the word %s" % (_label(it), it["id"], e["w"]), "message": "Pinned to word %s (it now follows that word when you re-cut)." % e["w"]}


def _unpin(edit, root, fps, b, it, body, edges, m):
    if not it.get("anchor"):
        return "That block is not pinned to a word."
    it["at"] = _r3(b["start"])
    it["anchor"] = None
    return {"desc": "unpinned %s %s (stays at %s)" % (_label(it), it["id"], _fmt(b["start"])), "message": "Unpinned: it stays at %s." % _fmt(b["start"])}


_DO = {"move": _move, "trim": _trim, "split": _split, "delete": _delete, "pin": _pin, "unpin": _unpin}


def apply(root, body, fps=24, enabled=True):
    """One gesture. -> {"ok": True, "message", "notes", "rev", "changed"} or {"error": plain text}. The edit changes only when it is accepted."""
    body = body or {}
    op = str(body.get("op") or "")
    if not enabled:
        return {"error": "Editing on the timeline is switched off (Edit tab, Timeline: \"Allow editing on the timeline\")."}
    if op not in _DO:
        return {"error": "unknown timeline gesture: %s" % op}
    if str(body.get("lane") or "") in VOICE_LANES:
        return {"error": "The voice is part of its picture block. Use the Voice box (Edit tab) to change it, or edit the picture block (V1)."}
    edit = S.load(root, fps)
    fps = int(edit.get("fps") or fps)                      # the edit's own frame rate decides every frame rounding
    iid = str(body.get("id") or "")
    it = S.item_by_id(edit, iid)
    if it is None:
        return {"error": "That item no longer exists (the timeline may be out of date: press Reload)."}
    try:
        m = TL.model(root, fps)
        b = _block(m, iid, str(body.get("lane") or "") or None)
        if b is None:
            return {"error": "%s is not on the film right now (see the placement notes). Fix its place in the lists above first." % iid}
        before = list(T.place(edit, root, fps).notes)
        need_edges = op in ("pin",) or body.get("snap")
        edges = word_edges(edit, root, fps) if need_edges else []
        work = copy.deepcopy(edit)
        wit = S.item_by_id(work, iid)
        res = _DO[op](work, root, fps, b, wit, body, edges, m)
    except Exception as e:                                          # a half-built edit must never crash the Studio
        return {"error": "That gesture could not be worked out (%s). Nothing was changed." % e}
    if isinstance(res, str):
        return {"ok": True, "changed": False, "message": "No change.", "notes": []} if res == "nothing_to_do" else {"error": res}
    after_notes = []
    try:
        norm, _n = S.norm(work, fps)
        after_notes = list(T.place(norm, root, fps).notes)
        probs = [p for p in S.validate(norm, root) if p.startswith(iid + ":")]
    except Exception as e:
        return {"error": "That would make the edit unreadable (%s). Nothing was changed." % e}
    if probs:
        return {"error": _cap(probs[0].split(": ", 1)[-1]) + " Nothing was changed."}
    new_notes = [n for n in after_notes if n not in before]
    mine = _own_notes(new_notes, iid) if op != "delete" else []
    if op not in ("delete",) and it["track"] != "V1":              # a block you moved must not make ANOTHER block drop out of the film
        mine += [n for n in new_notes if "skipped" in n and n not in mine]
    if mine:                                                         # refused, never silently clamped (36.14)
        return {"error": "That does not fit there: %s Nothing was changed." % _cap(mine[0].split(": ", 1)[-1])}
    others = [n for n in new_notes if n not in mine]
    key = "tl:%s:%s" % (op, iid) if op in ("move", "trim") else None
    out = R.commit(root, work, by="you", desc=res["desc"], key=key, fps_default=fps, autolock=True)
    return {"ok": True, "changed": out["changed"], "rev": out["rev"], "message": res.get("message") or ("Done: " + res["desc"] + "."),
            "notes": others + list(out.get("notes") or [])}
