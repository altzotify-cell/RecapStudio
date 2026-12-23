#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R9.8: the preview timeline (live preview pane, sub-chat C1b).

The Studio's preview pane plays `timeline_preview.json` with the REAL `MovieRecap` composition. This module builds that
file. It is the same code as "Build timeline.json" (timeline.make), pointed at its own folders, so the final render, its
clips and `timeline.json` are never touched:

    remotion_public_preview/   staged files (hard links)           (the final one is remotion_public/)
    timeline_preview.json      the contract the pane plays          (the final one is timeline.json)
    preview/audio/             real voice-over (linked) + silent placeholders for segments without voice
    preview/trim/              fitted audio, music bed
    preview/clips/             DRAFT picture clips, drawn smaller (config preview.clip_scale, default 0.5)
    preview/info.json          what the pane shows: estimated segments, sizes, timings

Estimated timing: a segment with no voice-over yet (or whose text changed after it was voiced) gets a silent placeholder
as long as its words take to speak (about 2.5 words per second, the same number the prompts use) and evenly spread
caption words. Segments that already have voice use it. Nothing is written into audio/.

Run from the project folder (the Studio does this):   python recap.py preview_tl
Switch: config.json  preview.enabled  (default true).  Does not call Whisper, never voices anything.
"""
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time

PREVIEW_DIR = "preview"
AUDIO = PREVIEW_DIR + "/audio"
TRIM = PREVIEW_DIR + "/trim"
CLIPS = PREVIEW_DIR + "/clips"
PUBLIC = "remotion_public_preview"
TIMELINE = "timeline_preview.json"
INFO = PREVIEW_DIR + "/info.json"
DEFAULTS = {"enabled": True, "clip_scale": 0.5, "words_per_second": 2.5, "min_seconds": 1.2, "pause_seconds": 0.6, "finish": True}


def settings(cfg):
    """config.json "preview" block with defaults; junk values fall back."""
    out = dict(DEFAULTS)
    raw = (cfg or {}).get("preview")
    if isinstance(raw, dict):
        for k, dv in DEFAULTS.items():
            v = raw.get(k, dv)
            if isinstance(dv, bool):
                out[k] = bool(v)
            else:
                try:
                    f = float(v)
                    out[k] = f if f > 0 else dv
                except (TypeError, ValueError):
                    out[k] = dv
    out["clip_scale"] = min(1.0, max(0.2, out["clip_scale"]))
    return out


def estimate_seconds(text, cfg):
    """~2.5 words per second plus a pause per [pause] tag, never below min_seconds."""
    t = str(text or "")
    pauses = len(re.findall(r"\[(?:long )?pause\]", t, re.I))
    words = len(re.sub(r"\[[^\]]*\]", " ", t).split())
    return max(cfg["min_seconds"], words / cfg["words_per_second"] + cfg["pause_seconds"] * pauses)


def _link(src, dst):
    """Hard link (keeps the mtime, no extra disk space), else copy2 (keeps the mtime too)."""
    try:
        if os.path.exists(dst):
            os.remove(dst)
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def _silent_mp3(path, seconds):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono",
                        "-t", f"{seconds:.3f}", "-c:a", "libmp3lame", "-b:a", "32k", path],
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if r.returncode != 0 or not os.path.exists(path):
        raise RuntimeError("ffmpeg could not make the placeholder audio: " + r.stderr.decode("utf-8", "replace")[-300:])


def _voice_is_stale(rc, seg, man):
    """True when the voice-over on disk was made from different text than the script says now."""
    try:
        engine = (rc.CFG.get("tts") or {}).get("engine") or ""
        rec = man.get(seg["id"])
        if rec is None or "text" not in rec:
            return False
        text = rc.voice_text(seg, engine, rc.CFG)
        suffix = f"|spd{rc.seg_speed(seg)}" if engine in rc.SPEED_ENGINES and rc.seg_speed(seg) != 1.0 else ""
        return rec["text"] != rc.h8(text + suffix)
    except Exception:
        return False


def prepare_audio(rc, segments, cfg):
    """Fills preview/audio with one mp3 per segment. Returns (info per segment, folder)."""
    root = rc.ROOT
    out_dir = os.path.join(root, AUDIO)
    os.makedirs(out_dir, exist_ok=True)
    keep = set()
    man = rc.load_manifest()
    est_path = os.path.join(out_dir, "_est.json")
    try:
        est_old = json.load(open(est_path, encoding="utf-8"))
    except Exception:
        est_old = {}
    est_new, rows = {}, []
    for seg in segments:
        sid = seg.get("id")
        if not sid:
            continue
        keep.add(sid + ".mp3")
        real = os.path.join(root, rc.AUDIO_DIR, sid + ".mp3")
        dst = os.path.join(out_dir, sid + ".mp3")
        has = os.path.isfile(real)
        stale = has and _voice_is_stale(rc, seg, man)
        narr = str(seg.get("narration") or "")
        if has and not stale:
            _link(real, dst)
            est_new[sid] = None
            rows.append({"id": sid, "estimated": False, "reason": ""})
            continue
        if not narr.strip():
            # no narration at all (a silent beat): keep it short so the order is still visible
            secs = cfg["min_seconds"]
        else:
            secs = estimate_seconds(narr, cfg)
        secs = round(secs, 2)
        est_new[sid] = secs
        if not (os.path.isfile(dst) and est_old.get(sid) == secs):
            _silent_mp3(dst, secs)
        rows.append({"id": sid, "estimated": True, "seconds": secs,
                     "reason": "script edited after the voice-over" if stale else "no voice-over yet"})
    for f in os.listdir(out_dir):                      # drop placeholders of segments that no longer exist
        if f.endswith(".mp3") and f not in keep:
            try:
                os.remove(os.path.join(out_dir, f))
            except OSError:
                pass
    with open(est_path, "w", encoding="utf-8") as f:
        json.dump(est_new, f)
    return rows


@contextlib.contextmanager
def _redirected(rc, timeline, sceneassets, sfx):
    """Point every module-level path at the preview folders, and put it all back afterwards (even on an error)."""
    saved = [(rc, "AUDIO_DIR", rc.AUDIO_DIR), (rc, "TRIM_DIR", rc.TRIM_DIR), (rc, "CLIPS_DIR", rc.CLIPS_DIR),
             (timeline, "PUBLIC_DIR", timeline.PUBLIC_DIR), (timeline, "TIMELINE_FILE", timeline.TIMELINE_FILE),
             (sceneassets, "PUBLIC_DIR", sceneassets.PUBLIC_DIR), (sfx, "PUBLIC_DIR", sfx.PUBLIC_DIR),
             (sfx, "PLAN_FILE", sfx.PLAN_FILE), (sfx, "merge_credits", sfx.merge_credits),
             (timeline, "PORTRAIT_CLIPS", timeline.PORTRAIT_CLIPS)]
    try:
        rc.AUDIO_DIR, rc.TRIM_DIR, rc.CLIPS_DIR = AUDIO, TRIM, CLIPS
        timeline.PUBLIC_DIR, timeline.TIMELINE_FILE = PUBLIC, TIMELINE
        timeline.PORTRAIT_CLIPS = PREVIEW_DIR + "/clips_9x16"   # TikTok preview clips: never the final clips_9x16/
        sceneassets.PUBLIC_DIR = sfx.PUBLIC_DIR = PUBLIC
        sfx.PLAN_FILE = PREVIEW_DIR + "/sfx_plan.json"          # never overwrite the real plan or credits
        sfx.merge_credits = lambda *a, **k: None
        yield
    finally:
        for mod, name, val in saved:
            setattr(mod, name, val)


class _Args:
    """What timeline.make reads (plus the three preview hooks)."""
    portrait = False

    def __init__(self, json_arg, clip_scale, words_hook, source="", part=""):
        self.source = source
        self.part = part
        self.json = json_arg
        self.clip_scale = clip_scale
        self.words_hook = words_hook
        self.scene_mode = "live"


def _words_hook(estimated_ids):
    """Real timings for segments with voice (the normal cache), even spreading for the placeholders."""
    import wordtimes

    def hook(rc, items, ccfg):
        real = [i for i in items if i["id"] not in estimated_ids]
        out = wordtimes.ensure(rc, real, ccfg) if real else {}
        for it in items:
            if it["id"] not in estimated_ids:
                continue
            display = wordtimes.caption_tokens(it.get("text"))
            if not display:
                continue
            dur = it["frames"] / (it.get("fps") or rc.FPS)
            times = wordtimes._finish(wordtimes.even_times(display, dur), dur)
            out[it["id"]] = {"method": "even", "words": [{"w": w, "s": round(s, 3), "e": round(e, 3)}
                                                         for w, (s, e) in zip(display, times)]}
        return out
    return hook


def ensure_app(rc, force=False):
    """Bundles the Player page (remotion/preview_app/) when it is missing or the code / scenes changed. Returns a dict."""
    import scenes
    ready, why = scenes.scenes_ready(rc)
    if not ready:
        rc.die(f"The live preview cannot start: {why}.")
    rdir = scenes._rdir(rc)
    cmd = [shutil.which("node"), os.path.join("tools", "build_preview.mjs")] + (["--force"] if force else [])
    p = subprocess.run(cmd, cwd=rdir, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    last = [ln for ln in (p.stdout or "").splitlines() if ln.strip().startswith("{")]
    try:
        res = json.loads(last[-1])
    except (IndexError, ValueError):
        res = {"ok": False, "error": (p.stdout or "no output")[-300:]}
    if not res.get("ok"):
        rc.die("The preview page could not be built: " + str(res.get("error")))
    print("[preview] page " + ("up to date" if res.get("cached") else f"built in {res.get('seconds', 0):.1f}s") + ".")
    return res


def build(rc, args):
    """The step. Returns the info dict (also written to preview/info.json)."""
    import timeline
    import sceneassets
    import sfx
    cfg = settings(rc.CFG)
    if not cfg["enabled"]:
        rc.die("The live preview is switched off (config.json preview.enabled = false).")
    if _edit_active(rc):                               # F3 / G3: with the Edit module on, the pane plays the edit (16:9 or 9:16)
        portrait = getattr(args, "source", "") == "tiktok" or bool(getattr(args, "portrait", False))
        if not portrait:
            try:
                import freestyle_presets as FP
                portrait = FP.settings(rc.CFG)["aspect"] == "9:16"
            except Exception:
                pass
        return build_edit(rc, cfg, portrait=portrait)
    data = rc.load_data(rc.find_json(getattr(args, "json", None)))
    praw = rc.CFG.get("preview") if isinstance(rc.CFG.get("preview"), dict) else {}
    pargs0 = _Args(getattr(args, "json", None), cfg["clip_scale"], None,
                   getattr(args, "source", "") or praw.get("source") or "", getattr(args, "part", "") or praw.get("part") or "")
    source, segments, part_label, src_notes = timeline.pick_source(rc, data, pargs0)
    if not segments:
        rc.die("There are no 'youtube' segments and no 'tiktok' clips in the JSON yet. Paste the script first.")
    for n_ in src_notes:
        print("[preview] " + n_)
    if source == "tiktok":
        print(f"[preview] showing the TikTok clips ({part_label}) at 9:16.")
    t0 = time.time()
    ensure_app(rc)                                     # first: a missing Node / Remotion should fail before any clip is drawn
    rows = prepare_audio(rc, segments, cfg)
    est_ids = {r["id"] for r in rows if r["estimated"]}
    n_est = len(est_ids)
    print(f"[preview] {len(rows)} segments: {len(rows) - n_est} with voice-over, {n_est} with estimated timing"
          + (f" (about {cfg['words_per_second']:g} words per second)" if n_est else "") + ".")
    for d in (TRIM, CLIPS):
        os.makedirs(os.path.join(rc.ROOT, d), exist_ok=True)
    pargs = _Args(getattr(args, "json", None), cfg["clip_scale"], _words_hook(est_ids), source, part_label if source == "tiktok" and part_label != "all parts" else "")
    with _redirected(rc, timeline, sceneassets, sfx):
        tl = timeline.make(rc, pargs)
    if not cfg["finish"]:
        tl["finish"] = None
    # the pane reads the timeline from inside remotion_public_preview/ (one place, same origin as the files it points at)
    tl["preview"] = {"estimated": sorted(est_ids), "built": time.strftime("%Y-%m-%d %H:%M:%S")}
    tl_path = os.path.join(rc.ROOT, TIMELINE)
    with open(tl_path, "w", encoding="utf-8") as f:
        json.dump(tl, f, indent=2, ensure_ascii=False)
    shutil.copyfile(tl_path, os.path.join(rc.ROOT, PUBLIC, "preview_timeline.json"))
    by = {s["id"]: s for s in tl["segments"]}
    for r in rows:
        s = by.get(r["id"])
        if s:
            r["start"] = round(s["startFrame"] / tl["fps"], 3)
            r["seconds"] = round(s["durationFrames"] / tl["fps"], 3)
            r["scene"] = (s.get("scene") or {}).get("type", "footage")
    info = {"built": tl["preview"]["built"], "fps": tl["fps"], "width": tl["width"], "height": tl["height"],
            "totalFrames": tl["totalFrames"], "estimatedCount": n_est, "segments": rows,
            "clipScale": cfg["clip_scale"], "seconds_to_build": round(time.time() - t0, 1),
            "source": source, "part": part_label, "parts": list(rc.tiktok_parts(data).keys()),
            "has_youtube": bool(rc.yt_segments(data)), "has_tiktok": bool(rc.tiktok_parts(data))}
    with open(os.path.join(rc.ROOT, INFO), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
    word = "ESTIMATED TIMING for " + str(n_est) + " of " + str(len(rows)) if n_est else "real voice-over timing"
    print(f"[+] {TIMELINE}: {len(tl['segments'])} segments, {tl['totalFrames']} frames ({tl['totalFrames'] / tl['fps']:.1f}s); {word}.")
    return info


def _edit_active(rc):
    try:
        import edit_compile
        import edit_schema
        if not edit_compile.settings(rc.CFG)["enabled"]:
            return False
        return bool(edit_schema.rows(edit_schema.load(rc.ROOT, rc.FPS)))
    except Exception:
        return False


def build_edit(rc, cfg, portrait=False):
    """F3 / G3: the preview of an edit = the edit compiled into the preview folders (16:9 or 9:16; real voice, nothing estimated)."""
    import timeline
    import sceneassets
    import sfx
    import edit_compile
    t0 = time.time()
    ensure_app(rc)
    for d in (TRIM, CLIPS):
        os.makedirs(os.path.join(rc.ROOT, d), exist_ok=True)
    with _redirected(rc, timeline, sceneassets, sfx):
        tl = edit_compile.compile_edit(rc, log=lambda m: print("[preview] " + str(m).lstrip()), portrait=portrait)
    if not cfg["finish"]:
        tl["finish"] = None
    tl["preview"] = {"estimated": [], "built": time.strftime("%Y-%m-%d %H:%M:%S")}
    tl_path = os.path.join(rc.ROOT, TIMELINE)
    with open(tl_path, "w", encoding="utf-8") as f:
        json.dump(tl, f, indent=2, ensure_ascii=False)
    shutil.copyfile(tl_path, os.path.join(rc.ROOT, PUBLIC, "preview_timeline.json"))
    rows = []
    for s_ in tl["segments"]:
        rows.append({"id": s_["id"], "estimated": False, "reason": "", "start": round(s_["startFrame"] / tl["fps"], 3),
                     "seconds": round(s_["durationFrames"] / tl["fps"], 3), "scene": (s_.get("scene") or {}).get("type", "footage")})
    info = {"built": tl["preview"]["built"], "fps": tl["fps"], "width": tl["width"], "height": tl["height"],
            "totalFrames": tl["totalFrames"], "estimatedCount": 0, "segments": rows, "clipScale": 1.0,
            "seconds_to_build": round(time.time() - t0, 1), "source": "edit", "part": "edit", "parts": [], "has_youtube": False, "has_tiktok": False}
    with open(os.path.join(rc.ROOT, INFO), "w", encoding="utf-8") as f:
        json.dump(info, f, indent=2)
    print("[+] %s: %d segments, %d frames (%.1fs) from the edit; real voice, nothing estimated." % (TIMELINE, len(tl["segments"]), tl["totalFrames"], tl["totalFrames"] / tl["fps"]))
    return info


DRAFT_FILE = PREVIEW_DIR + "/draft.mp4"


def render_draft(rc, scale=0.25):
    """The fallback for a machine that plays the live pane badly: the same preview timeline rendered once into a small mp4
    (480 px wide at 16:9, no film finish) that a plain <video> plays smoothly. Goes through Remotion's own render, so it is as
    slow as a real render of a small film; the live pane is the quick one."""
    import timeline
    rdir = timeline._remotion_dir(rc)
    npx = timeline._npx()
    if not rdir or not npx or not shutil.which("node"):
        rc.die("The draft video needs Node.js and Remotion (run SETUP.bat).")
    tl_path = os.path.abspath(os.path.join(rc.ROOT, TIMELINE))
    props = os.path.abspath(os.path.join(rc.ROOT, PREVIEW_DIR, "draft_timeline.json"))
    tl = json.load(open(tl_path, encoding="utf-8"))
    tl["finish"] = None                                           # draft = finish off
    with open(props, "w", encoding="utf-8") as f:
        json.dump(tl, f)
    out = os.path.abspath(os.path.join(rc.ROOT, DRAFT_FILE))
    rcfg = rc.CFG.get("remotion", {}) if isinstance(rc.CFG.get("remotion"), dict) else {}
    conc = int(rcfg.get("concurrency", 2))
    mb = max(int(rcfg.get("cache_mb", 1024)), 1024)
    for attempt, (c, m) in enumerate([(conc, mb), (1, max(mb, 1536))], 1):
        cmd = [npx, "remotion", "render", "src/index.ts", "MovieRecap", out, f"--props={props}",
               f"--public-dir={os.path.abspath(os.path.join(rc.ROOT, PUBLIC))}", f"--scale={scale}",
               f"--concurrency={c}", f"--offthreadvideo-cache-size-in-bytes={m * 1024 * 1024}",
               "--codec=h264", "--crf=32", "--overwrite"]
        if rcfg.get("browser_executable"):
            cmd.append(f"--browser-executable={rcfg['browser_executable']}")
        print(f"[preview] drawing the draft video, attempt {attempt}/2 ({c} parallel frame(s))...")
        if subprocess.run(cmd, cwd=rdir).returncode == 0 and os.path.isfile(out):
            print(f"[+] draft video: {DRAFT_FILE} ({rc.get_duration(out):.1f}s)")
            return out
        print("[!] That attempt failed.")
    rc.die("Remotion could not draw the draft video. The live preview does not need it.")


def step_preview_tl(rc, args):
    build(rc, args)
    if getattr(args, "draft", False):
        render_draft(rc)
