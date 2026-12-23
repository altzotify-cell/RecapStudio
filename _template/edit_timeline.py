#!/usr/bin/env python3
"""F5a: the timeline view of the Edit module, READ ONLY (gameplan section 36.3). Nothing here writes: no edit.json, no revision, no lock.

`model(project_dir)` -> one dict the Studio draws as lanes of blocks on a film-seconds axis. It does not invent a second timeline:
block times come from the same functions the build uses, so what you see is where the film puts things.

    V1 picture        edit_schema.rows            (ripple: start is derived; a replaced voice can make a block longer, S.voice_slot)
    A1 voice          one block per V1 item: the ORIGINAL sound, or the made replacement voice (state: ready / stale / missing)
    A1 original       only replaced items: the original sound kept on a muted lane (what the exports mark disabled)
    V2 b-roll, G1 scenes, G1 captions, C1 characters, A2 music, A3 sound effects (a point, no length)
                      edit_tracks.place           (anchors resolved through the word timings and the V1 ripple; notes say what moved)

Block lengths of V1 / A1 use `edit_schema.item_seconds` (the voice slot), never the pure picture length, as 36.13 asks.
F5b (not here) will make blocks draggable; the block dict already carries `lock` and `by` for it.
"""
import os

import edit_schema as S
import edit_sources as ES
import edit_tracks as T
import edit_voice as V

LANES = (
    {"id": "V1", "label": "V1 picture", "track": "V1"},
    {"id": "A1", "label": "A1 voice", "track": "A1"},
    {"id": "A1o", "label": "A1 original (muted)", "track": "A1", "muted": True},
    {"id": "V2", "label": "V2 b-roll", "track": "V2"},
    {"id": "G1s", "label": "G1 scenes", "track": "G1"},
    {"id": "G1c", "label": "G1 captions", "track": "G1"},
    {"id": "C1", "label": "C1 characters", "track": "C1"},
    {"id": "A2", "label": "A2 music", "track": "A2"},
    {"id": "A3", "label": "A3 sound effects", "track": "A3"},
)
SNIPPET_WORDS = 14


def _r(x):
    return round(float(x), 3)


def _snippet(root, src, it, cache):
    """The first words a V1 item plays (from its source transcript), or ''."""
    sid = it.get("src")
    if not src or src.get("kind") == "image" or not src.get("words"):
        return ""
    if sid not in cache:
        cache[sid] = ES.load_words(root, sid)
    a, b = float(it.get("in", 0)), float(it.get("out", 0))
    ws = [w["w"] for w in cache[sid] if a <= float(w["s"]) < b]
    txt = " ".join(ws[:SNIPPET_WORDS])
    return txt + (" ..." if len(ws) > SNIPPET_WORDS else "")


def _label(it, kind, src, edit):
    if kind == "scene":
        return (it.get("brief") or "scene").strip()[:60]
    if kind == "layout":
        import freestyle
        return freestyle.label(it, edit)
    if kind == "captions":
        return "captions: " + (it.get("look") or "default")
    if kind == "character":
        return (it.get("character") or "character") + (" (speaks)" if it.get("speaker") else "")
    if kind == "music":
        s = S.source_by_id(edit, it.get("src")) if it.get("src") else None
        return "music " + ((s or {}).get("name") or str(it.get("src") or ""))
    if kind == "sfx":
        return str(it.get("sound") or "sound") + (" (muted)" if it.get("mute") else "")
    if kind == "clip":
        return (src or {}).get("name") or str(it.get("src") or "")
    return kind


def model(root, fps=None, snaps=False):
    """-> {"fps", "rev", "total", "lanes": [{id, label, muted, blocks}], "notes", "counts", "empty"}; never raises on a half-built edit."""
    edit = S.load(root, fps or 24)
    fps = int(edit.get("fps") or fps or 24)
    rows = V.attach(S.rows(edit, fps), root)
    total = sum(r["frames"] for r in rows) / float(fps)
    vst = V.status(root, edit)
    cache = {}
    lanes = {l["id"]: {"id": l["id"], "label": l["label"], "muted": bool(l.get("muted")), "blocks": []} for l in LANES}

    def put(lane, it, kind, start, end, label, point=False, **extra):
        b = {"id": it["id"], "lane": lane, "track": it.get("track"), "kind": kind, "label": label, "start": _r(start), "end": _r(end),
             "point": bool(point), "lock": bool(it.get("lock")), "by": it.get("by") or "llm"}
        b.update(extra)
        lanes[lane]["blocks"].append(b)

    for r in rows:
        it, src = r["item"], r["src"]
        slot_end = r["start"] + r["seconds"]
        vk = S.voice_kind(it)
        st = vst.get(it["id"]) or {}
        slot = S.voice_slot(it, S.picture_seconds(it, src)) if vk in ("tts", "file") else None
        put("V1", it, "clip", r["start"], slot_end, _label(it, "clip", src, edit),
            src=it.get("src"), src_name=(src or {}).get("name"), media=(src or {}).get("kind"), speed=it.get("speed", 1.0),
            vol=it.get("vol", 1.0), fit=it.get("fit") or "", src_in=it.get("in"), src_out=it.get("out"), dur=it.get("dur"),
            words=_snippet(root, src, it, cache), voice=it.get("voice") or "original", frames=r["frames"])
        if (src or {}).get("kind") == "image":
            pass                                         # a still has no sound
        elif vk in ("tts", "file"):
            put("A1", it, "voice", r["start"], slot_end, "%s%s" % (it.get("voice"), "" if st.get("state", "ready") == "ready" else " (%s)" % st.get("state")),
                voice=it.get("voice"), voice_state=st.get("state", "missing"), say=st.get("text") or it.get("say") or "",
                voice_fit=it.get("voice_fit") or "auto", voice_dur=it.get("voice_dur") or 0,
                grow=bool(slot and slot["grow"]), tempo=round(slot["tempo"], 3) if slot else 1.0, cut=round(slot["cut"], 3) if slot else 0.0)
            put("A1o", it, "original", r["start"], slot_end, "original sound (muted)", voice="original", muted=True)
        elif src and src.get("has_audio"):
            put("A1", it, "voice", r["start"], slot_end, "original sound", voice="original", voice_state="original")

    notes = []
    try:
        pl = T.place(edit, root, fps)
        notes = list(pl.notes)
        for p in pl.items:
            it, kind, tr = p["item"], p["kind"], p["track"]
            lane = {"V2": "V2", "A2": "A2", "A3": "A3", "C1": "C1"}.get(tr)
            if tr == "G1":
                lane = "G1c" if kind == "captions" else "G1s"
            if lane is None:
                continue
            start, end = p["start"] / float(fps), p["end"] / float(fps)
            src = S.source_by_id(edit, it.get("src")) if it.get("src") else None
            ex = {"anchor": it.get("anchor"), "at": it.get("at"), "until": it.get("until"), "dur": it.get("dur"), "vol": it.get("vol")}
            for k in ("brief", "composition", "look", "character", "pos", "size", "speaker", "cues", "sound", "mute", "fade_in", "fade_out", "loop", "layout", "screen", "screen_in", "screen_speed", "shape", "corner", "bubble", "zoom"):
                if k in it:
                    ex[k] = it[k]
            put(lane, it, kind, start, end, _label(it, kind, src, edit), point=bool(p.get("point")), src=it.get("src"), **ex)
    except Exception as e:                                # a half-built edit must still show its picture track
        notes.append("The other tracks could not be placed: %s" % e)

    out = [lanes[l["id"]] for l in LANES]
    tot = max([total] + [b["end"] for l in out for b in l["blocks"]]) if out else total
    counts = {l["id"]: len(l["blocks"]) for l in out}
    res = {"fps": fps, "rev": edit.get("rev", 0), "total": _r(total), "span": _r(tot), "lanes": out, "notes": notes, "counts": counts,
           "empty": not rows, "words_sources": [s["id"] for s in edit.get("sources", []) if s.get("words")]}
    if snaps:                                             # F5b: film times of the word edges, for snapping while dragging (the drop is still checked on the server)
        try:
            import edit_timeline_ops as TO
            we = TO.word_edges(edit, root, fps)[:TO.MAX_SNAPS]
            res["snaps"] = [[e["t"], e["w"], e["edge"]] for e in we]
        except Exception:
            res["snaps"] = []
    return res


def find_block(m, bid):
    """The block with item id `bid` (first lane that has it), or None. For tests and the inspector."""
    for l in m["lanes"]:
        for b in l["blocks"]:
            if b["id"] == bid:
                return b
    return None
