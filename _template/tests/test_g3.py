#!/usr/bin/env python3
"""G3: Freestyle presets, project start screen (brief-first vs voice-first), 9:16 portrait Freestyle layouts,
off-switches, and live HTTP API checks.
Run:  python _template/tests/test_g3.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.dirname(HERE)
ROOT = os.path.dirname(TPL)
sys.path.insert(0, ROOT)
sys.path.insert(0, TPL)

import edit_api as EA
import edit_schema as S
import edit_sources as ES
import edit_revisions as R
import freestyle_brief as FB
import freestyle_presets as FP
import studio

n = 0


def ok(cond, msg):
    global n
    n += 1
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)
    print("PASS", msg)


def run_step(proj, *args):
    return subprocess.run(
        [sys.executable, "recap.py", *args],
        cwd=proj, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )


def make_video(path, dur, color, w=1280, h=720, freq=440):
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error",
         "-f", "lavfi", "-i", f"color=c={color}:s={w}x{h}:r=24:d={dur}",
         "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={dur}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", path],
        check=True,
    )


def ffprobe_size(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0", path],
        capture_output=True, text=True, check=True,
    )
    return r.stdout.strip()


# ---- 1. Presets, start mode, aspect, off-switches (unit tests in temp dir) ----
tmp = tempfile.mkdtemp(prefix="rs_g3_")
try:
    shutil.copyfile(os.path.join(TPL, "config.json"), os.path.join(tmp, "config.json"))

    st0 = FP.settings(tmp)
    ok(st0["enabled"] is True and st0["mode"] == "brief_first" and st0["aspect"] == "16:9", "default freestyle settings")

    v0 = FP.view(tmp)
    ok(len(v0["presets"]) == 4, "4 Freestyle presets exposed (promo, tutorial, explainer, talking_head)")
    ok([p["id"] for p in v0["presets"]] == ["promo", "tutorial", "explainer", "talking_head"], "preset order matches plan")

    # Apply each preset and check config values + starter brief behavior
    r_promo = FP.apply_preset(tmp, "promo")
    ok(r_promo.get("ok") and r_promo["mode"] == "brief_first" and r_promo["brief_prefilled"] is True, "promo preset applies config + pre-fills starter brief")
    cfg = json.load(open(os.path.join(tmp, "config.json"), encoding="utf-8"))
    ok(cfg["captions"]["style"] == "oneword" and cfg["edit"]["fit"] == "fill" and cfg["edit"]["enabled"] is True, "promo sets captions=oneword, fit=fill, edit.enabled=True")
    ok("promo" in (FB.load(tmp).get("brief") or "").lower(), "promo starter brief saved in edit/brief.json")

    # Switching to explainer does NOT clobber an existing non-empty brief unless overwrite_brief=True
    r_exp = FP.apply_preset(tmp, "explainer")
    ok(r_exp.get("ok") and r_exp["brief_prefilled"] is False, "explainer preserves existing user brief by default")
    cfg = json.load(open(os.path.join(tmp, "config.json"), encoding="utf-8"))
    ok(cfg["captions"]["style"] == "karaoke" and cfg["edit"]["freestyle"]["preset"] == "explainer", "explainer updates captions=karaoke and active preset")

    r_exp_ow = FP.apply_preset(tmp, "explainer", overwrite_brief=True)
    ok(r_exp_ow.get("ok") and r_exp_ow["brief_prefilled"] is True and "explainer" in FB.load(tmp)["brief"].lower(), "overwrite_brief=True replaces starter brief")

    r_tut = FP.apply_preset(tmp, "tutorial")
    cfg = json.load(open(os.path.join(tmp, "config.json"), encoding="utf-8"))
    ok(r_tut.get("ok") and r_tut["mode"] == "voice_first" and cfg["captions"]["style"] == "clean", "tutorial sets voice_first and clean captions")

    r_th = FP.apply_preset(tmp, "talking_head")
    cfg = json.load(open(os.path.join(tmp, "config.json"), encoding="utf-8"))
    ok(r_th.get("ok") and r_th["mode"] == "voice_first" and cfg["captions"]["style"] == "pill", "talking_head sets voice_first and pill captions")

    ok("error" in FP.apply_preset(tmp, "nope"), "unknown preset refused in plain words")

    # Start mode & aspect ratio API
    r_m = EA.update(tmp, {"action": "fs_mode", "mode": "brief_first"})
    ok(r_m.get("ok") and r_m["freestyle"]["mode"] == "brief_first", "edit_api fs_mode sets brief_first")
    r_a = EA.update(tmp, {"action": "fs_aspect", "aspect": "9:16"})
    ok(r_a.get("ok") and r_a["freestyle"]["aspect"] == "9:16", "edit_api fs_aspect sets 9:16")
    ok("error" in EA.update(tmp, {"action": "fs_aspect", "aspect": "4:3"}), "invalid aspect refused")
    r_p = EA.update(tmp, {"action": "fs_preset", "preset": "tutorial"})
    ok(r_p.get("ok") and r_p["freestyle"]["preset"] == "tutorial" and r_p["freestyle"]["mode"] == "voice_first", "edit_api fs_preset works")

    # Config off-switch: edit.freestyle.enabled = false
    cfg = json.load(open(os.path.join(tmp, "config.json"), encoding="utf-8"))
    cfg["edit"]["freestyle"]["enabled"] = False
    json.dump(cfg, open(os.path.join(tmp, "config.json"), "w", encoding="utf-8"))
    ok("switched off" in (EA.update(tmp, {"action": "fs_preset", "preset": "promo"}).get("error") or ""), "off-switch refuses fs_preset")
    ok("switched off" in (EA.update(tmp, {"action": "fs_mode", "mode": "voice_first"}).get("error") or ""), "off-switch refuses fs_mode")
    ok("switched off" in (EA.update(tmp, {"action": "fs_aspect", "aspect": "16:9"}).get("error") or ""), "off-switch refuses fs_aspect")
    ok(EA.view(tmp)["freestyle"]["enabled"] is False, "edit_api view reports freestyle.enabled=False when off")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---- 2. Wiring checks (Studio, UI, JS syntax, Remotion 9:16 geometry) ----
ok("freestyle_presets.py" in studio.ENGINE_MODULES, "Studio ships freestyle_presets.py to projects")
st_src = open(os.path.join(ROOT, "studio.py"), encoding="utf-8").read()
ok('"/freestyle.js"' in st_src, "Studio serves /freestyle.js")
idx_html = open(os.path.join(ROOT, "web", "index.html"), encoding="utf-8").read()
ok('id="tabFreestyle"' in idx_html and '/freestyle.js' in idx_html, "index.html has Freestyle tab and script tag")
fs_js = open(os.path.join(ROOT, "web", "freestyle.js"), encoding="utf-8").read()
ok("fsModeBrief" in fs_js and "fsModeVoice" in fs_js and "fsAsp9" in fs_js and "fsBuild9" in fs_js, "freestyle.js has start screen, presets, and 9:16 controls")
ed_js = open(os.path.join(ROOT, "web", "edit.js"), encoding="utf-8").read()
ok("edBuild9" in ed_js, "edit.js has Build 9:16 film button")

for jsf in ("web/freestyle.js", "web/edit.js", "web/app.js", "web/preview.js"):
    r_js = subprocess.run(["node", "--check", os.path.join(ROOT, jsf)], capture_output=True, text=True)
    ok(r_js.returncode == 0, f"{jsf} parses cleanly")

# Check Remotion 9:16 geometry directly in node
geo_check = subprocess.run(
    ["node", "-e",
     "const fs=require('fs'), ts=require('./remotion/node_modules/typescript');"
     "const code=ts.transpileModule(fs.readFileSync('remotion/src/freestyle/geometry.ts','utf8'),{compilerOptions:{module:1}}).outputText;"
     "const m={exports:{}}; new Function('exports','module',code)(m.exports,m); const g=m.exports;"
     "const b=g.bubbleRect(1080,1920,'br',0.22,'circle');"
     "const sp=g.splitRects(1080,1920);"
     "const ok = b.left>=0 && b.top>=0 && b.left+b.width<=1080 && b.top+b.height<1920-300 && sp.face.top===0 && sp.screen.top===sp.face.height && sp.face.height+sp.screen.height===1920;"
     "if(!ok){console.error({b,sp}); process.exit(1);} console.log('geo9x16 ok');"],
    cwd=ROOT, capture_output=True, text=True,
)
ok(geo_check.returncode == 0 and "geo9x16 ok" in geo_check.stdout, "Remotion 9:16 Freestyle geometry (bubble above Shorts zone, stacked split)")

# ---- 3. End-to-end 9:16 Freestyle compile + 9:16 live preview (leaving 16:9 timeline.json untouched!) ----
if not (os.path.isdir(os.path.join(ROOT, "remotion", "node_modules", "remotion"))
        and shutil.which("ffmpeg") and shutil.which("ffprobe") and shutil.which("node")):
    print(f"G3: {n} checks passed (end-to-end compile skipped)")
    sys.exit(0)

proj_name = "_g3_portrait_test"
proj = os.path.join(ROOT, "Projects", proj_name)
shutil.rmtree(proj, ignore_errors=True)
shutil.copytree(TPL, proj, ignore=shutil.ignore_patterns("tests", "__pycache__"))
media_dir = tempfile.mkdtemp(prefix="rs_g3_media_")

try:
    face_mp4 = os.path.join(media_dir, "face.mp4")
    scr_mp4 = os.path.join(media_dir, "screen.mp4")
    make_video(face_mp4, 4.0, "0x335588", 1280, 720, 440)
    make_video(scr_mp4, 4.0, "0x223322", 1280, 720, 330)

    # Apply tutorial preset (enables edit.enabled=True) and set 9:16 aspect
    FP.apply_preset(proj, "tutorial")
    FP.set_aspect(proj, "9:16")

    s_face, _ = ES.register(proj, face_mp4, 24)
    s_scr, _ = ES.register(proj, scr_mp4, 24)
    EA.update(proj, {"action": "set_role", "id": s_face["id"], "roles": ["voice", "facecam"]})
    EA.update(proj, {"action": "set_role", "id": s_scr["id"], "roles": ["screen"]})

    # Add facecam to V1 and add two Freestyle layouts (screen_face + split)
    EA.update(proj, {"action": "add_item", "source": s_face["id"]})
    EA.update(proj, {"action": "add_track_item", "op": {
        "op": "layout", "layout": "screen_face", "screen": s_scr["id"],
        "at": 0.0, "dur": 2.0, "corner": "br", "shape": "circle", "bubble": 0.24,
    }})
    EA.update(proj, {"action": "add_track_item", "op": {
        "op": "layout", "layout": "split", "screen": s_scr["id"],
        "at": 2.0, "dur": 2.0,
    }})

    # Build 16:9 first -> writes timeline.json (1920x1080)
    r16 = run_step(proj, "edit")
    ok(r16.returncode == 0, "16:9 edit build succeeds: " + r16.stdout[-300:])
    tl16_path = os.path.join(proj, "timeline.json")
    tl16_before = open(tl16_path, "rb").read()
    tl16 = json.loads(tl16_before.decode("utf-8"))
    ok(tl16["width"] == 1920 and tl16["height"] == 1080, f"16:9 timeline is 1920x1080, got {tl16['width']}x{tl16['height']}")

    # Build 9:16 -> writes timeline_9x16.json (1080x1920) and leaves 16:9 timeline.json byte-identical!
    r9 = run_step(proj, "edit", "--portrait")
    ok(r9.returncode == 0, "9:16 edit build succeeds: " + r9.stdout[-400:])
    ok(open(tl16_path, "rb").read() == tl16_before, "16:9 timeline.json stays byte-identical after 9:16 build")
    tl9_path = os.path.join(proj, "timeline_9x16.json")
    ok(os.path.isfile(tl9_path), "timeline_9x16.json written")
    tl9 = json.load(open(tl9_path, encoding="utf-8"))
    ok(tl9["width"] == 1080 and tl9["height"] == 1920, f"9:16 timeline is 1080x1920, got {tl9['width']}x{tl9['height']}")
    fs_segs = [s for s in tl9["segments"] if s.get("freestyle")]
    ok(len(fs_segs) == 2, f"both Freestyle layout pieces carried into 9:16 timeline ({len(fs_segs)})")
    ok({s["freestyle"]["layout"] for s in fs_segs} == {"screen_face", "split"}, "9:16 timeline carries screen_face and split specs")
    scr_clip = os.path.join(proj, "remotion_public_9x16", *fs_segs[0]["freestyle"]["screen"].split("/"))
    ok(os.path.isfile(scr_clip) and ffprobe_size(scr_clip) == "1080x1920", f"9:16 screen clip staged at 1080x1920 ({ffprobe_size(scr_clip) if os.path.isfile(scr_clip) else 'missing'})")
    ok(EA.view(proj)["freestyle"]["has_9x16"] is True, "edit_api freestyle view detects timeline_9x16.json")

    # Live preview with aspect=9:16 automatically previews at 1080x1920
    rpv = run_step(proj, "preview_tl")
    ok(rpv.returncode == 0, "preview_tl for 9:16 Freestyle edit succeeds: " + rpv.stdout[-400:])
    tl_pv = json.load(open(os.path.join(proj, "timeline_preview.json"), encoding="utf-8"))
    ok(tl_pv["width"] == 1080 and tl_pv["height"] == 1920, f"preview_tl respects Freestyle 9:16 aspect ({tl_pv['width']}x{tl_pv['height']})")

    # Live HTTP API check for Freestyle endpoints
    import threading
    import urllib.request
    from http.server import ThreadingHTTPServer

    srv = ThreadingHTTPServer(("127.0.0.1", 0), studio.Handler)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/freestyle.js", timeout=5) as resp:
            ok(resp.status == 200 and "freestyleMount" in resp.read().decode("utf-8"), "HTTP GET /freestyle.js returns 200")
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/projects/{proj_name}/edit",
            data=json.dumps({"action": "fs_preset", "preset": "promo"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            j = json.loads(resp.read().decode("utf-8"))
            ok(j.get("ok") and j["freestyle"]["preset"] == "promo", "HTTP POST /edit fs_preset works end-to-end")
    finally:
        srv.shutdown()
        srv.server_close()

finally:
    shutil.rmtree(proj, ignore_errors=True)
    shutil.rmtree(media_dir, ignore_errors=True)

print(f"G3: {n} checks passed")
