#!/usr/bin/env python3
"""F3: puts the items of the OTHER tracks on the film and cuts the picture sequence into PIECES (gameplan section 36.12).

The engine (scenes, characters, sound cues, captions, Remotion, the exports) works on SEGMENTS, one picture clip each. The edit has
more going on than that: b-roll over the picture, a motion plate for 3 seconds in the middle of a take, a caption look for one
section, a character for a while. So the compile cuts every V1 item into PIECES wherever something starts or stops; each piece is
an ordinary segment and carries what is active in it. The cuts are invisible: the picture and the voice are cut from the SAME source
at consecutive frames, and a piece inside a V1 item enters with a `cut` transition.

    place(edit, root, fps)  -> Placed: every V2 / G1 / C1 / A3 / A2 item with a start frame and a length, plus plain notes
    pieces(edit, placed)    -> [piece] covering the film frame by frame (the V1 rows, cut where needed)

Word anchors ("s1:231" + offset) become film time here: the film time of a SOURCE moment is the start of the V1 item that plays it
plus the distance into that item (divided by its speed). A word that was cut out snaps to the nearest kept moment and says so.
Stdlib only.
"""
import edit_schema as S
import edit_sources as ES
import edit_voice as V

MIN_PIECE_FRAMES = 4            # a piece shorter than this is merged into its neighbour (a boundary that is not a V1 cut is dropped)
MIN_SCENE_FRAMES = 6
PIECE_TRACKS = ("V2", "G1", "C1")


def source_to_film(rows, sid, t):
    """Source seconds `t` of source `sid` -> (film seconds, note). note is '' when the moment is in the film."""
    best = None
    for r in rows:
        it = r["item"]
        if it.get("src") != sid or (r["src"] or {}).get("kind") == "image":
            continue
        a, b, sp = float(it.get("in", 0)), float(it.get("out", 0)), float(it.get("speed") or 1.0)
        if a <= t < b:
            if r.get("vmap"):                           # F4: this item speaks a replacement voice; follow the matching new word
                return r["start"] + V.interp(r["vmap"], (t - a) / sp), ""
            return r["start"] + (t - a) / sp, ""
        d = a - t if t < a else t - b
        cand = (d, r["start"] if t < a else r["start"] + r["seconds"])
        if best is None or cand[0] < best[0]:
            best = cand
    if best is None:
        return None, "source %s is not on the picture track, so the anchor cannot be placed." % sid
    return best[1], "that moment was cut out of the film; placed at the nearest kept moment (%.1fs away)." % best[0]


def anchor_to_film(edit, rows, root, anchor, cache):
    """{"word": "s1:231", "offset": -0.1} -> (film seconds or None, note)."""
    sid, _, idx = str(anchor["word"]).partition(":")
    if sid not in cache:
        cache[sid] = ES.load_words(root, sid)
    words = cache[sid]
    try:
        w = words[int(idx)]
    except (ValueError, IndexError):
        return None, "word %s does not exist (source %s has %d timed words)." % (anchor["word"], sid, len(words))
    t, note = source_to_film(rows, sid, float(w["s"]))
    if t is None:
        return None, note
    return max(0.0, t + float(anchor.get("offset") or 0.0)), note


class Placed(object):
    def __init__(self):
        self.items = []          # {"item", "kind", "track", "start", "end", "frames", "point"}
        self.notes = []
        self.total = 0


def _sec(it, rows, edit, root, fps, cache, notes, key="anchor"):
    a = it.get(key)
    if a:
        t, note = anchor_to_film(edit, rows, root, a, cache)
        if note:
            notes.append("%s: %s" % (it["id"], note))
        if t is not None:
            return t
        if it.get("at") is not None:
            return float(it["at"])
        return None
    if it.get("at") is not None:
        return float(it["at"])
    return None


def place(edit, root, fps=None):
    fps = int(fps or edit.get("fps") or 24)
    rows = V.attach(S.rows(edit, fps), root)
    total = sum(r["frames"] for r in rows)
    pl = Placed()
    pl.total = total
    cache = {}
    notes = pl.notes
    for it in edit.get("items", []):
        tr, kind = it.get("track"), it.get("kind") or S.DEFAULT_KIND.get(it.get("track"), "clip")
        if tr in ("V1", "A1") or tr not in S.COMPILED_TRACKS:
            continue
        iid = it["id"]
        start = _sec(it, rows, edit, root, fps, cache, notes)
        if start is None:
            notes.append("%s: has no usable start (no \"at\" and its anchor could not be placed); skipped." % iid)
            continue
        sf = int(round(start * fps))
        if kind == "sfx":
            if sf >= total:
                notes.append("%s: starts after the end of the film (%.1fs); skipped." % (iid, total / float(fps)))
                continue
            pl.items.append({"item": it, "kind": kind, "track": tr, "start": max(0, sf), "end": max(0, sf), "frames": 0, "point": True})
            continue
        if kind == "music":
            sf = max(0, sf)
            if it.get("dur"):
                fr = int(round(float(it["dur"]) * fps))
            else:
                fr = total - sf
            pl.items.append({"item": it, "kind": kind, "track": tr, "start": sf, "end": min(total, sf + max(1, fr)),
                             "frames": max(0, min(total, sf + max(1, fr)) - sf), "point": False})
            continue
        if kind == "clip":
            src = S.source_by_id(edit, it["src"])
            fr = max(1, int(round(S.item_seconds(it, src) * fps)))
        else:
            fr = None
            if it.get("until"):
                t2 = _sec(it, rows, edit, root, fps, cache, notes, "until")
                if t2 is not None:
                    fr = int(round(t2 * fps)) - sf
                    if fr <= 0:
                        notes.append("%s: its end comes before its start; using dur instead." % iid)
                        fr = None
            if fr is None:
                fr = max(1, int(round(float(it.get("dur") or S.SCENE_DEFAULT_SECONDS) * fps)))
        if sf >= total:
            notes.append("%s: starts at %.1fs, after the end of the film (%.1fs); skipped." % (iid, sf / float(fps), total / float(fps)))
            continue
        sf = max(0, sf)
        end = min(total, sf + fr)
        if end < sf + fr:
            notes.append("%s: runs past the end of the film; shortened." % iid)
        pl.items.append({"item": it, "kind": kind, "track": tr, "start": sf, "end": end, "frames": end - sf, "point": False})
    _fit_scenes(pl, rows, fps)
    return pl


def _row_at(rows, frame):
    for r in rows:
        if r["start_frame"] <= frame < r["start_frame"] + r["frames"]:
            return r
    return rows[-1] if rows else None


def _fit_scenes(pl, rows, fps):
    """A scene is one plate: it stays inside the V1 item it starts in and never overlaps another scene."""
    scenes = sorted([p for p in pl.items if p["kind"] == "scene"], key=lambda p: p["start"])
    last_end = -1
    for p in scenes:
        iid = p["item"]["id"]
        r = _row_at(rows, p["start"])
        if r is not None:
            row_end = r["start_frame"] + r["frames"]
            if p["end"] > row_end:
                pl.notes.append("%s: a scene cannot cross a cut of the picture track; shortened to the end of %s (%.1fs)." % (iid, r["item"]["id"], row_end / float(fps)))
                p["end"] = row_end
        if p["start"] < last_end:
            pl.notes.append("%s: overlaps the previous scene, which is still on screen; skipped (scenes cannot overlap)." % iid)
            p["skip"] = True
            continue
        p["frames"] = p["end"] - p["start"]
        if p["frames"] < MIN_SCENE_FRAMES:
            pl.notes.append("%s: shorter than %d frames after fitting; skipped." % (iid, MIN_SCENE_FRAMES))
            p["skip"] = True
            continue
        last_end = p["end"]
    pl.items = [p for p in pl.items if not p.get("skip")]


def pieces(edit, pl, fps=None):
    """The picture sequence cut where something starts or stops. -> [piece dicts, in film order]."""
    fps = int(fps or edit.get("fps") or 24)
    rows = S.rows(edit, fps)
    if not rows:
        return []
    total = pl.total
    must = {0, total}
    for r in rows:
        must.add(r["start_frame"])
        must.add(r["start_frame"] + r["frames"])
    scenes = [p for p in pl.items if p["kind"] == "scene"]
    prot = [(p["start"], p["end"]) for p in scenes]
    scene_edges = set()
    for p in scenes:
        scene_edges.update((p["start"], p["end"]))
    opt = set()
    for p in pl.items:
        if p["track"] in PIECE_TRACKS and not p["point"]:
            opt.add(p["start"])
            opt.add(p["end"])
    opt = {b for b in opt if 0 < b < total} - must
    inside = {b for b in opt if any(a < b < c for a, c in prot) and b not in scene_edges}
    for b in sorted(inside):
        pl.notes.append("something starts or stops at %.1fs inside a scene; it takes effect after the scene (a scene is one plate)." % (b / float(fps)))
    opt -= inside
    keep = set(must) | scene_edges
    for b in sorted(opt - keep):
        keep.add(b)
    bounds = sorted(keep)
    changed = True
    while changed:                                   # merge slivers: drop an optional boundary that makes a piece too short
        changed = False
        for k in range(1, len(bounds) - 1):
            b = bounds[k]
            if b in must or b in scene_edges:
                continue
            if b - bounds[k - 1] < MIN_PIECE_FRAMES or bounds[k + 1] - b < MIN_PIECE_FRAMES:
                del bounds[k]
                changed = True
                break
    out, per_row = [], {}
    look_default = (edit.get("captions") or {}).get("look") or None
    for a, b in zip(bounds, bounds[1:]):
        if b <= a:
            continue
        r = _row_at(rows, a)
        it = r["item"]
        sp = float(it.get("speed") or 1.0)
        n = per_row.get(it["id"], 0) + 1
        per_row[it["id"]] = n
        scene = next((p["item"] for p in scenes if p["start"] <= a < p["end"]), None)
        v2 = None
        for p in pl.items:
            if p["track"] == "V2" and p["kind"] == "clip" and p["start"] <= a < p["end"]:
                v2 = p
        looks = [p["item"] for p in pl.items if p["kind"] == "captions" and p["start"] <= a < p["end"]]
        chars = [p["item"] for p in pl.items if p["kind"] == "character" and p["start"] <= a < p["end"]]
        lays = [p for p in pl.items if p["kind"] == "layout" and p["start"] <= a < p["end"]]
        layout = lays[-1] if lays else None
        if layout is not None and layout["item"].get("layout") == "face_only":
            layout = None
        if layout is not None and scene is not None:
            pl.notes.append("%s: a scene covers %.1fs, so the layout is not shown there (a scene is the whole picture)." % (layout["item"]["id"], a / float(fps)))
            layout = None
        if scene is not None:
            pid = scene["id"]
        elif n == 1:
            pid = it["id"]
        else:
            pid = "%s_%d" % (it["id"], n)
        off = (a - r["start_frame"]) / float(fps)
        out.append({"id": pid, "start_frame": a, "frames": b - a, "row": r, "first_of_row": a == r["start_frame"],
                    "v1_in": float(it.get("in", 0)) + off * sp if (r["src"] or {}).get("kind") != "image" else None,
                    "pic": ({"item": v2["item"], "off": (a - v2["start"]) / float(fps)} if v2 else None),
                    "scene": scene, "look": (looks[-1].get("look") if looks else look_default) or None,
                    "chars": chars, "layout": layout})
    return out


def film_to_piece(pcs, frame):
    for p in pcs:
        if p["start_frame"] <= frame < p["start_frame"] + p["frames"]:
            return p
    return pcs[-1] if pcs else None
