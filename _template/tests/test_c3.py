"""C3 checks (R9.6 transitions, R9.7 music mix + mix preview, R9.5 engine sync / Do all steps / folds): python tests/test_c3.py
Needs ffmpeg for the mix checks. The TypeScript checks need remotion/node_modules (skipped, and said so, when it is missing)."""
import copy, io, contextlib, json, math, os, re, shutil, subprocess, sys, tempfile, wave, array
HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "..")
REM = os.path.join(TPL, "..", "remotion")
sys.path.insert(0, TPL)
n_ok = 0
def check(name, cond):
    global n_ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    n_ok += 1

import authoring, timeline, sfx, mixpreview as MX
W = tempfile.mkdtemp()
NEW = ("wipe", "shapereveal", "colorflood")
OLD = ("cut", "fade", "whip", "zoom", "flash", "glitch")

# ------------------------------------------------------------------ R9.6 transitions
check("timeline.py lists the six old and the three new transitions", set(timeline.TRANSITIONS) == set(OLD) | set(NEW))
check("authoring.py accepts the same names (plus auto)", set(authoring.TRANSITIONS) == set(OLD) | set(NEW) | {"auto"})
tc = {"enabled": True, "auto": "cut", "on_chapter": "whip", "frames": 8}
check("a segment can ask for each new transition; the old ones still resolve",
      all(timeline.resolve_transition(1, {"id": "d_02", "transition": t}, False, tc) == t for t in OLD + NEW))
class RC: CFG = {"transitions": {"on_chapter": "wipe", "color": "#112233"}}
st = timeline.style_from_cfg(RC)
check("transitions.on_chapter may be a new one and transitions.color is kept", st["transitions"]["on_chapter"] == "wipe" and st["transitions"]["color"] == "#112233")
RC.CFG = {"transitions": {"color": "gold"}}
with contextlib.redirect_stdout(io.StringIO()):
    st = timeline.style_from_cfg(RC)
check("a bad transitions.color is dropped with a message (the film accent is used)", "color" not in st["transitions"])
RC.CFG = {}
check("with no config the style has no transitions.color (timeline.json unchanged for projects that do not use it)", "color" not in timeline.style_from_cfg(RC)["transitions"])
types = open(os.path.join(REM, "src", "types.ts"), encoding="utf-8").read()
tsx = open(os.path.join(REM, "src", "transitions", "transitions.tsx"), encoding="utf-8").read()
check("types.ts has the three names and transitions.color", all("'%s'" % t in types for t in NEW) and "color?: string" in types)
check("transitions.tsx handles all three in exitLength, enterFx and exitFx (cover half on each side of the cut)",
      "case 'wipe'" in tsx and "isCover(type)" in tsx and "isCover(nextType)" in tsx and "COVERS" in tsx)
check("the six old transitions' code is untouched (whip / zoom / flash / glitch cases still present)",
      all(("case '%s'" % t) in tsx for t in ("fade", "whip", "zoom", "flash", "glitch")))
for f in sorted(os.listdir(TPL)):
    if f.startswith("PASTE_THIS_TO_CLAUDE_") and f.endswith(".txt"):
        t = open(os.path.join(TPL, f), encoding="utf-8").read()
        if "glitch | " in t or "flash | glitch" in t:
            check("prompt " + f + " names the three colour covers and when to use them", "wipe | shapereveal | colorflood" in t and "Colour covers" in t)
import sheets_scenes as SS, r7_cache as R7
seg = {"id": "d_01", "kind": "video", "startFrame": 0, "durationFrames": 48, "video": "clips/d_01.mp4", "words": [], "captions": None, "scene": {"type": "footage"}, "transition": "cut", "transitionFrames": 8}
seg2 = dict(seg, id="d_02", startFrame=48, transition="cut")
tl = {"fps": 24, "width": 1920, "height": 1080, "segments": [seg, seg2], "theme": {}, "style": {"transitions": {"enabled": True, "frames": 8}}, "finish": None}
proj = os.path.join(W, "tproj"); os.makedirs(os.path.join(proj, "remotion_public"))
keys = set()
for t in ("cut",) + NEW:
    x = copy.deepcopy(tl); x["segments"][1]["transition"] = t
    keys.add(SS.segment_key(proj, x, 0, "h", {}))   # contact-sheet key of the OUTGOING segment (its exit half changes)
check("contact-sheet key of the outgoing segment changes with the next segment's transition", len(keys) == 4)
x = copy.deepcopy(tl); x["segments"][1]["transition"] = "wipe"
y = copy.deepcopy(x); y["style"]["transitions"]["color"] = "#ff0000"
check("contact-sheet key changes with transitions.color", SS.segment_key(proj, x, 0, "h", {}) != SS.segment_key(proj, y, 0, "h", {}))
def pk(t): return tuple(k["key"] for k in R7.fingerprints(t, proj, os.path.join(proj, "remotion_public"), "E"))
check("plate-cache keys change with the transition and with transitions.color", len({pk(tl), pk(x), pk(y)}) == 3)

# ------------------------------------------------------------------ R9.7 settings and defaults
GOLD = os.path.join(HERE, "c3_duck_golden.json")
g = json.load(open(GOLD))
act = [bool(a) for a in g["act"]]
check("default attack / release / depth give EXACTLY the envelope the code gave before R9.7 (263 keyframes, golden file)",
      sfx.duck_envelope(act, g["fps"], g["open_gain"]) == g["env"] and sfx.duck_envelope(act, g["fps"], 2.0, 0.06, 0.35) == g["env"])
d = sfx.settings({})
check("sfx defaults: depth from open_gain 2.0 (6 dB), attack 0.06, release 0.35, target -16",
      d["music_duck_db"] is None and abs(d["music_open_gain"] - 2.0) < 1e-9 and d["music_attack"] == 0.06 and d["music_release"] == 0.35 and d["master_lufs"] == -16.0)
s = sfx.settings({"sfx": {"music_duck_db": 12}})
check("music_duck_db 12 gives gain 3.98 (about +12 dB), clamped to 0..12", abs(20 * math.log10(s["music_open_gain"]) - 12) < 0.01 and sfx.settings({"sfx": {"music_duck_db": 40}})["music_duck_db"] == 12.0 and sfx.settings({"sfx": {"music_duck_db": -3}})["music_duck_db"] == 0.0)
s = sfx.settings({"sfx": {"music_attack": "x", "music_release": 99}})
check("bad attack falls back to the default, release is clamped", s["music_attack"] == 0.06 and s["music_release"] == 5.0)
check("loudness target: a number, or off", sfx.settings({"sfx": {"master_lufs": -14}})["master_lufs"] == -14.0 and sfx.settings({"sfx": {"master_lufs": "off"}})["master_lufs"] is None)

# attack / release really change the speed (measured on the envelope)
step = [False] * 24 + [True] * 96 + [False] * 120
def frames_to(env_fn, pred, a0):
    env = MX.envelope_gains(env_fn, len(step))
    for i in range(a0, len(env)):
        if pred(env[i]):
            return i - a0
    return 10 ** 6
fast = frames_to(sfx.duck_envelope(step, 24, 2.0, 0.03, 0.35), lambda v: v < 0.55, 12)
slow = frames_to(sfx.duck_envelope(step, 24, 2.0, 0.60, 0.35), lambda v: v < 0.55, 12)
check("a longer attack time makes the music dip later (fast %d frames, slow %d frames)" % (fast, slow), slow > fast + 3)
r_fast = frames_to(sfx.duck_envelope(step, 24, 2.0, 0.06, 0.15), lambda v: v > 0.9, 120)
r_slow = frames_to(sfx.duck_envelope(step, 24, 2.0, 0.06, 1.5), lambda v: v > 0.9, 120)
check("a longer release time brings the music back later (fast %d, slow %d frames)" % (r_fast, r_slow), r_slow > r_fast + 10)
shallow = min(MX.envelope_gains(sfx.duck_envelope(step, 24, 10 ** (3 / 20.0)), len(step)))
deep = min(MX.envelope_gains(sfx.duck_envelope(step, 24, 10 ** (12 / 20.0)), len(step)))
check("duck depth: 3 dB dips to about 0.71 of open, 12 dB to about 0.25 (shallow %.2f, deep %.2f)" % (shallow, deep), abs(shallow - 0.708) < 0.03 and abs(deep - 0.251) < 0.03)

# ------------------------------------------------------------------ R9.7 the preview, measured on real audio
def have_ffmpeg():
    try:
        return subprocess.run([sfx._ffmpeg(), "-version"], capture_output=True).returncode == 0
    except Exception:
        return False
RATE = 32000
def write_wav(path, samples):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    a = array.array("h", [int(max(-32767, min(32767, v))) for v in samples])
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(RATE); w.writeframes(a.tobytes())
def sine(freq, secs, amp, gate=None):
    n = int(secs * RATE)
    return [amp * 32767 * math.sin(2 * math.pi * freq * i / RATE) * (1 if (gate is None or gate(i / RATE)) else 0) for i in range(n)]
def goertzel(pcm, freq):
    k = 2 * math.cos(2 * math.pi * freq / RATE); s1 = s2 = 0.0
    for v in pcm:
        s0 = v + k * s1 - s2; s2, s1 = s1, s0
    p = s1 * s1 + s2 * s2 - k * s1 * s2
    return math.sqrt(max(0.0, p)) * 2 / len(pcm)
def read_wav(path):
    with wave.open(path, "rb") as w:
        a = array.array("h"); a.frombytes(w.readframes(w.getnframes()))
        return a, w.getframerate()

if not have_ffmpeg():
    print("SKIP mix preview checks: ffmpeg not found")
else:
    root = os.path.join(W, "mixproj"); pub = os.path.join(root, "remotion_public")
    # two 4 s segments, a 440 Hz "voice" at 0.5-2.5 s and 1.5-3.5 s into them; a 1000 Hz "music" bed of 10 s
    voice_gate = lambda t: 0.5 <= t < 2.5
    write_wav(os.path.join(pub, "audio", "s0.wav"), sine(440, 4, 0.30, voice_gate))
    write_wav(os.path.join(pub, "audio", "s1.wav"), sine(440, 4, 0.30, lambda t: 1.5 <= t < 3.5))
    write_wav(os.path.join(root, "music", "bed.wav"), sine(1000, 10, 0.12))
    os.makedirs(os.path.join(pub, "music"), exist_ok=True)
    shutil.copy(os.path.join(root, "music", "bed.wav"), os.path.join(pub, "music", "bed.wav"))
    tl = {"fps": 24, "width": 1920, "height": 1080, "totalFrames": 192, "music": {"file": "music/bed.wav", "source": "music/bed.wav", "envelope": None},
          "segments": [{"id": "s0", "startFrame": 0, "durationFrames": 96, "audio": "audio/s0.wav"},
                       {"id": "s1", "startFrame": 96, "durationFrames": 96, "audio": "audio/s1.wav"}]}
    json.dump(tl, open(os.path.join(root, "timeline.json"), "w"))
    # voice is on 0.5-2.5 s and 5.5-7.5 s; quiet 2.5-5.5 s (the gap is longer than the 0.35 s bridge)
    def music_level(wav, t0, t1):
        pcm, rate = read_wav(wav)
        return goertzel(pcm[int(t0 * rate):int(t1 * rate)], 1000)
    quiet_cfg = {"sfx": {"master_lufs": "off"}}
    with contextlib.redirect_stdout(io.StringIO()):
        res = MX.build(root, quiet_cfg, 0, 8)
    check("mix preview builds (8 s) and says it has music and ducking", res.get("ok") and res["has_music"] and res["duck"] and abs(res["seconds"] - 8) < 0.01)
    wav = os.path.join(root, res["file"])
    during, after_s, quiet = music_level(wav, 1.0, 2.0), music_level(wav, 2.0 + 1.5, 2.0 + 2.5), music_level(wav, 4.0, 5.0)
    check("DEFAULTS: music is 6 dB lower while the voice speaks than where nobody speaks (measured %.1f dB)" % (20 * math.log10(quiet / during)),
          abs(20 * math.log10(quiet / during) - 6.02) < 0.8)
    check("the music comes back after the voice stops (1.5 s later it is at the quiet level, within 1 dB)", abs(20 * math.log10(after_s / quiet)) < 1.0)
    with contextlib.redirect_stdout(io.StringIO()):
        deep = MX.build(root, quiet_cfg, 0, 8, {"music_duck_db": 12})
    d2 = music_level(os.path.join(root, deep["file"]), 1.0, 2.0)
    q2 = music_level(os.path.join(root, deep["file"]), 4.0, 5.0)
    check("12 dB depth: measured dip %.1f dB" % (20 * math.log10(q2 / d2)), abs(20 * math.log10(q2 / d2) - 12.0) < 1.2)
    with contextlib.redirect_stdout(io.StringIO()):
        off = MX.build(root, quiet_cfg, 0, 8, {"music_duck": False})
    o1, o2 = music_level(os.path.join(root, off["file"]), 1.0, 2.0), music_level(os.path.join(root, off["file"]), 4.0, 5.0)
    check("ducking off: the music level is the same with and without voice (within 0.5 dB) and ducked=False", abs(20 * math.log10(o2 / o1)) < 0.5 and not off["duck"])
    with contextlib.redirect_stdout(io.StringIO()):
        lv = MX.build(root, {"sfx": {"master_lufs": -16}}, 0, 8)
    check("loudness target: the preview lands on -16 LUFS within 1 LU (before %s, after %s)" % (lv["lufs_before"], lv["lufs_after"]), lv["lufs_after"] is not None and abs(lv["lufs_after"] + 16) < 1.0)
    with contextlib.redirect_stdout(io.StringIO()):
        lv2 = MX.build(root, {"sfx": {"master_lufs": -20}}, 0, 8)
    check("a different target (-20) is honoured within 1 LU (after %s)" % lv2["lufs_after"], lv2["lufs_after"] is not None and abs(lv2["lufs_after"] + 20) < 1.0)
    check("length is clamped to 20 s / the film, start to the film", MX.build(root, quiet_cfg, 0, 500)["seconds"] <= 8.01)
    before_tl = open(os.path.join(root, "timeline.json"), "rb").read()
    check("the preview never changes timeline.json or remotion_public/", open(os.path.join(root, "timeline.json"), "rb").read() == before_tl and not os.path.exists(os.path.join(pub, "music", "bed.wav.open.wav")))
    e = MX.build(os.path.join(W, "nope"), {}, 0, 5)
    check("no timeline.json gives a plain message", "timeline.json" in e.get("error", ""))
    shutil.rmtree(os.path.join(pub, "audio"))
    e = MX.build(root, quiet_cfg, 0, 5)
    check("no voice-over files gives a plain message", "voice-over" in e.get("error", ""))

# ------------------------------------------------------------------ TikTok in the timeline / preview (the "TikTok-only" fix)
import types
def _rc():
    def yt(data): return data if isinstance(data, list) else (data.get("youtube", []) if isinstance(data, dict) else [])
    def tp(data):
        t = data.get("tiktok", {}) if isinstance(data, dict) else {}
        return {"tiktok": t} if isinstance(t, list) else (t or {})
    return types.SimpleNamespace(yt_segments=yt, tiktok_parts=tp)
rc_ = _rc()
A = lambda **k: types.SimpleNamespace(**k)
yt_ = [{"id": "y1"}, {"id": "y2"}]
d_both = {"youtube": yt_, "tiktok": {"p1": [{"id": "t1"}, {"id": "t2"}], "p2": [{"id": "t3"}, {"id": "t1"}]}}
src, segs, part, notes = timeline.pick_source(rc_, d_both, A(source="", part=""))
check("both present, nothing chosen: YouTube is shown (as before)", src == "youtube" and [x["id"] for x in segs] == ["y1", "y2"] and not notes)
src, segs, part, notes = timeline.pick_source(rc_, d_both, A(source="tiktok", part=""))
check("both present, TikTok chosen: every part one after another, duplicates by id removed", src == "tiktok" and [x["id"] for x in segs] == ["t1", "t2", "t3"])
src, segs, part, notes = timeline.pick_source(rc_, d_both, A(source="tiktok", part="P2"))
check("a named TikTok part (case-insensitive)", [x["id"] for x in segs] == ["t3", "t1"] and part == "p2")
src, segs, part, notes = timeline.pick_source(rc_, d_both, A(source="tiktok", part="nope"))
check("an unknown part falls back to all parts with a note", len(segs) == 3 and notes and "nope" in notes[0])
d_tt = {"youtube": [], "tiktok": {"p1": [{"id": "t1"}]}}
src, segs, part, notes = timeline.pick_source(rc_, d_tt, A(source="", part=""))
check("TikTok-only project, nothing chosen: the TikTok clips are used (was: 'No youtube segments' error)", src == "tiktok" and [x["id"] for x in segs] == ["t1"])
src, segs, part, notes = timeline.pick_source(rc_, d_tt, A(source="youtube", part=""))
check("YouTube asked for but there is none: TikTok is shown, with a note", src == "tiktok" and segs and notes)
src, segs, part, notes = timeline.pick_source(rc_, {"youtube": yt_}, A(source="tiktok", part=""))
check("TikTok asked for but there is none: YouTube is shown, with a note", src == "youtube" and len(segs) == 2 and notes)
src, segs, part, notes = timeline.pick_source(rc_, {"tiktok": [{"id": "a"}, {"id": "b"}]}, A(source="", part=""))
check('"tiktok": [ ... ] (a plain list) counts as one part', src == "tiktok" and len(segs) == 2)
check("nothing at all gives no segments (make() then says so)", timeline.pick_source(rc_, {"youtube": [], "tiktok": {}}, A(source="", part=""))[1] == [])
tl_src = open(os.path.join(TPL, "timeline.py"), encoding="utf-8").read()
check("make() forces the 9:16 path for TikTok clips and step_remotion renders a tall timeline as 9:16",
      'or source == "tiktok"' in tl_src and 'tl["height"] > tl["width"]' in tl_src)
pb = open(os.path.join(TPL, "preview_build.py"), encoding="utf-8").read()
check("the preview keeps its TikTok clips out of the final clips_9x16/ folder", 'PREVIEW_DIR + "/clips_9x16"' in pb and "pick_source" in pb)
# authoring: scenes / cues for a TikTok-only project
ap = os.path.join(W, "authproj"); os.makedirs(ap)
json.dump({"youtube": [], "tiktok": {"p1": [{"id": "t1", "narration": "x"}]}}, open(os.path.join(ap, "segments.json"), "w"))
check("authoring sees the TikTok clips when there are no YouTube segments", [x["id"] for x in authoring.youtube_segments(ap)] == ["t1"])
authoring._save_segments(ap, lambda sg: sg.update({"sfx": []}) or True)
check("scene / cue edits reach TikTok clips", json.load(open(os.path.join(ap, "segments.json")))["tiktok"]["p1"][0].get("sfx") == [])
pv = open(os.path.join(TPL, "..", "web", "preview.js"), encoding="utf-8").read()
check("the pane builds for TikTok-only projects, has the YouTube / TikTok switch, and goes 9:16", "sc.tiktok || 0" in pv and 'pvSource' in pv and 'aspect-9-16' in pv)

# ------------------------------------------------------------------ R9.5 automatic engine sync, Do all steps, folds; segment fixes
STUDIO = os.path.join(TPL, "..", "studio.py")
WEB = os.path.join(TPL, "..", "web")
import importlib.util
spec = importlib.util.spec_from_file_location("studio_under_test", STUDIO)
studio = importlib.util.module_from_spec(spec)
spec.loader.exec_module(studio)
proot = os.path.join(W, "Projects"); os.makedirs(proot)
studio.PROJECTS = proot
pd = os.path.join(proot, "old"); os.makedirs(pd)
shutil.copyfile(os.path.join(TPL, "recap.py"), os.path.join(pd, "recap.py"))
open(os.path.join(pd, "timeline.py"), "w").write("# an old copy\n")
open(os.path.join(pd, "sfx.py"), "w").write("# edited by hand\n")
shutil.copyfile(os.path.join(TPL, "config.json"), os.path.join(pd, "config.json"))
v1 = studio.engine_version(); v2 = studio.engine_version()
check("engine_version is stable (cached) and ten characters", v1 == v2 and len(v1) == 10)
msg = studio.auto_sync_engine("old")
check("opening an old project updates it and says so in one line", msg and "updated" in msg and "engine_backup" in msg)
check("the project now has the template's timeline.py and mixpreview.py", open(os.path.join(pd, "timeline.py"), "rb").read() == open(os.path.join(TPL, "timeline.py"), "rb").read() and os.path.isfile(os.path.join(pd, "mixpreview.py")))
check("the replaced hand-edited file is kept once in engine_backup/", open(os.path.join(pd, "engine_backup", "sfx.py")).read() == "# edited by hand\n")
check("engine_version.json records the version", json.load(open(os.path.join(pd, "engine_version.json")))["version"] == v1)
check("opening it again does nothing", studio.auto_sync_engine("old") is None)
open(os.path.join(pd, "engine_version.json"), "w").write(json.dumps({"version": "stale"}))
cfg = json.load(open(os.path.join(pd, "config.json"))); cfg["engine"] = {"auto_update": False}; json.dump(cfg, open(os.path.join(pd, "config.json"), "w"))
open(os.path.join(pd, "timeline.py"), "w").write("# old again\n")
check("config.json engine.auto_update=false switches it off", studio.auto_sync_engine("old") is None and open(os.path.join(pd, "timeline.py")).read() == "# old again\n")
cfg["engine"] = {}; json.dump(cfg, open(os.path.join(pd, "config.json"), "w"))
studio.ACTIVE["old"] = "job1"
check("it never touches a project while a step runs in it", studio.auto_sync_engine("old") is None and open(os.path.join(pd, "timeline.py")).read() == "# old again\n")
del studio.ACTIVE["old"]
check("and does the update once the step is over", studio.auto_sync_engine("old") is not None)
check("mixpreview.py is part of ENGINE_MODULES (new projects and Update engine get it)", "mixpreview.py" in studio.ENGINE_MODULES)
n = studio.normalize_segments({"youtube": [], "tiktok": [{"id": "a"}, {"id": "b"}]})
check('"tiktok": [ ... ] is kept as one part (it used to be emptied on paste)', n["tiktok"] == {"tiktok": [{"id": "a"}, {"id": "b"}]} and studio.normalize_segments({"tiktok": []})["tiktok"] == {})
mv = studio.mix_update("old", {"save": {"music_duck": False, "duck_db": 3, "master_lufs": "off"}})
saved = json.load(open(os.path.join(pd, "config.json")))["sfx"]
check("mix card Save writes config.json sfx (duck off, 3 dB, loudness off) and reads back", saved["music_duck"] is False and saved["music_duck_db"] == 3.0 and saved["master_lufs"] is False and mv["settings"]["master_lufs"] is None and mv["settings"]["duck_db"] == 3.0)
mv = studio.mix_update("old", {"reset": True})
check("Reset removes those keys: back to duck on, 6 dB, 0.06 / 0.35 s, -16 LUFS", "music_duck" not in (json.load(open(os.path.join(pd, "config.json"))).get("sfx") or {}) and mv["settings"] == mv["defaults"])
check("garbage in the card is clamped, not stored", studio._mix_overrides({"duck_db": 99, "attack": "x", "release": 0, "master_lufs": 5}) == {"music_duck_db": 12.0, "music_release": 0.05, "master_lufs": -8.0})
check("mix build without a timeline gives a plain message", "timeline.json" in studio.mix_update("old", {"build": {}}).get("error", ""))
app = open(os.path.join(WEB, "app.js"), encoding="utf-8").read()
check("Do all steps: the button, the chain (timeline, scenes, scenesheet, remotion) and no voice-over in it",
      "doAllSteps()" in app and '{ step: "timeline"' in app and '{ step: "scenesheet"' in app and '{ step: "remotion"' in app and 'step: "tts"' not in app[app.index("function doAllSteps"):app.index("function runAll")])
check("the chain stops at the first step that is not done", 'if (j.status !== "done") { toast(j.status === "stopped"' in app and "break; }" in app)
check("Run steps: preview / 9:16 / simple VideoPad / TikTok are folded; a project with TikTok clips keeps Build TikTok in the open",
      'id: "more"' in app and "segment_counts) || {}).tiktok > 0" in app)
check("the Studio toasts the engine note when a project is opened", "d.engine_note" in app)
check("Script tab: a transition dropdown with all nine names, and Save keeps fields the card has no input for",
      all(n_ in app for n_ in ("shapereveal", "colorflood")) and "storedSegment(seg.id)" in app and "SEG_CARD_KEYS" in app)
check("a draft render is NOT the default for review renders (your answer to R9.5 item 4)", 'flags.draft = true; step = "r7_cache"' in app and "draft: true" not in app.replace("flags.draft = true", ""))
html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
check("index.html loads mix.js after voice_extras.js and has the YouTube / TikTok switch", html.index("/mix.js") > html.index("/voice_extras.js") and 'id="pvSource"' in html)

print("\nALL %d C3 CHECKS PASSED" % n_ok)
