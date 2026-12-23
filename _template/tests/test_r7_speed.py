"""R7 speed-feature checks: python tests/test_r7_speed.py   (stdlib only; no Remotion needed: a fake renderer stands in)"""
import io, contextlib, json, os, stat, sys, tempfile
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

import r7_bench as B

def timeline():
    segs = []
    for i, t in enumerate(("custom", "footage", "keywords", "custom")):
        segs.append({"id": f"d_0{i+1}", "frames": 120, "scene": {"type": t, "file": "x"} if t == "custom" else {"type": t}, "captions": None})
    return {"schema": 4, "fps": 24, "width": 1920, "height": 1080, "totalFrames": 480, "segments": segs,
            "finish": {"grade": {"saturate": 1.1}, "vignette": 0.25, "grain": 0.2}, "style": {"captions": {"enabled": True, "style": "karaoke"}}}

# ---- T3 variants
tl = timeline()
v = B.make_variant(tl, "nofinish")
check("nofinish drops the finish and keeps scenes", v["finish"] is None and v["segments"][0]["scene"]["type"] == "custom")
v = B.make_variant(tl, "noscenes")
check("noscenes makes every segment plain footage and keeps the finish", all(s["scene"] == {"type": "footage"} for s in v["segments"]) and v["finish"])
v = B.make_variant(tl, "bare")
check("bare drops both", v["finish"] is None and all(s["scene"]["type"] == "footage" for s in v["segments"]))
v = B.make_variant(tl, "nocaptions")
check("nocaptions switches the film style and every segment off", v["style"]["captions"]["enabled"] is False and all(s["captions"] == "off" for s in v["segments"]))
check("full is an equal copy", B.make_variant(tl, "full") == tl and B.make_variant(tl, "full") is not tl)
B.make_variant(tl, "bare")
check("the source timeline is never modified", tl["finish"] and tl["segments"][0]["scene"]["type"] == "custom" and tl["segments"][0]["captions"] is None)
try:
    B.make_variant(tl, "nope"); ok = False
except ValueError:
    ok = True
check("an unknown variant is refused", ok)
check("frame_range: whole film", B.frame_range(tl, 0) is None and B.frame_range(tl, 99) is None)
check("frame_range: first 10 s at 24 fps = frames 0-239", B.frame_range(tl, 10) == "0-239")
d = B.describe(tl)
check("describe counts the pictures", d["pictures"] == {"custom": 2, "footage": 1, "keywords": 1} and d["finish"] and d["captions"])
cmd = B.render_command("npx", "r", "o.mp4", "p.json", "pub", 2, 1024, "0-239", "chrome.exe")
check("render command carries props, concurrency, frames and the browser", "--props=p.json" in cmd and "--concurrency=2" in cmd and "--frames=0-239" in cmd and "--browser-executable=chrome.exe" in cmd)
lines = B.summarize({"nofinish": 80.0, "full": 100.0, "noscenes": 60.0, "bare": 40.0}, {"frames": 480, "fps": 24})
text = "\n".join(lines)
check("summary names finish and scene cost", "Finish" in text and "about 20 s = 20%" in text and "Scenes cost about 40 s = 40%" in text and "-20%" in text)

# ---- end to end with a fake renderer (sleeps longer for the 'heavy' variants, writes the output file)
w = tempfile.mkdtemp()
proj = os.path.join(w, "Studio", "Projects", "p"); os.makedirs(proj)
rem = os.path.join(w, "Studio", "remotion"); os.makedirs(rem)
open(os.path.join(w, "Studio", "studio.py"), "w").write("")
open(os.path.join(rem, "package.json"), "w").write("{}")
os.makedirs(os.path.join(proj, "remotion_public"))
json.dump(tl, open(os.path.join(proj, "timeline.json"), "w"))
before = open(os.path.join(proj, "timeline.json"), "rb").read()
open(os.path.join(proj, "recap_remotion.mp4"), "wb").write(b"KEEP")
fake_py = os.path.join(w, "fake_render.py")              # a Python fake so it runs on Windows as well as Linux / macOS
open(fake_py, "w").write(r'''
# args: remotion render src/index.ts MovieRecap OUT --props=FILE ...
import json, sys, time
a = sys.argv[1:]
out = a[4]
props = next(x.split("=", 1)[1] for x in a if x.startswith("--props="))
print("Rendered 1/10"); print("Rendered 1/10"); print("Rendered 10/10"); sys.stdout.flush()
t = json.load(open(props))
time.sleep(0.05 + (0.15 if t.get("finish") else 0) + 0.05 * sum(1 for s in t["segments"] if s["scene"]["type"] != "footage"))
open(out, "wb").write(b"mp4")
''')
fake = os.path.join(w, "fakenpx")
if os.name == "nt":
    fake += ".cmd"
    open(fake, "w").write('@"%s" "%s" %%*\r\n' % (sys.executable, fake_py))
else:
    open(fake, "w").write('#!/bin/sh\nexec "%s" "%s" "$@"\n' % (sys.executable, fake_py))
    os.chmod(fake, os.stat(fake).st_mode | stat.S_IEXEC)
os.environ["R7_NPX"] = fake
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    rc = B.main(["--root", proj, "--all"])
out = buf.getvalue()
check("end to end: exit code 0", rc == 0)
check("end to end: the report has all five variants", all(n in out.split("T3 RESULT")[1] for n in B.ALL_SET))
check("end to end: repeated progress lines are collapsed (none printed)", "Rendered" not in out.replace("last progress: Rendered", ""))
check("end to end: timeline.json is byte-identical afterwards", open(os.path.join(proj, "timeline.json"), "rb").read() == before)
check("end to end: recap_remotion.mp4 untouched", open(os.path.join(proj, "recap_remotion.mp4"), "rb").read() == b"KEEP")
check("end to end: bench renders are deleted, reports kept", not [f for f in os.listdir(os.path.join(proj, "bench")) if f.endswith(".mp4")]
      and os.path.isfile(os.path.join(proj, "bench", "t3_report.txt")) and len(open(os.path.join(proj, "bench", "t3_runs.jsonl")).read().splitlines()) == 5)
r = json.loads
secs = {x["variant"]: x["seconds"] for x in map(r, open(os.path.join(proj, "bench", "t3_runs.jsonl")).read().splitlines())}
check("end to end: the heavier variants measured slower than 'bare'", secs["full"] > secs["nofinish"] > secs["bare"] and secs["full"] > secs["noscenes"])
os.remove(os.path.join(proj, "timeline.json"))
with contextlib.redirect_stdout(io.StringIO()) as b2:
    rc2 = B.main(["--root", proj])
check("no timeline.json gives a plain message and exit 2", rc2 == 2 and "Build timeline.json" in b2.getvalue())

# ---- finish parts (--parts)
_tl = {"totalFrames": 240, "fps": 24, "segments": [{"scene": {"type": "custom"}}],
       "finish": {"grade": {"saturate": 1.1, "contrast": 1.08, "warmth": 0.15}, "vignette": 0.25, "grain": 0.2, "grainFile": "film/grain.png"}}
_g = B.make_variant(_tl, "nograde")["finish"]
check("nograde drops saturate/contrast, keeps warmth, vignette, grain", "saturate" not in _g["grade"] and "contrast" not in _g["grade"] and _g["grade"]["warmth"] == 0.15 and _g["vignette"] == 0.25 and _g["grain"] == 0.2)
_w = B.make_variant(_tl, "nowarmth")["finish"]
check("nowarmth drops only warmth", "warmth" not in _w["grade"] and _w["grade"]["saturate"] == 1.1 and _w["grain"] == 0.2)
check("novignette drops only the vignette", "vignette" not in B.make_variant(_tl, "novignette")["finish"] and B.make_variant(_tl, "novignette")["finish"]["grain"] == 0.2)
check("nograin drops only the grain", "grain" not in B.make_variant(_tl, "nograin")["finish"] and B.make_variant(_tl, "nograin")["finish"]["vignette"] == 0.25)
check("variants never change the original timeline", _tl["finish"]["grain"] == 0.2 and "saturate" in _tl["finish"]["grade"])
check("a timeline with no finish survives the part variants", B.make_variant({"segments": [], "finish": None}, "nograin")["finish"] is None)
_l = B.summarize({"full": 100.0, "nofinish": 50.0, "nograde": 80.0, "nograin": 70.0}, {"frames": 240, "fps": 24})
check("summary names the cost of each finish part", any("Inside the finish" in x and "grade +20 s" in x and "grain +30 s" in x for x in _l))
print(f"\n{n_ok} checks passed")
