"""R7 fix checks (test report of Nov 2): python tests/test_r7.py   (needs ffmpeg for the media checks)"""
import json, os, shutil, subprocess, sys, tempfile, types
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

import authoring, scenes, sfx, sheets_scenes, wordtimes, finish

# 1. theme.json written by Notepad (BOM) or PowerShell (UTF-16) must be read, not silently ignored
body = json.dumps({"finish": {"grade": {"saturate": 1.1, "contrast": 1.08, "brightness": 0.98, "warmth": 0.15}, "vignette": 0.25, "grain": 0.2}})
d = tempfile.mkdtemp()
for label, raw in (("plain utf-8", body.encode()), ("utf-8 BOM", b"\xef\xbb\xbf" + body.encode()), ("utf-16", b"\xff\xfe" + body.encode("utf-16-le"))):
    open(os.path.join(d, "theme.json"), "wb").write(raw)
    t = sfx.load_theme_json(d)
    fin, msgs = finish.from_theme(t)
    check(f"finish reaches the timeline from a {label} theme.json", fin and fin["grade"]["saturate"] == 1.1 and fin["grain"] == 0.2)
    for mod in (authoring, scenes, sheets_scenes):
        check(f"  {mod.__name__}._read_json reads {label}", "finish" in mod._read_json(os.path.join(d, "theme.json"), {}))
    check(f"  wordtimes._read_json reads {label}", "finish" in (wordtimes._read_json(os.path.join(d, "theme.json")) or {}))
open(os.path.join(d, "theme.json"), "w").write('{"finish": {"grain": 0.2,}}')       # trailing comma
import io, contextlib
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    t = sfx.load_theme_json(d)
check("a broken theme.json gives a visible warning, not silence", t == {} and "theme.json" in buf.getvalue() and "could not be read" in buf.getvalue())
check("a missing file stays silent", sfx._read_json(os.path.join(d, "nope.json"), 5) == 5)

# 2. sound range
have_ffmpeg = shutil.which("ffmpeg") is not None
lib = sfx.Library(os.path.join(TPL, "..", "sfx_library"))
if have_ffmpeg and lib.entries:
    e = next(x for x in lib.entries if x["duration"] > 1.0)
    r = lib.range_of(e, 0.2, 0.8)
    check("range entry has the chosen length", abs(r["duration"] - 0.6) < 0.01 and lib.usable(r))
    check("range entry is found again by id (the mixer needs this)", lib.get(r["id"])["duration"] == r["duration"])
    check("range too short is refused", lib.range_of(e, 0.5, 0.52) is None)
    check("whole sound returns the original", lib.range_of(e, 0, e["duration"])["id"] == e["id"])
    check("range is clamped to the sound", lib.range_of(e, -3, 99)["id"] == e["id"])
    check("picks carry a range dict", isinstance(sfx.load_picks(d)["range"], dict))
    shutil.rmtree(os.path.join(lib.root, "_ranges"), ignore_errors=True)
else:
    print("SKIP sound range (no ffmpeg / library)")

# 3. caption validation in the timeline builder
import timeline
cfg = {"captions": {"position": "sideways", "highlight_mode": "glow", "background": "pill", "color": "red", "highlight": "#00ff88", "size": 9}}
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    st = timeline.style_from_cfg(types.SimpleNamespace(CFG=cfg))
c = st["captions"]
check("bad caption values are replaced with a message", c["position"] == "bottom" and "highlight_mode" not in c and "color" not in c and c["size"] == 2.0 and "[!]" in buf.getvalue())
check("good caption values are kept", c["background"] == "pill" and c["highlight"] == "#00ff88")

# 4. render output lock (EPERM)
out = os.path.join(d, "recap_remotion.mp4")
open(out, "wb").write(b"x")
check("free output: file removed, same name", timeline._free_output(out) == out and not os.path.exists(out))
check("free output: nothing there is fine", timeline._free_output(out) == out)

# 5. console encoding
src = open(os.path.join(TPL, "recap.py"), encoding="utf-8").read()
check("engine switches its console to UTF-8", "def _utf8_console" in src and "_utf8_console()" in src)
check("studio launches jobs with UTF-8", 'env["PYTHONIOENCODING"] = "utf-8"' in open(os.path.join(TPL, "..", "studio.py"), encoding="utf-8").read())
buf = subprocess.run([sys.executable, "-c", "import sys;sys.stdout.reconfigure(encoding='cp1252');print('x')"], capture_output=True)
try:
    "Mushi-shi \u30e0\u30b7".encode("cp1252")
    crashed = False
except UnicodeEncodeError:
    crashed = True
check("(the original crash is reproducible: cp1252 cannot print the track title)", crashed)

# 6. exports keep the original media
if have_ffmpeg:
    w = tempfile.mkdtemp()
    os.chdir(w)
    json.dump({"fps": 24, "width": 1280, "height": 720}, open("config.json", "w"))
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=10:s=320x180:r=24", "-f", "lavfi", "-i", "sine=d=10",
                    "-shortest", "-pix_fmt", "yuv420p", "src.mp4"], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=2:s=320x180:r=24", "-pix_fmt", "yuv420p", "silent.mp4"], check=True)
    W_SRC, W_SIL = os.path.abspath("src.mp4"), os.path.abspath("silent.mp4")     # recap.py changes the working folder when imported
    sys.argv = ["recap.py", "check"]
    import importlib
    try:
        import recap
    except SystemExit:
        recap = None
    if recap is None:
        print("SKIP export checks (recap.py needs a full project to import)")
    else:
        recap.CFG = {"fps": 24}
        mk = lambda sid, f, start, fr: {"id": sid, "kind": "video", "media": {"file": f, "start": start, "kind": "video"},
              "video_file": os.path.join(w, "clip_" + sid + ".mp4"), "audio_file": os.path.join(w, "v_" + sid + ".wav"), "frames": fr,
              "orig_file": None, "gfx_file": None, "char_file": None, "char_name": "", "caption": "", "rank": None, "chapter": "", "text": ""}
        items = [mk("a", W_SRC, 3.0, 48), mk("b", W_SRC, 6.5, 24), mk("c", W_SIL, 0.5, 24)]
        refs = recap.source_refs(items)
        check("three originals found", len(refs) == 3)
        check("in points come from the real cut", [round(r["in_s"], 1) for r in refs] == [3.0, 6.5, 0.5])
        check("audio presence is real (silent file has none)", [r["has_audio"] for r in refs] == [True, True, False])
        recap.FPS = 24
        recap.XML_OUT = os.path.join(w, "t.xml")
        total, _ = recap.write_premiere_xml(items, None)
        xml = open(recap.XML_OUT, encoding="utf-8").read()
        import xml.etree.ElementTree as ET
        root = ET.fromstring(xml.split("<!DOCTYPE xmeml>")[1])
        v = root.find(".//media/video").findall("track")
        a = root.find(".//media/audio").findall("track")
        src_v = v[-1]
        check("a hidden source video track exists", src_v.find("enabled").text == "FALSE" and len(src_v.findall("clipitem")) == 3)
        c1 = src_v.findall("clipitem")[0]
        check("source clip keeps the uncut file length and the real in/out", c1.find("in").text == "72" and c1.find("out").text == "120" and c1.find("duration").text == "240")
        check("source clip starts where the edit does", [c.find("start").text for c in src_v.findall("clipitem")] == ["0", "48", "72"])
        check("source clips are disabled", all(c.find("enabled").text == "FALSE" for c in src_v.findall("clipitem")))
        check("source audio track has 2 clips (silent file skipped)", len(a[-1].findall("clipitem")) == 2 and a[-1].find("enabled").text == "FALSE")
        check("the edit tracks are untouched", v[0].find("enabled").text == "TRUE" and len(v[0].findall("clipitem")) == 3)
        recap.CFG = {"fps": 24, "exports": {"source_media": False}}
        check("exports.source_media=false switches it off", recap.source_refs(items) == [])
        recap.CFG = {"fps": 24}
        text_total, problems = recap.write_videopad_project(items, None, out=os.path.join(w, "t.vpj"))
        vpj = open(os.path.join(w, "t.vpj"), encoding="utf-8").read()
        check("videopad bin lists the originals", vpj.count("SOURCE%20src.mp4") >= 1 and "SOURCE%20silent.mp4" in vpj)
        check("videopad project still passes its own consistency check", problems == [])
else:
    print("SKIP export checks (no ffmpeg)")

# F2 (Nov 22 demo run): a Remotion render in the project folder must never be picked as "the film"
import recap as _recap
_d = tempfile.mkdtemp()
_big = lambda n, k: open(os.path.join(_d, n), "wb").write(b"x" * k)
_big("film.mp4", 1000)                                  # the film is the SMALLEST video on purpose
for _n in ("recap_remotion.mp4", "recap_remotion_9x16.mp4", "recap_remotion_old_20261122-101500.mp4",
           "recap_remotion_20261122-101500.mp4", "Recap_Remotion.MP4", "recap_final.mp4", "tiktok_01.mp4"):
    _big(_n, 5000)
_cwd = os.getcwd()
try:
    os.chdir(_d)
    _got = _recap._largest_video_in(".")
    check("F2: the film wins over every recap_remotion* output, recap_final and tiktok_*", _got == "film.mp4")
    os.remove("film.mp4")
    check("F2: with only outputs in the folder there is no default source", _recap._largest_video_in(".") is None)
finally:
    os.chdir(_cwd)

# F5: Remotion's repeated "Rendered n/N" lines collapse in the Studio log
import importlib.util as _iu
_sp = _iu.spec_from_file_location("studio_mod", os.path.join(TPL, "..", "studio.py"))
_st = _iu.module_from_spec(_sp); _sp.loader.exec_module(_st)
_m = _st._RENDER_LINE
check("F5: render-progress pattern matches Rendered / Encoded lines", _m.match("Rendered 12/514") and _m.match("  Encoded 3/514, time remaining: 2m") and not _m.match("[+] Loudness: -11.3 LUFS"))

print(f"\n{n_ok} checks passed")
