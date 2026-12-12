#!/usr/bin/env python3
"""D3: "Preview this segment" for the Characters tab editor. Draws a strip of frames of ONE segment with the real film code
(CharacterLayer, captions, the segment's own word timings and its performance entry, custom actions included) at 16:9 and
9:16, on the stand-in picture. Output: character_preview/<segment>_{h,v}_<n>.png + character_preview/<segment>.json.
A strip of stepped frames, not a video: cut-out motion is stepped anyway and a strip renders in seconds.
Run:  python character_preview.py --segment d_01 [--root <project>]"""
import argparse
import json
import os
import re
import shutil
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import caption_preview as cp
import character_kit as ck
import character_perf as cperf

OUT_DIR = "character_preview"
STILL_SCALE = 0.30
N_FRAMES = 6


def pick_frames(dur, ents):
    """Evenly spaced frames plus a frame just after each cue start (so the move is seen), at most N_FRAMES + 2, sorted."""
    even = [int(dur * k / N_FRAMES) + 2 for k in range(N_FRAMES)]
    cue_at = sorted({c["at"] + 4 for e in ents for c in (e.get("cues", []) + e.get("face", [])) if isinstance(c.get("at"), int)})[:3]
    fr = sorted({max(0, min(dur - 1, f)) for f in even + cue_at})
    while len(fr) > N_FRAMES + 2:                     # too many: drop the even ones closest to a cue frame
        cand = [f for f in fr if f not in cue_at]
        fr.remove(min(cand, key=lambda f: min(abs(f - c) for c in cue_at)) if cand and cue_at else fr[len(fr) // 2])
    return fr


def main(argv=None):
    ap = argparse.ArgumentParser(description="frame strip of one segment with its rig characters")
    ap.add_argument("--segment", required=True)
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    sid = a.segment
    if not re.match(r"^[A-Za-z0-9_\-]+$", sid):
        print("[ERROR] Unknown segment name.")
        return 2
    root = os.path.abspath(a.root)
    chars = {c["id"]: c for c in ck.list_characters(root)}
    if not chars:
        print("[ERROR] No rig characters are imported yet. Import a kit in the Characters tab first.")
        return 2
    base = ck.studio_base(root)
    rdir = os.path.join(base, "remotion")
    if not os.path.isdir(os.path.join(rdir, "node_modules", "remotion")) or not shutil.which("node"):
        print("[ERROR] Remotion or Node.js is not set up. Run SETUP.bat (or Install / repair Remotion), then try again.")
        return 2
    cfg = cp.read_json(os.path.join(root, "config.json"), {}) or {}
    tl_real = cp.read_json(os.path.join(root, "timeline.json"), {}) or {}
    seg = next((s for s in tl_real.get("segments", []) if s.get("id") == sid), None)
    if seg is None:
        print("[ERROR] There is no segment '%s' in timeline.json. Run Build timeline.json first." % sid)
        return 2
    perf, err = cperf.load(root)
    if err:
        print("[!] " + err)
    spec = perf.get(sid)
    if isinstance(spec, dict):
        spec = spec.get("characters", spec.get("entries"))
    if not isinstance(spec, list) or not spec:
        print("[ERROR] Segment %s has no character in performance.json yet (nothing to preview)." % sid)
        return 2
    dur = int(seg["durationFrames"])
    custom, rejected = cperf._custom_actions(root, cfg)         # also stages the accepted custom actions for the bundle
    ents, msgs = [], []
    for raw in spec:
        e, m = cperf.normalize_entry(raw, chars, sid, dur, custom, rejected)
        msgs += m
        if e:
            ents.append(e)
    for m in msgs:
        print("[!] " + m)
    if not ents:
        print("[ERROR] Nothing to draw: every entry of %s was dropped (see the notes above)." % sid)
        return 2
    fps = int(tl_real.get("fps") or 24)
    words = seg.get("words") or []
    method = seg.get("wordMethod")
    if not words and seg.get("text"):                       # no timing yet: spread the words evenly and say so (estimate)
        ws = str(seg["text"]).split()
        step = max(1, (dur - 6) // max(1, len(ws)))
        words = [{"word": w, "startFrame": 3 + i * step, "endFrame": 3 + i * step + max(2, step - 1)} for i, w in enumerate(ws)]
        method = "even"
    style = cp.film_style(root, cfg)
    style["captions"]["enabled"] = True
    W, H = int(tl_real.get("width") or 1920), int(tl_real.get("height") or 1080)
    if W < H:
        W, H = H, W
    portrait = cp.portrait_block(cfg, W, H)
    public = os.path.join(root, cp.PUBLIC_DIR)
    os.makedirs(public, exist_ok=True)
    if not cp.make_assets(public, dur / fps + 1):
        print("[ERROR] ffmpeg could not make the stand-in picture. Is ffmpeg installed?")
        return 2
    for cid in {e["id"] for e in ents}:
        ck.stage_character(root, public, cid)
    s = {k: v for k, v in seg.items() if k not in ("portrait", "scene", "sfx")}
    s.update({"startFrame": 0, "kind": "slate", "video": cp.PUBLIC_SUB + "/bg.mp4", "audio": cp.PUBLIC_SUB + "/silence.wav", "origAudio": None,
              "words": words, "wordMethod": method, "transition": "cut", "transitionFrames": 0, "scene": {"type": "footage"}, "sfx": [],
              "portrait": {"layout": "full", "framing": None, "focus": None}, "rig": ents})
    tl = {"schema": 4, "module": "character_preview", "fps": fps, "width": W, "height": H, "totalFrames": dur, "theme": {}, "style": style,
          "finish": None, "portrait": portrait, "music": None, "sfx": [], "segments": [s],
          "rigCharacters": {"defs": {cid: ck.timeline_def(chars[cid]) for cid in {e["id"] for e in ents}}}, "generated": ""}
    out_dir = os.path.join(root, OUT_DIR)
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        if f.startswith(sid + "_"):
            os.remove(os.path.join(out_dir, f))
    frames = pick_frames(dur, ents)
    tpath, mpath, rpath = (os.path.join(root, n) for n in ("_charprev_timeline.json", "_charprev_manifest.json", "_charprev_report.json"))
    json.dump(tl, open(tpath, "w"))
    rc_ = cfg.get("remotion") if isinstance(cfg.get("remotion"), dict) else {}
    jobs = [{"key": "%s_h" % sid, "portrait": False, "frames": frames}, {"key": "%s_v" % sid, "portrait": True, "frames": frames}]
    json.dump({"out": rpath, "outDir": out_dir, "timeline": tpath, "publicDir": public, "browserExecutable": rc_.get("browser_executable") or None,
               "timeoutMs": 60000, "scale": STILL_SCALE, "jobs": jobs}, open(mpath, "w"))
    print("Drawing %d picture(s) of segment %s ..." % (len(frames) * 2, sid), flush=True)
    t0 = time.time()
    code, tail = cp.run_stills(rdir, mpath)
    rep = cp.read_json(rpath, {}) or {}
    for tmp in (tpath, mpath, rpath):
        try:
            os.remove(tmp)
        except OSError:
            pass
    if code != 0 or not rep.get("ok"):
        print("[ERROR] the pictures could not be drawn: %s" % (rep.get("error") or tail or "unknown error"))
        return 1
    res = {"segment": sid, "made": time.strftime("%Y-%m-%d %H:%M:%S"), "fps": fps, "frames": frames, "estimated": method in (None, "even"), "h": [], "v": []}
    for key, label in (("h", "16:9"), ("v", "9:16")):
        for r in rep.get("jobs", {}).get("%s_%s" % (sid, key), []):
            if r.get("file") and os.path.isfile(r["file"]):
                res[key].append({"frame": r["frame"], "file": os.path.basename(r["file"])})
            else:
                print("[!] a %s picture (frame %s) could not be drawn: %s" % (label, r.get("frame"), r.get("error") or "no result"))
    json.dump(res, open(os.path.join(out_dir, sid + ".json"), "w"), indent=1)
    print("[OK] Strip of %s drawn in %.0f s (%d pictures)%s." % (sid, time.time() - t0, len(res["h"]) + len(res["v"]),
          "; word timing is an estimate until the voice-over exists" if res["estimated"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
