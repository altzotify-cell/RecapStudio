"""Review loop (gameplan R3): contact sheets of the scenes, so the chat can LOOK at what it made.

  python recap.py scenesheet [--only d_03,d_05] [--range d_03-d_08 | 0-45] [--force]

For every scene segment in the range it renders 4-6 low-resolution stills of the REAL film picture (footage + scene +
captions, as the final video draws it): start, the emphasised words (beats), the held end, plus one 9:16 frame. They are
assembled into ONE contact sheet PNG per segment, and one combined sheet for the whole range (one tile per segment).

  sheets/review/<segment id>.png     the per-segment sheet            (travels in the film pack)
  sheets/review/_range.png (_2, ...) the combined sheet of the range  (travels first)
  sheets/review/_frames/             the raw stills (cache; not sent anywhere)
  sheets/review/index.json           what was made, from which state (the cache key)

NOT sheets/ itself: that folder already holds the footage-selection sheets of the 'sheets' step.
Cached: a segment is rendered again only when its timeline entry, its scene code, the theme, the style or the kit changed.
Python (stdlib + Pillow) does the planning and the assembly; remotion/tools/render_stills.mjs does the rendering.
"""

import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import time

SHEET_VERSION = 1
REVIEW_DIR = os.path.join("sheets", "review")
FRAMES_DIR = "_frames"
INDEX_FILE = "index.json"
SCENE_TYPES = ("generated", "keywords")
MAX_TILES = 6                 # 16:9 stills per segment sheet
RANGE_COLS = 4
RANGE_PER_PART = 24
TILE_W = 420                  # width of a 16:9 tile on a segment sheet
RANGE_TILE_W = 360
STILL_WIDTH = 480             # stills are rendered at about this width (low resolution); tiles are scaled down from it
MIN_GAP_S = 0.8               # beats closer than this are merged


# --------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------
def _read_json(path, default):
    """Reads JSON tolerantly: UTF-8 with or without a BOM (Windows Notepad), UTF-16 (PowerShell). A missing file gives
    the default silently; a file that exists but cannot be parsed prints one plain warning (it used to fail silently)."""
    if not os.path.exists(path):
        return default
    last = None
    for enc in ("utf-8-sig", "utf-16"):
        try:
            with open(path, "r", encoding=enc) as f:
                return json.load(f)
        except (UnicodeError, ValueError) as e:
            last = e
        except OSError as e:
            last = e
            break
    print(f"[!] {os.path.basename(path)} exists but could not be read ({last}); using the defaults. "
          "Open it in an editor, check for a typo (a trailing comma, a missing quote) and save it as UTF-8.")
    return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _safe(s):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", str(s))


def review_dir(root):
    return os.path.join(root, REVIEW_DIR)


def is_scene_seg(seg):
    return (seg.get("scene") or {}).get("type") in SCENE_TYPES


# --------------------------------------------------------------------
# range
# --------------------------------------------------------------------
def parse_range(spec, segments, fps):
    """spec: '' (everything) | 'd_03-d_08' (segment ids, either end may be missing: 'd_05-') | '0-45' (seconds of the film).
    Returns (list of segment indexes, plain description). Raises ValueError with a plain message."""
    spec = (spec or "").strip()
    if not spec or spec.lower() in ("all", "*"):
        return list(range(len(segments))), "the whole film"
    ids = [str(s["id"]) for s in segments]
    if spec in ids:
        i = ids.index(spec)
        return [i], f"segment {spec}"
    # seconds: "12-45", "12.5-40", "-30", "20-"
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)?\s*[-:–]\s*(\d+(?:\.\d+)?)?\s*", spec)
    if m and (m.group(1) or m.group(2)):
        a = float(m.group(1)) if m.group(1) else 0.0
        b = float(m.group(2)) if m.group(2) else float("inf")
        out = [i for i, s in enumerate(segments)
               if s["startFrame"] / fps < b and (s["startFrame"] + s["durationFrames"]) / fps > a]
        if not out:
            raise ValueError(f"no segment lies between {spec} seconds")
        return out, f"{spec} seconds"
    # ids: try every '-' as the separator (ids may contain '-')
    for k in [p.start() for p in re.finditer(r"-", spec)]:
        a, b = spec[:k].strip(), spec[k + 1:].strip()
        if (not a or a in ids) and (not b or b in ids) and (a or b):
            i0 = ids.index(a) if a else 0
            i1 = ids.index(b) if b else len(ids) - 1
            if i0 > i1:
                i0, i1 = i1, i0
            return list(range(i0, i1 + 1)), f"{ids[i0]} to {ids[i1]}"
    raise ValueError(f"'{spec}' is not a range. Use two segment ids ('d_03-d_08'), seconds ('0-45') or leave it empty for the whole film.")


# --------------------------------------------------------------------
# which frames
# --------------------------------------------------------------------
def pick_frames(seg, nxt, fps, tr_on=True, default_tr=0):
    """4-6 SEGMENT-LOCAL frames: start (after the entering transition), up to 3 beats (emphasised words, else evenly spread),
    and the end (just before the exit transition, so it shows whether the end state holds). -> [{"frame", "label"}]"""
    dur = max(1, int(seg.get("durationFrames") or 1))
    if dur <= 6:
        return [{"frame": dur // 2, "label": "mid"}]
    enter = int(seg.get("transitionFrames") if seg.get("transitionFrames") is not None else default_tr) if tr_on else 0
    exit_ = 0
    if tr_on and nxt:
        exit_ = int(nxt.get("transitionFrames") if nxt.get("transitionFrames") is not None else default_tr)
    first = min(dur - 2, max(3, enter + 2))
    if first > dur * 0.3:
        first = max(2, int(dur * 0.1))
    last = max(first + 1, dur - 1 - exit_ - 1)
    last = min(last, dur - 1)

    gap = max(4, int(MIN_GAP_S * fps))
    chosen = [(first, "start")]
    beats = []
    for w in seg.get("words") or []:
        if w.get("emphasis"):
            f = int(w.get("startFrame") or 0)
            if first + gap <= f <= last - gap and all(abs(f - b[0]) >= gap for b in beats):
                beats.append((f, "beat: " + str(w.get("word") or "").strip(" .,;:!?\"'")[:14]))
    beats = beats[:3]
    if len(beats) < 2:                       # no (or one) emphasised word: spread the beats over the middle
        want = 2 if dur > fps * 2 else 1
        for k in range(1, want + 1):
            f = first + int((last - first) * k / (want + 1))
            if all(abs(f - b[0]) >= gap for b in beats) and abs(f - first) >= gap and abs(last - f) >= gap:
                beats.append((f, "mid"))
    chosen += sorted(beats)
    chosen.append((last, "end"))
    out, seen = [], []
    for f, label in chosen:
        if any(abs(f - s) < 3 for s in seen):
            continue
        seen.append(f)
        out.append({"frame": int(f), "label": label})
    return out[:MAX_TILES]


def portrait_frame(seg, frames):
    dur = max(1, int(seg.get("durationFrames") or 1))
    return int(min(dur - 1, max(0, round(dur * 0.6))))


def context_frame(seg):
    return max(0, int(seg.get("durationFrames") or 1) // 2)


# --------------------------------------------------------------------
# cache key
# --------------------------------------------------------------------
def segment_key(root, tl, i, rdir_hash, frames, kind="scene"):
    """Changes when anything that shows in the picture of segment i changes."""
    segs = tl["segments"]
    seg = {k: v for k, v in segs[i].items() if k not in ("startFrame", "audio", "origAudio", "sfx", "text")}
    nxt = segs[i + 1] if i + 1 < len(segs) else None
    clip = os.path.join(root, "remotion_public", *str(segs[i].get("video") or "").split("/"))
    try:
        st = os.stat(clip)
        clip_sig = [st.st_size, st.st_mtime_ns]
    except OSError:
        clip_sig = None
    scene_file = (segs[i].get("scene") or {}).get("file") or os.path.join("scenes", f"{segs[i]['id']}.tsx")
    payload = {"v": SHEET_VERSION, "seg": seg, "next_tr": [(nxt or {}).get("transition"), (nxt or {}).get("transitionFrames")],
               "wh": [tl.get("width"), tl.get("height"), tl.get("fps")], "theme": tl.get("theme"), "style": tl.get("style"), "finish": tl.get("finish"),
               "code": hashlib.sha1(_read_text(os.path.join(root, scene_file)).encode("utf-8")).hexdigest(),
               "clip": clip_sig, "kit": rdir_hash, "frames": frames, "kind": kind}
    return hashlib.sha1(json.dumps(payload, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:20]


# --------------------------------------------------------------------
# pictures (Pillow)
# --------------------------------------------------------------------
def _font(size, bold=False):
    from PIL import ImageFont
    names = (["arialbd.ttf", "DejaVuSans-Bold.ttf"] if bold else []) + ["arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]
    for n in names:
        try:
            return ImageFont.truetype(n, size)
        except OSError:
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:
        return ImageFont.load_default()


def _tag(draw, xy, text, font, fill=(255, 255, 255), bg=(0, 0, 0, 190)):
    x, y = xy
    l, t, r, b = draw.textbbox((x, y), text, font=font)
    draw.rectangle((l - 4, t - 2, r + 4, b + 3), fill=bg)
    draw.text((x, y), text, font=font, fill=fill)


def _fit(img, w=None, h=None):
    from PIL import Image
    if w is not None:
        h = max(1, round(img.height * w / img.width))
    else:
        w = max(1, round(img.width * h / img.height))
    return img.convert("RGB").resize((w, h), Image.LANCZOS)


def _wrap(text, font, draw, width, lines=2):
    words, out, cur = str(text).split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width:
            cur = t
        else:
            if cur:
                out.append(cur)
            cur = w
            if len(out) == lines:
                break
    if cur and len(out) < lines:
        out.append(cur)
    if len(out) == lines and " ".join(out) != " ".join(words):
        out[-1] = out[-1].rstrip(" .,") + "…"
    return out


def make_segment_sheet(out_path, head, tiles, portrait, fps):
    """head: {"id","composition","seconds","narration"}; tiles: [(png, local frame, label)]; portrait: png | None."""
    from PIL import Image, ImageDraw
    pad, cols = 8, 3
    ims = [(_fit(Image.open(p), w=TILE_W), f, lab) for p, f, lab in tiles]
    th = ims[0][0].height
    rows = (len(ims) + cols - 1) // cols
    grid_w = cols * TILE_W + (cols + 1) * pad
    grid_h = rows * th + (rows + 1) * pad
    pim = _fit(Image.open(portrait), h=grid_h - 2 * pad) if portrait else None
    head_h = 62
    W = grid_w + ((pim.width + pad) if pim else 0)
    sheet = Image.new("RGB", (W, head_h + grid_h), (20, 20, 24))
    d = ImageDraw.Draw(sheet, "RGBA")
    f_big, f_mid, f_small = _font(20, True), _font(14), _font(13)
    d.text((pad + 2, 8), f"{head['id']}  ·  {head.get('composition') or '—'}  ·  {head.get('seconds', 0):.1f} s", font=f_big, fill=(255, 255, 255))
    for k, line in enumerate(_wrap(head.get("narration") or "", f_mid, d, W - 2 * pad - 4, lines=1)):
        d.text((pad + 2, 36 + 18 * k), "“" + line + "”", font=f_mid, fill=(190, 190, 200))
    for n, (im, f, lab) in enumerate(ims):
        x = pad + (n % cols) * (TILE_W + pad)
        y = head_h + pad + (n // cols) * (th + pad)
        sheet.paste(im, (x, y))
        _tag(d, (x + 6, y + 6), f"{n + 1}  {f / fps:.1f}s  {lab}", f_small)       # top-left: the tool's captions sit at the bottom
    if pim:
        x, y = grid_w, head_h + pad
        sheet.paste(pim, (x, y))
        _tag(d, (x + 6, y + 6), "9:16", f_small)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    sheet.save(out_path, "PNG", optimize=True)
    return out_path


def make_range_sheets(out_dir, tiles, fps):
    """tiles: [{"png","id","composition","seconds","scene":bool,"label"}]. -> list of written files (parts of 24)."""
    from PIL import Image, ImageDraw
    pad = 8
    for old in os.listdir(out_dir) if os.path.isdir(out_dir) else []:
        if re.fullmatch(r"_range(_\d+)?\.png", old):
            os.remove(os.path.join(out_dir, old))
    written = []
    parts = [tiles[i:i + RANGE_PER_PART] for i in range(0, len(tiles), RANGE_PER_PART)]
    for pi, part in enumerate(parts):
        ims = [_fit(Image.open(t["png"]), w=RANGE_TILE_W) for t in part]
        th = max(i.height for i in ims)
        rows = (len(ims) + RANGE_COLS - 1) // RANGE_COLS
        head_h = 34
        W = RANGE_COLS * RANGE_TILE_W + (RANGE_COLS + 1) * pad
        H = head_h + rows * (th + pad) + pad
        sheet = Image.new("RGB", (W, H), (20, 20, 24))
        d = ImageDraw.Draw(sheet, "RGBA")
        f_big, f_small = _font(18, True), _font(13)
        title = "Film overview, one frame per segment" + (f"  (part {pi + 1} of {len(parts)})" if len(parts) > 1 else "")
        d.text((pad + 2, 6), title, font=f_big, fill=(255, 255, 255))
        for n, (t, im) in enumerate(zip(part, ims)):
            x = pad + (n % RANGE_COLS) * (RANGE_TILE_W + pad)
            y = head_h + (n // RANGE_COLS) * (th + pad)
            sheet.paste(im, (x, y))
            tag = f"{t['id']}  {t.get('composition') or ''}  {t.get('seconds', 0):.1f}s".replace("  ", " ").strip()
            _tag(d, (x + 6, y + 6), tag + ("" if t.get("scene") else "  (footage)"), f_small,
                 bg=(0, 0, 0, 190) if t.get("scene") else (60, 60, 70, 200))
        name = "_range.png" if pi == 0 else f"_range_{pi + 1}.png"
        path = os.path.join(out_dir, name)
        sheet.save(path, "PNG", optimize=True)
        written.append(path)
    return written


# --------------------------------------------------------------------
# status (what the Studio shows)
# --------------------------------------------------------------------
def status(root):
    """{"sheets": {segment id: {"file": rel, "stale": bool, "made": 'YYYY-MM-DD HH:MM'}}, "range": [rel, ...]}.
    stale = the timeline or the scene file is newer than the sheet (a rough check; the real cache key is the hash)."""
    d = review_dir(root)
    out = {"sheets": {}, "range": []}
    if not os.path.isdir(d):
        return out
    tl_m = 0
    try:
        tl_m = os.path.getmtime(os.path.join(root, "timeline.json"))
    except OSError:
        pass
    for fn in sorted(os.listdir(d)):
        p = os.path.join(d, fn)
        if not (os.path.isfile(p) and fn.lower().endswith(".png")):
            continue
        rel = (REVIEW_DIR + "/" + fn).replace("\\", "/")
        if fn.startswith("_range"):
            out["range"].append(rel)
            continue
        sid = fn[:-4]
        m = os.path.getmtime(p)
        code_m = 0
        try:
            code_m = os.path.getmtime(os.path.join(root, "scenes", sid + ".tsx"))
        except OSError:
            pass
        out["sheets"][sid] = {"file": rel, "stale": bool(tl_m > m + 1 or code_m > m + 1), "made": time.strftime("%Y-%m-%d %H:%M", time.localtime(m))}
    return out


def review_images(root, limit=12, ids=None):
    """Files for the film pack, most useful first: the combined sheet(s), then the sheets of `ids` (scenes the pack is about),
    then the rest. -> [(relative path, label)]"""
    st = status(root)
    out = [(r, "contact sheet of the whole range (one frame per segment)") for r in st["range"]]
    order = [i for i in (ids or []) if i in st["sheets"]] + [i for i in st["sheets"] if i not in (ids or [])]
    for sid in order:
        s = st["sheets"][sid]
        out.append((s["file"], f"contact sheet of scene {sid}: numbered frames in time order, the tall tile is the 9:16 version"
                    + (" (may be out of date: the timeline changed since)" if s["stale"] else "")))
    return out[:limit]


# --------------------------------------------------------------------
# the build
# --------------------------------------------------------------------
def default_render(rdir, manifest_path, browser=None, progress=None):
    """Runs tools/render_stills.mjs. -> (exit code, tail of its output)."""
    node = shutil.which("node")
    if not node:
        return 1, "Node.js is not installed (run SETUP.bat)"
    try:
        p = subprocess.Popen([node, os.path.join("tools", "render_stills.mjs"), manifest_path], cwd=rdir, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    except OSError as e:
        return 1, f"could not start Node: {e}"
    tail = []
    for line in p.stdout:
        line = line.rstrip()
        m = re.match(r"still (\d+)/(\d+)", line)
        if m and progress:
            progress(int(m.group(1)), int(m.group(2)))
        elif line.strip():
            tail = (tail + [line])[-12:]
    p.wait()
    return p.returncode, "\n".join(tail)


def build(root, tl, rdir, rdir_hash, spec="", only=None, force=False, render=None, browser=None, progress=None, log=print):
    """Plans, renders (only what changed), assembles. Returns
    {"ok", "error", "made": [ids], "cached": [ids], "failed": {id: why}, "range_files": [rel], "range": plain text}."""
    fps = int(tl.get("fps") or 24)
    segs = tl["segments"]
    res = {"ok": False, "error": "", "made": [], "cached": [], "failed": {}, "range_files": [], "range": ""}
    try:
        idx, res["range"] = parse_range(spec, segs, fps)
    except ValueError as e:
        res["error"] = str(e)
        return res
    only = [str(x) for x in (only or []) if str(x)]
    if only:
        known = {str(s["id"]) for s in segs}
        miss = [x for x in only if x not in known]
        if miss:
            res["error"] = "unknown segment id: " + ", ".join(miss)
            return res
        idx = [i for i in idx if str(segs[i]["id"]) in only] or [i for i, s in enumerate(segs) if str(s["id"]) in only]
        res["range"] = "segment " + ", ".join(only)
    sty = tl.get("style") or {}
    tr = sty.get("transitions") or {}
    tr_on, default_tr = bool(tr.get("enabled", True)), int(tr.get("frames") or 0)

    out_dir = review_dir(root)
    fr_dir = os.path.join(out_dir, FRAMES_DIR)
    os.makedirs(fr_dir, exist_ok=True)
    index = _read_json(os.path.join(out_dir, INDEX_FILE), {})
    if index.get("version") != SHEET_VERSION:
        index = {"version": SHEET_VERSION, "segments": {}, "context": {}}
    index.setdefault("segments", {})
    index.setdefault("context", {})

    plan = {}                     # sid -> dict
    jobs = []
    for i in idx:
        seg = segs[i]
        sid = str(seg["id"])
        nxt = segs[i + 1] if i + 1 < len(segs) else None
        if is_scene_seg(seg):
            frames = pick_frames(seg, nxt, fps, tr_on, default_tr)
            pf = portrait_frame(seg, frames)
            key = segment_key(root, tl, i, rdir_hash, {"l": [f["frame"] for f in frames], "p": pf})
            ent = index["segments"].get(sid)
            sheet = os.path.join(out_dir, _safe(sid) + ".png")
            cached = bool(ent and ent.get("hash") == key and os.path.isfile(sheet) and not force)
            plan[sid] = {"i": i, "scene": True, "frames": frames, "pf": pf, "key": key, "cached": cached}
            if not cached:
                base_f = seg["startFrame"]
                jobs.append({"key": _safe(sid) + "_l", "portrait": False, "frames": [base_f + f["frame"] for f in frames]})
                jobs.append({"key": _safe(sid) + "_p", "portrait": True, "frames": [base_f + pf]})
        else:
            cf = context_frame(seg)
            key = segment_key(root, tl, i, rdir_hash, {"c": cf}, kind="context")
            ent = index["context"].get(sid)
            cached = bool(ent and ent.get("hash") == key and os.path.isfile(ent.get("file", "")) and not force)
            plan[sid] = {"i": i, "scene": False, "cf": cf, "key": key, "cached": cached}
            if not cached and len(idx) > 1 and not only:
                jobs.append({"key": "ctx_" + _safe(sid), "portrait": False, "frames": [seg["startFrame"] + cf]})

    if not any(p["scene"] for p in plan.values()):
        res["error"] = "There is no scene segment in " + res["range"] + ": nothing to review. (Scenes appear after 'Check scenes' / 'Build timeline.json'.)"
        return res

    report = {"jobs": {}}
    if jobs:
        manifest = {"out": os.path.join(root, "_stills_report.json"), "outDir": fr_dir, "timeline": os.path.join(root, "timeline.json"),
                    "publicDir": os.path.join(root, "remotion_public"), "browserExecutable": browser, "timeoutMs": 60000, "jobs": jobs,
                    "scale": round(STILL_WIDTH / float(max(tl.get("width") or 1920, tl.get("height") or 1080)), 4)}
        mpath = os.path.join(root, "_stills_manifest.json")
        _write_json(mpath, manifest)
        total = sum(len(j["frames"]) for j in jobs)
        log(f"  Rendering {total} still(s) for {sum(1 for p in plan.values() if p['scene'] and not p['cached'])} scene(s) "
            f"(the first run downloads a headless browser)...")
        render = render or (lambda rd, mp: default_render(rd, mp, browser, progress))
        code, tail = render(rdir, mpath)
        report = _read_json(manifest["out"], {})
        for tmp in (mpath, manifest["out"]):
            try:
                os.remove(tmp)
            except OSError:
                pass
        if code != 0 or not report.get("ok"):
            res["error"] = "the stills could not be rendered: " + (report.get("error") or tail or "unknown error")
            return res

    def good(key):
        recs = report.get("jobs", {}).get(key, [])
        return [(r["file"], r["frame"]) for r in recs if r.get("file") and os.path.isfile(r["file"])], [r["error"] for r in recs if r.get("error")]

    range_tiles = []
    for i in idx:
        seg = segs[i]
        sid = str(seg["id"])
        p = plan[sid]
        secs = seg["durationFrames"] / float(fps)
        motion_comp = (seg.get("scene") or {}).get("composition") or ("replace" if (seg.get("scene") or {}).get("type") == "keywords" else "")
        if p["scene"]:
            sheet = os.path.join(out_dir, _safe(sid) + ".png")
            if p["cached"]:
                res["cached"].append(sid)
                ent = index["segments"][sid]
                range_tiles.append({"png": ent["mid"], "id": sid, "composition": motion_comp, "seconds": secs, "scene": True})
                continue
            gl, el = good(_safe(sid) + "_l")
            gp, _ep = good(_safe(sid) + "_p")
            if not gl:
                res["failed"][sid] = (el[0] if el else "no still was produced")
                continue
            base_f = seg["startFrame"]
            by_abs = {f: path for path, f in gl}
            tiles = []
            for fr in p["frames"]:
                path = by_abs.get(base_f + fr["frame"])
                if path:
                    tiles.append((path, fr["frame"], fr["label"]))
            head = {"id": sid, "composition": motion_comp, "seconds": secs, "narration": seg.get("text") or ""}
            make_segment_sheet(sheet, head, tiles, gp[0][0] if gp else None, fps)
            mid = tiles[len(tiles) // 2][0]
            index["segments"][sid] = {"hash": p["key"], "file": (REVIEW_DIR + "/" + _safe(sid) + ".png").replace("\\", "/"),
                                      "frames": [{"frame": f, "label": lab, "time": round(f / fps, 2)} for _p, f, lab in tiles],
                                      "mid": mid, "made": time.strftime("%Y-%m-%d %H:%M:%S")}
            res["made"].append(sid)
            if el:
                res.setdefault("warnings", []).append(f"{sid}: {len(el)} frame(s) failed: {el[0]}")
            range_tiles.append({"png": mid, "id": sid, "composition": motion_comp, "seconds": secs, "scene": True})
        else:
            ent = index["context"].get(sid)
            if p["cached"] and ent:
                range_tiles.append({"png": ent["file"], "id": sid, "composition": "", "seconds": secs, "scene": False})
                continue
            gl, _e = good("ctx_" + _safe(sid))
            if gl:
                index["context"][sid] = {"hash": p["key"], "file": gl[0][0]}
                range_tiles.append({"png": gl[0][0], "id": sid, "composition": "", "seconds": secs, "scene": False})

    if len(range_tiles) > 1 and not only:
        for pth in make_range_sheets(out_dir, range_tiles, fps):
            res["range_files"].append((REVIEW_DIR + "/" + os.path.basename(pth)).replace("\\", "/"))
    # forget sheets of segments that no longer exist (renamed / deleted)
    ids_now = {str(s["id"]) for s in segs}
    for sid in list(index["segments"]):
        if sid not in ids_now:
            index["segments"].pop(sid, None)
            try:
                os.remove(os.path.join(out_dir, _safe(sid) + ".png"))
            except OSError:
                pass
    index["made"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _write_json(os.path.join(out_dir, INDEX_FILE), index)
    res["ok"] = True
    return res


# --------------------------------------------------------------------
# the engine step (recap.py scenesheet)
# --------------------------------------------------------------------
def step_scenesheet(rc, args):
    import scenes
    ready, why = scenes.scenes_ready(rc)
    if not ready:
        rc.die(f"Cannot make contact sheets: {why}.")
    try:
        import PIL  # noqa: F401
    except ImportError:
        rc.die("Contact sheets need Pillow. Run SETUP.bat again (or: pip install pillow).")
    _path, tl, segs = scenes._load_for_steps(rc, args)
    rdir = scenes._rdir(rc)
    # stage the scene files + registry exactly as 'Preview scenes' does (timeline.json is NOT touched)
    scenes.resolve(rc, copy.deepcopy(tl), segs, "preview")
    only = [x.strip() for x in str(getattr(args, "only", "") or "").split(",") if x.strip()]
    spec = str(getattr(args, "range", "") or "")

    def prog(done, total):
        rc.progress(done, total, "Contact sheets")

    res = build(rc.ROOT, tl, rdir, scenes._kit_hash(rdir), spec=spec, only=only, force=bool(getattr(args, "force", False)),
                browser=scenes._browser_exe(rc), progress=prog)
    if not res["ok"]:
        rc.die(res["error"])
    print(f"\nContact sheets for {res['range']}:")
    for sid in res["made"]:
        print(f"  [+] {sid}: sheets/review/{_safe(sid)}.png")
    for sid in res["cached"]:
        print(f"  [-] {sid}: unchanged since the last sheet (use 'again' to force)")
    for sid, why_ in res["failed"].items():
        print(f"  [!] {sid}: {why_}")
    for w in res.get("warnings", []):
        print("  [!] " + w)
    for f in res["range_files"]:
        print(f"  [+] overview of the range: {f}")
    print("\nThey travel in the next Film pack (Scenes tab, B) and say 'review' in the chat. "
          "9:16 tiles are plain crops until the real 9:16 layouts (R6).")
    try:
        rc.reveal(review_dir(rc.ROOT))
    except Exception:
        pass
