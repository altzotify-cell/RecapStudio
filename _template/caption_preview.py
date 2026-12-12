#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R9.1: preview of the caption looks, drawn by the REAL Captions component.   (does NOT import recap.py)

Run from the project folder (the Studio's "Caption preview" card does this):

    python caption_preview.py                         # the film's current caption style, 16:9 and 9:16
    python caption_preview.py --styles karaoke,pill   # pick looks (karaoke, bold, clean, pill, oneword)
    python caption_preview.py --aspects 16x9          # only one shape
    python caption_preview.py --sample                # always use the sample sentence, never the project's words
    python caption_preview.py --force                 # draw again even if the same preview exists

How: it writes ONE small timeline (a slate picture, silent audio, the words of your first recorded segment or a sample
sentence), one segment per look, each with the look set the way a segment override sets it, and asks
remotion/tools/render_stills.mjs for a still at the start of every word. That is the same code path as the final video
(Captions.tsx, the 9:16 safe-zone caption box included), so the preview cannot drift from a real render.

Result: caption_preview/index.json plus one PNG per word and look. Nothing else in the project is touched.
The previews are cached by a hash of the settings, the words and the Captions code: asking twice draws once.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import wave

ROOT = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = "caption_preview"
PUBLIC_DIR = "remotion_public"
PUBLIC_SUB = "_capprev"
LOOKS = ("karaoke", "bold", "clean", "pill", "oneword")
ASPECTS = {"16x9": False, "9x16": True}
SAMPLE = "The quick brown fox jumps over the lazy dog, and nobody saw it coming."
FPS = 24
STILL_SCALE = 0.5
MAX_WORDS = 14
VERSION = 1


def read_json(path, default=None):
    try:
        raw = open(path, "rb").read()
    except OSError:
        return default
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return json.loads(raw.decode(enc))
        except (UnicodeError, ValueError):
            continue
    return default


def studio_base(root=ROOT):
    for d in (root, os.path.dirname(root), os.path.dirname(os.path.dirname(root))):
        if os.path.isfile(os.path.join(d, "SETUP.bat")) or os.path.isfile(os.path.join(d, "studio.py")):
            return d
    return root


def sha(*parts):
    h = hashlib.sha1()
    for p in parts:
        h.update(p if isinstance(p, bytes) else json.dumps(p, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8"))
    return h.hexdigest()[:16]


def file_bytes(path):
    try:
        return open(path, "rb").read()
    except OSError:
        return b""


# --------------------------------------------------------------------
# the words
# --------------------------------------------------------------------
def sample_words(text=SAMPLE, fps=FPS, per_word=0.4, lead=0.3):
    out, t = [], lead
    for w in text.split():
        s = int(round(t * fps))
        e = int(round((t + per_word * 0.9) * fps))
        out.append({"word": w, "startFrame": s, "endFrame": max(e, s + 1), "emphasis": False})
        t += per_word + (0.18 if re.search(r"[,;:]$", w) else 0)
    return out


def project_words(root, fps):
    """The words (in frames, shifted to start at 0.3 s) of the first segment of timeline.json that has some. None if none."""
    tl = read_json(os.path.join(root, "timeline.json"), None)
    if not isinstance(tl, dict):
        return None, None
    for seg in tl.get("segments") or []:
        ws = [w for w in (seg.get("words") or []) if isinstance(w, dict) and str(w.get("word", "")).strip()]
        if len(ws) >= 4:
            tfps = float(tl.get("fps") or fps)
            ws = ws[:MAX_WORDS]
            base = ws[0]["startFrame"]
            lead = int(round(0.3 * fps))
            out = []
            for w in ws:
                s = int(round((w["startFrame"] - base) / tfps * fps)) + lead
                e = int(round((w["endFrame"] - base) / tfps * fps)) + lead
                out.append({"word": str(w["word"]), "startFrame": s, "endFrame": max(e, s + 1), "emphasis": bool(w.get("emphasis"))})
            return out, str(seg.get("id"))
    return None, None


# --------------------------------------------------------------------
# the small timeline
# --------------------------------------------------------------------
def make_assets(public, seconds):
    """A slate picture (so white text has something to sit on) and silent audio. Returns False when ffmpeg is missing."""
    d = os.path.join(public, PUBLIC_SUB)
    os.makedirs(d, exist_ok=True)
    bg = os.path.join(d, "bg.mp4")
    if not os.path.isfile(bg) or os.path.getsize(bg) < 1000:
        ff = shutil.which("ffmpeg")
        if not ff:
            return False
        # a muted blue-violet gradient with a few lighter blocks: dark enough for white text, bright enough to show a dark pill
        flt = ("color=c=0x2a3350:s=1280x720:r=24:d=%d,"
               "drawbox=x=0:y=380:w=1280:h=340:color=0x55608a@0.55:t=fill,"
               "drawbox=x=820:y=120:w=360:h=260:color=0xd8c58a@0.35:t=fill,"
               "drawbox=x=90:y=200:w=300:h=170:color=0x7a4b6e@0.45:t=fill,format=yuv420p" % (int(seconds) + 2))
        r = subprocess.run([ff, "-y", "-loglevel", "error", "-f", "lavfi", "-i", flt, "-c:v", "libx264", "-pix_fmt", "yuv420p", bg],
                           capture_output=True, text=True)
        if r.returncode != 0 or not os.path.isfile(bg):
            return False
    wav = os.path.join(d, "silence.wav")
    if not os.path.isfile(wav):
        with wave.open(wav, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(16000)
            w.writeframes(b"\x00\x00" * 16000 * (int(seconds) + 2))
    return True


def film_style(root, cfg):
    """The caption style exactly as timeline.json would carry it (same function the real build uses)."""
    sys.path.insert(0, root)
    import timeline as T

    class _RC:
        CFG = cfg
    return T.style_from_cfg(_RC)


def portrait_block(cfg, W, H):
    try:
        sys.path.insert(0, ROOT)
        import portrait_layouts as P
        S = P.settings(cfg, say=lambda *a, **k: None)
        geo = P.geometry(H, W, S)                     # the 9:16 frame: width = the short side
        return {"v": P.VERSION, "layout": S["layout"], "safe": geo["safe"], "captions": geo["captions"]}
    except Exception:
        return None


def build_timeline(style, looks, words, fps, W, H, portrait):
    dur_words = max(w["endFrame"] for w in words) + int(fps * 1.2)
    segs, start, spans = [], 0, {}
    for look in looks:
        sid = "cap_" + look
        segs.append({
            "id": sid, "kind": "slate", "startFrame": start, "durationFrames": dur_words,
            "video": PUBLIC_SUB + "/bg.mp4", "audio": PUBLIC_SUB + "/silence.wav", "origAudio": None,
            "text": " ".join(w["word"] for w in words), "caption": "", "rank": None, "chapter": "",
            "words": words, "wordMethod": "preview", "captions": look, "theme": None,
            "transition": "cut", "transitionFrames": 0, "scene": {"type": "footage"}, "sfx": [],
            "portrait": {"layout": "full", "framing": None, "focus": None},
        })
        spans[look] = start
        start += dur_words
    tl = {"schema": 4, "module": "caption_preview", "fps": fps, "width": W, "height": H, "totalFrames": start, "theme": {},
          "style": style, "finish": None, "portrait": portrait, "music": None, "sfx": [], "segments": segs, "generated": ""}
    return tl, spans, dur_words


# --------------------------------------------------------------------
# render
# --------------------------------------------------------------------
def run_stills(rdir, manifest_path):
    node = shutil.which("node")
    if not node:
        return 1, "Node.js is not installed (run SETUP.bat)"
    p = subprocess.Popen([node, os.path.join("tools", "render_stills.mjs"), manifest_path], cwd=rdir, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    tail = []
    for line in p.stdout:
        line = line.rstrip()
        m = re.match(r"still (\d+)/(\d+)", line)
        if m:
            print("@@PROGRESS %s %s stills" % (m.group(1), m.group(2)), flush=True)
        elif line.strip():
            tail = (tail + [line])[-12:]
    p.wait()
    return p.returncode, "\n".join(tail)


def main(argv=None):
    ap = argparse.ArgumentParser(description="caption preview from the real Captions component")
    ap.add_argument("--styles", default="", help="comma list of looks (default: the film's current style)")
    ap.add_argument("--aspects", default="16x9,9x16")
    ap.add_argument("--sample", action="store_true", help="use the sample sentence, not the project's words")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    cfg = read_json(os.path.join(root, "config.json"), {}) or {}

    style = film_style(root, cfg)
    cur = style["captions"]["style"]
    looks = [x.strip() for x in a.styles.split(",") if x.strip()] or [cur]
    bad = [x for x in looks if x not in LOOKS]
    if bad:
        print("[ERROR] unknown caption look: %s. Choose from: %s" % (", ".join(bad), ", ".join(LOOKS)))
        return 2
    asp = [x.strip() for x in a.aspects.split(",") if x.strip()]
    if not asp or any(x not in ASPECTS for x in asp):
        print("[ERROR] --aspects must be 16x9, 9x16 or both")
        return 2
    style["captions"]["enabled"] = True

    words, src = (None, None) if a.sample else project_words(root, FPS)
    if not words:
        words, src = sample_words(), "sample"
        print("[i] No recorded words found in timeline.json yet: using a sample sentence.")
    else:
        print("[i] Using the words of segment %s (from timeline.json)." % src)

    base = studio_base(root)
    rdir = os.path.join(base, "remotion")
    code_files = [os.path.join(rdir, "src", "captions", "Captions.tsx"), os.path.join(rdir, "src", "layout.ts"),
                  os.path.join(rdir, "src", "portraitLayout.ts"), os.path.join(rdir, "src", "MovieRecap.tsx")]
    code_hash = sha(*[file_bytes(p) for p in code_files])
    W, H = 1920, 1080
    portrait = portrait_block(cfg, W, H)
    key = sha({"v": VERSION, "style": style, "looks": looks, "asp": asp, "words": words, "portrait": portrait, "code": code_hash})
    out_dir = os.path.join(root, OUT_DIR)
    idx_path = os.path.join(out_dir, "index.json")
    old = read_json(idx_path, {}) or {}
    if not a.force and old.get("hash") == key and all(os.path.isfile(os.path.join(out_dir, f["file"]))
                                                       for lk in old.get("looks", {}).values() for ar in lk.values() for f in ar["frames"]):
        print("[OK] The preview for these settings is already drawn (%s). Nothing to do." % ", ".join(looks))
        print("@@PROGRESS 1 1 cached", flush=True)
        return 0

    if not os.path.isfile(os.path.join(rdir, "package.json")) or not shutil.which("node"):
        print("[ERROR] Remotion or Node.js is not set up. Run SETUP.bat, then try again.")
        return 2
    if not os.path.isdir(os.path.join(rdir, "node_modules", "remotion")):
        print("[ERROR] Remotion is not installed yet. Run SETUP.bat again, or 'npm install' inside %s" % rdir)
        return 2
    public = os.path.join(root, PUBLIC_DIR)
    os.makedirs(public, exist_ok=True)
    tl, spans, dur = build_timeline(style, looks, words, FPS, W, H, portrait)
    if not make_assets(public, dur / FPS * len(looks)):
        print("[ERROR] ffmpeg could not make the stand-in picture. Is ffmpeg installed (SETUP.bat)?")
        return 2

    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)
    tpath = os.path.join(root, "_capprev_timeline.json")
    mpath = os.path.join(root, "_capprev_manifest.json")
    rpath = os.path.join(root, "_capprev_report.json")
    with open(tpath, "w", encoding="utf-8") as f:
        json.dump(tl, f)
    jobs = []
    for look in looks:
        for ar in asp:
            fr = []
            for w in words:
                # three frames after the start: the spoken word has landed, its little pop is mid-way
                fr.append(spans[look] + min(w["startFrame"] + 3, max(w["startFrame"], w["endFrame"] - 1)))
            jobs.append({"key": "%s_%s" % (look, ar), "portrait": ASPECTS[ar], "frames": fr})
    total = sum(len(j["frames"]) for j in jobs)
    manifest = {"out": rpath, "outDir": out_dir, "timeline": tpath, "publicDir": public,
                "browserExecutable": ((cfg.get("remotion") or {}).get("browser_executable") or None) if isinstance(cfg.get("remotion"), dict) else None,
                "timeoutMs": 60000, "scale": STILL_SCALE, "jobs": jobs}
    with open(mpath, "w", encoding="utf-8") as f:
        json.dump(manifest, f)
    print("Drawing %d still(s): %s, %s (the first run downloads a headless browser)..." % (total, ", ".join(looks), " and ".join(asp)), flush=True)
    t0 = time.time()
    code, tail = run_stills(rdir, mpath)
    rep = read_json(rpath, {}) or {}
    for tmp in (tpath, mpath, rpath):
        try:
            os.remove(tmp)
        except OSError:
            pass
    if code != 0 or not rep.get("ok"):
        shutil.rmtree(out_dir, ignore_errors=True)
        print("[ERROR] the stills could not be drawn: %s" % (rep.get("error") or tail or "unknown error"))
        return 1
    result = {"version": VERSION, "hash": key, "fps": FPS, "source": src, "words": [w["word"] for w in words], "looks": {}}
    failed = 0
    for look in looks:
        result["looks"][look] = {}
        for ar in asp:
            rows = rep.get("jobs", {}).get("%s_%s" % (look, ar), [])
            frames = []
            for w, r in zip(words, rows):
                if r.get("file") and os.path.isfile(r["file"]):
                    frames.append({"t": round(w["startFrame"] / FPS, 3), "word": w["word"], "file": os.path.basename(r["file"])})
                else:
                    failed += 1
            result["looks"][look][ar] = {"frames": frames, "end": round(max(w["endFrame"] for w in words) / FPS + 0.8, 3)}
    with open(idx_path, "w", encoding="utf-8") as f:
        json.dump(result, f, indent=1)
    if failed:
        print("[!] %d still(s) could not be drawn; the preview skips those words." % failed)
    print("[OK] Caption preview drawn in %.0f s: %d picture(s) in %s/" % (time.time() - t0, total - failed, OUT_DIR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
