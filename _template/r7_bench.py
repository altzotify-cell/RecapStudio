#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R7 / T3: where does the Remotion render time go?   (stdlib only; does NOT import recap.py)

Run from the project folder AFTER "Build timeline.json":

    python r7_bench.py                    # nofinish, full, noscenes   (the three runs asked for in F4)
    python r7_bench.py --all              # also: bare, nocaptions
    python r7_bench.py --parts            # full, nofinish and each finish part alone (grade, warmth, vignette, grain)
    python r7_bench.py --only full,bare   # pick variants
    python r7_bench.py --seconds 10       # render only the first 10 s of each variant (faster)
    python r7_bench.py --concurrency 1    # try another parallel-frame count (default: config.json remotion.concurrency)
    python r7_bench.py --repeat 2         # run each variant twice, report the faster (hides noise)

Each variant is a COPY of timeline.json with one thing switched off. The real timeline.json, recap_remotion.mp4 and
every other project file are never touched; renders go to bench/ and are deleted afterwards (--keep to keep them).
The report is printed and appended to bench/t3_report.txt (one JSON line per run in bench/t3_runs.jsonl).
"""
import argparse
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
TIMELINE_FILE = "timeline.json"
PUBLIC_DIR = "remotion_public"
BENCH_DIR = "bench"

# name -> (what it measures, what is switched off)
VARIANTS = {
    "full":       ("as built",                                   ()),
    "nofinish":   ("film finish (grade / vignette / grain) off", ("finish",)),
    "noscenes":   ("finish on, every scene replaced by plain footage", ("scenes",)),
    "bare":       ("finish off and scenes off",                  ("finish", "scenes")),
    "nocaptions": ("finish and scenes on, captions off",         ("captions",)),
    # which PART of the finish is expensive (everything else as built)
    "nograde":    ("only the grade filter (saturate / contrast / brightness) off", ("grade",)),
    "nowarmth":   ("only the warmth tint (soft-light blend) off",    ("warmth",)),
    "novignette": ("only the vignette off",                          ("vignette",)),
    "nograin":    ("only the grain (overlay blend) off",             ("grain",)),
}
DEFAULT_SET = ("nofinish", "full", "noscenes")
ALL_SET = ("nofinish", "full", "noscenes", "bare", "nocaptions")
PARTS_SET = ("full", "nofinish", "nograde", "nowarmth", "novignette", "nograin")   # --parts: where inside the finish the time goes
PART_KEYS = {"nograde": "grade", "nowarmth": "warmth", "novignette": "vignette", "nograin": "grain"}
_PROGRESS = re.compile(r"^\s*(Rendered|Encoded|Stitched)\s+\d+/\d+")


def read_json(path, default=None):
    """UTF-8 with or without BOM, or UTF-16 (same tolerance as the engine readers)."""
    try:
        raw = open(path, "rb").read()
    except OSError:
        return default
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return json.loads(raw.decode(enc))
        except (UnicodeError, ValueError):
            continue
    print(f"[!] {os.path.basename(path)} exists but could not be read as JSON.")
    return default


def studio_base(root=ROOT):
    for d in (root, os.path.dirname(root), os.path.dirname(os.path.dirname(root))):
        if os.path.isfile(os.path.join(d, "SETUP.bat")) or os.path.isfile(os.path.join(d, "studio.py")):
            return d
    return root


def npx_path():
    forced = os.environ.get("R7_NPX")                       # tests point this at a fake renderer
    if forced:
        return forced
    for name in (("npx.cmd", "npx") if os.name == "nt" else ("npx",)):
        p = shutil.which(name)
        if p:
            return p
    return None


def make_variant(tl, name):
    """A deep copy of the timeline with the named variant's features switched off. Pure function."""
    if name not in VARIANTS:
        raise ValueError(f"unknown variant '{name}' (choose from: {', '.join(VARIANTS)})")
    out = copy.deepcopy(tl)
    off = VARIANTS[name][1]
    if "finish" in off:
        out["finish"] = None
    fin = out.get("finish")
    if isinstance(fin, dict):
        for part in off:
            if part == "grade":
                for k in ("saturate", "contrast", "brightness"):
                    (fin.get("grade") or {}).pop(k, None)
            elif part == "warmth":
                (fin.get("grade") or {}).pop("warmth", None)
            elif part == "vignette":
                fin.pop("vignette", None)
            elif part == "grain":
                fin.pop("grain", None)
    if "scenes" in off:
        for s in out.get("segments", []):
            s["scene"] = {"type": "footage"}
    if "captions" in off:
        out.setdefault("style", {}).setdefault("captions", {})["enabled"] = False
        for s in out.get("segments", []):
            s["captions"] = "off"
    return out


def describe(tl):
    """Counts that make a report readable: how much work the timeline contains."""
    segs = tl.get("segments", [])
    kinds = {}
    for s in segs:
        t = (s.get("scene") or {}).get("type", "footage")
        kinds[t] = kinds.get(t, 0) + 1
    return {"segments": len(segs), "frames": int(tl.get("totalFrames", 0)), "fps": tl.get("fps", 24),
            "size": f"{tl.get('width')}x{tl.get('height')}", "pictures": kinds,
            "finish": bool(tl.get("finish")), "captions": bool(((tl.get("style") or {}).get("captions") or {}).get("enabled", True))}


def frame_range(tl, seconds):
    """Remotion --frames value for the first `seconds` seconds, or None for the whole film."""
    total, fps = int(tl.get("totalFrames", 0)), float(tl.get("fps", 24))
    if not seconds or seconds <= 0 or seconds * fps >= total:
        return None
    return f"0-{max(1, int(round(seconds * fps))) - 1}"


def render_command(npx, rdir, out, props, public, concurrency, cache_mb, frames=None, browser=None):
    cmd = [npx, "remotion", "render", "src/index.ts", "MovieRecap", out,
           f"--props={props}", f"--public-dir={public}",
           f"--concurrency={concurrency}", f"--offthreadvideo-cache-size-in-bytes={cache_mb * 1024 * 1024}",
           "--codec=h264", "--crf=18", "--overwrite"]
    if frames:
        cmd.append(f"--frames={frames}")
    if browser:
        cmd.append(f"--browser-executable={browser}")
    return cmd


def run_render(cmd, cwd):
    """-> (seconds, ok, last progress line). Remotion's repeated progress lines are collapsed to the last one."""
    t0 = time.time()
    last = ""
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", bufsize=1)
    except OSError as e:
        print(f"    [!] could not start the renderer: {e}")
        return 0.0, False, ""
    for line in iter(p.stdout.readline, ""):
        line = line.rstrip()
        if _PROGRESS.match(line):
            last = line
            continue
        if line.strip():
            print("    " + line[:200])
    p.wait()
    return time.time() - t0, p.returncode == 0, last


def summarize(results, frames_rendered):
    """results: {variant: seconds}. -> list of text lines. Pure, so it can be tested."""
    lines = []
    base = results.get("full")
    lines.append(f"{'variant':<12}{'seconds':>9}{'frames/s':>10}{'x real time':>13}{'vs full':>10}")
    for name in VARIANTS:
        if name not in results:
            continue
        sec = results[name]
        fps_eff = frames_rendered["frames"] / sec if sec > 0 else 0
        real = sec / (frames_rendered["frames"] / frames_rendered["fps"]) if frames_rendered["frames"] else 0
        delta = f"{(sec - base) / base * 100:+.0f}%" if base and name != "full" else "-"
        lines.append(f"{name:<12}{sec:>9.1f}{fps_eff:>10.2f}{real:>12.1f}x{delta:>10}")
    lines.append("")
    if base and "nofinish" in results:
        d = base - results["nofinish"]
        lines.append(f"Finish (grade + vignette + grain) costs about {d:.0f} s = {d / base * 100:.0f}% of the full render.")
    if base and "noscenes" in results:
        d = base - results["noscenes"]
        lines.append(f"Scenes cost about {d:.0f} s = {d / base * 100:.0f}% of the full render.")
    parts = [(PART_KEYS[n], base - results[n]) for n in PART_KEYS if n in results and base]
    if parts:
        lines.append("Inside the finish (time saved by removing only that part): " +
                     ", ".join(f"{k} {d:+.0f} s ({d / base * 100:+.0f}%)" for k, d in parts) + ".")
    if "bare" in results and base:
        lines.append(f"What is left with no finish and no scenes: {results['bare']:.0f} s = {results['bare'] / base * 100:.0f}% "
                     "(footage decoding, captions, character baking, browser start-up and encode).")
    if "nocaptions" in results and base:
        d = base - results["nocaptions"]
        lines.append(f"Captions cost about {d:.0f} s = {d / base * 100:.0f}% of the full render.")
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description="T3: render-time benchmark of timeline.json variants")
    ap.add_argument("--only", help="comma list of variants: " + ", ".join(VARIANTS))
    ap.add_argument("--all", action="store_true", help="run all five variants")
    ap.add_argument("--parts", action="store_true", help="run full, nofinish and each finish part alone (grade, warmth, vignette, grain)")
    ap.add_argument("--seconds", type=float, default=0, help="render only the first N seconds of each variant")
    ap.add_argument("--concurrency", type=int, default=0, help="parallel frames (default: config.json remotion.concurrency, else 2)")
    ap.add_argument("--repeat", type=int, default=1, help="runs per variant; the fastest is reported")
    ap.add_argument("--keep", action="store_true", help="keep the rendered bench/*.mp4 files")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)

    tl_path = os.path.join(root, TIMELINE_FILE)
    tl = read_json(tl_path)
    if not tl or not tl.get("segments"):
        print(f"[ERROR] {TIMELINE_FILE} not found or empty. Run 'Build timeline.json' first, then this step again.")
        return 2
    if tl.get("width", 0) < tl.get("height", 0):
        print("[!] timeline.json is the 9:16 version (a 9:16 build was the last one). The benchmark still runs, "
              "but compare only with other 9:16 runs.")
    names = (a.only.split(",") if a.only else (ALL_SET if a.all else PARTS_SET if a.parts else DEFAULT_SET))
    names = [n.strip() for n in names if n.strip()]
    for n in names:
        if n not in VARIANTS:
            print(f"[ERROR] unknown variant '{n}'. Choose from: {', '.join(VARIANTS)}")
            return 2

    base = studio_base(root)
    rdir = os.path.join(base, "remotion")
    npx = npx_path()
    if not os.path.isfile(os.path.join(rdir, "package.json")) or not npx or not shutil.which("node") and not os.environ.get("R7_NPX"):
        print("[ERROR] Remotion or Node.js is not set up. Run SETUP.bat, then try again.")
        return 2
    if not os.environ.get("R7_NPX") and not os.path.isdir(os.path.join(rdir, "node_modules", "remotion")):
        print(f"[ERROR] Remotion is not installed yet. Run SETUP.bat again, or 'npm install' inside {rdir}")
        return 2

    cfg = read_json(os.path.join(root, "config.json"), {}) or {}
    rcfg = cfg.get("remotion") if isinstance(cfg.get("remotion"), dict) else {}
    conc = a.concurrency or int(rcfg.get("concurrency", 2))
    cache_mb = int(rcfg.get("cache_mb", 1024))
    browser = rcfg.get("browser_executable") or None
    public = os.path.abspath(os.path.join(root, PUBLIC_DIR))
    bench = os.path.join(root, BENCH_DIR)
    os.makedirs(bench, exist_ok=True)

    frames = frame_range(tl, a.seconds)
    info = describe(tl)
    n_frames = int(frames.split("-")[1]) + 1 if frames else info["frames"]
    print(f"\nT3 render benchmark: {info['segments']} segments, {n_frames} frames of {info['frames']} "
          f"({n_frames / info['fps']:.1f} s at {info['fps']} fps, {info['size']}), pictures {info['pictures']}, "
          f"finish {'on' if info['finish'] else 'OFF in this timeline'}, concurrency {conc}, {os.cpu_count()} logical CPUs.")
    if not info["finish"] and any(n in ("full", "noscenes", "nocaptions") for n in names):
        print("[!] This timeline has no finish (theme.json has none, or it was not read). 'full' and 'nofinish' will then be "
              "the same render and the finish cost will read ~0. Add a finish to theme.json, run Build timeline.json, then try again.")
    print("Nothing in the project is changed; renders go to bench/. Each variant is a full render: be patient.\n")

    results, runs = {}, []
    for n in names:
        variant = make_variant(tl, n)
        vpath = os.path.join(bench, f"timeline_{n}.json")
        with open(vpath, "w", encoding="utf-8") as f:
            json.dump(variant, f)
        best = None
        for r in range(max(1, a.repeat)):
            out = os.path.join(bench, f"{n}.mp4")
            if os.path.exists(out):
                try:
                    os.remove(out)
                except OSError:
                    out = os.path.join(bench, f"{n}_{int(time.time())}.mp4")
            tag = f" (run {r + 1}/{a.repeat})" if a.repeat > 1 else ""
            print(f"--- {n}: {VARIANTS[n][0]}{tag}")
            cmd = render_command(npx, rdir, out, os.path.abspath(vpath), public, conc, cache_mb, frames, browser)
            sec, ok, last = run_render(cmd, rdir)
            if not ok or not os.path.exists(out):
                print(f"    [!] {n} failed after {sec:.0f} s; it is left out of the table.")
                break
            print(f"    done in {sec:.1f} s" + (f"   (last progress: {last.strip()})" if last else ""))
            best = sec if best is None else min(best, sec)
            runs.append({"variant": n, "seconds": round(sec, 2), "frames": n_frames, "concurrency": conc,
                         "stamp": time.strftime("%Y-%m-%d %H:%M:%S"), "cpus": os.cpu_count()})
            if not a.keep:
                try:
                    os.remove(out)
                except OSError:
                    pass
        if best is not None:
            results[n] = best
    if not results:
        print("\n[ERROR] No variant finished. Read the messages above (paste them to Claude).")
        return 1

    lines = summarize(results, {"frames": n_frames, "fps": info["fps"]})
    print("\n" + "=" * 64 + "\nT3 RESULT (paste this block to Claude)\n" + "=" * 64)
    print(f"{info['segments']} segments, {n_frames} frames, concurrency {conc}, {os.cpu_count()} CPUs")
    for ln in lines:
        print(ln)
    try:
        with open(os.path.join(bench, "t3_runs.jsonl"), "a", encoding="utf-8") as f:
            for r_ in runs:
                f.write(json.dumps(r_) + "\n")
        with open(os.path.join(bench, "t3_report.txt"), "a", encoding="utf-8") as f:
            f.write(time.strftime("\n%Y-%m-%d %H:%M:%S") + f"  concurrency {conc}, {n_frames} frames\n" + "\n".join(lines) + "\n")
        print(f"\n(also saved in {BENCH_DIR}\\t3_report.txt)")
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main())
