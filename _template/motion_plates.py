#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""C2 / R9.4: motion plates for editors.   (stdlib + Pillow for the pixel check; does NOT import recap.py)

A *motion plate* is one scene rendered on its own, as a clip you can drag around in Premiere or VideoPad:

    overlay scene, no `camera` export  ->  TRANSPARENT clip: only the graphics (no footage, captions, finish, transition)
    inset / replace scene              ->  OPAQUE clip (h264): the scene with its own background / the footage it places
    anything else                      ->  not exported; the reason is listed (plain footage, keywords fallback,
                                           scene that failed its check, overlay scene WITH a camera move)

Why overlay scenes with a camera move are skipped: `camera` moves / grades the FOOTAGE layer, which a plate does not
contain. Exporting only the graphics would look different from the film. Do that move in the editor.

Run from the project folder AFTER "Build timeline.json":

    python motion_plates.py                       # render the plates that are new or changed, write motion_plates/plates.json
    python motion_plates.py --plan                # only list what would be rendered / skipped
    python motion_plates.py --all                 # render every plate again
    python motion_plates.py --only d_03,d_05      # render these again
    python motion_plates.py --codec qtrle|png|prores
    python motion_plates.py --test-overlay        # 1 s transparent test clip in each codec (no Remotion needed)

How it works: Remotion draws the MovieRecap composition with `plates: {ids}` (the scene only, no background) as a PNG
sequence of that segment's frames (alpha kept); the SYSTEM ffmpeg wraps the frames in the layer codec (Remotion's own
bundled ffmpeg has no qtrle). Opaque plates are a normal Remotion h264 render of the same frame range, `--muted`.
Plates are cached like R7 plates: a plate is rendered again only when its segment, scene file, theme, size or the
Remotion code changed (captions, finish and transitions do not matter for a plate).

recap.py exports (Premiere XML, VideoPad project) read motion_plates/plates.json and put the plates on their own
video tracks ABOVE the picture. No plates.json (or `plates.enabled` false) = the exports are exactly as before.
Switch off: config.json  "plates": {"enabled": false}.  Codec: "plates": {"codec": "qtrle"}  (qtrle | png | prores).
"""
import argparse
import copy
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

import r7_bench as B
import r7_cache as C

ROOT = os.path.dirname(os.path.abspath(__file__))
PLATE_DIR = "motion_plates"
MANIFEST = "plates.json"
INDEX = "index.json"
TEST_DIR = os.path.join("motion_plates", "test_overlays")
RESULTS = "alpha_results.json"
SALT = "plate-c2-v1"
CODECS = {                         # same table as the character / graphics layers in recap.py
    "qtrle": ["-c:v", "qtrle", "-pix_fmt", "argb"],                                    # safest for VideoPad
    "png": ["-c:v", "png", "-pix_fmt", "rgba"],                                        # about half the size
    "prores": ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-qscale:v", "12"],   # Premiere
}
CODEC_NOTE = {
    "qtrle": "QuickTime Animation: biggest files, works in VideoPad and Premiere",
    "png": "PNG-in-MOV: about half the size of qtrle, works in VideoPad (tested on your PC in Pastecut) and Premiere",
    "prores": "ProRes 4444: smallest for painted art, the Premiere choice, NOT for VideoPad",
}


# ---------------------------------------------------------------- settings
def settings(cfg):
    p = cfg.get("plates") if isinstance(cfg, dict) and isinstance(cfg.get("plates"), dict) else {}
    codec = str(p.get("codec") or "qtrle").lower()
    return {"enabled": p.get("enabled") is not False, "codec": codec if codec in CODECS else "qtrle"}


def _ffmpeg():
    return shutil.which("ffmpeg") or "ffmpeg"


def ffmpeg_has(encoder):
    try:
        r = subprocess.run([_ffmpeg(), "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=30)
        return re.search(r"\b" + re.escape(encoder) + r"\b", r.stdout or "") is not None
    except (OSError, subprocess.SubprocessError):
        return False


CODEC_ENCODER = {"qtrle": "qtrle", "png": "png", "prores": "prores_ks"}


# ---------------------------------------------------------------- what can be exported
def _scene_file(root, seg):
    sc = seg.get("scene") or {}
    cands = []
    if isinstance(sc.get("file"), str):
        cands.append(os.path.join(root, sc["file"]))
    cands.append(os.path.join(root, "scenes", f"{seg.get('id')}.tsx"))
    for p in cands:
        if os.path.isfile(p):
            return p
    return None


def has_camera(root, seg):
    """True when the scene file exports `camera` (it moves / grades the footage under the scene)."""
    p = _scene_file(root, seg)
    if not p:
        return False
    try:
        src = open(p, encoding="utf-8", errors="replace").read()
    except OSError:
        return False
    if re.search(r"export\s+(const|function|let|var)\s+camera\b", src):
        return True
    for block in re.findall(r"export\s*\{([^}]*)\}", src):          # export { camera }  /  export { x as camera }
        for spec in block.split(","):
            if spec.strip().split(" as ")[-1].strip() == "camera":
                return True
    return False


def classify(tl, root):
    """-> (items, skipped). items: [{id, mode: 'alpha'|'opaque', composition}], skipped: [{id, reason}]. Pure apart from reading scene files."""
    items, skipped = [], []
    for s in tl.get("segments", []):
        sid = s.get("id")
        sc = s.get("scene") or {}
        typ = sc.get("type", "footage")
        if typ == "footage":
            skipped.append({"id": sid, "reason": "plain footage: no scene to export"})
        elif typ != "generated":
            skipped.append({"id": sid, "reason": "the fixed keywords fallback (the scene failed its check or has no footage): nothing to move in an editor"})
        else:
            comp = sc.get("composition") or "replace"
            if comp == "overlay":
                if has_camera(root, s):
                    skipped.append({"id": sid, "reason": "overlay scene with a `camera` move: the move acts on the footage, which a plate does not contain. Do the move in the editor"})
                else:
                    items.append({"id": sid, "mode": "alpha", "composition": "overlay"})
            elif comp in ("inset", "replace"):
                items.append({"id": sid, "mode": "opaque", "composition": comp})
            else:
                skipped.append({"id": sid, "reason": f"unknown composition '{comp}'"})
    return items, skipped


# ---------------------------------------------------------------- cache keys
def fingerprints(tl, root, public, engine, codec):
    """-> {id: key}. A plate does not depend on captions, the film finish, transitions or the sound."""
    st = tl.get("style") if isinstance(tl.get("style"), dict) else {}
    film = C._hh({"w": tl.get("width"), "h": tl.get("height"), "fps": tl.get("fps"), "theme": tl.get("theme"),
                  "accent": st.get("accent"), "font": st.get("font"), "portrait": tl.get("portrait"), "salt": SALT})
    keys = {}
    for s in tl.get("segments", []):
        scene = s.get("scene") or {}
        files = []
        if scene.get("type") == "generated":
            p = _scene_file(root, s)
            if p:
                files.append(C._file_hash(p))
        drop = set(C.SEG_DROP) | {"captions", "transition", "transitionFrames", "words", "caption", "chapter", "chapterStart",
                                  "chapterIndex", "lowerThird", "rank"}
        comp = scene.get("composition") or "replace"
        parts = {"segment": C._hh({k: v for k, v in s.items() if k not in drop}),
                 "clip": C.sample_hash(os.path.join(public, s.get("video") or "")) if comp != "overlay" else "",
                 "scene": C._hh(files), "film": film, "engine": engine, "codec": codec if comp == "overlay" else "h264"}
        keys[s["id"]] = C._hh(parts)
    return keys


def _plate_path(cache_dir, sid, key, mode, codec):
    return os.path.join(cache_dir, f"{C._safe(sid)}_{key}." + ("mp4" if mode == "opaque" else "mov"))


# ---------------------------------------------------------------- ffmpeg: frames -> mov, alpha probe
FRAME_RE = re.compile(r"^element-(\d+)\.png$")


def frame_files(d):
    try:
        return sorted(n for n in os.listdir(d) if FRAME_RE.match(n))
    except OSError:
        return []


def wrap_frames(frame_dir, out, fps, codec, log=print):
    """Remotion's element-N.png sequence -> a MOV in `codec` (alpha kept). -> (ok, message)."""
    names = frame_files(frame_dir)
    if not names:
        return False, "Remotion produced no frames."
    nums = [int(FRAME_RE.match(n).group(1)) for n in names]
    lens = {len(FRAME_RE.match(n).group(1)) for n in names}
    pattern = f"element-%0{lens.pop()}d.png" if len(lens) == 1 else "element-%d.png"
    cmd = [_ffmpeg(), "-y", "-nostdin", "-loglevel", "error", "-framerate", str(fps), "-start_number", str(min(nums)),
           "-i", os.path.join(frame_dir, pattern)] + CODECS[codec] + ["-an", out]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1800)
    if r.returncode != 0 or not os.path.isfile(out):
        return False, (r.stderr or "ffmpeg failed").strip().splitlines()[-1][:300]
    return True, ""


def probe(path):
    """-> {codec, pix_fmt, width, height, frames} or {}."""
    try:
        r = subprocess.run([shutil.which("ffprobe") or "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=codec_name,pix_fmt,width,height", "-of", "json", path], capture_output=True, text=True, timeout=60)
        st = json.loads(r.stdout)["streams"][0]
        st["frames"] = C.video_frames(path)
        return {"codec": st.get("codec_name"), "pix_fmt": st.get("pix_fmt"), "width": st.get("width"),
                "height": st.get("height"), "frames": st.get("frames")}
    except Exception:
        return {}


def pixel(path, frame=0, xy=(0, 0)):
    """RGBA of one pixel of one decoded frame (decoded to PNG by ffmpeg, so alpha survives). None if it cannot be read."""
    try:
        from PIL import Image
    except ImportError:
        return None
    import tempfile
    d = tempfile.mkdtemp(prefix="plate_px_")
    png = os.path.join(d, "f.png")
    try:
        cmd = [_ffmpeg(), "-y", "-nostdin", "-loglevel", "error"]
        if str(path).lower().endswith(".webm"):
            cmd += ["-c:v", "libvpx-vp9"]
        cmd += ["-i", path, "-vf", f"select=eq(n\\,{int(frame)})", "-frames:v", "1", "-vsync", "0", "-pix_fmt", "rgba", png]
        subprocess.run(cmd, capture_output=True, timeout=120)
        if not os.path.isfile(png):
            return None
        im = Image.open(png).convert("RGBA")
        x, y = xy
        x = im.width // 2 if x == "c" else x
        y = im.height // 2 if y == "c" else y
        return im.getpixel((x, y))
    except Exception:
        return None
    finally:
        shutil.rmtree(d, ignore_errors=True)


def has_alpha(path, frame=0):
    """True when the corner pixel of the decoded frame is fully transparent (a real plate leaves its corners empty)."""
    px = pixel(path, frame, (0, 0))
    return px is not None and px[3] == 0


# ---------------------------------------------------------------- test overlay (ffmpeg only)
def make_test_overlay(root, codec, fps=30, w=1280, h=720, secs=1.0):
    """A 1 s transparent clip: orange frame, a moving square and a label. Settles in a minute how an editor reads alpha."""
    out_dir = os.path.join(root, TEST_DIR)
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"alpha-test-{codec}.mov")
    n = int(round(secs * fps))
    base = f"color=c=black@0.0:s={w}x{h}:r={fps}:d={secs},format=rgba"
    chain = (f"{base},drawbox=x=60:y=40:w={w - 120}:h={h - 80}:color=0xff7a00@1:t=10:replace=1,"
             f"drawbox=x='60+(t/{secs})*{w - 260}':y={h // 2 - 70}:w=140:h=140:color=0xff7a00@0.85:t=fill:replace=1")
    for label in (chain + ",drawtext=text='ALPHA TEST':fontcolor=white:fontsize=64:x=(w-text_w)/2:y=110", chain):
        cmd = [_ffmpeg(), "-y", "-nostdin", "-loglevel", "error", "-f", "lavfi", "-i", label, "-frames:v", str(n)] + CODECS[codec] + ["-an", out]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        if r.returncode == 0 and os.path.isfile(out):
            return out, ("with a label" if "drawtext" in label else "without a label (this ffmpeg has no drawtext font)")
    return None, (r.stderr or "").strip().splitlines()[-1][:300] if r.stderr else "ffmpeg failed"


def run_test_overlays(root, codecs=None):
    codecs = codecs or list(CODECS)
    print("Test overlays: 1 s, 1280x720, transparent except an orange frame, a moving square and a label.")
    bad = 0
    for c in codecs:
        if not ffmpeg_has(CODEC_ENCODER[c]):
            print(f"  [!] {c}: this ffmpeg has no '{CODEC_ENCODER[c]}' encoder, skipped.")
            bad += 1
            continue
        out, note = make_test_overlay(root, c)
        if not out:
            print(f"  [!] {c}: failed ({note})")
            bad += 1
            continue
        corner, centre = pixel(out, 5, (0, 0)), pixel(out, 5, ("c", "c"))
        pr = probe(out)
        okpix = corner is not None and corner[3] == 0
        print(f"  [{'+' if okpix else '!'}] {c}: {os.path.relpath(out, root)}  {pr.get('codec')} / {pr.get('pix_fmt')}, {pr.get('frames')} frames, "
              f"{os.path.getsize(out) // 1024} KB, corner alpha {corner[3] if corner else '?'}, {note}. {CODEC_NOTE[c]}")
        bad += 0 if okpix else 1
    print("\nNow drop these files on a track above a video in VideoPad / Premiere. The video must show through everywhere\n"
          "except the orange frame, the square and the label. Then use the buttons in the Studio to say which one worked.")
    return 1 if bad else 0


def save_result(root, codec, editor, result):
    """Remember what the user saw: results[codec|editor] = ok | bad (clear removes it)."""
    if codec not in CODECS or editor not in ("videopad", "premiere", "other") or result not in ("ok", "bad", "clear"):
        raise ValueError("bad alpha result")
    d = os.path.join(root, PLATE_DIR)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, RESULTS)
    cur = B.read_json(p, {}) or {}
    if result == "clear":
        cur.pop(f"{codec}|{editor}", None)
    else:
        cur[f"{codec}|{editor}"] = result
    with open(p, "w", encoding="utf-8") as f:
        json.dump(cur, f, indent=1)
    return cur


# ---------------------------------------------------------------- manifest (read by the exporters)
def load_manifest(root):
    return B.read_json(os.path.join(root, PLATE_DIR, MANIFEST), None)


def overlays_for_items(items, root, fps, cfg=None):
    """For recap.py exports. `items` are build_items() rows (need "id" and "frames", in film order).
    -> ({item index: {"path", "name", "alpha", "frames"}}, [warning text]). Empty when there is no manifest or the switch is off."""
    cfg = cfg if cfg is not None else (B.read_json(os.path.join(root, "config.json"), {}) or {})
    if not settings(cfg)["enabled"]:
        return {}, []
    m = load_manifest(root)
    if not m or not m.get("items"):
        return {}, []
    warns = []
    if abs(float(m.get("fps") or 0) - float(fps)) > 0.01:
        return {}, [f"Motion plates were made at {m.get('fps')} fps but this export runs at {fps} fps: plates NOT added. Make them again after Build timeline.json."]
    by = {p["id"]: p for p in m["items"]}
    out = {}
    for idx, it in enumerate(items):
        p = by.get(it.get("id"))
        if not p:
            continue
        path = os.path.join(root, PLATE_DIR, p["file"])
        if not os.path.isfile(path):
            warns.append(f"Motion plate for {it['id']} is missing on disk ({p['file']}): skipped. Run 'Export motion plates' again.")
            continue
        if int(p["frames"]) != int(it["frames"]):
            warns.append(f"Motion plate for {it['id']} is {p['frames']} frames but the segment is {it['frames']}: the voice-over or script changed. Export the plates again.")
            continue
        out[idx] = {"path": os.path.abspath(path), "name": ("PLATE " if p["alpha"] else "SCENE ") + it["id"], "alpha": bool(p["alpha"]), "frames": int(p["frames"])}
    if out and not any(v["alpha"] for v in out.values()):
        pass
    return out, warns


def track_names(over):
    """Which plate tracks are needed: (has_alpha, has_opaque)."""
    return any(v["alpha"] for v in over.values()), any(not v["alpha"] for v in over.values())


# ---------------------------------------------------------------- the step
def _remotion_cmd(npx, rdir, target, props, public, conc, cache_mb, browser, frames, sequence):
    c = [npx, "remotion", "render", "src/index.ts", "MovieRecap", target, f"--props={props}", f"--public-dir={public}",
         f"--concurrency={conc}", f"--offthreadvideo-cache-size-in-bytes={cache_mb * 1024 * 1024}", "--overwrite",
         f"--frames={frames}", "--muted"]
    if sequence:
        c += ["--sequence", "--image-format=png"]
    else:
        c += ["--codec=h264", "--crf=18"]
    if browser:
        c.append(f"--browser-executable={browser}")
    return c


def main(argv=None):
    ap = argparse.ArgumentParser(description="C2: motion plates for editors")
    ap.add_argument("--plan", action="store_true", help="only list what would be rendered / skipped")
    ap.add_argument("--all", action="store_true", help="render every plate again")
    ap.add_argument("--only", default="", help="comma list of segment ids to render again")
    ap.add_argument("--codec", default="", help="qtrle | png | prores (default: config.json plates.codec)")
    ap.add_argument("--test-overlay", action="store_true", help="make a 1 s transparent test clip in each codec")
    ap.add_argument("--timeline", default="timeline.json")
    ap.add_argument("--concurrency", type=int, default=0)
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    cfg = B.read_json(os.path.join(root, "config.json"), {}) or {}
    st = settings(cfg)

    if a.test_overlay:
        return run_test_overlays(root, [a.codec] if a.codec in CODECS else None)
    if not st["enabled"]:
        print('[i] Motion plates are switched off (config.json "plates": {"enabled": false}). Remove that line to use them.')
        return 0
    codec = a.codec.lower() if a.codec.lower() in CODECS else st["codec"]
    tl = B.read_json(os.path.join(root, a.timeline))
    if not tl or not tl.get("segments"):
        print(f"[ERROR] {a.timeline} not found or empty. Run 'Build timeline.json' first, then this step again.")
        return 2
    if tl.get("plates"):
        tl = {k: v for k, v in tl.items() if k != "plates"}
    items, skipped = classify(tl, root)
    only = tuple(x.strip() for x in a.only.split(",") if x.strip())
    bad = [x for x in only if x not in {s["id"] for s in tl["segments"]}]
    if bad:
        print(f"[ERROR] unknown segment id(s): {', '.join(bad)}.")
        return 2

    base = B.studio_base(root)
    rdir = os.path.join(base, "remotion")
    public = os.path.abspath(os.path.join(root, B.PUBLIC_DIR))
    cache_dir = os.path.join(root, PLATE_DIR)
    fps = int(tl.get("fps") or 24)
    keys = fingerprints(tl, root, public, C.engine_hash(rdir), codec)
    idx_path = os.path.join(cache_dir, INDEX)
    index = B.read_json(idx_path, {}) or {}
    segs = {s["id"]: s for s in tl["segments"]}

    plan = []
    for it in items:
        sid = it["id"]
        path = _plate_path(cache_dir, sid, keys[sid], it["mode"], codec)
        old = (index.get("segments") or {}).get(sid)
        if a.all:
            why = "--all"
        elif sid in only:
            why = "--only"
        elif not old:
            why = "new (never exported)"
        elif old.get("key") != keys[sid]:
            why = "changed"
        elif not os.path.isfile(path):
            why = "saved clip is missing"
        else:
            why = ""
        plan.append((it, path, why))
    todo = [p for p in plan if p[2]]
    print(f"\nMotion plates: {len(items)} exportable ({sum(1 for i in items if i['mode'] == 'alpha')} transparent, "
          f"{sum(1 for i in items if i['mode'] == 'opaque')} opaque), {len(skipped)} not exported, "
          f"{len(plan) - len(todo)} reused, {len(todo)} to render. Layer codec: {codec} ({CODEC_NOTE[codec]}).")
    for it, path, why in plan:
        print(f"  {it['id']:<10}{it['mode']:<8}{it['composition']:<9}{'RENDER ' + why if why else 'reuse'}")
    for s in skipped:
        print(f"  {s['id']:<10}skipped  {s['reason']}")
    if a.plan:
        print("\n(--plan: nothing was rendered.)")
        return 0
    if not items:
        print("\n[i] Nothing to export: no segment has an overlay / inset / replace scene that passed its check. Run 'Check scenes' first.")
        write_manifest(root, tl, codec, [], skipped)
        return 0
    need_enc = CODEC_ENCODER[codec]
    if any(i["mode"] == "alpha" for i in items) and not ffmpeg_has(need_enc):
        print(f"[ERROR] Your ffmpeg has no '{need_enc}' encoder, which the '{codec}' layer codec needs. Pick another codec in Settings > Motion plates (png needs only the png encoder).")
        return 2
    npx = B.npx_path()
    if not os.path.isfile(os.path.join(rdir, "package.json")) or not npx:
        print("[ERROR] Remotion or Node.js is not set up. Run SETUP.bat, then try again.")
        return 2
    if not os.environ.get("R7_NPX") and not os.path.isdir(os.path.join(rdir, "node_modules", "remotion")):
        print(f"[ERROR] Remotion is not installed yet. Run SETUP.bat again, or 'npm install' inside {rdir}")
        return 2
    rcfg = cfg.get("remotion") if isinstance(cfg.get("remotion"), dict) else {}
    conc = a.concurrency or int(rcfg.get("concurrency", 2))
    cache_mb = int(rcfg.get("cache_mb", 1024))
    browser = rcfg.get("browser_executable") or None
    os.makedirs(cache_dir, exist_ok=True)

    failed = []
    seg_idx = index.setdefault("segments", {})
    for n, (it, path, why) in enumerate(todo, 1):
        sid = it["id"]
        s = segs[sid]
        f0, f1 = int(s["startFrame"]), int(s["startFrame"]) + int(s["durationFrames"]) - 1
        print(f"\n--- plate {n}/{len(todo)}: {sid} ({it['mode']}, frames {f0}-{f1})")
        props = os.path.abspath(os.path.join(cache_dir, f"_props_{C._safe(sid)}.json"))
        t2 = copy.deepcopy(tl)
        t2["plates"] = {"ids": [sid]}
        with open(props, "w", encoding="utf-8") as f:
            json.dump(t2, f)
        t0 = time.time()
        nframes = f1 - f0 + 1
        if it["mode"] == "opaque":
            sec = C.render_with_retry(sid, lambda c, mb: _remotion_cmd(npx, rdir, path, props, public, c, mb, browser, f"{f0}-{f1}", False),
                                      path, rdir, conc, cache_mb, lambda p: C.video_frames(p) == nframes, log=print)
            ok = sec is not None
            msg = "the renderer failed (see above)"
        else:
            fdir = os.path.join(cache_dir, "_frames_" + C._safe(sid))
            shutil.rmtree(fdir, ignore_errors=True)
            sec_run, okr, _last = B.run_render(_remotion_cmd(npx, rdir, fdir, props, public, conc, cache_mb, browser, f"{f0}-{f1}", True), rdir)
            ok, msg = (okr and len(frame_files(fdir)) == nframes), ""
            if not okr:
                msg = "the renderer exited with an error (its own messages are above)"
            elif len(frame_files(fdir)) != nframes:
                msg = f"the renderer wrote {len(frame_files(fdir))} frames, expected {nframes}"
            else:
                ok, msg = wrap_frames(fdir, path, fps, codec)
                if ok and C.video_frames(path) != nframes:
                    ok, msg = False, "the wrapped clip has the wrong number of frames"
                if ok and not has_alpha(path, min(2, nframes - 1)):
                    print(f"    [i] {sid}: the corners of this plate are not fully transparent (the scene draws its own vignette / scrim). That is part of the scene and is exported as it is.")
            shutil.rmtree(fdir, ignore_errors=True)
        try:
            os.remove(props)
        except OSError:
            pass
        if not ok:
            print(f"    [!] {sid}: not exported: {msg}")
            failed.append(sid)
            seg_idx.pop(sid, None)
            continue
        seg_idx[sid] = {"key": keys[sid], "file": os.path.basename(path), "mode": it["mode"], "frames": nframes}
        print(f"    [+] {sid}: {os.path.basename(path)} in {time.time() - t0:.0f} s, {os.path.getsize(path) // 1024} KB")
    with open(idx_path, "w", encoding="utf-8") as f:
        json.dump(index, f, indent=1)

    done = []
    for it in items:
        e = seg_idx.get(it["id"])
        path = _plate_path(cache_dir, it["id"], keys[it["id"]], it["mode"], codec)
        if e and e.get("key") == keys[it["id"]] and os.path.isfile(path):
            done.append({"id": it["id"], "file": os.path.basename(path), "alpha": it["mode"] == "alpha", "frames": int(e["frames"]),
                         "start": int(segs[it["id"]]["startFrame"]), "composition": it["composition"]})
    write_manifest(root, tl, codec, done, skipped)
    print(f"\nDone. {len(done)} plate(s) in {PLATE_DIR}/ (list: {PLATE_DIR}/{MANIFEST})" + (f", {len(failed)} failed: {', '.join(failed)}" if failed else "") + ".")
    print("Now run 'Premiere XML' or 'VideoPad project' again: the plates go on their own video tracks above the picture.")
    print("Alpha plates are on the 'PLATES' track (transparent graphics); opaque scenes are on the 'SCENES' track.")
    return 1 if failed else 0


def write_manifest(root, tl, codec, done, skipped):
    d = os.path.join(root, PLATE_DIR)
    os.makedirs(d, exist_ok=True)
    m = {"version": 1, "codec": codec, "fps": int(tl.get("fps") or 24), "width": tl.get("width"), "height": tl.get("height"),
         "made": time.strftime("%Y-%m-%d %H:%M:%S"), "items": done, "skipped": skipped}
    with open(os.path.join(d, MANIFEST), "w", encoding="utf-8") as f:
        json.dump(m, f, indent=1)


def status(root):
    """For the Studio card: manifest, alpha results, what the timeline would give."""
    cfg = B.read_json(os.path.join(root, "config.json"), {}) or {}
    st = settings(cfg)
    tl = B.read_json(os.path.join(root, "timeline.json"), None)
    items, skipped = classify(tl, root) if tl and tl.get("segments") else ([], [])
    return {"enabled": st["enabled"], "codec": st["codec"], "codecs": [{"id": c, "note": CODEC_NOTE[c], "available": ffmpeg_has(CODEC_ENCODER[c])} for c in CODECS],
            "has_timeline": bool(tl and tl.get("segments")), "eligible": items, "skipped": skipped,
            "manifest": load_manifest(root), "results": B.read_json(os.path.join(root, PLATE_DIR, RESULTS), {}) or {}}


if __name__ == "__main__":
    sys.exit(main())
