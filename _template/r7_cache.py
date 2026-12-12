#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R7 / item 2: plate-level render cache.   (stdlib + the project's own r7_bench.py / sfx.py; does NOT import recap.py)

Change one segment, and only that segment is rendered again.  Run from the project folder AFTER "Build timeline.json":

    python r7_cache.py --plan             # show which segments would be rendered again, and why. Renders nothing.
    python r7_cache.py                    # render what changed, join everything -> recap_remotion_cached.mp4
    python r7_cache.py --draft            # same, with the film finish OFF (about 40% faster; for review renders)
    python r7_cache.py --all              # ignore the cache, render every segment (and the audio) again
    python r7_cache.py --only d_02,d_05   # render these segments again even if nothing changed
    python r7_cache.py --compare recap_remotion.mp4     # also measure how close the result is to a normal full render
    python r7_cache.py --concurrency 3    # parallel frames (default: config.json remotion.concurrency, else 2)

How it works (the composition and the audio path are the normal ones, nothing in Remotion is changed):
  1. every segment gets a fingerprint of everything that changes its PICTURE: its timeline entry, the next segment's
     transition, the footage clip, the scene file, the film style / theme / finish and the Remotion code itself.
  2. a segment whose fingerprint is unchanged reuses its saved silent clip (plate_cache/).  Others are rendered with
     Remotion's --frames range of the same MovieRecap composition, --muted.
  3. the audio (voice, music, sound effects) is rendered separately (audio only, no frames) by the same composition, and is
     cached too: it is rendered again only when a voice / music / sound file, a sound cue, the music envelope, a segment's
     position or length, or the Remotion code changes. Changing captions, the picture or the finish does not touch it.
  4. ffmpeg joins the plates and the audio (no re-encode; if the frame count is off it re-encodes the join instead).
  5. the same loudness pass and length check as "Render with Remotion" run on the result.

Nothing but plate_cache/ and the output file is written. timeline.json, recap_remotion.mp4 and theme.json are never touched.
Switch the whole feature off with  config.json  "r7": {"plate_cache": false}.
Limits (stated plainly): a scene's still IMAGE that is replaced under the same name is not noticed (use --only <id>);
every Remotion run copies remotion_public/, so very large projects pay that copy per rendered segment.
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

ROOT = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = "plate_cache"
INDEX = "index.json"
OUT_NAME = "recap_remotion_cached.mp4"
OUT_DRAFT = "recap_remotion_cached_draft.mp4"
OUT_PORTRAIT = "recap_remotion_cached_9x16.mp4"
_RENDER_EXTRA = []        # Remotion flags from --preset (codec / crf / scale): set once in main(), used by every plate render
AUDIO_SALT = "audio-v1 aac"               # change when the way the audio is rendered changes: it invalidates the saved audio
SALT = "plate-v1 crf18 h264 muted"         # change when the way plates are rendered changes: it invalidates every plate
SEG_DROP = ("startFrame", "audio", "origAudio", "sfx")      # not part of the PICTURE (position / sound only)


# ---------------------------------------------------------------- fingerprints
def sample_hash(path):
    """Fast content hash of a (possibly large) file: size + 4 chunks. '' if it does not exist."""
    try:
        size = os.path.getsize(path)
        h = hashlib.md5(str(size).encode())
        with open(path, "rb") as f:
            for pos in (0, size // 3, 2 * size // 3, max(0, size - 262144)):
                f.seek(pos)
                h.update(f.read(262144))
        return h.hexdigest()[:16]
    except OSError:
        return ""


def _file_hash(path):
    try:
        with open(path, "rb") as f:
            return hashlib.md5(f.read()).hexdigest()[:16]
    except OSError:
        return ""


def engine_hash(rdir):
    """Hash of the Remotion code that draws the picture (src/ except generated/, kit/, config). A code change = every plate stale."""
    h = hashlib.md5()
    for sub in ("src", "kit"):
        top = os.path.join(rdir, sub)
        for dp, dns, fns in os.walk(top):
            dns[:] = sorted(d for d in dns if not (sub == "src" and d == "generated" and dp == top) and d != "node_modules")
            for fn in sorted(fns):
                if fn.endswith((".ts", ".tsx", ".css", ".json")):
                    p = os.path.join(dp, fn)
                    h.update(os.path.relpath(p, rdir).replace("\\", "/").encode())
                    h.update(_file_hash(p).encode())
    for fn in ("package.json", "remotion.config.ts"):
        h.update(_file_hash(os.path.join(rdir, fn)).encode())
    return h.hexdigest()[:16]


def _j(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _hh(x):
    return hashlib.sha1(_j(x).encode("utf-8")).hexdigest()[:12]


def _rig_part(s, tl, root):
    """D3: what a rig character on this segment depends on besides the entry itself (the entry, with its custom actions' file
    hashes, is already part of "segment"): the character definitions used, the day the kit was imported, the installed rig."""
    defs = (tl.get("rigCharacters") or {}).get("defs", {})
    used = sorted({e.get("id") for e in s.get("rig", []) if isinstance(e, dict)})
    stamps = {}
    for cid in used:
        try:
            meta = json.load(open(os.path.join(root, "rig_characters", cid, "character.json"), encoding="utf-8"))
            stamps[cid] = (meta.get("kit") or {}).get("imported", "")
        except (OSError, ValueError):
            stamps[cid] = ""
    return _hh({"defs": {c: defs.get(c) for c in used}, "stamps": stamps})


def fingerprints(tl, root, public, engine):
    """-> list of {id, start, frames, parts{...}, key}. Pure apart from reading files. `tl` is the timeline AS RENDERED."""
    fin = tl.get("finish")
    grain = sample_hash(os.path.join(public, (fin or {}).get("grainFile") or "")) if isinstance(fin, dict) and fin.get("grainFile") else ""
    film = _hh({"w": tl.get("width"), "h": tl.get("height"), "fps": tl.get("fps"), "style": tl.get("style"),
                "theme": tl.get("theme"), "finish": fin, "grain": grain, "salt": SALT})
    segs = tl.get("segments", [])
    out = []
    for i, s in enumerate(segs):
        nxt = segs[i + 1] if i + 1 < len(segs) else None
        scene = s.get("scene") or {}
        scene_files = []
        if scene.get("type") == "generated":
            cands = [os.path.join(root, "scenes", f"{s.get('id')}.tsx")]
            if isinstance(scene.get("file"), str):
                cands.append(os.path.join(root, scene["file"]))
            scene_files = [_file_hash(p) for p in cands if os.path.isfile(p)]
        parts = {
            "segment": _hh({k: v for k, v in s.items() if k not in SEG_DROP}),
            "next": _hh({"t": nxt.get("transition"), "n": nxt.get("transitionFrames")} if nxt else None),
            "clip": sample_hash(os.path.join(public, s.get("video") or "")),
            "scene": _hh(scene_files),
            "film": film,
            "engine": engine,
        }
        if s.get("rig"):
            parts["rig"] = _rig_part(s, tl, root)     # D3: only segments with a character get this part, so other keys do not change
        out.append({"id": s["id"], "start": int(s["startFrame"]), "frames": int(s["durationFrames"]),
                    "parts": parts, "key": _hh(parts)})
    return out


def _media_hash(path):
    """Content hash of a voice / music / sound file: the whole file when small, sampled when large. '' if missing."""
    try:
        return _file_hash(path) if os.path.getsize(path) <= 32 * 1024 * 1024 else sample_hash(path)
    except OSError:
        return ""


def audio_fingerprint(tl, public, engine):
    """-> {parts{...}, key}. Everything the audio-only render reads: the same fields MovieRecap.tsx feeds to <Audio>.
    That is each segment's position / length and its voice + original-sound files, tl.music (file + envelope),
    tl.sfx (every cue) and the length of the film. Picture, captions and finish are NOT part of it."""
    segs = [{"id": s.get("id"), "start": s.get("startFrame"), "frames": s.get("durationFrames"),
             "audio": s.get("audio"), "orig": s.get("origAudio")} for s in tl.get("segments", [])]
    files = set()
    for s in segs:
        files.update(f for f in (s["audio"], s["orig"]) if isinstance(f, str) and f)
    mus = tl.get("music")
    if isinstance(mus, dict) and isinstance(mus.get("file"), str):
        files.add(mus["file"])
    for c in tl.get("sfx") or []:
        if isinstance(c, dict) and isinstance(c.get("file"), str):
            files.add(c["file"])
    parts = {
        "timeline": _hh({"fps": tl.get("fps"), "total": tl.get("totalFrames"), "segments": segs, "music": mus,
                         "sfx": tl.get("sfx") or []}),
        "files": _hh({f: _media_hash(os.path.join(public, f)) for f in sorted(files)}),
        "engine": engine,
        "salt": AUDIO_SALT,
    }
    return {"parts": parts, "key": _hh(parts)}


def audio_path(cache_dir, afp):
    return os.path.join(cache_dir, f"audio_{afp['key']}.aac")


def plan_audio(afp, index, cache_dir, force_all=False):
    """-> ('cached'|'stale', reason). Pure."""
    old = index.get("audio")
    if force_all:
        return "stale", "--all"
    if not isinstance(old, dict) or not old.get("key"):
        return "stale", "new (never rendered)"
    if old["key"] != afp["key"]:
        changed = [k for k in afp["parts"] if (old.get("parts") or {}).get(k) != afp["parts"][k]]
        return "stale", "changed: " + ", ".join(changed or ["?"])
    if not os.path.isfile(audio_path(cache_dir, afp)):
        return "stale", "saved audio is missing"
    return "cached", ""


def plan(fps_list, index, cache_dir, force_all=False, only=()):
    """-> list of (fingerprint, 'cached'|'stale', reason text). Pure."""
    res = []
    for fp in fps_list:
        old = (index.get("segments") or {}).get(fp["id"])
        path = os.path.join(cache_dir, f"{_safe(fp['id'])}_{fp['key']}.mp4")
        if force_all:
            res.append((fp, "stale", "--all"))
        elif fp["id"] in only:
            res.append((fp, "stale", "--only"))
        elif not old:
            res.append((fp, "stale", "new (never rendered)"))
        elif old.get("key") != fp["key"]:
            changed = [k for k in fp["parts"] if (old.get("parts") or {}).get(k) != fp["parts"][k]]
            res.append((fp, "stale", "changed: " + ", ".join(changed or ["?"])))
        elif not os.path.isfile(path):
            res.append((fp, "stale", "saved clip is missing"))
        else:
            res.append((fp, "cached", ""))
    return res


def _safe(sid):
    return re.sub(r"[^A-Za-z0-9_.-]+", "_", str(sid)) or "seg"


# ---------------------------------------------------------------- ffmpeg helpers
def _ffmpeg():
    return shutil.which("ffmpeg") or "ffmpeg"


def _ffprobe():
    return shutil.which("ffprobe") or "ffprobe"


def _frames_ffprobe(path):
    r = subprocess.run([_ffprobe(), "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", path], capture_output=True, text=True, timeout=300)
    return int(r.stdout.strip().split()[0])


def _frames_ffmpeg(path):
    """Fallback when ffprobe is missing or fails: decode the video and read ffmpeg's own final frame= count."""
    r = subprocess.run([_ffmpeg(), "-nostdin", "-v", "error", "-stats", "-i", path, "-map", "0:v:0", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=600)
    found = re.findall(r"frame=\s*(\d+)", r.stderr or "")
    return int(found[-1]) if found else None


def video_frames(path):
    """Number of video frames in a file (counted, not trusted from the header), or None.
    ffprobe first; if it is missing or fails, ffmpeg decodes the file and counts."""
    try:
        return _frames_ffprobe(path)
    except Exception:
        pass
    try:
        return _frames_ffmpeg(path)
    except Exception:
        return None


def duration(path):
    try:
        r = subprocess.run([_ffprobe(), "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def psnr(a, b):
    """Average PSNR (dB) between two videos of the same size, or None. 'inf' -> 99."""
    try:
        r = subprocess.run([_ffmpeg(), "-nostdin", "-v", "info", "-i", a, "-i", b, "-lavfi", "[0:v][1:v]psnr", "-f", "null", "-"],
                           capture_output=True, text=True, timeout=1800)
        m = re.search(r"average:(\S+)", r.stderr)
        if not m:
            return None
        return 99.0 if m.group(1) == "inf" else float(m.group(1))
    except Exception:
        return None


def join_plates(paths, audio, out, total_frames, log=print):
    """Concatenate silent plates and mux the audio. Stream copy first; if the frame count is off, re-encode the join.
    -> True when `out` has exactly total_frames video frames."""
    lst = out + ".list.txt"
    with open(lst, "w", encoding="utf-8") as f:
        for p in paths:
            f.write("file '" + os.path.abspath(p).replace("\\", "/").replace("'", "'\\''") + "'\n")
    base = [_ffmpeg(), "-y", "-v", "error", "-nostdin", "-f", "concat", "-safe", "0", "-i", lst]
    if audio:
        base += ["-i", audio]
    tail = ["-map", "0:v:0"] + (["-map", "1:a:0", "-c:a", "aac", "-b:a", "192k"] if audio else []) + ["-movflags", "+faststart", out]
    ok = False
    for mode, venc in (("stream copy", ["-c:v", "copy"]), ("re-encode", ["-c:v", "libx264", "-crf", "17", "-preset", "veryfast", "-pix_fmt", "yuv420p"])):
        r = subprocess.run(base + venc + tail, capture_output=True, text=True)
        if r.returncode != 0 or not os.path.isfile(out):
            log(f"    [!] join by {mode} failed: {(r.stderr or '').strip()[-300:]}")
            continue
        n = video_frames(out)
        if n == total_frames:
            log(f"    join by {mode}: {n} frames, as expected")
            ok = True
            break
        log(f"    [!] join by {mode} gave {n} frames, expected {total_frames}" + ("; trying a re-encoded join" if mode == "stream copy" else ""))
    try:
        os.remove(lst)
    except OSError:
        pass
    return ok


# ---------------------------------------------------------------- rendering
def _cmd(npx, rdir, out, props, public, conc, cache_mb, browser, frames=None, audio_only=False):
    c = B.render_command(npx, rdir, out, props, public, conc, cache_mb, frames, browser)
    if audio_only:
        c = [x for x in c if not x.startswith("--codec=") and not x.startswith("--crf=") and not x.startswith("--frames=")]
        c.append("--codec=aac")
    else:
        if _RENDER_EXTRA:
            c = [x for x in c if not x.startswith("--codec=") and not x.startswith("--crf=")] + list(_RENDER_EXTRA)
        c.append("--muted")
    return c


def render_with_retry(label, make_cmd, out, rdir, conc, cache_mb, check, log=print, describe=None):
    """Same safety net as the normal render: the configured settings, then one frame at a time with a bigger cache.
    A failed attempt says WHY: the renderer exited with an error / wrote no file / the file is wrong (describe(out))."""
    attempts = [(conc, cache_mb)]
    if conc > 1 or cache_mb < 1536:
        attempts.append((1, max(cache_mb, 1536)))
    for n, (c, mb) in enumerate(attempts, 1):
        if os.path.exists(out):
            try:
                os.remove(out)
            except OSError:
                pass
        t0 = time.time()
        sec, ok, last = B.run_render(make_cmd(c, mb), rdir)
        if ok and os.path.isfile(out) and check(out):
            return time.time() - t0
        if not ok:
            why = "the renderer exited with an error (its own messages are above)"
        elif not os.path.isfile(out):
            why = "the renderer finished but wrote no file"
        else:
            why = (describe(out) if describe else "") or "the file it wrote did not pass the check"
        log(f"    [!] {label}: attempt {n}/{len(attempts)} failed after {sec:.0f} s: {why}")
    return None


def load_index(cache_dir):
    d = B.read_json(os.path.join(cache_dir, INDEX), {}) or {}
    return d if isinstance(d, dict) else {}


def save_index(cache_dir, idx):
    tmp = os.path.join(cache_dir, INDEX + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(idx, f, indent=1)
    os.replace(tmp, os.path.join(cache_dir, INDEX))


def touch_segment(tl, sid):
    """TEST ONLY: change how one segment's captions look so exactly that picture changes. Pure copy."""
    out = copy.deepcopy(tl)
    for s in out["segments"]:
        if s["id"] == sid:
            s["captions"] = "bold" if s.get("captions") != "bold" else "clean"
            return out
    raise ValueError(f"no segment '{sid}' in the timeline")


def touch_audio(tl):
    """TEST ONLY: nudge the volume of the first sound cue by 2% in a copy, so exactly the audio changes. Pure copy."""
    out = copy.deepcopy(tl)
    cues = [c for c in (out.get("sfx") or []) if isinstance(c, dict) and "volume" in c]
    if not cues:
        raise ValueError("the timeline has no sound cue to nudge (--touch-audio needs at least one)")
    cues[0]["volume"] = round(float(cues[0]["volume"]) * 0.98, 6)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="R7: plate-level render cache")
    ap.add_argument("--plan", action="store_true", help="only show what would be rendered again")
    ap.add_argument("--draft", action="store_true", help="film finish off (fast review render)")
    ap.add_argument("--preset", default="", help="an export preset (youtube, youtube_fast, shorts, shorts_fast, instagram, draft): its size, quality and film finish apply to the plates too")
    ap.add_argument("--all", action="store_true", help="render every segment again")
    ap.add_argument("--only", default="", help="comma list of segment ids to render again")
    ap.add_argument("--touch", default="", help="TEST ONLY: change the captions look of this segment in the rendered copy")
    ap.add_argument("--touch-audio", action="store_true", help="TEST ONLY: nudge one sound cue's volume in the rendered copy")
    ap.add_argument("--compare", default="", help="a normal full render to measure the result against (PSNR)")
    ap.add_argument("--concurrency", type=int, default=0)
    ap.add_argument("--timeline", default="timeline.json")
    ap.add_argument("--portrait", action="store_true", help="use the 9:16 timeline (timeline_9x16.json + remotion_public_9x16/) that Render 9:16 / a TikTok build wrote")
    ap.add_argument("--out", default="")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)

    cfg = B.read_json(os.path.join(root, "config.json"), {}) or {}
    r7 = cfg.get("r7") if isinstance(cfg.get("r7"), dict) else {}
    if r7.get("plate_cache") is False:
        print('[i] The plate cache is switched off (config.json "r7": {"plate_cache": false}). Use "Render with Remotion", '
              "or remove that line.")
        return 0
    want_portrait = a.portrait
    if a.preset and not want_portrait:
        try:
            import render_presets as _rp
            _pp = _rp.resolve(cfg, a.preset)
            want_portrait = bool(_pp and _pp["aspect"] == "9x16")
        except (ImportError, ValueError):
            pass
    public_name = B.PUBLIC_DIR
    if a.timeline == "timeline.json" and want_portrait and os.path.isfile(os.path.join(root, "timeline_9x16.json")):
        a.timeline, public_name = "timeline_9x16.json", "remotion_public_9x16"      # the 9:16 build lives beside the 16:9 one
        print("[i] 9:16: using timeline_9x16.json and remotion_public_9x16/ (the 16:9 timeline.json is not touched).")
    elif a.timeline == "timeline_9x16.json":
        public_name = "remotion_public_9x16"
    tl = B.read_json(os.path.join(root, a.timeline))
    if not tl or not tl.get("segments"):
        print(f"[ERROR] {a.timeline} not found or empty. Run 'Build timeline.json' first, then this step again.")
        return 2
    draft = a.draft or bool(r7.get("draft"))
    if a.touch:
        try:
            tl = touch_segment(tl, a.touch)
        except ValueError as e:
            print(f"[ERROR] {e}")
            return 2
        print(f"[i] TEST: the captions look of {a.touch} is changed in the rendered copy only (timeline.json is untouched).")
    if a.touch_audio:
        try:
            tl = touch_audio(tl)
        except ValueError as e:
            print(f"[ERROR] {e}")
            return 2
        print("[i] TEST: one sound cue is 2% quieter in the rendered copy only (timeline.json is untouched).")
    preset = None
    if a.preset:
        try:
            import render_presets
            preset = render_presets.resolve(cfg, a.preset)
        except (ImportError, ValueError) as e:
            print(f"[ERROR] {e}")
            return 2
    if preset and (preset["codec"] != "h264" or preset["max_seconds"] > 0):
        print(f"[ERROR] The '{preset['name']}' preset makes a GIF / a cut-down clip, which the plate cache cannot join. Use 'Render with Remotion' for it.")
        return 2
    if preset:
        _RENDER_EXTRA[:] = [f for f in __import__("render_presets").cli_flags(preset, int(tl.get("totalFrames") or 0), float(tl.get("fps") or 24))]
        portrait_tl = tl.get("width", 0) < tl.get("height", 0)
        if (preset["aspect"] == "9x16") != portrait_tl:
            print(f"[i] The '{preset['name']}' preset is {preset['aspect']}, but timeline.json is {'9:16' if portrait_tl else '16:9'}. "
                  "The timeline's own shape wins; build the other one first (Render 9:16 / TikTok source) if you want it.")
        print(f"[i] Preset {preset['name']}: {' '.join(_RENDER_EXTRA)}")
    no_finish = draft or (cfg.get("film_finish") is False) or bool(preset and not preset["finish"])
    if no_finish:
        tl = copy.deepcopy(tl)
        tl["finish"] = None
        print("[i] The film finish (grade / vignette / grain) is OFF in this render" +
              (" (Draft)." if draft else " (Film finish switch / preset)."))

    base = B.studio_base(root)
    rdir = os.path.join(base, "remotion")
    public = os.path.abspath(os.path.join(root, public_name))
    cache_dir = os.path.join(root, CACHE_DIR)
    portrait = tl.get("width", 0) < tl.get("height", 0)
    default_out = OUT_PORTRAIT if portrait else OUT_DRAFT if draft else OUT_NAME
    if preset and not draft:
        default_out = f"recap_remotion_cached_{preset['name']}.mp4"
    out = os.path.abspath(os.path.join(root, a.out or default_out))

    only = tuple(x.strip() for x in a.only.split(",") if x.strip())
    ids = {s["id"] for s in tl["segments"]}
    bad = [x for x in only if x not in ids]
    if bad:
        print(f"[ERROR] unknown segment id(s): {', '.join(bad)}. The timeline has: {', '.join(sorted(ids))}")
        return 2

    index = load_index(cache_dir)
    eng = engine_hash(rdir) + ("|" + " ".join(_RENDER_EXTRA) if _RENDER_EXTRA else "")   # other size / quality = other plates
    fps_list = fingerprints(tl, root, public, eng)
    pl = plan(fps_list, index, cache_dir, a.all, only)
    stale = [p for p in pl if p[1] == "stale"]
    total = int(tl.get("totalFrames") or sum(f["frames"] for f in fps_list))
    print(f"\nPlate cache: {len(pl)} segment(s), {total} frames ({total / float(tl.get('fps', 24)):.1f} s), "
          f"{len(pl) - len(stale)} reused, {len(stale)} to render" + (" [draft]" if draft else "") + ".")
    for fp, st, why in pl:
        print(f"  {fp['id']:<10}{fp['frames']:>6} frames   {'reuse' if st == 'cached' else 'RENDER':<7}{why}")
    afp = audio_fingerprint(tl, public, eng)
    ast, awhy = plan_audio(afp, index, cache_dir, a.all)
    apath = audio_path(cache_dir, afp)
    print(f"  {'audio':<10}{'':>6}          {'reuse' if ast == 'cached' else 'RENDER':<7}{awhy}")
    if a.plan:
        print("\n(--plan: nothing was rendered.)")
        return 0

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
    props = os.path.abspath(os.path.join(cache_dir, "timeline_used.json"))
    with open(props, "w", encoding="utf-8") as f:
        json.dump(tl, f)

    t_all = time.time()
    rendered = []                     # (seconds, frames)
    seg_idx = index.setdefault("segments", {})
    for n, (fp, st, why) in enumerate(stale, 1):
        path = os.path.join(cache_dir, f"{_safe(fp['id'])}_{fp['key']}.mp4")
        f0, f1 = fp["start"], fp["start"] + fp["frames"] - 1
        print(f"\n--- plate {n}/{len(stale)}: {fp['id']} (frames {f0}-{f1})")
        sec = render_with_retry(fp["id"], lambda c, mb: _cmd(npx, rdir, path, props, public, c, mb, browser, f"{f0}-{f1}"),
                                path, rdir, conc, cache_mb, lambda p: video_frames(p) == fp["frames"],
                                describe=lambda p, n=fp["frames"]: f"the file has {video_frames(p)} frames, expected {n}")
        if sec is None:
            print(f"\n[ERROR] {fp['id']} could not be rendered. Nothing was joined. The plates that did render are kept, so a "
                  "second run continues from here. Read the messages above (paste them to Claude), or use 'Render with Remotion'.")
            return 1
        print(f"    done in {sec:.1f} s")
        rendered.append((sec, fp["frames"]))
        seg_idx[fp["id"]] = {"key": fp["key"], "parts": fp["parts"], "frames": fp["frames"], "file": os.path.basename(path)}
        save_index(cache_dir, index)

    asec = 0.0
    if ast == "cached":
        print("\n--- audio: reused from the cache (nothing it plays has changed)")
    else:
        print("\n--- audio (voice, music, sound effects; no frames are drawn)")
        asec = render_with_retry("audio", lambda c, mb: _cmd(npx, rdir, apath, props, public, c, mb, browser, None, True),
                                 apath, rdir, conc, cache_mb, lambda p: os.path.getsize(p) > 1000,
                                 describe=lambda p: f"the audio file is only {os.path.getsize(p)} bytes")
        if asec is None:
            print("[ERROR] The audio could not be rendered. Nothing was joined. Use 'Render with Remotion' instead.")
            return 1
        print(f"    done in {asec:.1f} s")
        index["audio"] = {"key": afp["key"], "parts": afp["parts"], "file": os.path.basename(apath)}
        save_index(cache_dir, index)

    print("\n--- join")
    paths = [os.path.join(cache_dir, f"{_safe(fp['id'])}_{fp['key']}.mp4") for fp, _, _ in pl]
    tmp = out + ".part.mp4"
    if not join_plates(paths, apath, tmp, total):
        print("[ERROR] The plates could not be joined into the right number of frames. Use 'Render with Remotion' instead "
              "(paste these messages to Claude).")
        return 1
    try:
        if os.path.exists(out):
            os.remove(out)
    except OSError:
        out = out.replace(".mp4", "_" + time.strftime("%H%M%S") + ".mp4")
        print(f"[!] The old output is in use by another program; writing {os.path.basename(out)} instead.")
    os.replace(tmp, out)

    try:
        import sfx
        scfg = sfx.settings(cfg, sfx.load_theme_json(root))
        if scfg["master_lufs"] is not None:  # R9.7: independent of the shelved sound effects (it was gated on sfx.enabled, so it never ran)
            res = sfx.master_audio(out, scfg["master_lufs"])
            if res:
                print(f"[+] Loudness: {res[0]:.1f} LUFS as rendered -> {res[1]:.1f} LUFS (target {scfg['master_lufs']:g})")
    except Exception as e:
        print(f"[i] Loudness pass skipped: {e}")

    got, want = duration(out), total / float(tl.get("fps", 24))
    diff = abs(got - want) * float(tl.get("fps", 24))
    print(f"\nDone. {out}  ({got:.2f}s, expected {want:.2f}s)")
    print("[+] PARITY CHECK PASSED: length matches the timeline within one frame." if diff <= 1.5
          else f"[!] PARITY CHECK FAILED: the video is {diff:.1f} frames off the timeline.")

    live = {os.path.basename(p) for p in paths} | {INDEX, "timeline_used.json", os.path.basename(apath)}
    for fn in os.listdir(cache_dir):                     # drop plates and audio nobody refers to any more
        if fn.endswith((".mp4", ".aac")) and fn not in live:
            try:
                os.remove(os.path.join(cache_dir, fn))
            except OSError:
                pass
    live_ids = {fp["id"] for fp, _, _ in pl}
    for k in [k for k in seg_idx if k not in live_ids]:
        del seg_idx[k]
    save_index(cache_dir, index)

    took = time.time() - t_all
    frames_done = sum(f for _, f in rendered)
    sec_done = sum(s for s, _ in rendered)
    print(f"\nPLATE CACHE RESULT: {len(pl) - len(stale)} reused, {len(stale)} rendered ({frames_done} frames in {sec_done:.0f} s), "
          f"audio {'reused' if ast == 'cached' else f'{asec:.0f} s'}, total {took:.0f} s.")
    if frames_done:
        per = sec_done / frames_done
        print(f"  Rendering every frame at this speed would take about {per * total:.0f} s; this run took {took:.0f} s.")
    if a.compare:
        ref = os.path.abspath(os.path.join(root, a.compare))
        if not os.path.isfile(ref):
            print(f"[!] --compare: {ref} not found.")
        else:
            p = psnr(out, ref)
            nf = video_frames(ref)
            if p is None:
                print("[!] --compare: ffmpeg could not compare the two videos (different sizes?).")
            else:
                print(f"  Compared with {os.path.basename(ref)}: PSNR {p:.1f} dB, {video_frames(out)} vs {nf} frames "
                      f"({'very close' if p >= 40 else 'close' if p >= 32 else 'DIFFERENT: look at both'}; >= 40 dB is visually the same)")
    return 0 if diff <= 1.5 else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main())
