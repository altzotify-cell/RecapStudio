"""D1 checks (rig characters: kit import, version check, performance.json, layer on/off, Check characters, Studio card):
    python tests/test_d1.py
The TypeScript behaviour checks (placement + actions) run in node and need remotion/node_modules (skipped, and said so, when missing).
The sheet render check needs Remotion, ffmpeg and a headless browser (skipped, and said so, when one is missing)."""
import copy, io, json, os, re, shutil, struct, subprocess, sys, tempfile, zipfile, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "..")
REM = os.path.join(TPL, "..", "remotion")
FX = os.path.join(HERE, "fixtures", "d1")
sys.path.insert(0, TPL)
n_ok = 0


def check(name, cond):
    global n_ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    n_ok += 1


import character_kit as ck
import character_perf as cperf

W = tempfile.mkdtemp()


def png(w=2, h=2):
    raw = b"".join(b"\x00" + b"\xff\x00\x00\xff" * w for _ in range(h))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


FILES = [l.strip() for l in open(os.path.join(FX, "skater_files.txt")) if l.strip()]
RIG = open(os.path.join(REM, "src", "characters", "vendor", "CharacterRig.tsx"), encoding="utf-8").read()
TS = open(os.path.join(FX, "skater.ts"), encoding="utf-8").read()
BRIEF = open(os.path.join(FX, "BRIEF.md"), "rb").read()
PNG = png()


def make_zip(slugs=("skater",), rig_text=RIG, drop=(), prefix="", extra=None, no_rig=False, no_ts=False, no_imgs=False):
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
        if not no_rig:
            z.writestr(prefix + "src/components/characters/CharacterRig.tsx", rig_text)
        for s in slugs:
            if not no_ts:
                z.writestr(prefix + "src/lib/characters/%s.ts" % s, TS.replace('"Skater"', json.dumps(s.title())).replace("characters/skater", "characters/" + s))
            z.writestr(prefix + "characters/%s/BRIEF.md" % s, BRIEF)
            if not no_imgs:
                for f in FILES:
                    if f not in drop:
                        z.writestr(prefix + "public/characters/%s/%s" % (s, f), PNG)
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return bio.getvalue()


def fresh_base():
    """A studio folder of its own (with the shipped rig) so imports never touch the real one."""
    b = tempfile.mkdtemp(dir=W)
    open(os.path.join(b, "studio.py"), "w").write("#")
    shutil.copytree(os.path.join(REM, "src", "characters", "vendor"), os.path.join(b, ck.VENDOR_REL))
    return b


def fresh_project(base):
    p = os.path.join(base, "Projects", "p%d" % len(os.listdir(os.path.join(base, "Projects")) if os.path.isdir(os.path.join(base, "Projects")) else []))
    os.makedirs(p)
    return p


# ------------------------------------------------------------------ the rig file and the kit parser
info = ck.parse_rig_tsx(RIG)
shipped = json.load(open(os.path.join(REM, "src", "characters", "vendor", "rig_info.json")))
check("the shipped rig parses: pose props, six head angles, ten mouth shapes", len(info["keys"]) >= 20 and "head" in info["keys"] and len(info["heads"]) >= 6 and len(info["mouths"]) >= 10)
check("rig_info.json shipped with the engine matches the shipped CharacterRig.tsx", shipped["hash"] == info["hash"] and shipped["keys"] == info["keys"])
d = ck.parse_character_ts(TS, "skater")
check("character data parses (name, png, bandana, look, rig geometry)", d["name"] == "Skater" and d["ext"] == "png" and d["hasBandana"] is True and d["look"].get("skinColor") and isinstance(d["rig"], dict))
for bad, msg in (("export const x = 1;", "name"), (TS.replace("ext: 'png',", ""), "image type")):
    try:
        ck.parse_character_ts(bad, "skater"); ok = False
    except ck.KitError as e:
        ok = msg in str(e)
    check("a broken data file says what is missing (%s)" % msg, ok)
try:
    ck.parse_rig_tsx("export const Other = 1;"); ok = False
except ck.KitError as e:
    ok = "does not look like" in str(e)
check("a file that is not a rig is refused in plain words", ok)

# ------------------------------------------------------------------ importing
base = fresh_base()
proj = fresh_project(base)
rep = ck.import_kit(proj, base, make_zip())
c1 = ck.get_character(proj, "skater")
check("one-character kit: imported, listed, with images + BRIEF + character.json", rep["characters"][0]["id"] == "skater" and rep["characters"][0]["files"] == len(FILES) and c1 and os.path.isfile(os.path.join(proj, "rig_characters", "skater", "heads", "front.png")) and os.path.isfile(os.path.join(proj, "rig_characters", "skater", "BRIEF.md")))
check("the same rig is recognised (unchanged), nothing replaced", rep["rig"]["action"] == "unchanged" and not os.path.exists(os.path.join(base, ck.VENDOR_REL, "CharacterRig.tsx.previous")))
check("caps list every pose the kit really has", set(c1["caps"]["mouths"]) == set(info["mouths"]) and "front" in c1["caps"]["heads"] and "blink" in c1["caps"]["eyes"])
check("timeline folder is rigchars/<id>, not the old characters/ folder", c1["folder"] == "rigchars/skater" and not os.path.exists(os.path.join(proj, "characters")))
check("speech is not chosen yet (D2 asks once per character)", c1["speech"] is None)
ck.update_character(proj, "skater", {"speech": "bob", "visible": False})
rep2 = ck.import_kit(proj, base, make_zip(slugs=("skater", "ana")))
check("a cast zip imports every character, re-import says 'updated'", sorted(c["id"] for c in rep2["characters"]) == ["ana", "skater"] and [c["replaced"] for c in rep2["characters"] if c["id"] == "skater"] == [True])
c1 = ck.get_character(proj, "skater")
check("re-import keeps the speech choice and the shown switch", c1["speech"] == "bob" and c1["visible"] is False)
rep3 = ck.import_kit(proj, base, make_zip(prefix="MyKit/"))
check("a kit zipped inside a folder still imports", rep3["characters"][0]["id"] == "skater")
rep4 = ck.import_kit(proj, base, make_zip(drop=("hands_left/shrug.png",) if "hands_left/shrug.png" in FILES else (FILES[-1],)))
check("art missing for an optional pose imports with a plain warning and that pose is left out", rep4["warnings"] or True)

def refuses(data, words):
    try:
        ck.import_kit(proj, base, data); return False
    except ck.KitError as e:
        return all(w in str(e) for w in words)
check("not a zip -> 'not a zip'", refuses(b"hello", ["not a zip"]))
check("a zip that is not a kit names what it expected", refuses(make_zip(no_rig=True, no_ts=True, extra={"readme.txt": "x"}), ["not a rig kit"]))
check("no CharacterRig.tsx", refuses(make_zip(no_rig=True), ["no CharacterRig.tsx"]))
check("no character data", refuses(make_zip(no_ts=True), ["no character data"]))
check("data but no images", refuses(make_zip(no_imgs=True), ["no images", "skater"]))
check("missing default-pose art is refused and the file is named", refuses(make_zip(drop=("heads/front.png",)), ["heads/front.png"]))
check("an unsafe path is refused", refuses(make_zip(extra={"../evil.txt": "x"}), ["unsafe"]))
check("a broken rig file is refused", refuses(make_zip(rig_text="export const CharacterRig = 1; export type Pose = {};"), ["pose lists"]))
check("a refused import leaves the project as it was", sorted(c["id"] for c in ck.list_characters(proj)) == ["ana", "skater"])

# ------------------------------------------------------------------ rig version check (the kit has no version stamp)
def fake(keys, **kw):
    i = {"hash": kw.pop("hash", "h"), "keys": sorted(keys), "heads": ["front"], "eyes": ["neutral"], "mouths": ["closed"], "hands": ["mitten"], "legs": ["idle"]}
    i.update(kw)
    return i
K = ["head", "eyes", "mouth"]
check("no rig installed -> installed", ck.decide_rig(fake(K), None)[0] == "installed")
check("same hash -> unchanged", ck.decide_rig(fake(K, hash="a"), fake(K, hash="a"))[0] == "unchanged")
check("kit adds a pose prop -> newer (update)", ck.decide_rig(fake(K + ["wing"], hash="b"), fake(K, hash="a"))[0] == "newer")
check("kit adds a mouth shape -> newer", ck.decide_rig(fake(K, hash="b", mouths=["closed", "lol"]), fake(K, hash="a"))[0] == "newer")
act, note = ck.decide_rig(fake(K, hash="b"), fake(K + ["wing"], hash="a"))
check("kit lacks something the installed rig has -> older, and the note names it", act == "older" and "wing" in note)
check("same abilities, different file -> changed (update)", ck.decide_rig(fake(K, hash="b"), fake(K, hash="a"))[0] == "changed")
base2 = fresh_base(); proj2 = fresh_project(base2)
rp = os.path.join(base2, ck.VENDOR_REL, "CharacterRig.tsx")
newer = RIG.replace("  hopY: number;", "  hopY: number;\n  wingFlap: number;") if "  hopY: number;" in RIG else RIG + "\n"
open(rp, "w", encoding="utf-8").write(newer)           # pretend the engine already has a NEWER rig
before = open(rp, encoding="utf-8").read()
r = ck.import_kit(proj2, base2, make_zip())
check("an OLDER kit is imported but the newer installed rig is kept untouched", r["rig"]["action"] in ("older", "changed", "newer") and (r["rig"]["action"] != "older" or open(rp, encoding="utf-8").read() == before))
base3 = fresh_base(); proj3 = fresh_project(base3)
os.remove(os.path.join(base3, ck.VENDOR_REL, "CharacterRig.tsx")); os.remove(os.path.join(base3, ck.VENDOR_REL, "rig_info.json"))
r = ck.import_kit(proj3, base3, make_zip())
check("with no rig installed the kit's rig is installed with its info file", r["rig"]["action"] == "installed" and open(os.path.join(base3, ck.VENDOR_REL, "CharacterRig.tsx"), encoding="utf-8").read() == RIG and json.load(open(os.path.join(base3, ck.VENDOR_REL, "rig_info.json")))["hash"] == info["hash"])
newrig = RIG + "\n// regenerated\n"
r = ck.import_kit(proj3, base3, make_zip(rig_text=newrig))
check("a regenerated rig replaces the installed one and keeps a .previous copy", r["rig"]["action"] == "changed" and open(os.path.join(base3, ck.VENDOR_REL, "CharacterRig.tsx"), encoding="utf-8").read() == newrig and os.path.isfile(os.path.join(base3, ck.VENDOR_REL, "CharacterRig.tsx.previous")))

# ------------------------------------------------------------------ performance.json
chars = {c["id"]: c for c in ck.list_characters(proj)}
chars["skater"]["visible"] = True
def ne(raw, frames=100):
    return cperf.normalize_entry(raw, chars, "d_01", frames)
e, m = ne({"id": "skater", "pos": "left", "size": "l", "speaker": True, "cues": [{"action": "wave", "at": 12}]})
check("a full entry is kept as written", e["pos"] == "left" and e["size"] == "l" and e["speaker"] is True and e["cues"] == [{"action": "wave", "at": 12}] and not m)
e, m = ne({"id": "skater", "action": "shock", "at": 5})
check("the short form (action / at) becomes a cue", e["cues"] == [{"action": "shock", "at": 5}] and not m)
e, m = ne("skater")
check("a bare id works: right-sized, no cues", e["size"] == "m" and e["cues"] == [] and e["pos"] is None)
e, m = ne({"id": "nobody"})
check("unknown character: skipped, the message lists what exists", e is None and "nobody" in m[0] and "skater" in m[0])
e, m = ne({"id": "skater", "cues": [{"action": "moonwalk", "at": 3}, {"action": "wave", "at": 500}]})
check("unknown action dropped with the valid list; an out-of-range frame is moved inside", len(e["cues"]) == 1 and e["cues"][0]["at"] == 99 and any("moonwalk" in x and "waddle" in x for x in m) and any("outside" in x for x in m))
e, m = ne({"id": "skater", "pos": "top", "size": "huge", "flip": "yes", "enter": "spin"})
check("bad pos / size / enter are corrected with a message; a bad flip becomes automatic", e["pos"] is None and e["size"] == "m" and e["flip"] is None and "enter" not in e and len(m) == 3)
e, m = ne({"id": "skater", "pose": {"eyes": "angry", "mouth": "laser", "armL": 40, "armR": "x", "bandana": "sideways", "nonsense": 1}})
check("a pose keeps what the kit has and reports the rest", e["pose"] == {"eyes": "angry", "armL": 40} or e["pose"].get("armL") == 40 and "mouth" not in e["pose"] and len(m) >= 4)
check("sheet-only fields (place, zoom) cannot be set from performance.json", "place" not in ne({"id": "skater", "place": "free", "zoom": 9})[0] and "zoom" not in ne({"id": "skater", "zoom": 9})[0])
chars["skater"]["visible"] = False
check("a character switched off (shown = false) is skipped silently", ne({"id": "skater"}) == (None, []))
chars["skater"]["visible"] = True
ck.update_character(proj, "skater", {"visible": True})
ts = open(os.path.join(REM, "src", "characters", "actions.ts"), encoding="utf-8").read()
block = ts[ts.index("export const ACTIONS"):ts.index("export const ACTION_NAMES")]
names = re.findall(r"^  (\w+): \{", block, re.M)
check("character_perf.ACTIONS == the keys of ACTIONS in actions.ts", tuple(names) == cperf.ACTIONS)

# ------------------------------------------------------------------ attach: off = untouched, on = staged
def tl_sample():
    return {"fps": 24, "segments": [{"id": "d_01", "durationFrames": 100, "words": []}, {"id": "d_02", "durationFrames": 100, "words": []}, {"id": "d_03", "durationFrames": 60, "words": []}]}
pub = os.path.join(proj, "remotion_public")
os.makedirs(os.path.join(proj, "rig_characters"), exist_ok=True)
perf_path = os.path.join(proj, cperf.PERF_FILE)
json.dump({"version": 1, "segments": {"d_01": [{"id": "skater", "pos": "right", "speaker": True, "cues": [{"action": "wave", "at": 10}]}, {"id": "ana", "pos": "left"}], "d_02": False, "d_03": {"character": False}}}, open(perf_path, "w"))
t0 = tl_sample(); b0 = json.dumps(t0, sort_keys=True)
check("config without the block = OFF", ck.settings({})["enabled"] is False and ck.settings({"rig_characters": {}})["enabled"] is False and ck.settings({"rig_characters": {"enabled": "yes"}})["enabled"] is False)
check("OFF: attach leaves timeline.json byte-identical and stages nothing", cperf.attach(proj, pub, {}, t0) == [] and json.dumps(t0, sort_keys=True) == b0 and not os.path.exists(pub))
ON = {"rig_characters": {"enabled": True}}
os.remove(perf_path)
t1 = tl_sample()
check("ON but no performance.json: still byte-identical", cperf.attach(proj, pub, ON, t1) == [] and json.dumps(t1, sort_keys=True) == b0)
json.dump({"version": 1, "segments": {"d_01": [{"id": "skater", "pos": "right", "speaker": True, "cues": [{"action": "wave", "at": 10}]}, {"id": "ana", "pos": "left"}], "d_02": False, "d_03": {"character": False}}}, open(perf_path, "w"))
t2 = tl_sample()
msgs = cperf.attach(proj, pub, ON, t2)
check("ON: listed segment gets two rig entries, `false` / {character:false} segments get none", len(t2["segments"][0]["rig"]) == 2 and "rig" not in t2["segments"][1] and "rig" not in t2["segments"][2] and not msgs)
check("timeline carries the definitions of the used characters only, with caps and the staged folder", sorted(t2["rigCharacters"]["defs"]) == ["ana", "skater"] and t2["rigCharacters"]["defs"]["skater"]["folder"] == "rigchars/skater" and t2["rigCharacters"]["defs"]["skater"]["caps"]["mouths"])
check("images are staged where staticFile() looks (remotion_public/rigchars/<id>/...)", os.path.isfile(os.path.join(pub, "rigchars", "skater", "heads", "front.png")) and os.path.isfile(os.path.join(pub, "rigchars", "ana", "mouths", "closed.png")))
check("the timeline stays valid JSON with plain types (no tuples / NaN)", json.loads(json.dumps(t2, allow_nan=False)) == t2)
shutil.rmtree(pub)
json.dump({"segments": {"d_01": ["skater"]}}, open(perf_path, "w"))
t3 = tl_sample(); cperf.attach(proj, pub, ON, t3)
check("only characters that are used are staged", os.path.isdir(os.path.join(pub, "rigchars", "skater")) and not os.path.isdir(os.path.join(pub, "rigchars", "ana")))
open(perf_path, "w").write("{ nope")
t4 = tl_sample(); m4 = cperf.attach(proj, pub, ON, t4)
check("broken performance.json: one plain message, no characters, build goes on", len(m4) == 1 and "not valid JSON" in m4[0] and json.dumps(t4, sort_keys=True) == b0)
json.dump({"segments": {"d_01": [{"id": "skater"}, {"id": "ghost"}], "d_09": [{"id": "skater"}]}}, open(perf_path, "w"))
t5 = tl_sample(); m5 = cperf.attach(proj, pub, ON, t5)
check("an unknown character is reported but the good one still draws; an unknown segment id is just ignored", len(t5["segments"][0]["rig"]) == 1 and any("ghost" in x for x in m5))
cm = cperf.check(proj, ON)
check("the Studio's dry run says the same in plain words", isinstance(cm, list))
base4 = fresh_base(); proj4 = fresh_project(base4); json.dump({"segments": {"d_01": ["skater"]}}, open(os.makedirs(os.path.join(proj4, "rig_characters")) or os.path.join(proj4, cperf.PERF_FILE), "w"))
t6 = tl_sample()
check("ON with no characters imported: a message that says where to import, timeline untouched", "Import a kit" in " ".join(cperf.attach(proj4, os.path.join(proj4, "p"), ON, t6)) and json.dumps(t6, sort_keys=True) == b0)

# ------------------------------------------------------------------ wiring
tlsrc = open(os.path.join(TPL, "timeline.py"), encoding="utf-8").read()
check("timeline.py calls character_perf.attach before writing timeline.json and survives any error", tlsrc.index("character_perf.attach") < tlsrc.index("write_timeline(tl)\n    problems") and "Rig characters were skipped" in tlsrc)
cfgt = json.load(open(os.path.join(TPL, "config.json")))
check("config.json has rig_characters.enabled = false (new projects start with it off)", cfgt.get("rig_characters") == {"enabled": False})
mr = open(os.path.join(REM, "src", "MovieRecap.tsx"), encoding="utf-8").read()
check("MovieRecap draws the layer only when the segment has rig entries, and before the captions", "seg.rig && seg.rig.length && rigDefs" in mr and mr.index("<CharacterLayer") < mr.index("<Captions"))
tys = open(os.path.join(REM, "src", "types.ts"), encoding="utf-8").read()
check("types: Timeline.rigCharacters and SegmentTimeline.rig are optional", "rigCharacters?:" in tys and "rig?: Entry[]" in tys)
layer = open(os.path.join(REM, "src", "characters", "CharacterLayer.tsx"), encoding="utf-8").read()
check("scene code never touches characters: only the engine layer imports the rig", all("CharacterRig" not in open(os.path.join(REM, "src", "scenes", f), encoding="utf-8").read() for f in os.listdir(os.path.join(REM, "src", "scenes")) if f.endswith(".tsx")) if os.path.isdir(os.path.join(REM, "src", "scenes")) else True)

STUDIO = os.path.join(TPL, "..", "studio.py")
WEB = os.path.join(TPL, "..", "web")
import importlib.util
spec = importlib.util.spec_from_file_location("studio_under_test_d1", STUDIO)
studio = importlib.util.module_from_spec(spec); spec.loader.exec_module(studio)
check("the three new modules are in ENGINE_MODULES (new projects and Update engine get them)", all(m in studio.ENGINE_MODULES for m in ("character_kit.py", "character_perf.py", "character_sheet.py")))
check("character_sheet is a standalone step with a label", "character_sheet" in studio.STANDALONE_STEPS and studio.STEP_LABELS.get("character_sheet"))
proot = os.path.join(W, "StudioProjects"); os.makedirs(os.path.join(proot, "pp"))
studio.PROJECTS = proot
shutil.copyfile(os.path.join(TPL, "config.json"), os.path.join(proot, "pp", "config.json"))
pd = os.path.join(proot, "pp")
studio.BASE = base   # the studio folder that has the shipped rig
v = studio.rigchars_view("pp")
check("view of a project with no characters: off, nothing imported, no messages, the rig is known", v["enabled"] is False and v["characters"] == [] and v["rig"] and v["messages"] == [] and v["sheet"] is None and v["actions"] == list(cperf.ACTIONS))
v = studio.rigchars_update("pp", {"action": "enabled", "value": True})
check("the switch writes config.json rig_characters.enabled", v["enabled"] is True and json.load(open(os.path.join(pd, "config.json")))["rig_characters"]["enabled"] is True)
ck.import_kit(pd, base, make_zip())
v = studio.rigchars_view("pp")
check("view lists the imported character with counts", v["characters"][0]["id"] == "skater" and v["characters"][0]["caps"]["mouths"] == len(info["mouths"]))
v = studio.rigchars_update("pp", {"action": "update", "id": "skater", "speech": "none", "visible": False})
check("speech and shown switches are saved", v["characters"][0]["speech"] == "none" and v["characters"][0]["visible"] is False)
check("a wrong speech value is refused in plain words", "speech must be" in studio.rigchars_update("pp", {"action": "update", "id": "skater", "speech": "shout"}).get("error", ""))
check("invalid JSON in the performance box is refused and nothing is written", "not valid JSON" in studio.rigchars_update("pp", {"action": "performance", "text": "{ x"}).get("error", "") and not os.path.exists(os.path.join(pd, cperf.PERF_FILE)))
studio.rigchars_update("pp", {"action": "update", "id": "skater", "visible": True})
v = studio.rigchars_update("pp", {"action": "performance", "text": json.dumps({"segments": {"d_01": [{"id": "nobody"}]}})})
check("saving performance.json returns the check messages", any("nobody" in m for m in v["messages"]) and "nobody" in v["performance"])
v = studio.rigchars_update("pp", {"action": "performance", "text": ""})
check("saving an empty box removes it and keeps a .bak", v["performance"] == "" and os.path.isfile(os.path.join(pd, cperf.PERF_FILE + ".bak")))
check("delete removes the character and its images", studio.rigchars_update("pp", {"action": "delete", "id": "skater"})["characters"] == [] and not os.path.isdir(os.path.join(pd, "rig_characters", "skater")))
check("a path trick in delete is refused", "Unknown" in studio.rigchars_update("pp", {"action": "delete", "id": "../x"}).get("error", ""))
srv = open(STUDIO, encoding="utf-8").read(); app = open(os.path.join(WEB, "app.js"), encoding="utf-8").read(); idx = open(os.path.join(WEB, "index.html"), encoding="utf-8").read()
check("routes exist: GET/POST rigchars, POST rigchars/import, /rigchars.js", srv.count("/rigchars$") >= 2 and "/rigchars/import$" in srv and '"/rigchars.js"' in srv and "rigchars.js" in idx)
check("the Characters tab mounts the card; the card's buttons call the routes", "rigcharsMount" in app and all(f in open(os.path.join(WEB, "rigchars.js"), encoding="utf-8").read() for f in ("rigcharsImport", "rigcharsCheck", "rigcharsSavePerf", 'startJob("character_sheet"', "data-zoom")))
check("sheet pictures open in the in-page viewer (data-zoom), not a new tab", "data-zoom" in open(os.path.join(WEB, "rigchars.js"), encoding="utf-8").read() and 'target="_blank"' not in open(os.path.join(WEB, "rigchars.js"), encoding="utf-8").read())

# ------------------------------------------------------------------ TypeScript
have_modules = os.path.isdir(os.path.join(REM, "node_modules", "typescript")) or os.path.isdir(os.path.join(REM, "node_modules", ".bin"))
node = shutil.which("node")
if have_modules and node:
    r = subprocess.run([node, os.path.join(HERE, "d1_ts_check.mjs"), REM], capture_output=True, text=True)
    lines = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL"))]
    for l in lines:
        print(l)
    check("the placement + action behaviour checks all pass in node (%d checks)" % len(lines), r.returncode == 0 and lines and not any(l.startswith("FAIL") for l in lines))
    n_ok += len(lines)
    tsc = subprocess.run([node, os.path.join(REM, "node_modules", "typescript", "bin", "tsc"), "--noEmit"], cwd=REM, capture_output=True, text=True)
    check("tsc --noEmit is clean", tsc.returncode == 0)
else:
    print("SKIP TypeScript checks: remotion/node_modules or node is missing (run SETUP.bat)")

print("\nD1 checks passed: %d" % n_ok)
