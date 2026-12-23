"""F5a checks (the Edit module's read-only timeline: lanes, block times that match the build, voice lanes, inspector data, switch, API and
Studio wiring, and that nothing is ever written): python tests/test_f5a.py
Needs ffmpeg + ffprobe. The 'tone' engine stands in for a real voice; no network."""
import hashlib, json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "..")
STUDIO = os.path.join(TPL, "..", "studio.py")
WEB = os.path.join(TPL, "..", "web")
sys.path.insert(0, TPL)
n_ok = 0


def check(name, cond):
    global n_ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    n_ok += 1


if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
    print("SKIP F5a: ffmpeg / ffprobe not found")
    sys.exit(0)
import edit_schema as S, edit_revisions as R, edit_sources as ES, edit_api as EA, edit_tracks as T, edit_timeline as TL, edit_voice as V

W = tempfile.mkdtemp()


def ff(*a):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + list(a), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


ff("-f", "lavfi", "-i", "color=c=blue:size=1280x720:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "10", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", os.path.join(W, "talk.mp4"))
ff("-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100", "-t", "20", os.path.join(W, "bed.wav"))
ff("-f", "lavfi", "-i", "color=c=green:size=640x480", "-frames:v", "1", os.path.join(W, "pic.png"))
P = os.path.join(W, "proj")
shutil.copytree(TPL, P, ignore=shutil.ignore_patterns("tests", "__pycache__"))
FPS = 30
src = {}
for f in ("talk.mp4", "bed.wav", "pic.png"):
    s, why = ES.register(P, os.path.join(W, f), FPS)
    src[f] = s["id"]
sid, bid, pid_ = src["talk.mp4"], src["bed.wav"], src["pic.png"]
ES.transcribe(P, sid, hook=lambda p, m, l: [(0.5 + i * 0.4, 0.8 + i * 0.4, "word%d" % i) for i in range(20)], fps_default=FPS)
cfgp = os.path.join(P, "config.json")
cfg = json.load(open(cfgp))
cfg.setdefault("edit", {})["enabled"] = True
json.dump(cfg, open(cfgp, "w"), indent=2)


def put(items, **kw):
    ed = S.load(P, FPS)
    ed["items"] = items
    ed.update(kw)
    return R.commit(P, ed, "you", fps_default=FPS, autolock=False)["edit"]


def digest():
    h = hashlib.sha1()
    for base, _d, files in sorted(os.walk(P)):
        for f in sorted(files):
            if f.endswith((".json", ".bak")):
                h.update(open(os.path.join(base, f), "rb").read())
    return h.hexdigest()


# ------------------------------------------------------------------ empty edit
m = TL.model(P, FPS)
check("an empty edit gives an empty model, not an error", m["empty"] and m["total"] == 0 and [l["id"] for l in m["lanes"]][0] == "V1")

# ------------------------------------------------------------------ a full edit
put([{"id": "i_001", "track": "V1", "src": sid, "in": 0, "out": 4, "by": "you", "lock": True},
     {"id": "i_002", "track": "V1", "src": pid_, "dur": 3, "by": "llm"},
     {"id": "i_003", "track": "V1", "src": sid, "in": 5, "out": 9, "speed": 2, "by": "llm"},
     {"id": "i_010", "track": "V2", "kind": "clip", "src": pid_, "dur": 1.5, "at": 1.0, "by": "you"},
     {"id": "i_011", "track": "G1", "kind": "scene", "brief": "big number", "anchor": {"word": sid + ":3", "offset": 0}, "dur": 1.5, "by": "you"},
     {"id": "i_012", "track": "G1", "kind": "captions", "look": "pill", "at": 0.5, "dur": 2, "by": "llm"},
     {"id": "i_013", "track": "C1", "kind": "character", "character": "bob", "pos": "left", "speaker": True, "at": 0.2, "dur": 2, "by": "you"},
     {"id": "i_014", "track": "A2", "kind": "music", "src": bid, "in": 0, "at": 0, "vol": 0.3, "by": "you"},
     {"id": "i_015", "track": "A3", "kind": "sfx", "sound": "impact/hit-01", "anchor": {"word": sid + ":5", "offset": 0}, "by": "you"}])
before = digest()
m = TL.model(P, FPS)
rows = S.rows(S.load(P, FPS), FPS)
ids = {l["id"]: [b["id"] for b in l["blocks"]] for l in m["lanes"]}
check("every lane has its blocks: " + json.dumps(ids), ids["V1"] == ["i_001", "i_002", "i_003"] and ids["V2"] == ["i_010"] and ids["G1s"] == ["i_011"] and ids["G1c"] == ["i_012"] and ids["C1"] == ["i_013"] and ids["A2"] == ["i_014"] and ids["A3"] == ["i_015"])
check("V1 block times are the build's ripple times (edit_schema.rows), no gaps",
      all(abs(b["start"] - r["start"]) < 1e-3 and abs(b["end"] - (r["start"] + r["seconds"])) < 1e-3 for b, r in zip(m["lanes"][0]["blocks"], rows)) and m["total"] == round(sum(r["seconds"] for r in rows), 3))
check("a 4 s cut at 2x is 2 s long on the timeline", abs(TL.find_block(m, "i_003")["end"] - TL.find_block(m, "i_003")["start"] - 2.0) < 1e-3)
pl = T.place(S.load(P, FPS), P, FPS)
want = {p["item"]["id"]: (p["start"] / float(FPS), p["end"] / float(FPS)) for p in pl.items}
check("other tracks are placed exactly where edit_tracks.place puts them",
      all(abs(TL.find_block(m, k)["start"] - v[0]) < 1e-3 and abs(TL.find_block(m, k)["end"] - v[1]) < 1e-3 for k, v in want.items()))
sc = TL.find_block(m, "i_011")
check("the scene pinned to word 3 starts on that word (film %.2fs)" % sc["start"], abs(sc["start"] - (0.5 + 3 * 0.4)) < 0.05 and sc["anchor"]["word"] == sid + ":3")
sfx = TL.find_block(m, "i_015")
check("a sound effect is a point (start = end) on its word", sfx["point"] and sfx["start"] == sfx["end"] and abs(sfx["start"] - 2.5) < 0.05)
b1 = TL.find_block(m, "i_001")
check("block carries what the inspector needs: lock, by, source, range, first words",
      b1["lock"] and b1["by"] == "you" and b1["src_name"] == "talk.mp4" and b1["src_in"] == 0 and b1["src_out"] == 4 and b1["words"].startswith("word0 word1"))
check("a locked / unlocked flag is per item", not TL.find_block(m, "i_002")["lock"] and TL.find_block(m, "i_002")["by"] == "llm")
check("a still has no words and no A1 sound; the talking clips have an original-sound block", TL.find_block(m, "i_002")["words"] == "" and ids["A1"] == ["i_001", "i_003"] and not ids["A1o"])
check("the span covers music that runs to the end of the film", m["span"] >= m["total"] and TL.find_block(m, "i_014")["end"] <= m["total"] + 1e-3)
check("music keeps its source and volume for the inspector", TL.find_block(m, "i_014")["src"] == bid and TL.find_block(m, "i_014")["vol"] == 0.3)
check("reading the timeline wrote nothing (edit.json, revisions, config, .bak all unchanged)", digest() == before)

# ------------------------------------------------------------------ a word that is cut out: the note is carried
ed = S.load(P, FPS)
ed["items"][0]["out"] = 1.0                                    # word 3 (1.7 s) now falls in no kept range of s1 until item 3 starts at 5 s
R.commit(P, ed, "you", fps_default=FPS, autolock=False)
m2 = TL.model(P, FPS)
check("a snapped anchor still has a block and the placement note is in the model", TL.find_block(m2, "i_011") is not None and any("i_011" in n for n in m2["notes"]))

# ------------------------------------------------------------------ replacement voice lanes (F4): slot length, muted original, states
put([{"id": "i_001", "track": "V1", "src": sid, "in": 0, "out": 6, "by": "you", "voice": "tts:tone"},
     {"id": "i_002", "track": "V1", "src": sid, "in": 6, "out": 9, "by": "you"}])
m = TL.model(P, FPS)
va = TL.find_block(m, "i_001")
check("voice not made yet: its A1 block says missing, and the muted original lane has the item",
      [b["voice_state"] for b in m["lanes"][1]["blocks"]][0] == "missing" and [b["id"] for b in m["lanes"][2]["blocks"]] == ["i_001"])
r = subprocess.run([sys.executable, "recap.py", "edit_voice"], cwd=P, capture_output=True, text=True, encoding="utf-8", errors="replace")
ed = S.load(P, FPS)
m = TL.model(P, FPS)
vb = [b for b in m["lanes"][1]["blocks"] if b["id"] == "i_001"][0]
vd = ed["items"][0]["voice_dur"]
check("made voice within 15%% of the picture: ready, the slot stays the 6 s picture and the voice is stretched (tempo %.2f)" % vb["tempo"],
      r.returncode == 0 and vb["voice_state"] == "ready" and abs(vb["end"] - 6.0) < 0.04 and not vb["grow"] and vb["tempo"] < 1.0)
ed["items"][0]["voice_fit"] = "grow"
R.commit(P, ed, "you", fps_default=FPS, autolock=False)
m = TL.model(P, FPS)
vb = [b for b in m["lanes"][1]["blocks"] if b["id"] == "i_001"][0]
check("with 'grow' the V1 block and the A1 block are the VOICE slot (%.2fs), not the 6 s picture (never picture_seconds)" % vd,
      abs(vb["end"] - vd) < 0.04 and abs(TL.find_block(m, "i_001")["end"] - vd) < 0.04 and vb["grow"] and vd < 5.9)
check("the second block follows the first one at the voice's end (ripple)", abs(TL.find_block(m, "i_002")["start"] - vd) < 0.04)
ed["items"][0]["say"] = "something else entirely"
R.commit(P, ed, "you", fps_default=FPS, autolock=False)
m = TL.model(P, FPS)
check("after the text changes the voice block says stale and is drawn as a warning (voice_state)", [b for b in m["lanes"][1]["blocks"] if b["id"] == "i_001"][0]["voice_state"] == "stale")

# ------------------------------------------------------------------ API, switch, Studio wiring
res = EA.timeline(P)
check("API: the model plus the switch (off by default)", res.get("lanes") and res["enabled"] is False and res["fps"] == FPS and "error" not in res)
EA.update(P, {"action": "timeline_switch", "value": True})
check("the switch is config.json edit.timeline and EA.view reports it", json.load(open(cfgp))["edit"]["timeline"] is True and EA.view(P)["settings"]["timeline"] is True and EA.timeline(P)["enabled"] is True)
EA.update(P, {"action": "timeline_switch", "value": False})
check("switching off again", json.load(open(cfgp))["edit"]["timeline"] is False and json.load(open(cfgp))["edit"]["enabled"] is True)
st = open(STUDIO, encoding="utf-8").read()
check("Studio serves /edit_timeline.js, answers ?timeline=1, and ships the module with the engine files", '"/edit_timeline.js"' in st and 'q1(qs, "timeline"' in st and '"edit_timeline.py"' in st)
html = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
check("index.html loads edit_timeline.js after edit.js", html.index("/edit.js") < html.index("/edit_timeline.js"))
js = open(os.path.join(WEB, "edit_timeline.js"), encoding="utf-8").read()
check("F5a rule kept: the timeline file reads with apiGet; its only direct writes are the two switches (edits go through edAct)", js.count("apiPost(") == 2 and "timeline_switch" in js and "timeline_edit_switch" in js)
pv = open(os.path.join(WEB, "preview.js"), encoding="utf-8").read()
check("preview.js exposes pvJumpSec and announces pv-frame", "window.pvJumpSec" in pv and '"pv-frame"' in pv)
check("edit.js mounts the timeline after each redraw", "edTimelineMount" in open(os.path.join(WEB, "edit.js"), encoding="utf-8").read())
print("F5a: %d checks passed" % n_ok)
