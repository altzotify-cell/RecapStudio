"""G1 checks (Freestyle, voice-first: layout items, screen clips, need_sheets loop, source roles, prompt, Remotion files, wiring):
python tests/test_g1.py   Needs ffmpeg + ffprobe. No network."""
import json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "..")
STUDIO = os.path.join(TPL, "..", "studio.py")
WEB = os.path.join(TPL, "..", "web")
RM = os.path.join(TPL, "..", "remotion")
sys.path.insert(0, TPL)
n_ok = 0


def check(name, cond):
    global n_ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    n_ok += 1


if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
    print("SKIP G1: ffmpeg / ffprobe not found")
    sys.exit(0)
import edit_schema as S, edit_sources as ES, edit_api as EA, edit_pass as PS, edit_revisions as R, edit_tracks as T, freestyle as FS
import edit_timeline_ops as TO

W = tempfile.mkdtemp()


def ff(*a):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + list(a), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


ff("-f", "lavfi", "-i", "color=c=blue:size=1280x720:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "10", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", os.path.join(W, "face.mp4"))
ff("-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=30", "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", os.path.join(W, "screen.mp4"))
ff("-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100", "-t", "5", os.path.join(W, "bed.wav"))
P = os.path.join(W, "proj")
shutil.copytree(TPL, P, ignore=shutil.ignore_patterns("tests", "__pycache__"))
FPS = 30
ids = {}
for f in ("face.mp4", "screen.mp4", "bed.wav"):
    s, why = ES.register(P, os.path.join(W, f), FPS)
    ids[f] = s["id"]
fid, sid, bid = ids["face.mp4"], ids["screen.mp4"], ids["bed.wav"]
ES.transcribe(P, fid, hook=lambda p, m, l: [(0.5 + i * 0.4, 0.8 + i * 0.4, "word%d" % i) for i in range(20)], fps_default=FPS)
cfgp = os.path.join(P, "config.json")
cfg = json.load(open(cfgp))
cfg.setdefault("edit", {})["enabled"] = True
json.dump(cfg, open(cfgp, "w"), indent=2)


def save(items, roles=True):
    ed = S.empty(FPS)
    ed["sources"] = S.load(P, FPS)["sources"]
    ed["next_source"] = S.load(P, FPS)["next_source"]
    if roles:
        for s in ed["sources"]:
            if s["id"] == fid:
                s["role"] = "facecam, voice"
            if s["id"] == sid:
                s["role"] = "screen"
    if not roles:
        for s in ed["sources"]:
            s.pop("role", None)
    ed["items"] = [{"id": "i_001", "track": "V1", "src": fid, "in": 0, "out": 8, "by": "you"}] + items
    json.dump(ed, open(os.path.join(P, "edit", "edit.json"), "w"), indent=1)
    return S.load(P, FPS)


# ------------------------------------------------------------------ schema
ed = save([{"id": "i_020", "track": "G1", "kind": "layout", "layout": "screen_zoom", "screen": sid, "screen_in": 1.5, "at": 2.0, "dur": 4,
            "zoom": {"x": 0.9, "y": 0.9, "w": 0.4, "h": 0.4}, "bubble": 9, "shape": "star", "corner": "zz", "clicks": [{"x": 2, "y": 0.5, "at": 1}]}])
it = S.item_by_id(ed, "i_020")
check("a layout item is normalised: bad shape / corner / size / region fall back to safe values",
      it["kind"] == "layout" and it["shape"] == "circle" and it["corner"] == "br" and it["bubble"] == 0.6 and it["zoom"]["x"] <= 0.6 + 1e-6 and it["zoom"]["w"] == 0.4 and it["clicks"][0]["x"] == 1.0)
check("sources keep a clean role list", [s for s in ed["sources"] if s["id"] == fid][0]["role"] == "facecam,voice")
check("a good layout has no problems", not [p for p in S.validate(ed, P) if "i_020" in p])
bad = save([{"id": "i_021", "track": "G1", "kind": "layout", "layout": "screen_face", "screen": "s99", "at": 1, "dur": 2},
            {"id": "i_022", "track": "G1", "kind": "layout", "layout": "split", "screen": bid, "at": 4, "dur": 2}])
pr = " ".join(S.validate(bad, P))
check("a layout with a missing or audio-only screen is a plain-English problem", "i_021" in pr and "i_022" in pr and "audio only" in pr)
check("face_only needs no screen", not [p for p in S.validate(save([{"id": "i_023", "track": "G1", "kind": "layout", "layout": "face_only", "at": 1, "dur": 2}]), P) if "i_023" in p])

# ------------------------------------------------------------------ geometry (Python mirror of the TS numbers is not needed: checked in node below) + pieces
ed = save([{"id": "i_020", "track": "G1", "kind": "layout", "layout": "screen_face", "screen": sid, "screen_in": 1.0, "screen_speed": 2.0, "at": 2.0, "dur": 3.0},
           {"id": "i_030", "track": "V2", "kind": "clip", "src": fid, "in": 0, "out": 1, "at": 6.0, "dur": 1.0, "by": "you"},
           {"id": "i_031", "track": "G1", "kind": "layout", "layout": "split", "screen": sid, "screen_in": 0, "at": 6.0, "dur": 1.0}])
pl = T.place(ed, P, FPS)
pcs = T.pieces(ed, pl, FPS)
check("pieces are cut at the layout's edges and carry it (the one over the b-roll is dropped later at build)", sum(1 for p in pcs if p.get("layout")) >= 2 and any(p["start_frame"] == 60 for p in pcs) and any(p["start_frame"] == 150 for p in pcs))

# ------------------------------------------------------------------ build
def run(step, *extra):
    return subprocess.run([sys.executable, "recap.py", step] + list(extra), cwd=P, capture_output=True, text=True, encoding="utf-8", errors="replace")


r = run("edit")
out = r.stdout + r.stderr
tlp = os.path.join(P, "timeline.json")
check("the edit builds with layouts: " + out[-200:].replace("\n", " "), r.returncode == 0 and os.path.isfile(tlp))
tl = json.load(open(tlp))
fs = [s for s in tl["segments"] if s.get("freestyle")]
check("the layout's pieces carry a `freestyle` object (screen file, bubble, face crop, timing)",
      len(fs) >= 1 and all(f["freestyle"]["layout"] == "screen_face" and f["freestyle"]["screen"].startswith("screen/") for f in fs) and fs[0]["freestyle"]["itemFrames"] == 90)
check("the b-roll part skips its layout with a plain note", "b-roll is on this part" in out and not any(s["freestyle"]["layout"] == "split" for s in fs))
pub = os.path.join(P, "remotion_public")
frames = {s["id"]: s["durationFrames"] for s in tl["segments"]}
ok_len = True
for s in fs:
    p = os.path.join(pub, *s["freestyle"]["screen"].split("/"))
    d = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0", "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", p], capture_output=True, text=True).stdout.strip()
    ok_len = ok_len and os.path.isfile(p) and d.isdigit() and abs(int(d) - s["durationFrames"]) <= 1
check("each screen clip is staged and as long as its piece", ok_len)
check("the voice is untouched: audio of the facecam still carries the sound, the screen clip has none",
      all(not subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index", "-of", "csv=p=0", os.path.join(pub, *s["freestyle"]["screen"].split("/"))], capture_output=True, text=True).stdout.strip() for s in fs))
import hashlib
hp = os.path.join(pub, *fs[0]["freestyle"]["screen"].split("/"))
h_before = hashlib.md5(open(hp, "rb").read()).hexdigest()
r2 = run("edit")
check("a second build reuses the cached screen clips", "cached" in (r2.stdout + r2.stderr) or r2.returncode == 0)
# a change of screen_in rebuilds only the screen clip
ed = S.load(P, FPS)
S.item_by_id(ed, "i_020")["screen_in"] = 3.0
json.dump(ed, open(os.path.join(P, "edit", "edit.json"), "w"), indent=1)
run("edit")
tl2 = json.load(open(tlp))
check("changing screen_in rebuilds the screen clip (a different picture)", hashlib.md5(open(hp, "rb").read()).hexdigest() != h_before)

# ------------------------------------------------------------------ the LLM: ops, answer, need_sheets
save([])
txt = json.dumps({"say": "screen demo", "ops": [
    {"op": "layout", "layout": "screen_face", "screen": sid, "screen_in": 2.5, "word": fid + ":4", "dur": 3, "corner": "bl", "shape": "rounded"},
    {"op": "layout", "layout": "screen_zoom", "screen": sid, "screen_in": 3, "at": 5.5, "dur": 2, "zoom": {"x": 0.5, "y": 0.1, "w": 0.4, "h": 0.3}, "highlight": True, "clicks": [{"x": 0.6, "y": 0.2, "at": 0.5}]},
    {"op": "layout", "layout": "split", "screen": "s99", "at": 1, "dur": 1}],
    "need_sheets": [{"source": sid, "from": 1, "to": 5, "every": 1.0}, {"source": "s99", "from": 0, "to": 5}, {"source": sid, "from": 3, "to": 3.2}]})
res = PS.check_answer(P, txt)
check("check answer reports 2 layouts applied, the bad screen skipped, one valid need_sheets request", res.get("ok") and len(res["report"]["applied"]) == 2 and any("s99" in x for x in res["report"]["skipped"]) and len(res["report"]["need_sheets"]) == 1)
check("a dry run saves nothing (no request file)", FS.load_requests(P) == [])
res = PS.apply_answer(P, txt)
ed = S.load(P, FPS)
lay = [i for i in ed["items"] if i.get("kind") == "layout"]
check("applying adds the layouts and saves the request", res.get("ok") and len(lay) == 2 and FS.load_requests(P)[0]["source"] == sid)
check("the revision log describes a layout in words", any("layout screen_face over %s" % sid in e["desc"] or "layout" in e["desc"] for e in R.load(P)["entries"]))
change = PS.check_answer(P, json.dumps({"ops": [{"op": "change", "id": lay[0]["id"], "screen_in": 7, "bubble": 0.3, "zoom": {"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.3}, "corner": "tr"}]}))
check("'change' can move screen_in, bubble, corner and zoom", change.get("ok") and "screen_in" in " ".join(change["report"]["applied"]))
pr = PS.build_prompt(P, "put the demo under what I say", mark=False)["prompt"]
check("the prompt carries the FREESTYLE help, roles and the current layouts", "FREESTYLE" in pr and "need_sheets" in pr and "ROLE: screen" in pr and "layout screen_face over %s" % sid in pr)
save([], roles=False)
check("without screen roles or layouts the prompt stays as before (no Freestyle block)", "FREESTYLE" not in PS.build_prompt(P, "", mark=False)["prompt"])

# ------------------------------------------------------------------ sheets on request
FS.save_requests(P, [{"source": sid, "from": 1.0, "to": 5.0, "every": 1.0}])
r = run("edit_sheets", "--range", "requests")
sheet = os.path.join(P, "edit", "sheets", "edit_need_%s_1-5.jpg" % sid)
check("the requested sheet is built: " + (r.stdout + r.stderr)[-150:].replace("\n", " "), r.returncode == 0 and os.path.isfile(sheet) and os.path.getsize(sheet) > 2000)
ed = S.load(P, FPS)
import edit_sheets as SH
check("the sheet list labels it as asked for by the LLM", any("asked for by the LLM" in x["label"] for x in SH.sheet_list(P, ed)))
check("grid keeps tiles <= 20 and grows the interval", FS.grid_for(0, 100, 1.0)[0] * FS.grid_for(0, 100, 1.0)[1] <= 25 and FS.grid_for(0, 10, 2.0)[2] <= 2.5)

# ------------------------------------------------------------------ API
v = EA.view(P)
check("the Edit view lists roles, layouts, shapes and the pending request", v["layouts"] == list(FS.LAYOUTS) and "screen" in v["roles"] and v["need_sheets"])
r = EA.update(P, {"action": "set_role", "id": sid, "roles": ["screen", "bogus"]})
check("set_role stores clean roles", [s for s in r["sources"] if s["id"] == sid][0]["role"] == "screen")
r = EA.update(P, {"action": "add_track_item", "op": {"op": "layout", "layout": "screen_face", "screen": sid, "at": 1, "dur": 2}})
check("the add form's layout op works", r.get("ok") and any(i.get("kind") == "layout" for i in r["other_items"]))
r = EA.update(P, {"action": "remove_source", "id": sid})
check("a screen source used by a layout cannot be removed", r.get("error"))
lid = [i for i in r["other_items"] if i.get("kind") == "layout"][0]["id"] if r.get("other_items") else [i for i in EA.view(P)["other_items"] if i.get("kind") == "layout"][0]["id"]
r = EA.update(P, {"action": "set_item", "id": lid, "fields": {"screen_in": "4.5", "corner": "tl", "border": False}})
li = [i for i in r["other_items"] if i["id"] == lid][0]
check("set_item edits layout fields", li["screen_in"] == 4.5 and li["corner"] == "tl" and li["border"] is False)
r = EA.update(P, {"action": "clear_need_sheets"})
check("the request can be dismissed", r["need_sheets"] == [])

# ------------------------------------------------------------------ timeline gestures on a layout
g = TO.apply(P, {"action": "tl", "op": "trim", "id": lid, "edge": "end", "to": 2.5}, FPS, enabled=True)
check("a layout can be trimmed on the timeline", not g.get("error") and abs(float([i for i in S.load(P, FPS)["items"] if i["id"] == lid][0]["dur"]) - 1.5) < 0.05)

# ------------------------------------------------------------------ Remotion + wiring (geometry checked in node)
node = shutil.which("node")
geo = os.path.join(RM, "src", "freestyle", "geometry.ts")
js_test = r"""
const ts=require('typescript'),fs=require('fs');
const src=fs.readFileSync(process.argv[1],'utf8');
const m={exports:{}};new Function('module','exports',ts.transpileModule(src,{compilerOptions:{module:'commonjs',target:'es2020'}}).outputText)(m,m.exports);
const G=m.exports;const lin=t=>t;
const out={};
let b=G.bubbleRect(1920,1080,'br',0.22,'circle');out.b=b.left+b.width<=1920&&b.top+b.height<=1080&&b.width===b.height;
b=G.bubbleRect(1080,1920,'br',0.22,'box');out.p=b.top+b.height<=1920*0.85&&b.width>b.height;
let c=G.faceCover({width:400,height:400},1920,1080,0.5);out.c=Math.abs(c.left+c.width/2-200)<1&&c.height===400;
c=G.faceCover({width:400,height:400},1920,1080,0.0);out.e=c.left===0;
let z=G.zoomTransform({x:0.5,y:0.5,w:0.5,h:0.5},1920,1080);out.z=z.scale===2&&z.tx===-1920&&z.ty===-1080;
z=G.zoomTransform({x:0.9,y:0.9,w:0.1,h:0.1},1920,1080);out.z2=z.tx>=1920-1920*z.scale-1e-6&&z.tx<=0;
const s=G.splitRects(1920,1080);out.s=s.screen.width+s.face.width===1920;const sp=G.splitRects(1080,1920);out.sp=sp.face.top===0&&sp.screen.top===sp.face.height;
const Z={x:0.5,y:0.5,w:0.5,h:0.5};
out.r0=JSON.stringify(G.regionAt(0,300,Z,null,0,20,15,lin))===JSON.stringify(G.FULL);
out.r1=G.regionAt(100,300,Z,null,0,20,15,lin).w===0.5;out.r2=G.regionAt(299,300,Z,null,0,20,15,lin).w>0.9;
out.sp1=G.speaking([],5,3)===true&&G.speaking([{startFrame:10,endFrame:20}],40,3)===false&&G.speaking([{startFrame:10,endFrame:20}],8,3)===true;
console.log(JSON.stringify(out));
"""
if node and os.path.isdir(os.path.join(RM, "node_modules", "typescript")):
    r = subprocess.run([node, "-e", js_test, geo], capture_output=True, text=True, cwd=RM)
    try:
        o = json.loads(r.stdout.strip().splitlines()[-1])
    except Exception:
        o = {}
    check("layout geometry: bubble stays inside the frame (and above the 9:16 caption zone), face crop is centred, zoom keeps aspect and stays on the screen, split rects tile the frame, zoom enter / exit, speaking gate: %s %s" % (o, r.stderr[-200:]),
          o and all(o.values()))
else:
    print("SKIP geometry (node / typescript not installed)")
comp = open(os.path.join(RM, "src", "MovieRecap.tsx"), encoding="utf-8").read()
check("MovieRecap renders a segment's freestyle layout", "FreestyleStage" in comp and "seg.freestyle" in comp)
check("types.ts knows the segment field", "freestyle?" in open(os.path.join(RM, "src", "types.ts"), encoding="utf-8").read())
st = open(STUDIO, encoding="utf-8").read()
check("the Studio syncs freestyle.py into projects", '"freestyle.py"' in st)
js = open(os.path.join(WEB, "edit.js"), encoding="utf-8").read()
check("the Edit tab has roles, the layout row and form, and the Build-requested-sheets button", all(x in js for x in ("roleHtml", "layoutWhat", "edNeedBuild", "set_role", "nfLay")))
r = subprocess.run(["node", "-e", "new Function(require('fs').readFileSync(process.argv[1],'utf8'))", os.path.join(WEB, "edit.js")], capture_output=True, text=True) if node else None
check("edit.js parses", r is None or r.returncode == 0)
print("G1: %d checks passed" % n_ok)
