"""R7 plate-cache checks: python tests/test_r7_cache.py   (needs ffmpeg; a fake Remotion draws real, tiny mp4 files)"""
import io, contextlib, json, os, shutil, stat, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "..")
sys.path.insert(0, TPL)
n_ok = 0
def check(name, cond):
    global n_ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    n_ok += 1

if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
    print("SKIP: ffmpeg / ffprobe not found")
    sys.exit(0)
import r7_cache as C

W = tempfile.mkdtemp()
studio = os.path.join(W, "Studio"); proj = os.path.join(studio, "Projects", "p"); rem = os.path.join(studio, "remotion")
for d in (proj, os.path.join(rem, "src"), os.path.join(rem, "kit"), os.path.join(proj, "remotion_public", "clips"), os.path.join(proj, "scenes")):
    os.makedirs(d)
open(os.path.join(studio, "studio.py"), "w").write("")
open(os.path.join(rem, "package.json"), "w").write("{}")
open(os.path.join(rem, "src", "MovieRecap.tsx"), "w").write("// v1")
open(os.path.join(rem, "kit", "theme.ts"), "w").write("// v1")
os.makedirs(os.path.join(rem, "src", "generated")); open(os.path.join(rem, "src", "generated", "registry.ts"), "w").write("// generated")
json.dump({"sfx": {"enabled": False}}, open(os.path.join(proj, "config.json"), "w"))

FRAMES = [12, 18, 10, 20]
segs, start = [], 0
for i, n in enumerate(FRAMES):
    sid = f"d_0{i+1}"
    open(os.path.join(proj, "remotion_public", "clips", sid + ".mp4"), "wb").write(os.urandom(3000) + bytes([i]))
    segs.append({"id": sid, "kind": "video", "startFrame": start, "durationFrames": n, "video": f"clips/{sid}.mp4",
                 "audio": f"voice/{sid}.wav", "origAudio": None, "text": f"text {i}", "words": [], "captions": None, "theme": None,
                 "transition": "cut", "transitionFrames": 4, "scene": {"type": "footage"}, "sfx": []})
    start += n
TL = {"schema": 4, "fps": 24, "width": 160, "height": 90, "totalFrames": start, "theme": {}, "music": None, "sfx": [],
      "style": {"captions": {"enabled": True, "style": "karaoke"}}, "finish": {"grade": {"saturate": 1.1}, "vignette": 0.25},
      "segments": segs}
TOTAL = start
tlp = os.path.join(proj, "timeline.json")
def write_tl(t): json.dump(t, open(tlp, "w"))
write_tl(TL)
tl_bytes = open(tlp, "rb").read()

# ---- fake Remotion: draws a deterministic picture per FRAME NUMBER, so a plate range and a full render agree
log = os.path.join(W, "calls.log")
py = os.path.join(W, "fake_render.py")
open(py, "w").write(r'''
import json, os, subprocess, sys
a = sys.argv[1:]
out = a[4]
frames = next((x.split("=", 1)[1] for x in a if x.startswith("--frames=")), None)
codec = next((x.split("=", 1)[1] for x in a if x.startswith("--codec=")), "h264")
props = json.load(open(next(x.split("=", 1)[1] for x in a if x.startswith("--props="))))
fps, w, h = props["fps"], props["width"], props["height"]
log = open(os.environ["FAKE_LOG"], "a")
if codec == "aac":
    log.write("audio\n")
    sec = props["totalFrames"] / fps
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency=440:duration={sec}", "-c:a", "aac", "-f", "adts", out], check=True)
    sys.exit(0)
s, e = (map(int, frames.split("-")) if frames else (0, props["totalFrames"] - 1))
log.write(("full" if not frames else f"plate {s}-{e}") + ("" if "--muted" in a or not frames else " NOT-MUTED") + "\n")
if os.environ.get("FAKE_FAIL_FRAME") == str(s):
    print("boom"); sys.exit(1)
if os.environ.get("FAKE_NOFILE") == str(s):
    sys.exit(0)
if os.environ.get("FAKE_SHORT") == str(s):
    e -= 1
fin = 40 if props.get("finish") else 0
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i",
    f"color=c=black:s={w}x{h}:r={fps},geq=r='mod((N+{s})*9+{fin},256)':g='mod((N+{s})*5,256)':b=100",
    "-frames:v", str(e - s + 1), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "12", out], check=True)
''')
fake = os.path.join(W, "fakenpx")
if os.name == "nt":                                     # Windows cannot run a /bin/sh script: use a .cmd wrapper
    fake += ".cmd"
    open(fake, "w").write(f'@"{sys.executable}" "{py}" %*\r\n')
else:
    open(fake, "w").write(f'#!/bin/sh\nexec "{sys.executable}" "{py}" "$@"\n')
    os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
os.environ["R7_NPX"] = fake; os.environ["FAKE_LOG"] = log
def calls(): return open(log).read().split("\n")[:-1] if os.path.exists(log) else []
def plates(text): return sum(1 for ln in text.splitlines() if " frames   RENDER" in ln)
def run(*args):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc = C.main(["--root", proj, *args])
    return rc, buf.getvalue()

# ---- fingerprints (pure)
pub = os.path.join(proj, "remotion_public")
f1 = C.fingerprints(TL, proj, pub, "E")
import copy
t2 = copy.deepcopy(TL); t2["segments"][1]["startFrame"] += 100; t2["segments"][1]["audio"] = "voice/other.wav"; t2["segments"][1]["sfx"] = ["x"]
f2 = C.fingerprints(t2, proj, pub, "E")
check("the key ignores start position, audio files and sound cues", [x["key"] for x in f1] == [x["key"] for x in f2])
t3 = copy.deepcopy(TL); t3["segments"][2]["transition"] = "whip"
f3 = C.fingerprints(t3, proj, pub, "E")
check("a segment's transition changes ITS key and the PREVIOUS segment's key (exit effect), nobody else's",
      [a["key"] != b["key"] for a, b in zip(f1, f3)] == [False, True, True, False])
t4 = copy.deepcopy(TL); t4["finish"] = None
check("changing the finish changes every key", all(a["key"] != b["key"] for a, b in zip(f1, C.fingerprints(t4, proj, pub, "E"))))
check("a different engine hash changes every key", all(a["key"] != b["key"] for a, b in zip(f1, C.fingerprints(TL, proj, pub, "E2"))))
open(os.path.join(proj, "remotion_public", "clips", "d_03.mp4"), "ab").write(b"more")
f5 = C.fingerprints(TL, proj, pub, "E")
check("a changed clip changes only its segment's key", [a["key"] != b["key"] for a, b in zip(f1, f5)] == [False, False, True, False])
_idx = {"segments": {x["id"]: {"key": x["key"], "parts": x["parts"]} for x in f1}}
_cd = os.path.join(W, "cd"); os.makedirs(_cd, exist_ok=True)
for x in f1: open(os.path.join(_cd, f"{C._safe(x['id'])}_{x['key']}.mp4"), "wb").write(b"x")
_pl = C.plan(f5, _idx, _cd)
check("... and the plan's reason names the clip", [p[1] for p in _pl] == ["cached", "cached", "stale", "cached"] and _pl[2][2] == "changed: clip")
os.remove(os.path.join(_cd, f"d_01_{f1[0]['key']}.mp4"))
check("a missing saved clip makes that segment stale", C.plan(f1, _idx, _cd)[0][2] == "saved clip is missing")
# restore the clip for the rest of the run
open(os.path.join(proj, "remotion_public", "clips", "d_03.mp4"), "wb").write(os.urandom(3000) + bytes([2]))
f1 = C.fingerprints(TL, proj, pub, "E")                      # the clip content changed (random), so re-take the baseline
check("sample_hash of a missing file is empty", C.sample_hash(os.path.join(W, "nope")) == "")

# ---- the audio key (pure): exactly what MovieRecap.tsx feeds to <Audio>
os.makedirs(os.path.join(pub, "voice"), exist_ok=True); os.makedirs(os.path.join(pub, "sfx"), exist_ok=True)
for i in range(4): open(os.path.join(pub, "voice", f"d_0{i+1}.wav"), "wb").write(os.urandom(2000))
open(os.path.join(pub, "sfx", "hit.wav"), "wb").write(os.urandom(2000)); open(os.path.join(pub, "music.mp3"), "wb").write(os.urandom(4000))
TLA = copy.deepcopy(TL)
TLA["sfx"] = [{"id": "c1", "file": "sfx/hit.wav", "startFrame": 5, "durationFrames": 10, "volume": 0.5, "fadeOutFrames": 0}]
TLA["music"] = {"file": "music.mp3", "envelope": [[0, 1.0], [30, 0.3]]}
write_tl(TLA); tl_bytes = open(tlp, "rb").read()
a0 = C.audio_fingerprint(TLA, pub, "E")["key"]
def akey(mut, eng="E"):
    t = copy.deepcopy(TLA); mut(t); return C.audio_fingerprint(t, pub, eng)["key"]
def _cap(t): t["segments"][1]["captions"] = "bold"; t["segments"][1]["scene"] = {"type": "generated"}; t["finish"] = None; t["style"] = {"x": 1}
check("the audio key ignores captions, scene, finish and style (picture-only changes)", akey(_cap) == a0)
def _vol(t): t["sfx"][0]["volume"] = 0.49
check("a sound cue's volume changes the audio key", akey(_vol) != a0)
def _env(t): t["music"]["envelope"][1][1] = 0.2
check("the music envelope changes the audio key", akey(_env) != a0)
def _start(t): t["segments"][2]["startFrame"] += 1
check("a segment's position changes the audio key", akey(_start) != a0)
def _len(t): t["segments"][3]["durationFrames"] += 1; t["totalFrames"] += 1
check("a segment's length (and the film's length) changes the audio key", akey(_len) != a0)
def _wav(t): t["segments"][0]["audio"] = "voice/d_02.wav"
check("pointing a segment at another voice file changes the audio key", akey(_wav) != a0)
check("a different engine hash changes the audio key", akey(lambda t: None, "E2") != a0)
_v = os.path.join(pub, "voice", "d_04.wav"); _old = open(_v, "rb").read()
open(_v, "wb").write(_old[:-1] + bytes([_old[-1] ^ 1]))                 # same size, one byte different, at the very end
check("a voice file re-recorded under the same name (same size) changes the audio key", C.audio_fingerprint(TLA, pub, "E")["key"] != a0)
open(_v, "wb").write(_old)
check("... and restoring it gives the old key back", C.audio_fingerprint(TLA, pub, "E")["key"] == a0)
_afp = C.audio_fingerprint(TLA, pub, "E")
check("plan_audio: never rendered / --all / unchanged / changed / file gone",
      [C.plan_audio(_afp, {}, _cd)[1], C.plan_audio(_afp, {"audio": {"key": _afp["key"], "parts": _afp["parts"]}}, _cd, True)[1]] == ["new (never rendered)", "--all"]
      and C.plan_audio(_afp, {"audio": {"key": "zzz", "parts": dict(_afp["parts"], files="q")}}, _cd)[1] == "changed: files"
      and C.plan_audio(_afp, {"audio": {"key": _afp["key"], "parts": _afp["parts"]}}, _cd)[1] == "saved audio is missing")
open(C.audio_path(_cd, _afp), "wb").write(b"x")
check("plan_audio: key matches and the file is there -> cached", C.plan_audio(_afp, {"audio": {"key": _afp["key"], "parts": _afp["parts"]}}, _cd)[0] == "cached")

# ---- plan only
rc, out = run("--plan")
check("--plan: exit 0, all four plates and the audio are new, nothing rendered, no cache files", rc == 0 and plates(out) == 4 and "audio" in out and out.count("new (never rendered)") == 5 and not calls() and not os.path.exists(os.path.join(proj, "plate_cache")))

# ---- first real run
rc, out = run()
check("first run: exit 0", rc == 0)
check("first run: four plates (muted, right ranges) and one audio render", calls() == ["plate 0-11", "plate 12-29", "plate 30-39", "plate 40-59", "audio"])
outp = os.path.join(proj, "recap_remotion_cached.mp4")
check("first run: the output has exactly the timeline's frame count", C.video_frames(outp) == TOTAL)
check("first run: parity check passed and a result block was printed", "PARITY CHECK PASSED" in out and "PLATE CACHE RESULT: 0 reused, 4 rendered" in out)
check("first run: timeline.json is byte-identical", open(tlp, "rb").read() == tl_bytes)
check("first run: the output has an audio track", subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=codec_name", "-of", "csv=p=0", outp], capture_output=True, text=True).stdout.strip() == "aac")

# ---- same again: only audio
rc, out = run()
check("second run: NOTHING is rendered, plates and audio both reused", rc == 0 and calls()[5:] == [] and "4 reused, 0 rendered" in out and "audio reused" in out)
check("... and the film is still complete", C.video_frames(outp) == TOTAL and "PARITY CHECK PASSED" in out)

# ---- change one segment
rc, out = run("--touch", "d_02")
check("change one segment (picture only): only that plate is rendered, the audio is reused", calls()[5:] == ["plate 12-29"] and "3 reused, 1 rendered" in out and "audio reused" in out)
check("... and the timeline file on disk is still untouched", open(tlp, "rb").read() == tl_bytes)
rc, out = run("--plan")
check("after a --touch run the untouched timeline plans d_02 again (it is a new picture)", "d_02" in out and plates(out) == 1 and "changed: segment" in out)

# ---- change only the audio
run()                                                           # back to the real picture of d_02 (the audio is reused)
n0 = len(calls())
rc, out = run("--touch-audio")
check("change only the audio: no plate is rendered, the audio is", rc == 0 and calls()[n0:] == ["audio"] and "4 reused, 0 rendered" in out)
rc, out = run("--plan")
check("... and the real timeline plans the audio again (changed: timeline), no plates", plates(out) == 0 and "changed: timeline" in out)
n0 = len(calls()); run()
check("... and running it renders the audio once, then it is reused",  calls()[n0:] == ["audio"] and run()[1].count("audio reused") == 1)
json.dump({"sfx": {"enabled": False}}, open(os.path.join(proj, "config.json"), "w"))
os.remove(os.path.join(proj, "plate_cache", json.load(open(os.path.join(proj, "plate_cache", "index.json")))["audio"]["file"]))
n0 = len(calls()); rc, out = run()
check("a deleted saved audio file is rendered again, the plates are not", calls()[n0:] == ["audio"] and "4 reused" in out)
check("only one audio file is kept in the cache", len([f for f in os.listdir(os.path.join(proj, "plate_cache")) if f.endswith(".aac")]) == 1)

# ---- a transition change re-renders the segment and its predecessor
n0 = len(calls())
t = copy.deepcopy(TLA); t["segments"][2]["transition"] = "whip"; write_tl(t)
rc, out = run()
check("transition change: the segment and the one before it re-render, the others (and the audio) do not", sorted(calls()[n0:]) == ["plate 12-29", "plate 30-39"])
write_tl(TLA)

# ---- engine code change invalidates everything
run()
n0 = len(calls())
open(os.path.join(rem, "src", "MovieRecap.tsx"), "w").write("// v2")
rc, out = run("--plan")
check("changing Remotion code makes every plate and the audio stale", plates(out) == 4 and out.count("RENDER") == 5 and "engine" in out)
open(os.path.join(rem, "src", "generated", "registry.ts"), "w").write("// generated, different")
open(os.path.join(rem, "src", "MovieRecap.tsx"), "w").write("// v1")
rc, out = run("--plan")
check("the generated/ folder (scene registry) does not invalidate plates or audio", out.count("RENDER") == 0)

# ---- parity with a normal full render
full = os.path.join(proj, "recap_remotion.mp4")
subprocess.run([fake, "remotion", "render", "src/index.ts", "MovieRecap", full, "--props=" + tlp], check=True)
rc, out = run("--compare", "recap_remotion.mp4")
import re
m = re.search(r"PSNR ([\d.]+) dB, (\d+) vs (\d+) frames", out)
check("--compare: the cached film matches a normal full render (PSNR >= 40 dB, same frame count)", m and float(m.group(1)) >= 40 and m.group(2) == m.group(3) == str(TOTAL))
check("the normal output recap_remotion.mp4 was not modified by the cache tool", os.path.getsize(full) > 0 and "recap_remotion.mp4" not in "".join(os.listdir(os.path.join(proj, "plate_cache"))))

# ---- draft and force switches
rc, out = run("--draft", "--plan")
check("--draft: finish is off, so every plate is stale but the audio is reused", plates(out) == 4 and out.count("RENDER") == 4 and "Draft" in out)
n0 = len(calls())
rc, out = run("--only", "d_01,d_04")
check("--only re-renders exactly those (no audio)", sorted(calls()[n0:]) == ["plate 0-11", "plate 40-59"])
n0 = len(calls())
rc, out = run("--all")
check("--all re-renders everything, the audio too", len([c for c in calls()[n0:] if c.startswith("plate")]) == 4 and calls()[n0:].count("audio") == 1)
rc, out = run("--only", "zzz")
check("unknown --only id: a plain message, exit 2", rc == 2 and "unknown segment id" in out)

# ---- a failing plate stops the join but keeps the progress
shutil.rmtree(os.path.join(proj, "plate_cache"))
os.environ["FAKE_FAIL_FRAME"] = "30"
rc, out = run()
idx = json.load(open(os.path.join(proj, "plate_cache", "index.json")))
check("a failing plate: exit 1, a plain message, plates before it are kept", rc == 1 and "d_03 could not be rendered" in out and sorted(idx["segments"]) == ["d_01", "d_02"])
check("... and it says WHY: the renderer exited with an error", "d_03: attempt 1/2 failed" in out and "the renderer exited with an error" in out)
del os.environ["FAKE_FAIL_FRAME"]
n0 = len(calls())
rc, out = run()
check("the next run continues where it stopped (only d_03 and d_04 render)", rc == 0 and sorted(c for c in calls()[n0:] if c.startswith("plate")) == ["plate 30-39", "plate 40-59"])

# ---- the other two failure reasons, and the ffmpeg fallback for counting frames
shutil.rmtree(os.path.join(proj, "plate_cache"))
os.environ["FAKE_NOFILE"] = "12"
rc, out = run()
check("a renderer that writes no file: the reason says so", rc == 1 and "the renderer finished but wrote no file" in out)
del os.environ["FAKE_NOFILE"]
os.environ["FAKE_SHORT"] = "12"
rc, out = run()
check("a plate with the wrong frame count: the reason names the count it found", rc == 1 and "the file has 17 frames, expected 18" in out)
del os.environ["FAKE_SHORT"]
rc, out = run()
check("after the failures a normal run completes", rc == 0 and "PARITY CHECK PASSED" in out)
_real = C._ffprobe
C._ffprobe = lambda: os.path.join(W, "no-such-ffprobe")
check("with ffprobe missing, frames are still counted (by ffmpeg)", C.video_frames(outp) == TOTAL)
C._ffprobe = _real
check("a file that is not a video: None, not a crash", C.video_frames(tlp) is None)

# ---- switch off, missing timeline
json.dump({"sfx": {"enabled": False}, "r7": {"plate_cache": False}}, open(os.path.join(proj, "config.json"), "w"))
n0 = len(calls())
rc, out = run()
check("config switch off: nothing runs", rc == 0 and "switched off" in out and len(calls()) == n0)
json.dump({"sfx": {"enabled": False}}, open(os.path.join(proj, "config.json"), "w"))
os.remove(tlp)
rc, out = run()
check("no timeline.json: plain message, exit 2", rc == 2 and "Build timeline.json" in out)
print(f"\n{n_ok} checks passed")
