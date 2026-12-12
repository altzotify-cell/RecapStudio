"""Stills for scenes (gameplan Phase 3.5): the approved way a generated scene gets a picture besides its own clip.

A script segment can ask for named stills in its `motion`:

    "motion": {"brief": "...", "composition": "replace",
               "assets": [{"id": "hero",   "at": "00:12:31"},          a frame of the film at that source time
                          {"id": "face",   "clip_at": 1.5},            a frame of THIS segment's own clip, 1.5 s in
                          {"id": "poster", "image": "poster.png"}]}    a project image (images/ or footage/), by file name

`at` may also carry `"file": "episode2.mkv"` to pick another source video (by name only). Scenes never get a file path:
this module makes ONE still per asset (max width 1920, cached in scenes/_assets/), stages it into remotion_public/stills/
and returns plain info (id, staged file, size, ok) that timeline.py puts into the timeline for the <Still id="..."> kit
component. An asset that cannot be made becomes ok=false and the scene simply draws a plain stand-in; nothing blocks the video.

`rc` is the recap module (passed in, so this file never imports recap).
"""

import hashlib
import json
import os
import re
import shutil

PUBLIC_DIR = "remotion_public"   # C1b: the live preview points this at remotion_public_preview

ASSET_DIR = os.path.join("scenes", "_assets")   # project-local cache: survives timeline rebuilds
PUBLIC_SUB = "stills"
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,23}$")
MAX_PER_SCENE = 4
MAX_PER_FILM = 24
MAX_WIDTH = 1920
KEEP_ALPHA = (".png", ".webp", ".gif", ".tif", ".tiff")
VERSION = 1


def parse_time(value):
    """12.5, '12.5', 'MM:SS', 'HH:MM:SS(.ms)' -> seconds (same rules as recap.parse_time)."""
    if isinstance(value, bool):
        raise ValueError("not a time")
    if isinstance(value, (int, float)):
        return float(value)
    secs = 0.0
    for p in str(value).strip().split(":"):
        secs = secs * 60 + float(p)
    return secs


def parse(motion):
    """motion dict -> (requests, problems). Each request: {id, kind: at|clip_at|image, t, name, file}.
    Pure validation (no files touched), also used by authoring.validate_script for plain messages."""
    reqs, problems = [], []
    raw = motion.get("assets") if isinstance(motion, dict) else None
    if raw is None:
        return reqs, problems
    if not isinstance(raw, list):
        return reqs, ["motion.assets must be a list like [{\"id\": \"hero\", \"at\": \"00:12:31\"}]"]
    seen = set()
    for i, a in enumerate(raw):
        label = f"asset #{i + 1}"
        if not isinstance(a, dict):
            problems.append(f"{label}: must be an object like {{\"id\": \"hero\", \"at\": \"00:12:31\"}}")
            continue
        aid = str(a.get("id") or "")
        label = f"asset '{aid or '#' + str(i + 1)}'"
        if not ID_RE.match(aid):
            problems.append(f"{label}: the id must start with a letter and use only letters, digits and _ (max 24 characters)")
            continue
        if aid in seen:
            problems.append(f"{label}: the id is used twice in this segment")
            continue
        seen.add(aid)
        given = [k for k in ("at", "clip_at", "image") if a.get(k) not in (None, "")]
        if len(given) != 1:
            problems.append(f"{label}: give exactly one of \"at\" (a time in the film), \"clip_at\" (seconds into this segment's clip) or \"image\" (a file name)")
            continue
        kind = given[0]
        req = {"id": aid, "kind": kind, "t": None, "name": None, "file": None}
        if kind in ("at", "clip_at"):
            try:
                req["t"] = parse_time(a[kind])
                if req["t"] < 0:
                    raise ValueError
            except Exception:
                problems.append(f"{label}: \"{kind}\" must be a time such as 83.5 or \"00:01:23\" (not {a[kind]!r})")
                continue
        else:
            name = str(a["image"]).strip()
            if not name or os.path.basename(name.replace("\\", "/")) != name:
                problems.append(f"{label}: \"image\" must be a plain file name from images/ (no folders), not {name!r}")
                continue
            req["name"] = name
        if a.get("file") not in (None, ""):
            f = str(a["file"]).strip()
            if kind != "at" or os.path.basename(f.replace("\\", "/")) != f:
                problems.append(f"{label}: \"file\" only goes with \"at\" and must be a plain file name from footage/")
                continue
            req["file"] = f
        reqs.append(req)
    if len(reqs) > MAX_PER_SCENE:
        problems.append(f"a scene may have at most {MAX_PER_SCENE} assets; the others are ignored")
        reqs = reqs[:MAX_PER_SCENE]
    return reqs, problems


# --------------------------------------------------------------------
# making the stills
# --------------------------------------------------------------------
def _link(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    if os.path.exists(dst):
        os.remove(dst)
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _extract(rc, src, t, out, is_video):
    vf = f"scale='min({MAX_WIDTH},iw)':-2"
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    if is_video:
        cmd += ["-ss", f"{max(0.0, t):.3f}"]
    cmd += ["-i", src, "-frames:v", "1", "-vf", vf]
    if out.lower().endswith(".jpg"):
        cmd += ["-q:v", "2"]
    cmd += [out]
    r = rc.run(cmd)
    if r.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) < 200:
        raise RuntimeError(rc.tail(r.stderr) or "ffmpeg made no picture")


def _make_one(rc, it, req):
    """-> (cached_path, description). Raises RuntimeError with a plain message."""
    seg_media = it.get("media") or {}
    if req["kind"] == "image":
        src = rc.find_in(req["name"], rc.IMAGES_DIR, rc.FOOTAGE_DIR, ".")
        if not src:
            raise RuntimeError(f"image '{req['name']}' was not found in images/")
        is_video, t, what = False, 0.0, f"image {req['name']}"
    elif req["kind"] == "clip_at":
        src = it.get("video_file")
        if not src or not os.path.isfile(src):
            raise RuntimeError("this segment's clip is not available")
        dur = max(0.04, float(it.get("frames", 0)) / float(it.get("fps") or rc.FPS))
        is_video, t, what = True, min(req["t"], dur - 0.05), f"this segment's clip at {req['t']:.1f}s"
    else:
        if req.get("file"):
            src = rc.find_in(req["file"], rc.FOOTAGE_DIR, ".")
            if not src:
                raise RuntimeError(f"video '{req['file']}' was not found in footage/")
        elif seg_media.get("kind") == "video" and seg_media.get("file"):
            src = seg_media["file"]
        else:
            src = rc.default_video()
            if not src:
                raise RuntimeError("no source video to take a frame from (put the film in footage/)")
        dur = rc.probe_media(src).get("dur") or 0.0
        if dur and req["t"] > dur:
            raise RuntimeError(f"time {req['t']:.0f}s is past the end of {os.path.basename(src)} ({dur:.0f}s)")
        is_video, t, what = True, req["t"], f"{os.path.basename(src)} at {req['t']:.1f}s"
    ext = ".png" if (not is_video and src.lower().endswith(KEEP_ALPHA)) else ".jpg"
    key = hashlib.sha256(json.dumps([os.path.abspath(src), rc.file_sig(src), round(t, 3), MAX_WIDTH, ext, VERSION]).encode()).hexdigest()[:16]
    out = os.path.join(rc.ROOT, ASSET_DIR, key + ext)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    if os.path.isfile(out) and os.path.getsize(out) > 200:
        return out, what, True
    _extract(rc, src, t, out, is_video)
    return out, what, False


def prepare(rc, items, tl):
    """items: rc.build_items() output; tl: the timeline (already staged: remotion_public/ exists).
    -> {segment id: [ {id, file, width, height, ok, source, why} ]} for segments whose motion has assets."""
    out = {}
    total = made = reused = failed = 0
    pub = os.path.join(rc.ROOT, PUBLIC_DIR)
    for it in items:
        seg = it.get("seg") or {}
        import authoring
        motion = authoring.scene_motion(seg)
        if not motion or motion.get("assets") in (None, []):
            continue
        sid = it["id"]
        reqs, problems = parse(motion)
        for p in problems:
            print(f"[!] {sid}: {p}")
        rows = []
        for req in reqs:
            if total >= MAX_PER_FILM:
                print(f"[!] {sid}: more than {MAX_PER_FILM} stills in one film; '{req['id']}' was skipped")
                break
            total += 1
            row = {"id": req["id"], "file": None, "width": 1920, "height": 1080, "ok": False, "source": "", "why": ""}
            try:
                path, what, cached = _make_one(rc, it, req)
                info = rc.probe_media(path)
                ext = os.path.splitext(path)[1]
                rel = f"{PUBLIC_SUB}/{sid}__{req['id']}{ext}"
                _link(path, os.path.join(pub, *rel.split("/")))
                row.update(file=rel, width=int(info.get("w") or 1920), height=int(info.get("h") or 1080), ok=True, source=what)
                made, reused = made + (0 if cached else 1), reused + (1 if cached else 0)
            except Exception as e:
                row["why"] = " ".join(str(e).split())[:200]
                failed += 1
                print(f"[!] {sid}: still '{req['id']}' could not be made: {row['why']} (the scene will draw a plain stand-in)")
            rows.append(row)
        if rows:
            out[sid] = rows
    if total:
        print(f"[+] stills for scenes: {made} made, {reused} reused, {failed} failed")
    return out
