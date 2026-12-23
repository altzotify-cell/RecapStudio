#!/usr/bin/env python3
"""Fix-1: re-recorded longer narration cut-off bug (comic + footage paths, stale/cutoff detection, Voice tab warning, off-switches).
Run:  python _template/tests/test_fix1.py
"""
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.dirname(HERE)
ROOT = os.path.dirname(TPL)
sys.path.insert(0, ROOT)
sys.path.insert(0, TPL)

import studio

n = 0


def ok(cond, msg):
    global n
    n += 1
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)


def ffprobe_dur(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        capture_output=True, text=True, check=True,
    )
    return float(r.stdout.strip())


def make_tone_mp3(path, dur, freq=440):
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
         "-i", f"sine=frequency={freq}:duration={dur}",
         "-c:a", "libmp3lame", "-b:a", "64k", path],
        check=True,
    )


def make_padded_mp3(path, lead_sil, tone_dur, trail_sil):
    """MP3 with leading/trailing silence so fit_audio trims it shorter than raw mp3 duration."""
    filt = (f"anullsrc=r=44100:cl=mono:d={lead_sil}[s1];"
            f"sine=frequency=440:sample_rate=44100:duration={tone_dur}[t];"
            f"anullsrc=r=44100:cl=mono:d={trail_sil}[s2];"
            f"[s1][t][s2]concat=n=3:v=0:a=1[out]")
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-filter_complex", filt,
         "-map", "[out]", "-c:a", "libmp3lame", "-b:a", "64k", path],
        check=True,
    )


def run_step(proj, *args):
    return subprocess.run(
        [sys.executable, "recap.py", *args],
        cwd=proj, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )


# ---- 1. Static checks on config defaults and UI hooks ----
cfg_tpl = json.load(open(os.path.join(TPL, "config.json"), encoding="utf-8"))
ok(cfg_tpl["preview"].get("auto_retry") is True, "config.json default preview.auto_retry is True")
ok(cfg_tpl["preview"].get("stale_warnings") is True, "config.json default preview.stale_warnings is True")

pv_js = open(os.path.join(ROOT, "web", "preview.js"), encoding="utf-8").read()
ok("scheduleIdleRetry" in pv_js and "autoRetryTimer" in pv_js, "preview.js has idle auto-retry")
ok("pvUpdateNow" in pv_js and "pvStaleBar" in pv_js, "preview.js wires Out-of-date Update now button")
ok("cutoff" in pv_js, "preview.js renders cut-off segment markers")

app_js = open(os.path.join(ROOT, "web", "app.js"), encoding="utf-8").read()
ok("voiceTimelineStale" in app_js and "voiceUpdateFilmBtn" in app_js, "app.js renders Voice tab film-out-of-date warning")

idx_html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
ok('id="pvStaleBar"' in idx_html and 'id="pvUpdateNow"' in idx_html, "index.html has #pvStaleBar and #pvUpdateNow")

# ---- 2. End-to-end comic recap reproduction & fix verification ----
if not (os.path.isdir(os.path.join(ROOT, "remotion", "node_modules", "remotion"))
        and shutil.which("ffmpeg") and shutil.which("ffprobe") and shutil.which("node")):
    print(f"{n} checks passed (end-to-end part skipped: Remotion / ffmpeg / ffprobe / node not found)")
    sys.exit(0)

from PIL import Image, ImageDraw

proj_name = "_fix1_comic_test"
proj = os.path.join(ROOT, "Projects", proj_name)
shutil.rmtree(proj, ignore_errors=True)
shutil.copytree(TPL, proj, ignore=shutil.ignore_patterns("tests", "__pycache__"))

try:
    os.makedirs(os.path.join(proj, "pages"), exist_ok=True)
    os.makedirs(os.path.join(proj, "audio"), exist_ok=True)

    # Create a real 2-panel comic page
    im = Image.new("RGB", (800, 1200), (242, 236, 224))
    draw = ImageDraw.Draw(im)
    draw.rectangle([40, 60, 760, 540], fill=(70, 110, 190), outline=(10, 10, 10), width=6)
    draw.rectangle([40, 600, 760, 1140], fill=(190, 85, 75), outline=(10, 10, 10), width=6)
    im.save(os.path.join(proj, "pages", "p001.png"))
    with open(os.path.join(proj, "pages", "panels.json"), "w", encoding="utf-8") as f:
        json.dump({
            "reading": "ltr",
            "pages": [{
                "page": 1, "file": "pages/p001.png", "w": 800, "h": 1200,
                "panels": [[0.05, 0.05, 0.95, 0.45], [0.05, 0.50, 0.95, 0.95]],
            }],
        }, f)
    with open(os.path.join(proj, "project.json"), "w", encoding="utf-8") as f:
        json.dump({"module": "comic_recap", "reading": "ltr", "topic": "Fix-1 Comic", "platform": "youtube"}, f)
    with open(os.path.join(proj, "segments.json"), "w", encoding="utf-8") as f:
        json.dump({
            "youtube": [
                {"id": "c_01", "narration": "Short opening line.", "page": 1, "panel": 1},
                {"id": "c_02", "narration": "Second panel line.", "page": 1, "panel": 2},
            ],
            "tiktok": {},
        }, f)

    # Initial audio: c_01 is 1.5s, c_02 has 0.5s leading+trailing silence around 1.5s tone (tests no false cutoff)
    make_tone_mp3(os.path.join(proj, "audio", "c_01.mp3"), 1.5)
    make_padded_mp3(os.path.join(proj, "audio", "c_02.mp3"), 0.5, 1.5, 0.5)

    r = run_step(proj, "preview_tl")
    ok(r.returncode == 0, "initial comic preview_tl: " + r.stdout[-400:])
    r = run_step(proj, "timeline")
    ok(r.returncode == 0, "initial comic timeline: " + r.stdout[-400:])

    tl_pv_1 = json.load(open(os.path.join(proj, "timeline_preview.json"), encoding="utf-8"))
    f1 = {s["id"]: s["durationFrames"] for s in tl_pv_1["segments"]}
    ok(30 <= f1["c_01"] <= 42, f"initial c_01 frames ~36 at 24fps, got {f1['c_01']}")

    st1 = studio.preview_status(proj_name)
    ok(st1["built"] is True and st1["stale"] is False, f"initial preview_status fresh: {st1}")
    ok(st1["cutoff"] == [], f"no false cutoff on up-to-date padded audio: {st1['cutoff']}")
    ok(st1["busy"] is False, "busy is False when idle")

    det1 = studio.project_detail(proj_name)
    ok(det1["timeline_stale"] is False and det1["timeline_stale_ids"] == [], "initial timeline.json not stale")

    # ---- Re-record c_01 with MUCH longer narration (4.5s) immediately (no sleep!) ----
    make_tone_mp3(os.path.join(proj, "audio", "c_01.mp3"), 4.5, freq=520)

    st2 = studio.preview_status(proj_name)
    ok(st2["stale"] is True, "immediately detects stale after re-record (no 1s blind spot)")
    ok(len(st2["cutoff"]) == 1 and st2["cutoff"][0]["id"] == "c_01", f"cutoff flags c_01: {st2['cutoff']}")
    ok(st2["cutoff"][0]["audio_sec"] >= 4.2 and st2["cutoff"][0]["segment_sec"] <= 1.8, f"cutoff durations accurate: {st2['cutoff']}")

    det2 = studio.project_detail(proj_name)
    ok(det2["timeline_stale"] is True and det2["timeline_stale_ids"] == ["c_01"], f"Voice tab detects timeline.json stale for c_01: {det2['timeline_stale_ids']}")

    # Simulate concurrent job running -> busy=True
    with studio.ACTIVE_LOCK:
        studio.ACTIVE[proj_name] = "fakejob123"
    try:
        st_busy = studio.preview_status(proj_name)
        ok(st_busy["busy"] is True, "preview_status reports busy=True while another job runs")
    finally:
        with studio.ACTIVE_LOCK:
            studio.ACTIVE.pop(proj_name, None)
    ok(studio.preview_status(proj_name)["busy"] is False, "busy returns to False when job ends")

    # ---- Rebuild preview_tl: comic clip & timeline_preview.json follow the new 4.5s length ----
    r = run_step(proj, "preview_tl")
    ok(r.returncode == 0, "rebuilt comic preview_tl: " + r.stdout[-400:])
    tl_pv_2 = json.load(open(os.path.join(proj, "timeline_preview.json"), encoding="utf-8"))
    f2 = {s["id"]: s["durationFrames"] for s in tl_pv_2["segments"]}
    ok(f2["c_01"] >= 104 and f2["c_01"] > f1["c_01"] + 60, f"rebuilt preview c_01 frames grew to ~108, got {f2['c_01']}")
    pv_clip = os.path.join(proj, "preview", "clips", "c_01.mp4")
    ok(abs(ffprobe_dur(pv_clip) - f2["c_01"] / tl_pv_2["fps"]) <= 0.1, "comic preview clip duration matches new frame count")

    st3 = studio.preview_status(proj_name)
    ok(st3["stale"] is False and st3["cutoff"] == [], f"stale and cutoff cleared after preview_tl: {st3}")

    # timeline.json is still old until Update film runs
    det3 = studio.project_detail(proj_name)
    ok(det3["timeline_stale"] is True, "timeline.json remains stale until Update film runs")

    # ---- Render path (timeline): comic clip & timeline.json also get the new 4.5s length ----
    r = run_step(proj, "timeline")
    ok(r.returncode == 0, "rebuilt comic timeline: " + r.stdout[-400:])
    tl_fin = json.load(open(os.path.join(proj, "timeline.json"), encoding="utf-8"))
    f_fin = {s["id"]: s["durationFrames"] for s in tl_fin["segments"]}
    ok(f_fin["c_01"] == f2["c_01"], f"render timeline.json matches preview frame count ({f_fin['c_01']} vs {f2['c_01']})")
    fin_clip = os.path.join(proj, "clips", "c_01.mp4")
    ok(abs(ffprobe_dur(fin_clip) - f_fin["c_01"] / tl_fin["fps"]) <= 0.1, "final comic clip duration matches new frame count")

    det4 = studio.project_detail(proj_name)
    ok(det4["timeline_stale"] is False and det4["timeline_stale_ids"] == [], "timeline_stale cleared after Update film")

    # ---- Config off-switches ----
    cfg_p = os.path.join(proj, "config.json")
    cfg = json.load(open(cfg_p, encoding="utf-8"))
    cfg["preview"]["auto_retry"] = False
    cfg["preview"]["stale_warnings"] = False
    with open(cfg_p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    st_off = studio.preview_status(proj_name)
    ok(st_off["auto_retry"] is False and st_off["stale_warnings"] is False, "config off-switches respected in preview_status")

    # ---- 3. Live HTTP API checks (preview status, project detail, busy refusal -> idle retry) ----
    import threading
    import urllib.request
    import urllib.error
    from http.server import ThreadingHTTPServer

    cfg["preview"]["auto_retry"] = True
    cfg["preview"]["stale_warnings"] = True
    with open(cfg_p, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    # Make c_01 even longer (5.2s) so preview + timeline are stale again
    make_tone_mp3(os.path.join(proj, "audio", "c_01.mp3"), 5.2, freq=580)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), studio.Handler)
    port = srv.server_address[1]
    t_srv = threading.Thread(target=srv.serve_forever, daemon=True)
    t_srv.start()
    try:
        def http_json(path, body=None):
            url = f"http://127.0.0.1:{port}{path}"
            data = json.dumps(body).encode("utf-8") if body is not None else None
            req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status, json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read().decode("utf-8"))

        code, pv_api = http_json(f"/api/projects/{proj_name}/preview")
        ok(code == 200 and pv_api["stale"] is True and pv_api["busy"] is False, f"HTTP /preview stale: {pv_api}")
        ok(len(pv_api["cutoff"]) == 1 and pv_api["cutoff"][0]["id"] == "c_01", f"HTTP /preview cutoff: {pv_api['cutoff']}")

        code, det_api = http_json(f"/api/projects/{proj_name}")
        ok(code == 200 and det_api["timeline_stale"] is True and det_api["timeline_stale_ids"] == ["c_01"],
           f"HTTP project detail timeline_stale: {det_api.get('timeline_stale_ids')}")

        # While another job is active, POST /run preview_tl is refused with job id and /preview reports busy=True
        with studio.ACTIVE_LOCK:
            studio.ACTIVE[proj_name] = "busyjob999"
        try:
            code_b, pv_busy = http_json(f"/api/projects/{proj_name}/preview")
            ok(code_b == 200 and pv_busy["busy"] is True, "HTTP /preview reports busy=True during active job")
            code_r, run_ref = http_json(f"/api/projects/{proj_name}/run", {"step": "preview_tl", "flags": {}})
            ok(run_ref.get("error") and run_ref.get("job") == "busyjob999", f"HTTP /run refuses with job id when busy: {run_ref}")
        finally:
            with studio.ACTIVE_LOCK:
                studio.ACTIVE.pop(proj_name, None)

        # Once idle, /preview reports busy=False and POST /run preview_tl succeeds and updates timeline_preview.json
        code_i, pv_idle = http_json(f"/api/projects/{proj_name}/preview")
        ok(code_i == 200 and pv_idle["busy"] is False and pv_idle["stale"] is True, "HTTP /preview idle & still stale")
        code_ok, run_ok = http_json(f"/api/projects/{proj_name}/run", {"step": "preview_tl", "flags": {}})
        ok(code_ok == 200 and run_ok.get("job"), f"HTTP /run preview_tl starts when idle: {run_ok}")
        jid = run_ok["job"]
        import time as _t
        for _ in range(120):
            _, jb = http_json(f"/api/jobs/{jid}?since=0")
            if jb.get("status") != "running":
                break
            _t.sleep(0.5)
        ok(jb.get("status") == "done", f"preview_tl job finished cleanly: {jb.get('status')}")
        tl_pv_3 = json.load(open(os.path.join(proj, "timeline_preview.json"), encoding="utf-8"))
        f3 = {s["id"]: s["durationFrames"] for s in tl_pv_3["segments"]}
        ok(f3["c_01"] >= 120 and f3["c_01"] > f2["c_01"], f"HTTP retry updated c_01 frames to ~125, got {f3['c_01']}")
        _, pv_done = http_json(f"/api/projects/{proj_name}/preview")
        ok(pv_done["stale"] is False and pv_done["cutoff"] == [], "HTTP /preview fresh and cutoff cleared after job")
    finally:
        srv.shutdown()
        srv.server_close()

finally:
    shutil.rmtree(proj, ignore_errors=True)

print(f"{n} checks passed")
