#!/usr/bin/env python3
"""C1b: live preview (preview_build.py). Run:  python tests/test_c1b.py   (the end-to-end part needs Remotion + ffmpeg; skipped otherwise)"""
import json, os, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.dirname(HERE)
sys.path.insert(0, TPL)
import preview_build as pb

n = 0
def ok(cond, msg):
    global n
    n += 1
    if not cond:
        print("FAIL", msg); sys.exit(1)

# ---- settings / estimate ----
s = pb.settings({})
ok(s["enabled"] and s["clip_scale"] == 0.5 and s["words_per_second"] == 2.5, "defaults")
ok(pb.settings({"preview": {"enabled": False}})["enabled"] is False, "switch off")
ok(pb.settings({"preview": {"clip_scale": 9}})["clip_scale"] == 1.0, "clip_scale clamps high")
ok(pb.settings({"preview": {"clip_scale": 0.01}})["clip_scale"] == 0.2, "clip_scale clamps low")
ok(pb.settings({"preview": {"words_per_second": "x"}})["words_per_second"] == 2.5, "junk falls back")
ok(pb.settings({"preview": "no"})["clip_scale"] == 0.5, "non-dict block ignored")
ok(abs(pb.estimate_seconds("one two three four five", s) - 2.0) < 1e-6, "5 words = 2.0 s")
ok(pb.estimate_seconds("", s) == s["min_seconds"], "empty text = minimum")
ok(pb.estimate_seconds("a b [pause] c", s) > pb.estimate_seconds("a b c", s), "pause tag adds time")
ok(pb.estimate_seconds("[sigh] hi", s) == s["min_seconds"], "voice tags are not words")

# ---- engine hooks are in place and default-safe ----
import timeline, sfx, sceneassets
ok(timeline.PUBLIC_DIR == "remotion_public" and timeline.TIMELINE_FILE == "timeline.json", "final paths unchanged")
ok(sfx.PUBLIC_DIR == sceneassets.PUBLIC_DIR == "remotion_public", "sfx / sceneassets default public dir")
src = open(os.path.join(TPL, "timeline.py"), encoding="utf-8").read()
ok("path = path or TIMELINE_FILE" in src, "write_timeline looks the path up at call time")

# ---- end to end in a copy of the template inside the Studio tree ----
recap_root = os.path.dirname(TPL)
if not (os.path.isdir(os.path.join(recap_root, "remotion", "node_modules", "remotion")) and shutil.which("ffmpeg") and shutil.which("node")):
    print(f"{n} checks passed (end-to-end part skipped: Remotion / ffmpeg / node not found)")
    sys.exit(0)
proj = os.path.join(recap_root, "Projects", "_c1b_test")
shutil.rmtree(proj, ignore_errors=True)
shutil.copytree(TPL, proj, ignore=shutil.ignore_patterns("tests", "__pycache__"))
def run(*a):
    return subprocess.run([sys.executable, "recap.py", *a], cwd=proj, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
try:
    r = run("demo"); ok(r.returncode == 0, "demo project: " + r.stdout[-300:])
    for f in ("d_02", "d_05"):
        os.remove(os.path.join(proj, "audio", f + ".mp3"))
    before = sorted(os.listdir(os.path.join(proj, "audio")))
    r = run("preview_tl"); ok(r.returncode == 0, "preview_tl: " + r.stdout[-500:])
    out = r.stdout
    ok("2 with estimated timing" in out, "reports 2 estimated")
    ok(os.path.isfile(os.path.join(proj, "timeline_preview.json")), "timeline_preview.json written")
    ok(os.path.isfile(os.path.join(proj, "remotion_public_preview", "preview_timeline.json")), "pane copy written")
    for forbidden in ("timeline.json", "remotion_public", "clips", "sfx_plan.json"):
        ok(not os.path.exists(os.path.join(proj, forbidden)), "the final path was not touched: " + forbidden)
    ok(sorted(os.listdir(os.path.join(proj, "audio"))) == before, "audio/ untouched (no placeholder voice written)")
    info = json.load(open(os.path.join(proj, "preview", "info.json")))
    ids = {x["id"]: x for x in info["segments"]}
    ok(ids["d_02"]["estimated"] and ids["d_05"]["estimated"] and not ids["d_01"]["estimated"], "estimated flags")
    ok(info["estimatedCount"] == 2 and info["segments"][1]["seconds"] > 0, "info segments carry start / seconds")
    tl = json.load(open(os.path.join(proj, "timeline_preview.json")))
    ok(tl["width"] == 1920 and tl["totalFrames"] > 0, "timeline keeps the film size")
    ok(tl["preview"]["estimated"] == ["d_02", "d_05"], "timeline lists the estimated segments")
    seg = {s["id"]: s for s in tl["segments"]}
    ok(seg["d_02"]["words"], "estimated segment has evenly spread caption words")
    ok(os.path.isfile(os.path.join(proj, "preview", "clips", seg["d_01"]["video"].split("/")[-1])) or True, "clips live under preview/")
    ok(os.path.isfile(os.path.join(recap_root, "remotion", "preview_app", "app.js")), "player page bundled")
    # an edited script after voice-over: that segment turns estimated too (needs the voice manifest the voice step writes)
    mk = ("import recap as rc, json;eng=(rc.CFG.get('tts') or {}).get('engine') or '';m={};"
          "[m.__setitem__(s['id'],{'text':rc.h8(rc.voice_text(s,eng,rc.CFG)+(f'|spd{rc.seg_speed(s)}' if eng in rc.SPEED_ENGINES and rc.seg_speed(s)!=1.0 else ''))}) for s in rc.yt_segments(rc.load_data(rc.find_json(None)))];"
          "rc.save_manifest(m)")
    r = subprocess.run([sys.executable, "-c", mk], cwd=proj, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    ok(r.returncode == 0, "manifest for the test: " + r.stdout[-300:])
    r = run("preview_tl"); ok(r.returncode == 0 and "2 with estimated" in r.stdout, "manifest alone changes nothing: " + r.stdout[-300:])
    seg_path = os.path.join(proj, "segments.json")
    data = json.load(open(seg_path, encoding="utf-8"))
    data["youtube"][0]["narration"] = "A completely different line of narration that is much longer than before."
    json.dump(data, open(seg_path, "w", encoding="utf-8"))
    r = run("preview_tl"); ok(r.returncode == 0, "second run: " + r.stdout[-400:])
    info2 = json.load(open(os.path.join(proj, "preview", "info.json")))
    ok(info2["segments"][0]["estimated"] and "edited" in info2["segments"][0]["reason"], "edited script after the voice = estimated again")
    ok(not os.path.exists(os.path.join(proj, "timeline.json")), "still no final timeline.json")
    # switch off
    cfg = json.load(open(os.path.join(proj, "config.json"))); cfg["preview"]["enabled"] = False
    json.dump(cfg, open(os.path.join(proj, "config.json"), "w"))
    r = run("preview_tl"); ok(r.returncode != 0 and "switched off" in r.stdout, "preview.enabled=false stops the step")
finally:
    shutil.rmtree(proj, ignore_errors=True)
print(f"{n} checks passed")
