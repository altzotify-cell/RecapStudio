"""C1 checks (R9.1 caption looks, R9.2 pronunciation + SRT/VTT, R9.3 presets, cancel/resume): python tests/test_c1.py
Needs ffmpeg for the cancel/resume check. The TypeScript twin check needs the remotion/ folder with node_modules (skipped, and
said so, when it is missing)."""
import copy, io, contextlib, json, os, random, re, shutil, signal, stat, subprocess, sys, tempfile, time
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

import authoring, timeline, pronounce, captions_export as CE, render_presets as RP, caption_preview as CP
W = tempfile.mkdtemp()

# ------------------------------------------------------------------ R9.1 caption looks
class RC:
    CFG = {"captions": {"style": "pill", "highlight_text": "#112233"}}
st = timeline.style_from_cfg(RC)
check("the film style accepts 'pill' and keeps highlight_text", st["captions"]["style"] == "pill" and st["captions"]["highlight_text"] == "#112233")
RC.CFG = {"captions": {"style": "oneword"}}
check("the film style accepts 'oneword'", timeline.style_from_cfg(RC)["captions"]["style"] == "oneword")
RC.CFG = {"captions": {"style": "disco", "highlight_text": "red"}}
with contextlib.redirect_stdout(io.StringIO()):
    st = timeline.style_from_cfg(RC)
check("an unknown look falls back to karaoke and a bad highlight_text colour is dropped", st["captions"]["style"] == "karaoke" and "highlight_text" not in st["captions"])
check("per-segment override accepts pill / oneword / off and refuses junk",
      [authoring.caption_override(x)[0] for x in ("pill", "ONEWORD", "off", "karaoke")] == ["pill", "oneword", "off", "karaoke"]
      and authoring.caption_override("neon")[0] is None and authoring.caption_override("neon")[1])
check("the same looks are listed in timeline.py, authoring.py and CE defaults", set(timeline.CAPTION_STYLES) == set(authoring.SEG_CAPTIONS) - {"off"} == set(CE.DEFAULTS))
REM = os.path.join(TPL, "..", "remotion")
tsx = open(os.path.join(REM, "src", "captions", "Captions.tsx"), encoding="utf-8").read()
types = open(os.path.join(REM, "src", "types.ts"), encoding="utf-8").read()
check("types.ts knows both looks (film and per-segment) and highlight_text", types.count("'pill'") >= 2 and types.count("'oneword'") >= 2 and "highlight_text" in types)
check("Captions.tsx: oneword is one word per page with no page fade; pill uses borderRadius 9999 and highlight_text",
      "oneWord ? 1 : " in tsx and "borderRadius: look === 'pill' ? 9999" in tsx and "cc.highlight_text" in tsx)
for f in sorted(os.listdir(TPL)):
    if f.startswith("PASTE_THIS_TO_CLAUDE_") and f.endswith(".txt"):
        t = open(os.path.join(TPL, f), encoding="utf-8").read()
        if '"captions"' in t or "captions     per-segment" in t:
            check("prompt " + f + " names pill and oneword", '"pill" | "oneword"' in t)
# the caches already see a look change (checked, not assumed)
import sheets_scenes as SS, r7_cache as R7
seg = {"id": "d_01", "kind": "video", "startFrame": 0, "durationFrames": 48, "video": "clips/d_01.mp4", "words": [], "captions": None, "scene": {"type": "footage"}}
tl = {"fps": 24, "width": 1920, "height": 1080, "segments": [seg], "theme": {}, "style": {"captions": {"enabled": True, "style": "karaoke"}}, "finish": None}
proj = os.path.join(W, "kproj"); os.makedirs(proj)
k1 = SS.segment_key(proj, tl, 0, "h", {})
tl2 = copy.deepcopy(tl); tl2["style"]["captions"]["style"] = "pill"
tl3 = copy.deepcopy(tl); tl3["segments"][0]["captions"] = "oneword"
tl4 = copy.deepcopy(tl); tl4["style"]["captions"]["highlight_text"] = "#ffffff"
check("contact-sheet key changes with the film look, a segment look and highlight_text",
      len({k1, SS.segment_key(proj, tl2, 0, "h", {}), SS.segment_key(proj, tl3, 0, "h", {}), SS.segment_key(proj, tl4, 0, "h", {})}) == 4)
pub = os.path.join(proj, "remotion_public"); os.makedirs(pub)
open(os.path.join(proj, "remotion_public", "x"), "w").write("x")
def pk(t): return [x["key"] for x in R7.fingerprints(t, proj, pub, "E")]
check("plate-cache key changes with the film look and a segment look", len({tuple(pk(tl)), tuple(pk(tl2)), tuple(pk(tl3))}) == 3)

# ------------------------------------------------------------------ R9.2 pronunciation
studio = os.path.join(W, "Studio"); pdir = os.path.join(studio, "Projects", "p"); os.makedirs(pdir)
open(os.path.join(studio, "studio.py"), "w").write("")
P = pronounce
check("studio_base finds the Studio folder from a project", P.studio_base(pdir) == studio)
tbl = P.table_for({"global": {"Smith": "smyth", "Mr Smith": "mister smith"}, "project": {}})
check("longest rule first: 'Mr Smith' beats 'Smith'", P.apply_table("Mr Smith met Smith.", tbl) == "mister smith met smyth.")
check("one pass: a respelling is never replaced again", P.apply_table("a b", {"a": "b", "b": "c"}) == "b c")
check("case-insensitive, whole words only", P.apply_table("NGUYEN and Nguyens and nguyen", {"nguyen": "win"}) == "win and Nguyens and win")
check("[tags] are never touched", P.apply_table("[whispers Nguyen] Nguyen", {"nguyen": "win"}) == "[whispers Nguyen] win")
check("regex characters in a word are literal", P.apply_table("C++ rocks", {"c++": "see plus plus"}) == "see plus plus rocks")
check("a number with a percent sign works as a word", P.apply_table("up 5% today", {"5%": "five percent"}) == "up five percent today")
P.save(P.paths(pdir)["global"], {"Nginx": {"default": "engine ex", "engines": {"elevenlabs": "engine X"}}, "Zed": "zee"})
P.save(P.paths(pdir)["project"], {"zed": "zed-ish", "": "nothing", "Blank": "  "})
d = P.load(pdir)
check("save drops empty words and blank values", set(d["project"]) == {"zed"} and set(d["global"]) == {"Nginx", "Zed"})
check("project beats global (case-insensitively)", P.apply("Zed uses Nginx", pdir, "edge") == "zed-ish uses engine ex")
check("an engine-specific respelling wins for that engine", P.apply("Nginx", pdir, "elevenlabs") == "engine X")
check("an unsaved test entry beats both", P.apply("Nginx", pdir, "edge", {"Nginx": "n jinx"}) == "n jinx")
os.environ["RECAP_NO_PRONOUNCE"] = "1"
check("RECAP_NO_PRONOUNCE=1 switches the rules off (Test word)", P.apply("Nginx", pdir, "edge") == "Nginx")
del os.environ["RECAP_NO_PRONOUNCE"]
s1 = P.signature(pdir, "edge")
P.save(P.paths(pdir)["project"], {"zed": "zed-ish", "Nginx": "n jinx"})
check("the signature changes when a rule changes", s1 != P.signature(pdir, "edge"))
open(P.paths(pdir)["project"], "wb").write(b"\xef\xbb\xbf" + json.dumps({"Bom": "bomb"}).encode())
check("a project file with a BOM is read", P.load(pdir)["project"] == {"Bom": "bomb"})
open(P.paths(pdir)["project"], "w").write("{broken")
check("a broken file is ignored, text passes through unchanged", P.apply("Hello Bom", pdir) == "Hello Bom")
cands = P.suggest(["Then Nguyen met NASA in Hanoi. Nguyen said so, and Hanoi agreed. Today we win 5% of McDonald sales."], have=["nasa"])
check("suggest: names, acronyms and numbers; skips known and common words",
      "Nguyen" in cands and "Hanoi" in cands and "NASA" not in cands and "Then" not in cands and "Today" not in cands and "McDonald" in cands and "5%" in cands)

# the engine really uses it: recap.voice_text with rules, and the segment hash changes (so the clip is re-voiced), captions keep spelling
proj2 = os.path.join(studio, "Projects", "q"); shutil.copytree(TPL, proj2, ignore=shutil.ignore_patterns("tests", "__pycache__"))
r = subprocess.run([sys.executable, "-c", r'''
import sys, json
sys.argv = ["recap.py", "check"]
import recap as rc
seg = {"id": "d_01", "narration": "Nguyen opened [pause] the door."}
a = rc.voice_text(seg, "edge", rc.CFG)
import pronounce
pronounce.save(pronounce.paths(rc.ROOT)["project"], {"Nguyen": "win"})
b = rc.voice_text(seg, "edge", rc.CFG)
print(json.dumps([a, b, rc.h8(a) != rc.h8(b), seg["narration"]]))
'''], cwd=proj2, capture_output=True, text=True, env=dict(os.environ, RECAP_NONINTERACTIVE="1", PYTHONUTF8="1"))
try:
    a, b, changed, narr = json.loads(r.stdout.strip().splitlines()[-1])
except Exception:
    print(r.stdout[-800:], r.stderr[-800:]); a = b = None; changed = False; narr = ""
check("recap.voice_text: without rules the text is as before", a == "Nguyen opened the door.")
check("recap.voice_text: with a rule the voice gets the respelling, the narration (captions) is untouched", b == "win opened the door." and narr == "Nguyen opened [pause] the door.")
check("recap.voice_text: a rule change changes the segment hash, so the clip counts as 'text changed'", changed is True)

# ------------------------------------------------------------------ R9.2 SRT / VTT
def wd(words, start=0, gap=2, dur=8):
    out, t = [], start
    for w in words:
        out.append({"word": w, "startFrame": t, "endFrame": t + dur}); t += dur + gap
    return out
tlx = {"fps": 24, "style": {"captions": {"enabled": True, "style": "karaoke", "max_words": 0, "uppercase": None}},
       "segments": [{"id": "a", "startFrame": 0, "durationFrames": 240, "words": wd("The quick brown fox jumps over the lazy dog".split()), "captions": None},
                    {"id": "b", "startFrame": 240, "durationFrames": 120, "words": wd("Silent part".split()), "captions": "off"},
                    {"id": "c", "startFrame": 360, "durationFrames": 120, "words": wd("Big NEWS today, folks".split()), "captions": "bold"}]}
cues, why = CE.cues_from_timeline(tlx)
check("karaoke: pages of 5 words; 'off' segments give no cues; bold is upper-case and 3 words", [c["text"] for c in cues] == ["The quick brown fox jumps", "over the lazy dog", "BIG NEWS TODAY,", "FOLKS"])
check("cues are in time order and never overlap", all(cues[i]["end"] <= cues[i + 1]["start"] + 1e-9 for i in range(len(cues) - 1)))
check("a cue starts at its first word (frame / fps) and the next cue is held to when the gap is under 0.4 s",
      abs(cues[0]["start"] - 0) < 1e-6 and abs(cues[0]["end"] - cues[1]["start"]) < 1e-6)
check("SRT format: index, comma timestamps, blank line", to := CE.to_srt(cues[:1]) and CE.to_srt(cues[:1]).startswith("1\n00:00:00,000 --> 00:00:02,"))
check("VTT format: header and dot timestamps", CE.to_vtt(cues[:1]).startswith("WEBVTT\n\n00:00:00.000 --> 00:00:02."))
check("long cues wrap to two lines of at most 42 characters", CE.wrap("a" * 30 + " " + "b" * 30).count("\n") == 1)
tloff = copy.deepcopy(tlx); tloff["style"]["captions"]["enabled"] = False
check("captions switched off: no cues and the reason says so", CE.cues_from_timeline(tloff)[0] == [] and "switched off" in CE.cues_from_timeline(tloff)[1])
open(os.path.join(proj2, "timeline.json"), "w").write(json.dumps(tlx))
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rc_ = CE.main(["--root", proj2])
check("captions_export.main writes captions.srt and captions.vtt", rc_ == 0 and os.path.isfile(os.path.join(proj2, "captions.srt")) and os.path.isfile(os.path.join(proj2, "captions.vtt")))
srt = open(os.path.join(proj2, "captions.srt"), encoding="utf-8").read()
check("the SRT parses back: cue count and numbering", [int(x) for x in re.findall(r"(?m)^(\d+)$", srt)] == [1, 2, 3, 4])
os.remove(os.path.join(proj2, "timeline.json"))
with contextlib.redirect_stdout(io.StringIO()):
    check("no timeline.json: a plain error, exit 2", CE.main(["--root", proj2]) == 2)

# Python page-splitting equals the TypeScript buildPages (the one that draws the captions), on random timings
esb = os.path.join(REM, "node_modules", ".bin", "esbuild" + (".cmd" if os.name == "nt" else ""))
if os.path.isfile(esb) and shutil.which("node"):
    out = os.path.join(W, "cap.cjs")
    rr = subprocess.run([esb, os.path.join(REM, "src", "captions", "Captions.tsx"), "--bundle", "--platform=node", "--format=cjs",
                         "--outfile=" + out, "--log-level=error", "--external:remotion", "--external:react"], capture_output=True, text=True)
    check("Captions.tsx bundles for the node twin check", rr.returncode == 0 and os.path.isfile(out))
    rnd = random.Random(7)
    cases = []
    for _ in range(60):
        n, t, ws = rnd.randint(1, 30), rnd.randint(0, 20), []
        for _i in range(n):
            word = rnd.choice(["a", "of", "Hello,", "world.", "extraordinarily", "NASA", "wait—", "ok;", "the", "Nguyen"])
            dur = rnd.randint(2, 14)
            ws.append({"word": word, "startFrame": t, "endFrame": t + dur}); t += dur + rnd.choice([0, 1, 2, 3, 20])
        cases.append({"ws": ws, "mw": rnd.choice([1, 3, 4, 5, 7]), "mc": rnd.choice([22, 28, 34, 44, 60]), "seg": t + rnd.randint(0, 40)})
    js = "const c=require(%r);const cases=JSON.parse(require('fs').readFileSync(0,'utf8'));" \
         "console.log(JSON.stringify(cases.map(k=>c.buildPages(k.ws,24,k.mw,k.mc,k.seg).map(p=>[p.words.map(w=>w.word),p.start,p.end]))))" % out
    rn = subprocess.run(["node", "-e", js], input=json.dumps(cases), capture_output=True, text=True, env=dict(os.environ, NODE_PATH=os.path.join(REM, "node_modules")))
    ts = json.loads(rn.stdout)
    py = [[[ [w["word"] for w in p["words"]], p["start"], p["end"]] for p in CE.build_pages(k["ws"], 24, k["mw"], k["mc"], k["seg"])] for k in cases]
    check("Python build_pages == TypeScript buildPages on 60 random timelines (%d pages)" % sum(len(x) for x in ts), ts == py)
else:
    print("SKIP: remotion/node_modules not installed, so the TypeScript twin check was not run")

# ------------------------------------------------------------------ R9.3 presets
check("no preset: resolve gives None (today's render)", RP.resolve({}, "") is None and RP.resolve({}, "none") is None)
try:
    RP.resolve({}, "tiktok"); ok_ = False
except ValueError as e:
    ok_ = "unknown render preset" in str(e)
check("an unknown preset is a plain error", ok_)
yt = RP.resolve({}, "youtube")
check("youtube preset = the old render settings (h264, crf 18, full size, finish on, no frame limit)",
      RP.cli_flags(yt, 240, 24) == ["--codec=h264", "--crf=18"] and yt["aspect"] == "16x9" and yt["finish"])
gif = RP.resolve({}, "gif")
fl = RP.cli_flags(gif, 24 * 60, 24)
check("gif preset: gif codec, no crf, every 2nd frame, scaled, first 12 s only",
      fl == ["--codec=gif", "--scale=0.35", "--every-nth-frame=2", "--frames=0-287"] and not gif["finish"])
check("short film: --frames is left out when the film is shorter than max_seconds", "--frames=0-" not in " ".join(RP.cli_flags(gif, 100, 24)))
check("shorts / instagram are 9:16 with their own safe zones", RP.resolve({}, "shorts")["aspect"] == "9x16"
      and RP.resolve({}, "instagram")["portrait_layouts"]["safe"]["bottom"] == 0.25 and RP.resolve({}, "shorts")["portrait_layouts"]["safe"]["bottom"] == 0.22)
over = RP.resolve({"render_presets": {"shorts": {"crf": 99, "scale": "x", "codec": "av1", "portrait_layouts": {"safe": {"bottom": 0.3}}}}}, "shorts")
check("user overrides are validated (crf clamped, bad scale / codec fall back) and safe zones merge",
      over["crf"] == 51 and over["scale"] == 1.0 and over["codec"] == "h264" and over["portrait_layouts"]["safe"] == {"top": 0.12, "bottom": 0.3, "side": 0.08})
check("a preset's file never takes the normal file's name", RP.output_name(yt, False) == "recap_remotion_youtube.mp4" and RP.output_name(gif, False).endswith(".gif"))
cfg_ = {"portrait_layouts": {"safe": {"top": 0.1, "bottom": 0.1, "side": 0.1}}}
RP.apply_portrait_layouts(cfg_, RP.resolve({}, "instagram"))
check("apply_portrait_layouts patches the in-memory config", cfg_["portrait_layouts"]["safe"]["bottom"] == 0.25)
src = open(os.path.join(TPL, "timeline.py"), encoding="utf-8").read()
check("step_remotion keeps today's flags when no preset is given", 'codec_flags = ["--codec=h264", "--crf=18"]' in src and "*codec_flags" in src)

# ------------------------------------------------------------------ caption preview module (pure parts)
sw = CP.sample_words()
check("sample words: frames increase and every word has a duration", all(a["startFrame"] < b["startFrame"] for a, b in zip(sw, sw[1:])) and all(w["endFrame"] > w["startFrame"] for w in sw))
tlp_, spans, dur = CP.build_timeline({"captions": {"enabled": True}}, ["karaoke", "pill"], sw, 24, 1920, 1080, None)
check("preview timeline: one segment per look, each with its look as a per-segment override, back to back",
      [s["captions"] for s in tlp_["segments"]] == ["karaoke", "pill"] and spans["pill"] == dur and tlp_["totalFrames"] == 2 * dur)
pw = os.path.join(W, "pw"); os.makedirs(os.path.join(pw, "remotion_public"))
json.dump({"fps": 30, "segments": [{"id": "d_01", "words": [{"word": "Hi", "startFrame": 0, "endFrame": 5}]},
                                   {"id": "d_02", "words": [{"word": w, "startFrame": 30 + i * 9, "endFrame": 36 + i * 9} for i, w in enumerate("one two three four five".split())]}]},
          open(os.path.join(pw, "timeline.json"), "w"))
pws, sid = CP.project_words(pw, 24)
check("project words: the first segment with at least 4 words, re-timed to 24 fps and shifted to start at 0.3 s",
      sid == "d_02" and [w["word"] for w in pws] == "one two three four five".split() and pws[0]["startFrame"] == 7 and pws[1]["startFrame"] > pws[0]["startFrame"])

# ------------------------------------------------------------------ cancel mid-render and resume (R9.3), fake Remotion
if shutil.which("ffmpeg") and shutil.which("ffprobe"):
    studio2 = os.path.join(W, "S2"); prj = os.path.join(studio2, "Projects", "p"); rem = os.path.join(studio2, "remotion")
    for dd in (prj, os.path.join(rem, "src"), os.path.join(rem, "kit"), os.path.join(prj, "remotion_public", "clips"), os.path.join(prj, "scenes"), os.path.join(rem, "src", "generated")):
        os.makedirs(dd)
    open(os.path.join(studio2, "studio.py"), "w").write("")
    open(os.path.join(rem, "package.json"), "w").write("{}")
    open(os.path.join(rem, "src", "MovieRecap.tsx"), "w").write("// v1")
    open(os.path.join(rem, "src", "generated", "registry.ts"), "w").write("// g")
    json.dump({"sfx": {"enabled": False}}, open(os.path.join(prj, "config.json"), "w"))
    FR = [12, 18, 10, 20]; segs, start = [], 0
    for i, n in enumerate(FR):
        sid = "d_0%d" % (i + 1)
        open(os.path.join(prj, "remotion_public", "clips", sid + ".mp4"), "wb").write(os.urandom(3000) + bytes([i]))
        segs.append({"id": sid, "kind": "video", "startFrame": start, "durationFrames": n, "video": "clips/%s.mp4" % sid, "audio": "voice/%s.wav" % sid,
                     "origAudio": None, "text": "t", "words": [], "captions": None, "theme": None, "transition": "cut", "transitionFrames": 4,
                     "scene": {"type": "footage"}, "sfx": []}); start += n
    json.dump({"schema": 4, "fps": 24, "width": 160, "height": 90, "totalFrames": start, "theme": {}, "music": None, "sfx": [],
               "style": {"captions": {"enabled": True, "style": "karaoke"}}, "finish": None, "segments": segs}, open(os.path.join(prj, "timeline.json"), "w"))
    os.makedirs(os.path.join(prj, "remotion_public", "voice"))
    for i in range(4):
        open(os.path.join(prj, "remotion_public", "voice", "d_0%d.wav" % (i + 1)), "wb").write(os.urandom(2000))
    flog = os.path.join(W, "calls2.log")
    fpy = os.path.join(W, "fake2.py")
    open(fpy, "w").write(r'''
import json, os, subprocess, sys, time
a = sys.argv[1:]
out = a[4]
frames = next((x.split("=", 1)[1] for x in a if x.startswith("--frames=")), None)
codec = next((x.split("=", 1)[1] for x in a if x.startswith("--codec=")), "h264")
props = json.load(open(next(x.split("=", 1)[1] for x in a if x.startswith("--props="))))
fps, w, h = props["fps"], props["width"], props["height"]
log = open(os.environ["FAKE_LOG"], "a")
if codec == "aac":
    log.write("audio\n"); log.flush()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=%s" % (props["totalFrames"] / fps), "-c:a", "aac", "-f", "adts", out], check=True)
    sys.exit(0)
s, e = (map(int, frames.split("-")) if frames else (0, props["totalFrames"] - 1))
log.write("plate %d-%d\n" % (s, e)); log.flush()
if os.environ.get("FAKE_HANG_AT") == str(s):
    open(out, "wb").write(b"half a file")           # the renderer was killed while writing
    time.sleep(120)
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=%dx%d:r=%d,geq=r='mod((N+%d)*9,256)':g='mod((N+%d)*5,256)':b=100" % (w, h, fps, s, s),
                "-frames:v", str(e - s + 1), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "12", out], check=True)
''')
    fk = os.path.join(W, "fakenpx2")
    if os.name == "nt":                                 # Windows cannot run a /bin/sh script: use a .cmd wrapper
        fk += ".cmd"
        open(fk, "w").write('@"%s" "%s" %%*\r\n' % (sys.executable, fpy))
    else:
        open(fk, "w").write('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, fpy)); os.chmod(fk, os.stat(fk).st_mode | stat.S_IEXEC)
    env = dict(os.environ, R7_NPX=fk, FAKE_LOG=flog, FAKE_HANG_AT="30", PYTHONUTF8="1")        # plate 3 starts at frame 30 and hangs
    kw = {"start_new_session": True} if os.name != "nt" else {}
    p = subprocess.Popen([sys.executable, os.path.join(TPL, "r7_cache.py"), "--root", prj], env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, **kw)
    t0 = time.time()
    while time.time() - t0 < 60:
        if os.path.exists(flog) and "plate 30-39" in open(flog).read():
            break
        time.sleep(0.2)
    time.sleep(0.5)
    if os.name != "nt":                                 # the Studio's Stop button kills the whole tree
        os.killpg(os.getpgid(p.pid), signal.SIGKILL)
    else:
        subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"], capture_output=True)
    p.wait()
    cdir = os.path.join(prj, "plate_cache")
    idx = json.load(open(os.path.join(cdir, "index.json")))
    check("cancelled during plate 3: plates 1 and 2 are in the index, plate 3 is not", sorted(idx["segments"]) == ["d_01", "d_02"])
    check("... and the half-written file is on disk but not trusted", any(open(os.path.join(cdir, f), "rb").read() == b"half a file" for f in os.listdir(cdir) if f.startswith("d_03")))
    open(flog, "w").close()
    env2 = dict(env); env2.pop("FAKE_HANG_AT")
    r2 = subprocess.run([sys.executable, os.path.join(TPL, "r7_cache.py"), "--root", prj], env=env2, capture_output=True, text=True, timeout=240)
    done = [x for x in open(flog).read().split("\n") if x]
    check("resume: only plates 3 and 4 and the audio are rendered; plates 1 and 2 are reused", done == ["plate 30-39", "plate 40-59", "audio"] or done == ["plate 30-39", "plate 40-59", "audio"][:3] and r2.returncode == 0)
    outp = os.path.join(prj, "recap_remotion_cached.mp4")
    check("resume: the joined film exists, the half file is gone and the length is right (probed)",
          r2.returncode == 0 and os.path.isfile(outp) and not any(open(os.path.join(cdir, f), "rb").read() == b"half a file" for f in os.listdir(cdir) if f.endswith(".mp4"))
          and abs(float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", outp], capture_output=True, text=True).stdout) - sum(FR) / 24) < 0.1)
else:
    print("SKIP: ffmpeg not found (cancel/resume check)")

print("\nALL %d CHECKS PASSED" % n_ok)
