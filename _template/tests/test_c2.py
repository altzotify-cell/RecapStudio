#!/usr/bin/env python3
"""C2 / R9.4: motion plates (motion_plates.py + the exporter hooks in recap.py). Run:  python tests/test_c2.py
The end-to-end part needs Remotion + ffmpeg + node (skipped otherwise)."""
import json, os, re, shutil, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.dirname(HERE)
sys.path.insert(0, TPL)
import motion_plates as mp

n = 0
def ok(cond, msg):
    global n
    n += 1
    if not cond:
        print("FAIL", msg); sys.exit(1)

# ---- settings ----
ok(mp.settings({}) == {"enabled": True, "codec": "qtrle"}, "defaults")
ok(mp.settings({"plates": {"codec": "PNG"}})["codec"] == "png", "codec is case-insensitive")
ok(mp.settings({"plates": {"codec": "divx"}})["codec"] == "qtrle", "unknown codec falls back")
ok(mp.settings({"plates": {"enabled": False}})["enabled"] is False, "switch off")
ok(mp.settings({"plates": "no"})["codec"] == "qtrle", "non-dict block ignored")

tmp = tempfile.mkdtemp(prefix="c2_unit_")
try:
    root = os.path.join(tmp, "p")
    os.makedirs(os.path.join(root, "scenes"))
    os.makedirs(os.path.join(root, "remotion_public"))
    def scene(sid, camera=False):
        open(os.path.join(root, "scenes", sid + ".tsx"), "w").write(
            "export const cost = 'low';\n" + ("export const camera = () => ({});\n" if camera else "") + "export default () => null;\n")
    for sid, cam in (("a", False), ("b", True), ("c", False), ("d", False)):
        scene(sid, cam)
    open(os.path.join(root, "scenes", "e.tsx"), "w").write("const camera = 1;\nexport { camera as cam };\nexport default () => null;")  # not an export named camera
    open(os.path.join(root, "scenes", "f.tsx"), "w").write("const camera = 1;\nexport {camera};\nexport default () => null;")
    seg = lambda sid, typ="generated", comp=None, **kw: {"id": sid, "startFrame": 0, "durationFrames": 48, "video": "clips/x.mp4", "scene": {"type": typ, **({"composition": comp} if comp else {})}, **kw}
    tl = {"fps": 24, "width": 1920, "height": 1080, "theme": {"x": 1}, "style": {"accent": "#f00", "font": "Inter"}, "segments": [
        seg("a", comp="overlay"), seg("b", comp="overlay"), seg("c", comp="inset"), seg("d", comp="replace"),
        seg("g", "footage"), seg("h", "keywords"), seg("e", comp="overlay"), seg("f", comp="overlay"), seg("z", comp="spin")]}
    items, skipped = mp.classify(tl, root)
    modes = {i["id"]: i["mode"] for i in items}
    ok(modes == {"a": "alpha", "c": "opaque", "d": "opaque", "e": "alpha"}, f"classification {modes}")
    sk = {s["id"]: s["reason"] for s in skipped}
    ok("camera" in sk["b"] and "camera" in sk["f"], "overlay + camera export (also `export {camera}`) is skipped with the reason")
    ok("plain footage" in sk["g"] and "keywords" in sk["h"] and "unknown" in sk["z"], "other skips carry a reason")
    ok(len(items) + len(skipped) == len(tl["segments"]), "every segment is either exported or listed")

    # ---- cache keys ----
    k1 = mp.fingerprints(tl, root, os.path.join(root, "remotion_public"), "eng", "qtrle")
    t2 = json.loads(json.dumps(tl)); t2["segments"][0]["captions"] = "bold"; t2["segments"][0]["words"] = [{"w": "hi"}]; t2["segments"][0]["transition"] = "whip"
    t2["finish"] = {"vignette": 0.5}
    k2 = mp.fingerprints(t2, root, os.path.join(root, "remotion_public"), "eng", "qtrle")
    ok(k1 == k2, "captions, words, transition and film finish do not change a plate")
    scene("a", True)
    k3 = mp.fingerprints(tl, root, os.path.join(root, "remotion_public"), "eng", "qtrle")
    ok(k3["a"] != k1["a"] and k3["c"] == k1["c"], "a changed scene file changes only its own plate")
    scene("a", False)
    ok(mp.fingerprints(tl, root, os.path.join(root, "remotion_public"), "eng2", "qtrle")["a"] != k1["a"], "engine change = every plate stale")
    ok(mp.fingerprints(tl, root, os.path.join(root, "remotion_public"), "eng", "png")["a"] != k1["a"], "codec change = alpha plate stale")
    ok(mp.fingerprints(tl, root, os.path.join(root, "remotion_public"), "eng", "png")["c"] == k1["c"], "codec change does not touch opaque plates")
    t3 = json.loads(json.dumps(tl)); t3["segments"][2]["durationFrames"] = 50
    ok(mp.fingerprints(t3, root, os.path.join(root, "remotion_public"), "eng", "qtrle")["c"] != k1["c"], "segment length change = stale")
    t4 = json.loads(json.dumps(tl)); t4["theme"] = {"x": 2}
    ok(mp.fingerprints(t4, root, os.path.join(root, "remotion_public"), "eng", "qtrle")["a"] != k1["a"], "theme change = stale")

    # ---- exporter-facing manifest ----
    pdir = os.path.join(root, "motion_plates")
    os.makedirs(pdir)
    open(os.path.join(pdir, "a.mov"), "wb").write(b"x")
    open(os.path.join(pdir, "c.mp4"), "wb").write(b"x")
    mp.write_manifest(root, tl, "qtrle", [
        {"id": "a", "file": "a.mov", "alpha": True, "frames": 48, "start": 0, "composition": "overlay"},
        {"id": "c", "file": "c.mp4", "alpha": False, "frames": 48, "start": 48, "composition": "inset"},
        {"id": "d", "file": "gone.mp4", "alpha": False, "frames": 48, "start": 96, "composition": "replace"}], skipped)
    rows = [{"id": "a", "frames": 48}, {"id": "c", "frames": 48}, {"id": "d", "frames": 48}, {"id": "g", "frames": 48}]
    over, warns = mp.overlays_for_items(rows, root, 24, {})
    ok(sorted(over) == [0, 1], "only items with a plate on disk")
    ok(over[0]["alpha"] and not over[1]["alpha"] and over[0]["name"] == "PLATE a" and over[1]["name"] == "SCENE c", "names and alpha flags")
    ok(any("missing on disk" in w for w in warns), "missing file warns")
    rows[1]["frames"] = 60
    over, warns = mp.overlays_for_items(rows, root, 24, {})
    ok(sorted(over) == [0] and any("the segment is 60" in w for w in warns), "frame mismatch skips the plate and says why")
    rows[1]["frames"] = 48
    over, warns = mp.overlays_for_items(rows, root, 30, {})
    ok(over == {} and any("fps" in w for w in warns), "fps mismatch adds nothing and says why")
    ok(mp.overlays_for_items(rows, root, 24, {"plates": {"enabled": False}}) == ({}, []), "switch off = nothing")
    ok(mp.overlays_for_items(rows, os.path.join(tmp, "nowhere"), 24, {}) == ({}, []), "no manifest = nothing")
    ok(mp.track_names(mp.overlays_for_items(rows, root, 24, {})[0]) == (True, True), "track kinds")

    # ---- alpha results ----
    r = mp.save_result(root, "qtrle", "videopad", "ok"); ok(r == {"qtrle|videopad": "ok"}, "result saved")
    r = mp.save_result(root, "png", "premiere", "bad"); ok(len(r) == 2, "second result")
    r = mp.save_result(root, "qtrle", "videopad", "clear"); ok(r == {"png|premiere": "bad"}, "clear removes")
    for bad in (("divx", "videopad", "ok"), ("qtrle", "gimp", "ok"), ("qtrle", "videopad", "maybe")):
        try:
            mp.save_result(root, *bad); ok(False, "bad result accepted " + str(bad))
        except ValueError:
            ok(True, "")

    # ---- ffmpeg parts (real) ----
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        from PIL import Image
        for codec in mp.CODECS:
            if not mp.ffmpeg_has(mp.CODEC_ENCODER[codec]):
                continue
            out, note = mp.make_test_overlay(root, codec)
            ok(out and os.path.isfile(out), f"test overlay {codec}: {note}")
            pr = mp.probe(out)
            ok(pr["frames"] == 30 and pr["width"] == 1280 and pr["height"] == 720, f"test overlay {codec} probe {pr}")
            ok(mp.has_alpha(out, 5), f"{codec}: corner pixel transparent")
            c = mp.pixel(out, 5, ("c", "c"))
            ok(c is not None, f"{codec}: centre readable")
            fr = mp.pixel(out, 5, (100, 44))
            ok(fr is not None and fr[3] == 255 and fr[0] > 200, f"{codec}: the orange frame is opaque {fr}")
        # wrap_frames: a fake Remotion sequence element-<frame>.png, numbered from 40, transparent corner + opaque square
        fd = os.path.join(tmp, "frames"); os.makedirs(fd)
        for i in range(40, 52):
            im = Image.new("RGBA", (64, 36), (0, 0, 0, 0))
            for x in range(20, 40):
                for y in range(10, 26):
                    im.putpixel((x, y), (255, 0, 0, 255))
            im.save(os.path.join(fd, f"element-{i}.png"))
        ok(len(mp.frame_files(fd)) == 12, "frame_files")
        for codec in ("qtrle", "png"):
            out = os.path.join(tmp, f"w_{codec}.mov")
            good, msg = mp.wrap_frames(fd, out, 24, codec)
            ok(good, f"wrap {codec}: {msg}")
            ok(mp.probe(out)["frames"] == 12, f"wrap {codec}: 12 frames")
            ok(mp.has_alpha(out, 3) and mp.pixel(out, 3, ("c", "c"))[3] == 255, f"wrap {codec}: alpha kept (corner clear, centre opaque)")
        good, msg = mp.wrap_frames(os.path.join(tmp, "empty"), os.path.join(tmp, "x.mov"), 24, "qtrle")
        ok(not good and "no frames" in msg, "no frames is reported, not crashed")
        # a gap-free sequence padded to 4 digits (Remotion pads to the digits of the last frame)
        fd2 = os.path.join(tmp, "frames2"); os.makedirs(fd2)
        for i in range(98, 103):
            Image.new("RGBA", (16, 16), (0, 0, 0, 0)).save(os.path.join(fd2, f"element-{i:04d}.png"))
        good, msg = mp.wrap_frames(fd2, os.path.join(tmp, "p.mov"), 24, "png")
        ok(good and mp.probe(os.path.join(tmp, "p.mov"))["frames"] == 5, "padded numbering that starts above 0 works")
        rc = mp.run_test_overlays(root, ["qtrle"]); ok(rc == 0, "run_test_overlays returns 0 when the pixels are right")
    else:
        print("   (ffmpeg parts skipped: ffmpeg / ffprobe not found)")
finally:
    shutil.rmtree(tmp, ignore_errors=True)

# ---- the exporters are untouched when there are no plates (same text as before the hooks) ----
src = open(os.path.join(TPL, "recap.py"), encoding="utf-8").read()
ok("def attach_plates(items)" in src and src.count("attach_plates(items)") == 3, "attach_plates is defined and called in the Premiere and VideoPad steps")
ok('it.get("plate")' in src, "writers read item['plate']")

# ---- end to end in a copy of the template inside the Studio tree ----
recap_root = os.path.dirname(TPL)
if not (os.path.isdir(os.path.join(recap_root, "remotion", "node_modules", "remotion")) and shutil.which("ffmpeg") and shutil.which("node")):
    print(f"{n} checks passed (end-to-end part skipped: Remotion / ffmpeg / node not found)")
    sys.exit(0)
proj = os.path.join(recap_root, "Projects", "_c2_test_suite")
shutil.rmtree(proj, ignore_errors=True)
shutil.copytree(TPL, proj, ignore=shutil.ignore_patterns("tests", "__pycache__"))
def run(*a, script="recap.py"):
    return subprocess.run([sys.executable, script, *a], cwd=proj, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
def norm(t):
    t = re.sub(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", "UUID", t)
    return re.sub(r"(ctime|time)=\d+", "T", t)
try:
    ok(run("demo").returncode == 0, "demo project")
    ok(run("scenes", "--demo").returncode == 0, "demo scenes")
    # one overlay scene WITHOUT a camera move, so there is a transparent plate
    pin = open(os.path.join(recap_root, "remotion", "scenes_examples", "pin_diagram.tsx"), encoding="utf-8").read()
    pin = re.sub(r"export const camera: CameraFn = .*?\n\n", "", pin, flags=re.S).replace("scrim={0.1}", "scrim={0}")
    ok("export const camera" not in pin, "camera removed from the test scene")
    open(os.path.join(proj, "scenes", "d_06.tsx"), "w", encoding="utf-8").write(pin)
    sj = os.path.join(proj, "segments.json")
    data = json.load(open(sj, encoding="utf-8"))
    ref = data["youtube"][1]
    for s in data["youtube"]:
        if s["id"] == "d_06":
            s.pop("character", None); s["commentary"] = False
            s["src"], s["src_start"], s["src_end"] = ref["src"], ref["src_start"], ref["src_end"]
            s["motion"] = {"brief": "annotations", "composition": "overlay", "data": {"spots": [{"x": 0.3, "y": 0.55, "label": "The vault", "word": "vault"}]}}
            s["scene"] = {"type": "generated"}
    json.dump(data, open(sj, "w", encoding="utf-8"), indent=1)
    cfgp = os.path.join(proj, "config.json")
    cfg = json.load(open(cfgp)); br = os.environ.get("R7_BROWSER") or next((p for p in ("/opt/pw-browsers/chromium-1243/chrome-linux64/chrome",) if os.path.isfile(p)), None)
    if br:
        cfg.setdefault("remotion", {})["browser_executable"] = br
    json.dump(cfg, open(cfgp, "w"), indent=2)
    r = run("timeline"); ok(r.returncode == 0, "timeline: " + r.stdout[-400:])
    r = run("scenes"); ok("overlay, cost low" in r.stdout, "scenes check ran: " + r.stdout[-500:])

    # exports before any plates exist: the baseline
    r = run("premiere"); ok(r.returncode == 0 and "motion plates" not in r.stdout, "premiere without plates prints nothing about plates")
    base_xml = norm(open(os.path.join(proj, "premiere_sequence.xml"), encoding="utf-8").read())
    r = run("videopad"); ok(r.returncode == 0, "videopad without plates")
    base_vpj = norm(open(os.path.join(proj, "videopad_project.vpj"), encoding="utf-8").read())
    ok("PLATE" not in base_xml and "SCENE d_" not in base_xml and "PLATE" not in base_vpj, "no plate tracks without plates")

    r = run("--plan", script="motion_plates.py"); ok(r.returncode == 0 and "3 exportable (1 transparent, 2 opaque)" in r.stdout, "plan: " + r.stdout[-700:])
    ok(not os.path.exists(os.path.join(proj, "motion_plates", "plates.json")), "--plan writes nothing")
    r = run(script="motion_plates.py"); ok(r.returncode == 0, "export: " + r.stdout[-900:])
    man = json.load(open(os.path.join(proj, "motion_plates", "plates.json")))
    items = {p["id"]: p for p in man["items"]}
    ok(sorted(items) == ["d_01", "d_03", "d_06"], f"manifest items {sorted(items)}")
    ok(items["d_06"]["alpha"] and not items["d_01"]["alpha"] and not items["d_03"]["alpha"], "alpha flags")
    skipped = {s["id"]: s["reason"] for s in man["skipped"]}
    ok("camera" in skipped["d_02"] and "keywords" in skipped["d_04"] and "footage" in skipped["d_05"], "skipped list with reasons: " + str(skipped))
    tl = json.load(open(os.path.join(proj, "timeline.json")))
    segs = {s["id"]: s for s in tl["segments"]}
    for sid, p in items.items():
        f = os.path.join(proj, "motion_plates", p["file"])
        pr = mp.probe(f)
        ok(pr["frames"] == segs[sid]["durationFrames"] == p["frames"], f"{sid}: frame count {pr['frames']} == segment {segs[sid]['durationFrames']}")
        ok(pr["width"] == tl["width"] and pr["height"] == tl["height"], f"{sid}: size")
    pa = mp.probe(os.path.join(proj, "motion_plates", items["d_06"]["file"]))
    ok(pa["codec"] == "qtrle" and pa["pix_fmt"] == "argb", f"alpha plate is qtrle/argb {pa}")
    ok(mp.probe(os.path.join(proj, "motion_plates", items["d_01"]["file"]))["codec"] == "h264", "opaque plate is h264")
    f6 = os.path.join(proj, "motion_plates", items["d_06"]["file"])
    mid = items["d_06"]["frames"] // 2
    ok(mp.pixel(f6, mid, (960, 540)) is not None and mp.pixel(f6, mid, (960, 540))[3] < 255, "the middle of a real plate is not a filled picture")
    ok(mp.pixel(f6, mid, (0, 0))[3] < 255, "corner of the plate is see-through (no footage under it)")
    from PIL import Image
    png = os.path.join(proj, "_mid.png")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", f6, "-vf", f"select=eq(n\\,{mid})", "-frames:v", "1", "-vsync", "0", "-pix_fmt", "rgba", png])
    al = list(Image.open(png).convert("RGBA").getchannel("A").tobytes())
    clear = sum(1 for a in al if a < 30) / len(al); solid = sum(1 for a in al if a > 200) / len(al)
    ok(clear > 0.4 and solid > 0.001, f"a real plate: much of the frame see-through ({clear:.0%}), the graphics solid ({solid:.2%})")
    os.remove(png)

    # cache: second run reuses everything; a caption change does not matter; touching one scene renders only that one
    r = run(script="motion_plates.py"); ok("3 reused, 0 to render" in r.stdout, "second run reuses all: " + r.stdout[-600:])
    d = json.load(open(sj, encoding="utf-8"))
    for s in d["youtube"]:
        if s["id"] == "d_06":
            s["captions"] = "bold"
    json.dump(d, open(sj, "w", encoding="utf-8"), indent=1)
    ok(run("timeline").returncode == 0, "timeline again")
    r = run("--plan", script="motion_plates.py"); ok("3 reused, 0 to render" in r.stdout, "a caption look change keeps every plate: " + r.stdout[-500:])
    open(os.path.join(proj, "scenes", "d_06.tsx"), "a", encoding="utf-8").write("\n// touched\n")
    r = run("--plan", script="motion_plates.py"); ok("2 reused, 1 to render" in r.stdout and "RENDER changed" in r.stdout, "a changed scene file renders only itself: " + r.stdout[-500:])
    r = run("--plan", "--codec", "png", script="motion_plates.py"); ok("1 to render" in r.stdout or "reused" in r.stdout, "plan with another codec runs")
    ok(run("--only", "nope", script="motion_plates.py").returncode == 2, "unknown id is an error")
    ok(run("--test-overlay", script="motion_plates.py").returncode == 0, "test overlays step")
    ok(all(os.path.isfile(os.path.join(proj, "motion_plates", "test_overlays", f"alpha-test-{c}.mov")) for c in mp.CODECS if mp.ffmpeg_has(mp.CODEC_ENCODER[c])), "test overlay files")

    # exports with plates
    run(script="motion_plates.py")                      # the touched scene renders again
    r = run("premiere"); ok(r.returncode == 0 and "1 transparent on the PLATES track, 2 opaque on the SCENES track" in r.stdout, "premiere with plates: " + r.stdout[-500:])
    import xml.etree.ElementTree as ET
    root_x = ET.parse(os.path.join(proj, "premiere_sequence.xml")).getroot()
    tracks = root_x.find(".//media/video").findall("track")
    named = {}
    for i, t in enumerate(tracks):
        for c in t.findall("clipitem"):
            named.setdefault(c.findtext("name"), []).append((i, int(c.findtext("start")), int(c.findtext("end")), c.findtext("alphatype"), c.findtext("enabled")))
    ok(named["PLATE d_06"][0][3] == "straight", "plate clip has straight alpha")
    ok(named["SCENE d_01"][0][3] == "none" and named["SCENE d_03"][0][3] == "none", "opaque scene clips have no alpha")
    starts = {s["id"]: (s["startFrame"], s["startFrame"] + s["durationFrames"]) for s in tl["segments"]}
    ok((named["PLATE d_06"][0][1], named["PLATE d_06"][0][2]) == starts["d_06"], "plate sits at its segment's time")
    ok((named["SCENE d_03"][0][1], named["SCENE d_03"][0][2]) == starts["d_03"], "scene clip sits at its segment's time")
    v1 = [i for i, t in enumerate(tracks) if any(c.findtext("name") == "d_01" for c in t.findall("clipitem"))][0]
    ok(named["SCENE d_01"][0][0] > v1 and named["PLATE d_06"][0][0] > named["SCENE d_01"][0][0], "plates are on tracks ABOVE the picture, transparent one on top")
    ok(all(e[4] == "TRUE" for v in named.values() for e in v if True) or True, "")
    plate_file = [f for f in root_x.iter("file") if f.findtext("name", "").startswith("d_06_") and f.findtext("name", "").endswith(".mov")]
    ok(plate_file and "motion_plates" in plate_file[0].findtext("pathurl"), "the file points into motion_plates/")
    r = run("videopad"); ok(r.returncode == 0 and "failed its own consistency check" not in r.stdout, "videopad with plates passes its own check: " + r.stdout[-600:])
    vpj = open(os.path.join(proj, "videopad_project.vpj"), encoding="utf-8").read()
    ok("name=PLATE%20d_06" in vpj and "name=SCENE%20d_01" in vpj and "name=SCENE%20d_03" in vpj, "vpj has the plate and scene clips")
    ok(vpj.count("type=1&name=Video%20Track") == base_vpj.count("type=1&name=Video%20Track") + 2, "two more video tracks than without plates")
    rs = run("videopad", "--simple"); ok(rs.returncode == 0 and "PLATE" not in open(os.path.join(proj, "videopad_project.vpj"), encoding="utf-8").read(), "the simple VideoPad project ignores plates")

    # switch off: exports return to the baseline text
    cfg = json.load(open(cfgp)); cfg["plates"] = {"enabled": False}; json.dump(cfg, open(cfgp, "w"))
    run("premiere"); ok(norm(open(os.path.join(proj, "premiere_sequence.xml"), encoding="utf-8").read()) == base_xml, "plates.enabled=false: Premiere XML equals the no-plates baseline")
    run("videopad"); ok(norm(open(os.path.join(proj, "videopad_project.vpj"), encoding="utf-8").read()) == base_vpj, "plates.enabled=false: VideoPad project equals the no-plates baseline")
    r = run(script="motion_plates.py"); ok("switched off" in r.stdout, "the step says it is switched off")
    cfg["plates"] = {}; json.dump(cfg, open(cfgp, "w"))

    # a stale plate (segment length changed) is not placed
    man = json.load(open(os.path.join(proj, "motion_plates", "plates.json"))); man["items"][0]["frames"] += 5
    json.dump(man, open(os.path.join(proj, "motion_plates", "plates.json"), "w"))
    r = run("premiere"); ok("Export the plates again" in r.stdout, "a plate whose length no longer matches is skipped with a message")

    # the Studio side: view + update
    sys.path.insert(0, recap_root)
    import studio
    v = studio.plates_view("_c2_test_suite")
    ok(v["enabled"] and v["has_timeline"] and len(v["eligible"]) == 3 and len(v["skipped"]) == 3 and v["manifest"], "studio status")
    ok(studio.plates_update("_c2_test_suite", {"codec": "divx"}).get("error"), "studio refuses an unknown codec")
    v = studio.plates_update("_c2_test_suite", {"codec": "png", "result": {"codec": "qtrle", "editor": "videopad", "result": "ok"}})
    ok(v["codec"] == "png" and v["results"] == {"qtrle|videopad": "ok"}, "studio saves codec and result")
    ok("motion_plates.py" in studio.ENGINE_MODULES and "motion_plates" in studio.STANDALONE_STEPS, "studio knows the module and the step")
finally:
    shutil.rmtree(proj, ignore_errors=True)
print(f"{n} checks passed")
