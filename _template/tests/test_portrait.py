"""Real 9:16 layouts: python tests/test_portrait.py  (needs ffmpeg + Pillow for the pixel checks; geometry checks need nothing)."""
import json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "..")
sys.path.insert(0, TPL)
import portrait_layouts as pl

n_ok = 0
def check(name, cond):
    global n_ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    n_ok += 1

msgs = []
say = msgs.append

# ---- settings
S = pl.settings({}, say)
check("defaults: on, stacked, blur, 16:9", S and S["layout"] == "stacked" and S["framing"] == "blur" and S["picture"] == "16:9")
check("switch: enabled=false -> None", pl.settings({"portrait_layouts": {"enabled": False}}, say) is None)
S2 = pl.settings({"portrait_layouts": {"layout": "wide", "framing": "crop", "picture": "3:2", "safe": {"top": 9, "bottom": "x", "side": -1}}}, say)
check("bad layout / picture fall back with a message, good framing kept", S2["layout"] == "stacked" and S2["picture"] == "16:9" and S2["framing"] == "crop" and len(msgs) == 2)
check("safe zones are clamped / defaulted", S2["safe"] == {"top": 0.3, "bottom": 0.22, "side": 0.0})
check("non-object config ignored", pl.settings({"portrait_layouts": "on"}, say)["layout"] == "stacked")

# ---- per-segment override
m0 = len(msgs)
sp = pl.seg_spec(S, {"id": "d_01"}, say); check("no override = film settings", sp == {"layout": "stacked", "framing": "blur", "focus": None})
sp = pl.seg_spec(S, {"id": "d_01", "portrait": {"layout": "full", "framing": "crop", "focus": 0.8}}, say)
check("override layout / framing / focus", sp == {"layout": "full", "framing": "crop", "focus": (0.8, None)})
sp = pl.seg_spec(S, {"id": "d_01", "portrait": {"focus": [0.2, 3]}}, say); check("[x, y] focus, clamped", sp["focus"] == (0.2, 1.0))
sp = pl.seg_spec(S, {"id": "d_02", "portrait": {"layout": "tall", "focus": "left"}}, say)
check("bad override values: message each, film settings kept", sp["layout"] == "stacked" and sp["focus"] is None and len(msgs) - m0 == 2)
check("focus auto is fine and silent", pl.seg_spec(S, {"id": "x", "portrait": {"focus": "auto"}}, say)["focus"] is None and len(msgs) - m0 == 2)
check("portrait not an object", pl.seg_spec(S, {"id": "x", "portrait": 5}, say)["layout"] == "stacked" and len(msgs) - m0 == 3)

# ---- geometry
g = pl.geometry(1080, 1920, S)
check("safe px at 1080x1920: top 230, bottom 422, side 86", g["safe"] == {"top": 230, "bottom": 422, "side": 86} and g["line"] == 1498)
p, q = g["stacked"]["picture"], g["stacked"]["panel"]
check("picture window: full width, 16:9 (1080x608), starts at the safe top", (p["left"], p["top"], p["width"], p["height"]) == (0, 230, 1080, 608))
check("panel starts under the picture and ends on the safe line", q["top"] == 838 and q["top"] + q["height"] == g["line"] and q["height"] == 660)
check("captions sit above the safe line, inside the side margins", H0 := (1920 - g["captions"]["bottom"]) < g["line"] and g["captions"]["side"] == 86)
check("caption band is inside the panel", 1920 - g["captions"]["bottom"] > q["top"])
g45 = pl.geometry(1080, 1920, pl.settings({"portrait_layouts": {"picture": "4:5"}}, say))
p45 = g45["stacked"]["picture"]
check("4:5 window is limited so the panel survives", g45["stacked"] and p45["height"] <= int(g45["band"] * 0.75) and g45["stacked"]["panel"]["height"] >= 192)
gtiny = pl.geometry(1080, 1920, pl.settings({"portrait_layouts": {"safe": {"top": 0.3, "bottom": 0.4}}}, say))
check("no room for a panel -> stacked is None (full layout is used)", gtiny["stacked"] is None)
g2 = pl.geometry(720, 1280, S)
check("geometry scales with the size", g2["stacked"]["picture"]["width"] == 720 and g2["stacked"]["picture"]["height"] == 404)
check("every number is even where h264 needs it", all(v % 2 == 0 for v in (p["width"], p["height"])))

# ---- subject finder window math (no ffmpeg)
prof = [1.0] * 100
for i in range(70, 80):
    prof[i] = 9.0
c, conf = pl._profile_window(prof, 32)
check("window finder: centres on the busy part (within the window), confident", 0.55 < c < 0.85 and conf > 1.12)
c, conf = pl._profile_window([1.0] * 100, 32)
check("flat profile: not confident", conf < 1.12)

have = shutil.which("ffmpeg") and shutil.which("ffprobe")
try:
    from PIL import Image
except ImportError:
    Image = None
if not (have and Image):
    print("SKIP pixel checks (need ffmpeg and Pillow)")
    print(f"\n{n_ok} checks passed")
    sys.exit(0)

# ---- real clips
w = tempfile.mkdtemp()
cwd0 = os.getcwd()
os.chdir(w)
json.dump({"fps": 24, "width": 1280, "height": 720}, open("config.json", "w"))
sys.argv = ["recap.py", "check"]
try:
    import recap as rc
except SystemExit:
    rc = None
os.chdir(w)
if rc is None:
    print("SKIP clip checks (recap.py needs a full project to import)")
    print(f"\n{n_ok} checks passed")
    sys.exit(0)
rc.CFG = {"fps": 24}

def ff(args):
    subprocess.run(["ffmpeg", "-y", "-v", "error"] + args, check=True)

# 640x360 footage: dim grey background, a bright white block that wobbles around x=75 % of the width
ff(["-f", "lavfi", "-i", "color=c=0x303030:s=640x360:r=24:d=3", "-f", "lavfi", "-i", "color=c=white:s=60x120:r=24:d=3",
    "-filter_complex", "[0][1]overlay=x='440+20*sin(2*PI*t)':y=120", "-pix_fmt", "yuv420p", "subj_right.mp4"])
# the same picture with a red block on the LEFT edge (to see what a stacked picture window contains)
ff(["-f", "lavfi", "-i", "color=c=0x303030:s=640x360:r=24:d=3", "-f", "lavfi", "-i", "color=c=red:s=64x64:r=24:d=3",
    "-filter_complex", "[0][1]overlay=x=0:y=148", "-pix_fmt", "yuv420p", "redleft.mp4"])
ff(["-f", "lavfi", "-i", "color=c=0x303030:s=640x360:r=24:d=3", "-pix_fmt", "yuv420p", "flat.mp4"])
SUBJ, RED, FLAT = (os.path.abspath(x) for x in ("subj_right.mp4", "redleft.mp4", "flat.mp4"))

def probe(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_frames", "-show_entries",
                        "stream=width,height,nb_read_frames", "-of", "json", path], capture_output=True, text=True)
    s = json.loads(r.stdout)["streams"][0]
    return int(s["width"]), int(s["height"]), int(s["nb_read_frames"])

def frame(path, n=10):
    out = os.path.join(w, "f.png")
    ff(["-i", path, "-vf", f"select=eq(n\\,{n})", "-frames:v", "1", out])
    return Image.open(out).convert("RGB")

def brightest_box(im, thr=200, ch=None):
    px = im.load()
    xs, ys = [], []
    for y in range(0, im.height, 2):
        for x in range(0, im.width, 2):
            r, g, b = px[x, y]
            hit = (r > thr and g > thr and b > thr) if ch is None else (r > 180 and g < 80 and b < 80)
            if hit:
                xs.append(x); ys.append(y)
    return (min(xs), max(xs), min(ys), max(ys)) if xs else None

# finder on the synthetic subject
m = {"file": SUBJ, "start": 0.0, "avail": 3.0, "kind": "video"}
wfx = (9 / 16) / (16 / 9)
fx, fy = pl.find_focus(rc, SUBJ, 0.0, 3.0, 640, 360, wfx, 1.0, say)
check(f"finder: subject at ~72 % of a 16:9 frame is found (got {fx})", 0.6 <= fx <= 0.85 and fy == 0.5)
fx0, _ = pl.find_focus(rc, FLAT, 0.0, 3.0, 640, 360, wfx, 1.0, say)
check("finder: a flat picture falls back to the centre", fx0 == 0.5)
check("finder: nothing to crop on either axis -> centre without ffmpeg", pl.find_focus(rc, "missing.mp4", 0, 1, 640, 360, 1.0, 1.0, say) == (0.5, 0.5))
check("finder: unreadable file -> centre, no crash", pl.find_focus(rc, "missing.mp4", 0, 1, 640, 360, wfx, 1.0, say) == (0.5, 0.5))

def item(sid, src, **seg):
    clip = os.path.join(w, "clips_9x16", sid + ".mp4")
    os.makedirs(os.path.dirname(clip), exist_ok=True)
    seg = dict(seg, id=sid)
    return {"id": sid, "kind": "video", "media": {"file": src, "start": 0.0, "avail": 3.0, "kind": "video"},
            "video_file": clip, "frames": 48, "seg": seg}

def placeholder(it):   # what build_items leaves behind (fill=FILL_KEY): a cheap pad clip of the right length
    rc.render_video_clip(it["media"], it["frames"], 1080, 1920, 24, it["video_file"], pl.FILL_KEY)

cd = os.path.join(w, "clips_9x16")
base = {"layout": "stacked", "framing": "blur", "picture": "16:9", "safe": {"top": 0.12, "bottom": 0.22, "side": 0.08}}

# stacked / blur: size, frame count, window content, backdrop
its = [item("s1", RED)]; placeholder(its[0])
geo = pl.prepare(rc, its, base, 1080, 1920, 24, cd, say)
cv, pc = its[0]["video_file"], its[0]["portrait"]["pic_file"]
check("stacked canvas is 1080x1920 with exactly 48 frames", probe(cv) == (1080, 1920, 48))
check("picture-only clip is 1080x608 with 48 frames", probe(pc) == (1080, 608, 48))
im = frame(cv)
box = brightest_box(im, ch="red")
check(f"red block sits at the LEFT edge of the picture window, inside its rows 230..838 (got {box})", box and box[0] <= 8 and 230 <= box[2] and box[3] <= 838)
check("red block height is the source scaled (64 px * 1.6875 = 108)", abs((box[3] - box[2]) - 108) <= 6)
top_zone = [im.getpixel((540, y)) for y in (20, 100, 200)]
check("above the picture window is a dark backdrop, not footage", all(max(p) < 90 for p in top_zone))
check("panel below the picture is backdrop too", all(max(im.getpixel((540, y))) < 90 for y in (900, 1200, 1480)))
pim = frame(pc)
check("picture-only clip is the whole 16:9 picture (red block at its left edge)", brightest_box(pim, ch="red")[0] <= 8)

# F10 (character layer baked into the 9:16 clip) was removed in D3 with the PNG character system; rig characters are drawn by Remotion.
check("keep_character is gone from the settings", "keep_character" not in pl.settings({"portrait_layouts": {}}))
def green_at(path):
    px = frame(path, 10).getpixel((960, 1560))
    return px[1] > 200 and px[0] < 80 and px[2] < 80
check("a segment without a character is unchanged (no green)", not green_at(its[0]["video_file"]))

# crop to subject, full layout: the subject is centred in the 1080-wide window
its = [item("c1", SUBJ, portrait={"layout": "full", "framing": "crop"})]; placeholder(its[0])
pl.prepare(rc, its, dict(base, layout="full", framing="crop"), 1080, 1920, 24, cd, say)
check("full crop clip is 1080x1920, 48 frames", probe(its[0]["video_file"]) == (1080, 1920, 48))
fx = its[0]["portrait"]["focus"][0]
im = frame(its[0]["video_file"], 0)
b = brightest_box(im)
check(f"crop-to-subject keeps the bright subject in the frame (focus {fx})", b is not None)
check(f"the whole subject is inside the 9:16 frame, not cut at an edge (x {b[0]}..{b[1]} of 1080, 60 px * 5.33 = 320 wide)",
      b[0] > 4 and b[1] < 1074 and abs((b[1] - b[0]) - 320) <= 24)
# the centre crop would have missed it: 9:16 window around x=320 of 640 covers 182..458 and the block is at 440..500
ctr = [item("c2", SUBJ, portrait={"layout": "full", "framing": "crop", "focus": 0.5})]; placeholder(ctr[0])
pl.prepare(rc, ctr, dict(base, layout="full", framing="crop"), 1080, 1920, 24, cd, say)
bc = brightest_box(frame(ctr[0]["video_file"], 0))
check("(control) a forced centre crop cuts the subject off", bc is None or (bc[1] - bc[0]) < (b[1] - b[0]) * 0.6)
fixed = [item("c3", SUBJ, portrait={"layout": "full", "framing": "crop", "focus": 0.78})]; placeholder(fixed[0])
pl.prepare(rc, fixed, dict(base, layout="full", framing="crop"), 1080, 1920, 24, cd, say)
check("a manual focus is used as given", fixed[0]["portrait"]["focus"][0] == 0.78 and brightest_box(frame(fixed[0]["video_file"], 0)) is not None)

# full / blur and pad: the picture is centred in the SAFE band (rows 230..1498, centre 864), not the frame (960)
for fr, nm in (("blur", "f_blur"), ("pad", "f_pad")):
    it = [item(nm, RED, portrait={"layout": "full", "framing": fr})]; placeholder(it[0])
    pl.prepare(rc, it, dict(base, layout="full", framing=fr), 1080, 1920, 24, cd, say)
    check(f"full/{fr}: 1080x1920 with 48 frames", probe(it[0]["video_file"]) == (1080, 1920, 48))
    bx = brightest_box(frame(it[0]["video_file"]), ch="red")
    mid = (bx[2] + bx[3]) / 2
    # the red block is vertically centred in the picture, so its centre = band centre
    check(f"full/{fr}: picture centred in the safe band (red centre y={mid:.0f}, band centre 864, frame centre 960)", abs(mid - 864) <= 8)

# cache: reused when nothing changed, re-baked when the settings or a placeholder change
it = [item("k1", RED)]; placeholder(it[0])
msgs.clear()
pl.prepare(rc, it, base, 1080, 1920, 24, cd, say)
t1 = os.stat(it[0]["video_file"]).st_mtime_ns
pl.prepare(rc, it, base, 1080, 1920, 24, cd, say)
check("unchanged: clip reused (not re-baked)", os.stat(it[0]["video_file"]).st_mtime_ns == t1 and "1 reused" in msgs[-1])
pl.prepare(rc, it, dict(base, picture="1:1"), 1080, 1920, 24, cd, say)
check("settings changed (1:1 window, limited to 75 % of the 1268 px band = 950 px): re-baked",
      os.stat(it[0]["video_file"]).st_mtime_ns != t1 and probe(it[0]["portrait"]["pic_file"])[:2] == (950, 950))
pl.prepare(rc, it, base, 1080, 1920, 24, cd, say)
t2 = os.stat(it[0]["video_file"]).st_mtime_ns
placeholder(it[0])                                       # build_items rendered the cheap clip again over ours
pl.prepare(rc, it, base, 1080, 1920, 24, cd, say)
check("placeholder rewritten by build_items: baked again", os.stat(it[0]["video_file"]).st_mtime_ns != t2 and probe(it[0]["video_file"]) == (1080, 1920, 48))

# stills / slates are left alone
st = {"id": "im", "kind": "image", "media": {"file": RED, "kind": "image"}, "video_file": os.path.join(cd, "im.mp4"), "frames": 24, "seg": {"id": "im"}}
pl.prepare(rc, [st], base, 1080, 1920, 24, cd, say)
check("image segments keep the R6 fill (not baked, layout full)", st["portrait"]["layout"] == "full" and not st["portrait"]["baked"])

# attach: descriptors + staged picture clips
pub = os.path.join(w, "remotion_public"); os.makedirs(pub, exist_ok=True)
def stage(src, rel, pub_root):
    dst = os.path.join(pub_root, *rel.split("/")); os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copy2(src, dst); return rel
its = [item("a1", RED), item("a2", RED, portrait={"layout": "full"}), st]
for i in its[:2]:
    placeholder(i)
geo = pl.prepare(rc, its, base, 1080, 1920, 24, cd, say)
tl = {"segments": [{"id": "a1"}, {"id": "a2"}, {"id": "im"}]}
probs = pl.attach(tl, its, base, geo, stage, pub, say)
s0, s1, s2 = tl["segments"]
check("stacked segment: picture + panel rects, picture clip staged", s0["portrait"]["layout"] == "stacked" and s0["portrait"]["picture"]["height"] == 608
      and s0["portrait"]["panel"]["top"] == 838 and s0["portrait"]["pic"] == "clips/a1_pic.mp4" and os.path.isfile(os.path.join(pub, "clips", "a1_pic.mp4")))
check("full segment (override) and image segment: layout full, no rects", s1["portrait"]["layout"] == "full" and "picture" not in s1["portrait"] and s2["portrait"]["layout"] == "full")
check("film block: safe zone + caption position, json-safe", tl["portrait"]["safe"] == {"top": 230, "bottom": 422, "side": 86} and tl["portrait"]["captions"]["bottom"] == 457 and not probs and json.dumps(tl))
os.remove(its[0]["portrait"]["pic_file"])
tl2 = {"segments": [{"id": "a1"}]}
probs = pl.attach(tl2, its[:1], base, geo, stage, pub, say)
check("a missing picture clip is reported and the segment falls back to full", probs and tl2["segments"][0]["portrait"]["layout"] == "full")

# the guide image
gp = os.path.join(w, "guide.png")
pl.guide_png(gp, 1080, 1920, base)
check("guide PNG is made at the right size", Image.open(gp).size == (1080, 1920))

# ---- the Remotion geometry file (pure TypeScript) compiled and run under node
tsc, node = shutil.which("tsc"), shutil.which("node")
RSRC = os.path.join(TPL, "..", "remotion", "src")
if tsc and node and os.path.isfile(os.path.join(RSRC, "portraitLayout.ts")):
    out = tempfile.mkdtemp()
    r = subprocess.run([tsc, "--outDir", out, "--module", "commonjs", "--target", "es2020", "--strict", "--skipLibCheck",
                        os.path.join(RSRC, "portraitLayout.ts"), os.path.join(RSRC, "layout.ts")], capture_output=True, text=True)
    check("portraitLayout.ts compiles with strict types" + ("" if r.returncode == 0 else ": " + r.stdout[-300:]), r.returncode == 0)
    open(os.path.join(out, "package.json"), "w").write('{"type":"commonjs"}')
    film = {"v": 1, "layout": "stacked", "safe": {"top": 230, "bottom": 422, "side": 86}, "captions": {"bottom": 457, "side": 86}}
    seg = {"layout": "stacked", "picture": p, "panel": q, "pic": "clips/a_pic.mp4"}
    js = """
const {placeScene, frameLayout, captionBox, compositionOf} = require('./portraitLayout.js');
const {makeLayout} = require('./layout.js');
const film = %s, seg = %s;
const eq = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const box = (l) => ({top: l.safeTop + 80 * l.u, bottom: l.height - Math.max(l.safeBottom, l.captionBottom + 150 * l.u)});
const res = {};
res.noFilm = eq(placeScene(null, null, 'replace', 1080, 1920), {rect: null, base: false, layout: makeLayout(1080, 1920)});
res.landscape = eq(placeScene(film, seg, 'replace', 1920, 1080), {rect: null, base: false, layout: makeLayout(1920, 1080)});
res.captionLandscape = captionBox(film, 1920, 1080) === null && captionBox(null, 1080, 1920) === null;
res.caption = eq(captionBox(film, 1080, 1920), {bottom: 457, side: 86});
const rep = placeScene(film, seg, 'replace', 1080, 1920);
res.replacePanel = eq(rep.rect, seg.panel) && rep.base === true && rep.layout.width === 1080 && rep.layout.height === 660 && rep.layout.safeSide === 86 && rep.layout.portrait === false;
const b = box(rep.layout);
res.panelBox = b.bottom - b.top > 250 && b.top >= 0 && b.bottom <= 660;
const ov = placeScene(film, seg, 'overlay', 1080, 1920);
res.overlayPicture = eq(ov.rect, seg.picture) && ov.base === true && ov.layout.height === 608 && ov.layout.captionBottom === 0;
const ins = placeScene(film, seg, 'inset', 1080, 1920);
res.insetWhole = ins.rect === null && ins.base === false && ins.layout.safeTop === 230 && ins.layout.safeBottom === 422 && ins.layout.safeSide === 86 && ins.layout.captionBottom === 457 && ins.layout.portrait === true;
const full = placeScene(film, {layout: 'full'}, 'replace', 1080, 1920);
res.fullSeg = full.rect === null && full.layout.safeBottom === 422;
res.badRect = placeScene(film, {layout: 'stacked', panel: {left: 0, top: 0, width: 0, height: 0}}, 'replace', 1080, 1920).rect === null;
res.noSeg = placeScene(film, null, 'replace', 1080, 1920).rect === null;
res.frameLayoutNaN = frameLayout({...film, safe: {top: NaN, bottom: 'x', side: null}}, 1080, 1920).safeTop === makeLayout(1080, 1920).safeTop;
res.comp = compositionOf({type: 'generated', composition: 'overlay'}) === 'overlay' && compositionOf({type: 'generated'}) === 'replace' && compositionOf({type: 'keywords'}) === 'replace' && compositionOf(null) === 'replace';
console.log(JSON.stringify(res));
""" % (json.dumps(film), json.dumps(seg))
    open(os.path.join(out, "t.js"), "w").write(js)
    r = subprocess.run([node, "t.js"], cwd=out, capture_output=True, text=True)
    res = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else {"crash": r.stderr[-300:]}
    names = {"noFilm": "no film data: exactly makeLayout (nothing changes)", "landscape": "16:9 frame with film data: exactly makeLayout",
             "captionLandscape": "caption box is null for 16:9 and without data", "caption": "caption box from the film block",
             "replacePanel": "stacked replace scene: drawn in the panel, base clip under it, region layout 1080x660",
             "panelBox": "the panel's content box is tall enough and inside the panel", "overlayPicture": "stacked overlay scene: drawn on the picture window (1080x608)",
             "insetWhole": "stacked inset scene: whole frame with the safe zones", "fullSeg": "full segment: whole frame, safe zones",
             "badRect": "a zero-size panel is ignored", "noSeg": "no segment data: whole frame", "frameLayoutNaN": "non-numeric safe values fall back", "comp": "composition rule is the old SceneHost rule"}
    for k, label in names.items():
        check("geometry (node): " + label, res.get(k) is True)
    # R4 toolkit in 9:16: the placement helpers land inside every region (compiled kit pieces run under node with stand-in react / remotion)
    kit = os.path.join(TPL, "..", "remotion", "kit")
    kout = tempfile.mkdtemp()
    for mod, body in (("react", "const f=()=>({});module.exports={createContext:(v)=>({Provider:f,_v:v}),useContext:(c)=>c._v,useMemo:(fn)=>fn(),Fragment:f,createElement:f,Component:class{}};"),
                      ("remotion", "const ez=()=>(x)=>x;const Easing=new Proxy({},{get:()=>ez()});Easing.bezier=()=>(x)=>x;const any=()=>null;"
                                   "module.exports={Easing,AbsoluteFill:any,Img:any,OffthreadVideo:any,useCurrentFrame:()=>0,useVideoConfig:()=>({width:1080,height:1920,fps:24,durationInFrames:100}),interpolate:(v,i,o)=>o[0],spring:()=>1,random:()=>0.5,staticFile:(s)=>s};")):
        os.makedirs(os.path.join(kout, "node_modules", mod)); open(os.path.join(kout, "node_modules", mod, "index.js"), "w").write(body)
    r = subprocess.run([tsc, "--outDir", kout, "--module", "commonjs", "--target", "es2020", "--jsx", "react", "--skipLibCheck", "--noCheck",
                        os.path.join(kit, "pip.tsx"), os.path.join(kit, "SceneFrame.tsx"), os.path.join(kit, "diagram.tsx"), os.path.join(kit, "context.tsx"),
                        os.path.join(RSRC, "layout.ts"), os.path.join(RSRC, "portraitLayout.ts")], capture_output=True, text=True)
    jk = """
const {placeScene}=require('./src/portraitLayout.js'); const {pipRect}=require('./kit/pip.js'); const {contentBox}=require('./kit/SceneFrame.js'); const {pt}=require('./kit/diagram.js');
const film=%s, seg=%s; const out={};
for (const comp of ['replace','overlay','inset']) {
  const pl=placeScene(film,seg,comp,1080,1920), L=pl.layout, b=contentBox(L), W=pl.rect?pl.rect.width:1080, H=pl.rect?pl.rect.height:1920;
  let inside=true; for (const side of ['right','left','top','bottom','center']) { const r=pipRect(L,{side}); inside = inside && r.left>=b.left-1 && r.left+r.width<=b.right+1 && r.top>=b.top-1 && r.top+r.height<=b.bottom+1; }
  const c=pt(L,0.5,0.5), e=pt(L,1,1);
  out[comp]={inside, boxOk:b.width>300&&b.height>250, ptOk:Math.abs(c.x-W/2)<1&&Math.abs(c.y-H/2)<1&&e.x===W&&e.y===H};
}
console.log(JSON.stringify(out));
""" % (json.dumps(film), json.dumps(seg))
    open(os.path.join(kout, "t.js"), "w").write(jk)
    r = subprocess.run([node, "t.js"], cwd=kout, capture_output=True, text=True)
    kr = json.loads(r.stdout.strip().splitlines()[-1]) if r.returncode == 0 else {}
    for comp, where in (("replace", "panel"), ("overlay", "picture window"), ("inset", "whole frame")):
        v = kr.get(comp) or {}
        check(f"toolkit in 9:16 ({where}): content box usable, all five PiP positions inside it, pt() maps to the region", v.get("inside") and v.get("boxOk") and v.get("ptOk"))
else:
    print("SKIP Remotion geometry checks (need tsc and node)")

os.chdir(cwd0)
print(f"\n{n_ok} checks passed")
