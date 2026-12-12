#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""One-click R7 test run: sync the new files into a project, Build timeline.json, run the tests, write ONE report.

    python r7_report.py                      # project demo1: QUICK audio-cache test, draft renders (about 5 min)
    python r7_report.py --full               # everything: normal render vs cached, one-segment change, draft, concurrency sweep (about 30 min)
    python r7_report.py --full --no-sweep    # the cache tests without the sweep
    python r7_report.py --parts              # also the finish-parts benchmark (already measured on Nov 22)

QUICK steps: Build timeline.json; then four cached draft renders that prove the audio is reused when it should be and rendered
again when it should be (nothing changed / one picture changed / only a sound cue changed), then one render that puts the cache back.
Each check is printed as PASS or FAIL at the top of the report.
Report: Projects\\<project>\\LAST_TEST_REPORT.txt  (a dated copy is kept in Projects\\<project>\\bench\\).
Paste that one file to Claude. Stdlib only. It does not import recap.py and changes nothing except: it copies
_template\\r7_bench.py and r7_cache.py (and their .bat files) into the project, writes timeline.json (the normal Build step) and the report.
"""
import argparse
import os
import platform
import shutil
import subprocess
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
SYNC = ("r7_bench.py", "4q_t3_benchmark.bat", "r7_cache.py", "4r_plate_cache.bat")


def run(cmd, cwd, log, timeout=None):
    """Run a command, show its output live, keep every line in `log`. -> (returncode, seconds)."""
    t0 = time.time()
    try:
        p = subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", bufsize=1)
    except OSError as e:
        log.append(f"[could not start: {e}]")
        print(f"[!] could not start: {e}")
        return -1, 0.0
    try:
        for line in iter(p.stdout.readline, ""):
            line = line.rstrip()
            print(line)
            log.append(line)
        p.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        p.kill()
        log.append("[killed: took too long]")
        return -2, time.time() - t0
    return p.returncode, time.time() - t0


def tool_version(cmd):
    exe = shutil.which(cmd[0])
    if not exe:
        return "NOT FOUND"
    try:
        r = subprocess.run([exe] + cmd[1:], capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace")
        return ((r.stdout or r.stderr).strip().splitlines() or ["?"])[0][:100]
    except Exception as e:
        return f"error: {e}"


def ram_gb():
    try:
        if os.name == "nt":
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("load", ctypes.c_ulong), ("total", ctypes.c_ulonglong), ("avail", ctypes.c_ulonglong),
                            ("a", ctypes.c_ulonglong), ("b", ctypes.c_ulonglong), ("c", ctypes.c_ulonglong), ("d", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
            m = M()
            m.l = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return f"{m.total / 2**30:.1f} GB total, {m.avail / 2**30:.1f} GB free"
        return f"{os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE') / 2**30:.1f} GB total"
    except Exception:
        return "unknown"


def rc_ok(lines):
    """True when the output has no [ERROR] line."""
    return not any("[ERROR]" in x for x in lines)


def extract_block(lines):
    """The 'T3 RESULT' block of the benchmark output, or []."""
    for i, ln in enumerate(lines):
        if "T3 RESULT" in ln:
            j = i - 1 if i and set(lines[i - 1].strip()) == {"="} else i
            out = lines[j:]
            return out
    return []


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", default="demo1")
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--extra", default="", help=argparse.SUPPRESS)
    ap.add_argument("--parts", action="store_true", help="also run the finish-parts benchmark (already measured)")
    ap.add_argument("--full", action="store_true", help="the long test (normal render vs cached render, draft, sweep); default is the quick audio-cache test")
    ap.add_argument("--no-open", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--no-cache", action="store_true", help="skip the plate-cache tests")
    ap.add_argument("--no-sweep", action="store_true", help="skip the concurrency sweep (1, 2, 3, 4)")
    ap.add_argument("--base", default=BASE, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    base = os.path.abspath(a.base)
    proj = os.path.join(base, "Projects", a.project)
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
    quick = not a.full
    steps_txt = "timeline, quick audio-cache test" if quick else (
        "timeline" + ("" if a.no_cache else ", plate cache") + ("" if a.no_sweep else ", concurrency sweep"))
    rep = [f"RECAP STUDIO R7 TEST REPORT  {time.strftime('%Y-%m-%d %H:%M:%S')}",
           f"project: {a.project}   steps: {steps_txt}" + (", finish parts" if a.parts else ""), "",
           "MACHINE",
           f"  {platform.platform()}   python {platform.python_version()}   CPUs {os.cpu_count()}   RAM {ram_gb()}",
           f"  node: {tool_version(['node', '--version'])}",
           f"  ffmpeg: {tool_version(['ffmpeg', '-version'])}",
           f"  ffprobe: {tool_version(['ffprobe', '-version'])}", ""]
    problems = []
    if not os.path.isdir(proj):
        print(f"[ERROR] Project folder not found: {proj}")
        print("Put this file and the .bat in the RecapStudio folder (next to SETUP.bat), and check the project name.")
        return 2

    rep.append("FILES COPIED INTO THE PROJECT")
    for f in SYNC:
        src = os.path.join(base, "_template", f)
        if not os.path.isfile(src):
            rep.append(f"  {f}: NOT in _template (did the new zip get copied over the app folder?)")
            problems.append(f"{f} missing from _template")
            continue
        shutil.copy2(src, os.path.join(proj, f))
        rep.append(f"  {f}: copied ({os.path.getsize(src)} bytes)")
    if not os.path.isfile(os.path.join(proj, "r7_bench.py")):
        print("[ERROR] r7_bench.py is not in the project and not in _template. Copy the new zip over the RecapStudio folder first.")
        return 2
    if not os.path.isfile(os.path.join(proj, "r7_cache.py")) and not a.no_cache:
        print("[ERROR] r7_cache.py is not in the project and not in _template. Copy the new zip over the RecapStudio folder first.")
        return 2
    rep.append("")

    print("\n=== STEP 1  Build timeline.json ===")
    log1 = []
    rc1, s1 = run([sys.executable, "recap.py", "timeline"], proj, log1)
    rep += [f"STEP 1: Build timeline.json   exit code {rc1}, {s1:.0f} s"] + ["  " + x for x in log1[-70:]] + [""]
    if rc1 != 0:
        problems.append(f"Build timeline.json failed (exit {rc1})")
    elif not any("finish:" in x for x in log1):
        problems.append("no 'finish:' line printed: theme.json has no finish, so the finish cost will read 0")

    key_lines = ("Plate cache:", "PLATE CACHE RESULT", "Rendering every frame", "Compared with", "PARITY CHECK", "Loudness:",
                 "  d_", "  audio", "[ERROR]", "[!]", "T3 RESULT", "Draft:", "TEST:", "--- ", "done in", "join by", "Composition",
                 "Codec", "Concurrency", "Output")
    summary = []                                     # one line per step: what ran, how long, what it said
    logs = {}

    def step(num, title, cmd, keep=40, only_keys=False, block=False):
        """Run one step. The report keeps the lines that matter, the END of the output (where an error is), the whole
        T3 table for the sweep steps, and the WHOLE output (last 200 lines) when the step failed."""
        print(f"\n=== {num}  {title} ===")
        lg = []
        rc, secs = run(cmd, proj, lg)
        logs[num] = lg
        summary.append(f"{title}: exit {rc}, {secs:.0f} s")
        rep.append(f"{num}  {title}   exit code {rc}, {secs:.0f} s")
        if rc != 0:
            rep.append("  (this step FAILED: its full output follows)")
            picked = lg[-200:]
        elif block and extract_block(lg):
            picked = extract_block(lg)
        elif only_keys:
            picked = [x for x in lg if any(k in x for k in key_lines) and "Bundling" not in x]
            tail = [x for x in lg[-12:] if x not in picked]
            picked = picked + (["  ..."] + tail if tail else [])
        else:
            picked = lg[-keep:]
        rep.extend("  " + x for x in (picked or lg[-keep:]))
        rep.append("")
        if rc != 0:
            problems.append(f"{title} failed (exit {rc})")
        return rc, secs, lg

    verdict_top = []
    seg_ids = []
    try:
        import json
        with open(os.path.join(proj, "timeline.json"), encoding="utf-8-sig") as fh:
            seg_ids = [x["id"] for x in json.load(fh).get("segments", [])]
    except Exception:
        pass
    py = sys.executable
    if rc1 != 0:
        rep.append("The remaining steps were skipped because Build timeline.json failed.")
    else:
        if a.parts:
            step("PARTS", "Finish-parts benchmark", [py, "r7_bench.py", "--parts", "--seconds", f"{a.seconds:g}"], only_keys=True)
        if quick:
            if not seg_ids:
                problems.append("timeline.json has no segments")
                seg_ids = ["?"]
            draft = ["--draft"]
            _, t_q1, l1 = step("QUICK-1", "Cached draft render (plates reused; the audio is rendered once if it was never cached)", [py, "r7_cache.py"] + draft, only_keys=True)
            _, t_q2, l2 = step("QUICK-2", "Again, nothing changed (the audio must be reused)", [py, "r7_cache.py"] + draft, only_keys=True)
            _, t_q3, l3 = step("QUICK-3", f"Change ONE picture ({seg_ids[1] if len(seg_ids) > 1 else seg_ids[0]}) (one plate renders, the audio is reused)",
                               [py, "r7_cache.py", "--touch", seg_ids[1] if len(seg_ids) > 1 else seg_ids[0]] + draft, only_keys=True)
            _, t_q4, l4 = step("QUICK-4", "Change ONLY a sound cue (no plate renders, the audio is rendered again)",
                               [py, "r7_cache.py", "--touch", seg_ids[1] if len(seg_ids) > 1 else seg_ids[0], "--touch-audio"] + draft, only_keys=True)
            _, t_q5, l5 = step("QUICK-5", "Put the cache back to the real timeline", [py, "r7_cache.py"] + draft, only_keys=True)
            txt = lambda lg: "\n".join(lg)
            n_seg = len(seg_ids)
            checks = [
                ("audio is reused when nothing changed", rc_ok(l2) and "audio reused" in txt(l2) and f"{n_seg} reused, 0 rendered" in txt(l2)),
                ("nothing-changed render is fast (under 40 s)", t_q2 < 40),
                ("one picture changed: exactly one plate rendered, audio reused", f"{n_seg - 1} reused, 1 rendered" in txt(l3) and "audio reused" in txt(l3)),
                ("only a sound cue changed: no plate rendered, audio rendered again", f"{n_seg} reused, 0 rendered" in txt(l4) and "audio reused" not in txt(l4) and "PLATE CACHE RESULT" in txt(l4)),
                ("every render passed the length check", all("PARITY CHECK PASSED" in txt(x) for x in (l1, l2, l3, l4, l5))),
            ]
            verdict = [("PASS  " if ok else "FAIL  ") + name for name, ok in checks]
            rep.append("QUICK CHECKS")
            rep.extend("  " + v for v in verdict)
            rep.append("QUICK TIMES (seconds): first %.0f | nothing changed %.0f | one picture changed %.0f | only a sound cue changed %.0f | cache restored %.0f"
                       % (t_q1, t_q2, t_q3, t_q4, t_q5))
            rep.append("")
            for v in verdict:
                print(v)
                if v.startswith("FAIL"):
                    problems.append(v[6:])
            verdict_top = verdict
        if not quick and not a.no_cache:
            step("CACHE-0", "Cache plan (what would render)", [py, "r7_cache.py", "--plan"], only_keys=True)
            _, t_full, _ = step("CACHE-1", "NORMAL full render (the reference; this is today's speed)", [py, "recap.py", "remotion"], only_keys=True)
            _, t_c1, _ = step("CACHE-2", "Cached render, empty cache (every segment rendered)", [py, "r7_cache.py", "--all", "--compare", "recap_remotion.mp4"], only_keys=True)
            _, t_c2, _ = step("CACHE-3", "Cached render again, nothing changed", [py, "r7_cache.py"], only_keys=True)
            if len(seg_ids) >= 2:
                _, t_c3, _ = step("CACHE-4", f"Cached render after changing ONE segment ({seg_ids[1]})", [py, "r7_cache.py", "--touch", seg_ids[1]], only_keys=True)
            else:
                t_c3 = 0
            _, t_c4, _ = step("CACHE-5", "Draft render (film finish off), empty cache", [py, "r7_cache.py", "--draft", "--all"], only_keys=True)
            rep.append("CACHE TIMES (minutes): normal full render %.1f | cached, empty cache %.1f | cached, nothing changed %.1f | "
                       "cached, one segment changed %.1f | draft %.1f" % (t_full / 60, t_c1 / 60, t_c2 / 60, t_c3 / 60, t_c4 / 60))
            rep.append("")
        if not quick and not a.no_sweep:
            rep.append("CONCURRENCY SWEEP (full variant, first %g s, same machine, same run)" % a.seconds)
            for c in (1, 2, 3, 4):
                step(f"SWEEP-{c}", f"{c} parallel frame(s)", [py, "r7_bench.py", "--only", "full", "--seconds", f"{a.seconds:g}", "--concurrency", str(c)], block=True)

    rep.append("")
    if verdict_top:
        i = rep.index("MACHINE")
        rep[i:i] = ["RESULT"] + ["  " + v for v in verdict_top] + [""]
    rep.append("SUMMARY")
    rep.extend("  " + x for x in summary)
    rep.append("PROBLEMS: " + ("; ".join(problems) if problems else "none"))

    text = "\n".join(rep) + "\n"
    last = os.path.join(proj, "LAST_TEST_REPORT.txt")
    os.makedirs(os.path.join(proj, "bench"), exist_ok=True)
    dated = os.path.join(proj, "bench", f"REPORT_{stamp}.txt")
    for path in (last, dated):
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
    print("\n" + "=" * 64)
    print("REPORT WRITTEN. Paste this one file to Claude:")
    print("  " + last)
    print("=" * 64)
    if os.name == "nt" and not a.no_open:
        try:
            os.startfile(last)                           # open the report so nobody has to look for it
        except Exception:
            pass
    return 0 if not problems else 1


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sys.exit(main())
