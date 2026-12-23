#!/usr/bin/env python3
"""G1: Freestyle, voice-first (gameplan section 37). Layouts for a facecam + a screen recording, on the Edit module's G1 track.

A LAYOUT is an edit item (track G1, kind "layout") that says what the picture looks like for a span of the film:

  {"id": "i_020", "track": "G1", "kind": "layout", "layout": "screen_face", "screen": "s2", "screen_in": 41.0, "screen_speed": 1.0,
   "shape": "circle", "corner": "br", "bubble": 0.22, "border": true, "face_x": null, "hide_silent": false,
   "zoom": {"x": 0.55, "y": 0.1, "w": 0.4, "h": 0.3}, "clicks": [{"x": 0.7, "y": 0.2, "at": 1.5}],
   "at": 42.0 | "anchor": {"word": "s1:231", "offset": -0.1}, "dur": 9.0, "until": {...}}

  screen_face   the screen recording fills the frame, the facecam (the V1 picture) sits in a bubble (circle / rounded / box)
  screen_zoom   like screen_face, but the screen zooms into `zoom` (a region, fractions of the screen), with highlight / click ripples
  split         screen on one side, you on the other (portrait: you on top)
  face_only     back to you (the plain V1 picture; use it to end a screen section explicitly)

The voice is the clock: the V1 item (usually the facecam, with your ORIGINAL voice) decides length and sound. A layout never
changes the voice; the screen recording only ever supplies a picture, placed and sped up / held to fit what is said.
`screen_in` is the second of the screen recording shown when the layout starts; `screen_speed` 0.25 to 4 (a held last frame when the
recording is shorter than the layout). Source roles (`edit.sources[].role`): voice, facecam, screen, broll, music (informational:
they appear in the LLM prompt; a source can have two, like "facecam,voice").

Stdlib only. Plain-English notes, never a traceback.
"""
import json
import os
import re

LAYOUTS = ("screen_face", "screen_zoom", "split", "face_only")
SHAPES = ("circle", "rounded", "box")
CORNERS = ("tl", "tr", "bl", "br")
ROLES = ("voice", "facecam", "screen", "broll", "music")
LAYOUT_KEYS = ("layout", "screen", "screen_in", "screen_speed", "shape", "corner", "bubble", "border", "face_x", "hide_silent",
               "zoom", "zoom_to", "highlight", "clicks")
CACHE_VERSION = "g1v1"
SCREEN_DIR = os.path.join("edit", "clips")
MAX_REQUEST_SHEETS = 6
NEED_FILE = os.path.join("edit", "need_sheets.json")


def _num(v, default, lo, hi, notes=None, label=""):
    try:
        x = float(v)
        if x != x:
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


def norm_region(r, notes, label):
    """{"x","y","w","h"} as fractions of the screen -> a valid region inside 0..1, or None."""
    if r is None:
        return None
    if not isinstance(r, dict):
        notes.append("%s must look like {\"x\":0.5,\"y\":0.1,\"w\":0.4,\"h\":0.3} (fractions of the screen); dropped." % label)
        return None
    w = _num(r.get("w", 0.5), 0.5, 0.05, 1.0, notes, label + " w")
    h = _num(r.get("h", 0.5), 0.5, 0.05, 1.0, notes, label + " h")
    x = _num(r.get("x", 0.0), 0.0, 0.0, 1.0 - w, notes, label + " x")
    y = _num(r.get("y", 0.0), 0.0, 0.0, 1.0 - h, notes, label + " y")
    return {"x": round(x, 4), "y": round(y, 4), "w": round(w, 4), "h": round(h, 4)}


def norm_layout(out, it, notes, lbl):
    """Fills the layout fields of a normalised item (edit_schema._norm_other calls this for kind == 'layout')."""
    lay = str(it.get("layout") or "screen_face").strip().lower()
    if lay not in LAYOUTS:
        notes.append("%s: layout '%s' is not one of %s; using screen_face." % (lbl, lay, ", ".join(LAYOUTS)))
        lay = "screen_face"
    out["layout"] = lay
    out["screen"] = str(it.get("screen") or "").strip()
    out["screen_in"] = round(_num(it.get("screen_in", 0.0), 0.0, 0.0, 1e6, notes, lbl + " screen_in"), 3)
    out["screen_speed"] = round(_num(it.get("screen_speed", 1.0), 1.0, 0.25, 4.0, notes, lbl + " screen_speed"), 4)
    shape = str(it.get("shape") or "circle").strip().lower()
    if shape not in SHAPES:
        notes.append("%s: shape '%s' is not one of %s; using circle." % (lbl, shape, ", ".join(SHAPES)))
        shape = "circle"
    out["shape"] = shape
    corner = str(it.get("corner") or "br").strip().lower()
    if corner not in CORNERS:
        notes.append("%s: corner '%s' is not one of %s; using br (bottom right)." % (lbl, corner, ", ".join(CORNERS)))
        corner = "br"
    out["corner"] = corner
    out["bubble"] = round(_num(it.get("bubble", 0.22), 0.22, 0.08, 0.6, notes, lbl + " bubble"), 3)
    out["border"] = bool(it.get("border", True))
    fx = it.get("face_x")
    out["face_x"] = None if fx is None or fx == "auto" else round(_num(fx, 0.5, 0.0, 1.0, notes, lbl + " face_x"), 3)
    out["hide_silent"] = bool(it.get("hide_silent", False))
    out["highlight"] = bool(it.get("highlight", False))
    for k in ("zoom", "zoom_to"):
        if it.get(k) is not None:
            reg = norm_region(it.get(k), notes, "%s %s" % (lbl, k))
            out[k] = reg
        else:
            out.pop(k, None)
    clicks = []
    for c in (it.get("clicks") or []):
        if isinstance(c, dict) and c.get("x") is not None and c.get("y") is not None:
            clicks.append({"x": round(_num(c["x"], 0.5, 0.0, 1.0, notes, lbl + " click x"), 4), "y": round(_num(c["y"], 0.5, 0.0, 1.0, notes, lbl + " click y"), 4),
                           "at": round(_num(c.get("at", 0.0), 0.0, 0.0, 3600.0, notes, lbl + " click at"), 3)})
    out["clicks"] = clicks
    if lay == "screen_zoom" and out.get("zoom") is None:
        notes.append("%s: screen_zoom needs a zoom region; it will show the whole screen until you set one." % lbl)


def validate_layout(it, iid, sids):
    p = []
    lay = it.get("layout")
    if lay not in LAYOUTS:
        p.append("%s: layout must be one of %s." % (iid, ", ".join(LAYOUTS)))
        return p
    if lay == "face_only":
        return p
    s = sids.get(it.get("screen"))
    if s is None:
        p.append("%s: the %s layout needs \"screen\": the id of a screen recording source (not '%s')." % (iid, lay, it.get("screen")))
    elif s["kind"] == "audio":
        p.append("%s: source %s is audio only; a layout needs a picture." % (iid, it.get("screen")))
    elif s["kind"] == "video" and s.get("dur") and float(it.get("screen_in", 0)) > float(s["dur"]):
        p.append("%s: screen_in %.1fs is after the end of %s (%.1fs)." % (iid, float(it["screen_in"]), s["id"], float(s["dur"])))
    return p


def label(it, edit):
    lay = it.get("layout") or "layout"
    names = {"screen_face": "screen + face", "screen_zoom": "screen zoom", "split": "split screen", "face_only": "face only"}
    return "layout: " + names.get(lay, lay) + ((" " + str(it.get("screen"))) if it.get("screen") and lay != "face_only" else "")


# ------------------------------------------------------------------ compile

def active_layout(p_start, items):
    """The layout item (planned item dict from edit_tracks.place) covering film frame p_start, last one wins. -> placed dict or None."""
    hit = None
    for p in items:
        if p["kind"] == "layout" and p["start"] <= p_start < p["end"]:
            hit = p
    return hit


def build_screen_clip(rc, edit, root, cache, pc, W, H, fps, clips_dir, log=print):
    """The screen recording for one piece: exactly pc['frames'] long, W x H, no sound. -> (path, tag) or (None, why)."""
    import edit_compile as C
    import edit_schema as S
    lay = pc["layout"]
    it = lay["item"]
    src = S.source_by_id(edit, it.get("screen"))
    if src is None:
        return None, "source %s is not in the edit" % it.get("screen")
    full = os.path.join(root, *src["file"].split("/"))
    if not os.path.isfile(full):
        return None, "the file of %s is missing" % src["id"]
    frames = pc["frames"]
    sp = float(it.get("screen_speed") or 1.0)
    off = (pc["start_frame"] - lay["start"]) / float(fps)
    v_in = float(it.get("screen_in", 0.0)) + off * sp
    out = os.path.join(clips_dir, pc["id"] + "_screen.mp4")
    sig = rc.file_sig(full)
    if src["kind"] == "image":
        key = "%s|simg|%s|%d|%s|%dx%d" % (CACHE_VERSION, sig, frames, fps, W, H)
        if not cache.fresh(pc["id"] + "#s", key, out):
            rc.render_image_clip({"file": full}, frames, W, H, fps, out)
            cache.set(pc["id"] + "#s", key)
        return out, "image"
    info = rc.probe_media(full)
    if not info["dur"]:
        info["dur"] = float(src.get("dur") or 0)
    fit_mode = "blur-fill" if H > W else "fill"
    key = "%s|svid|%s|%.3f|%d|%.4f|%s|%dx%d%s" % (CACHE_VERSION, sig, v_in, frames, sp, fps, W, H, ("|" + fit_mode if H > W else ""))
    if not cache.fresh(pc["id"] + "#s", key, out):
        C._video_clip(rc, full, info, {"in": v_in, "speed": sp}, frames, fps, W, H, fit_mode, out)
        cache.set(pc["id"] + "#s", key)
        return out, "rendered"
    return out, "cached"


def find_face_x(rc, root, edit, pc, fps, log=print):
    """Automatic centre of the facecam crop for a square bubble (0..1), by the 9:16 work's subject finder. 0.5 when unsure."""
    try:
        import portrait_layouts as PL
        row = pc["row"]
        src = row["src"] or {}
        if src.get("kind") != "video" or not src.get("w") or not src.get("h"):
            return 0.5
        full = os.path.join(root, *src["file"].split("/"))
        wf = min(1.0, float(src["h"]) / float(src["w"]))
        fx, _ = PL.find_focus(rc, full, float(pc.get("v1_in") or 0.0), pc["frames"] / float(fps), int(src["w"]), int(src["h"]), wf, 1.0, say=lambda m: None)
        return fx
    except Exception as e:                               # a heuristic never stops a build
        log("[i] face finder skipped: %s" % e)
        return 0.5


def seg_spec(pc, rel_screen, face_x, fps):
    """The `freestyle` object of a timeline segment (what Remotion's Freestyle component reads)."""
    lay = pc["layout"]
    it = lay["item"]
    d = {"layout": it["layout"], "screen": rel_screen, "shape": it.get("shape") or "circle", "corner": it.get("corner") or "br",
         "bubble": float(it.get("bubble") or 0.22), "border": bool(it.get("border", True)), "faceX": face_x,
         "hideSilent": bool(it.get("hide_silent")), "highlight": bool(it.get("highlight")),
         "t0": int(pc["start_frame"] - lay["start"]), "itemFrames": int(lay["end"] - lay["start"]),
         "zoom": it.get("zoom"), "zoomTo": it.get("zoom_to"),
         "clicks": [{"x": c["x"], "y": c["y"], "frame": int(round(c["at"] * fps))} for c in (it.get("clicks") or [])]}
    return d


# ------------------------------------------------------------------ the sheet-on-request loop

def parse_need_sheets(raw, edit, notes):
    """The LLM's `need_sheets` list -> clean requests [{source, from, to, every}]. Bad entries are dropped with a plain note."""
    import edit_schema as S
    out = []
    if raw is None:
        return out
    if not isinstance(raw, list):
        notes.append("need_sheets must be a list; ignored.")
        return out
    for k, r in enumerate(raw):
        if not isinstance(r, dict):
            notes.append("need_sheets[%d] is not an object; ignored." % k)
            continue
        sid = str(r.get("source") or r.get("src") or "").strip()
        s = S.source_by_id(edit, sid)
        if s is None or s["kind"] != "video":
            notes.append("need_sheets[%d]: '%s' is not a video source of this edit; ignored." % (k, sid))
            continue
        a, b = _num(r.get("from"), None, 0.0, 1e6), _num(r.get("to"), None, 0.0, 1e6)
        if a is None or b is None or b - a < 1.0:
            notes.append("need_sheets[%d]: give \"from\" and \"to\" in source seconds, at least 1 s apart; ignored." % k)
            continue
        if s.get("dur"):
            b = min(b, float(s["dur"]))
            if b - a < 1.0:
                notes.append("need_sheets[%d]: the range is outside %s (%.1f s); ignored." % (k, sid, float(s["dur"])))
                continue
        ev = _num(r.get("every"), 2.0, 0.1, 600.0)
        out.append({"source": sid, "from": round(a, 2), "to": round(b, 2), "every": round(ev, 2)})
    if len(out) > MAX_REQUEST_SHEETS:
        notes.append("need_sheets: only the first %d requests are kept." % MAX_REQUEST_SHEETS)
        out = out[:MAX_REQUEST_SHEETS]
    return out


def save_requests(root, reqs):
    p = os.path.join(root, NEED_FILE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump({"requests": reqs}, f, indent=2)


def load_requests(root):
    try:
        with open(os.path.join(root, NEED_FILE), encoding="utf-8") as f:
            r = json.load(f).get("requests")
        return r if isinstance(r, list) else []
    except (OSError, ValueError):
        return []


def grid_for(a, b, every, max_tiles=20):
    """Tiles for a range: one frame every `every` seconds, at most max_tiles (the interval grows). -> (cols, rows, interval seconds)."""
    n = max(1, int(round((b - a) / max(0.1, every))))
    n = min(max_tiles, max(2, n))
    cols = 4 if n <= 12 else 5
    rows = -(-n // cols)
    return cols, rows, (b - a) / float(cols * rows)


def build_requested(rc, edit, log=print):
    """Builds one sheet per saved request into edit/sheets/ (edit_need_<source>_<from>-<to>.jpg). -> number made."""
    import edit_sheets as SH
    root = rc.ROOT
    reqs = load_requests(root)
    if not reqs:
        log("No sheets were requested. Paste the LLM's answer into 'Check answer' first (a reply with need_sheets saves the request).")
        return 0
    os.makedirs(os.path.join(root, SH.SHEETS), exist_ok=True)
    made = 0
    for r in reqs:
        s = next((x for x in edit["sources"] if x["id"] == r["source"]), None)
        if s is None:
            log("[!] %s is not in the edit any more; skipped." % r["source"])
            continue
        full = os.path.join(root, *s["file"].split("/"))
        if not os.path.isfile(full):
            log("[!] %s: the file is missing." % s["id"])
            continue
        a, b = float(r["from"]), float(r["to"])
        cols, rows, step = grid_for(a, b, float(r.get("every") or 2.0))
        out = os.path.join(root, SH.SHEETS, "edit_need_%s_%d-%d.jpg" % (s["id"], int(a), int(b)))
        ok, err = rc.make_sheet(full, a, b - a, cols, rows, 360 if cols * rows > 12 else 480, out)
        if ok:
            made += 1
            log("[+] %s: %s to %s, a frame about every %.1f s (%d x %d tiles) -> %s" % (s["id"], rc.fmt_mmss(a), rc.fmt_mmss(b), step, cols, rows, os.path.basename(out)))
        else:
            log("    [!] failed: %s" % err)
    return made


# ------------------------------------------------------------------ the voice-first prompt part

PROMPT_HELP = """== FREESTYLE (voice-first): screen recordings under your own voice ==
The source with your voice (usually the facecam) is the clock. Its audio is NEVER replaced here. A layout changes only the picture:
  {"op":"layout", "layout":"screen_face", "screen":"s2", "screen_in":41.0, "word":"s1:231", "dur":9, "shape":"circle", "corner":"br", "bubble":0.22}
      screen recording fills the frame, you in a bubble. screen_in = the second of the recording to show when the layout starts.
  {"op":"layout", "layout":"screen_zoom", "screen":"s2", "screen_in":70, "word":"s1:260", "dur":6, "zoom":{"x":0.55,"y":0.1,"w":0.4,"h":0.3}, "highlight":true, "clicks":[{"x":0.7,"y":0.2,"at":1.5}]}
      same, zoomed on a region (fractions 0..1 of the screen: x,y = top-left corner, w,h = size) so a small button is readable.
  {"op":"layout", "layout":"split", "screen":"s2", "screen_in":10, "word":"s1:100", "dur":8}     screen beside you
  {"op":"layout", "layout":"face_only", "word":"s1:300", "dur":5}                                   back to you (default when no layout covers the time)
  "screen_speed": 0.25 to 4 fits a slow or fast recording to your speech; a recording shorter than the layout holds its last frame.
  Change one later with {"op":"change","id":"i_020","screen_in":72,"zoom":{...},"corner":"bl"}.
YOU CANNOT WATCH THE RECORDING. Match what you say to what the screen shows with the contact sheets (frames with time stamps) and the transcript:
find the sheet frame where the thing the speaker mentions appears, and set screen_in to that time (minus about 0.5 s). Accuracy is about one sheet interval.
When the sheets are too far apart (small UI, a click that lasts a moment, two similar screens), ASK for closer ones instead of guessing:
add to your reply  "need_sheets": [{"source":"s2", "from":60, "to":90, "every":1.5}]   (source seconds; one frame about every `every` seconds)
and do the layouts you are sure about now. The user builds those sheets and pastes them back; then you fix the screen_in values with "change"."""


def source_role_lines(edit):
    out = []
    for s in edit.get("sources", []):
        r = s.get("role")
        if r:
            out.append("%s is your %s" % (s["id"], str(r).replace(",", " and ")))
    return out
