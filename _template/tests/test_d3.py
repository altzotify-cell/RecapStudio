"""D3 checks (custom actions, locks and merge, character-pass prompt, cache rule, editor endpoints): python tests/test_d3.py
The action checker needs node + remotion/node_modules (skipped, and said so, when missing)."""
import importlib.util, json, os, shutil, sys, tempfile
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


import character_actions as ca
import character_kit as ck
import character_pass as cpass
import character_perf as cperf

HAVE_NODE = bool(shutil.which("node")) and os.path.isdir(os.path.join(REM, "node_modules", "typescript"))
W = tempfile.mkdtemp()
base = os.path.join(W, "Studio")
os.makedirs(os.path.join(base, "remotion", "src", "generated"))
shutil.copytree(os.path.join(REM, "tools"), os.path.join(base, "remotion", "tools"))
open(os.path.join(base, "studio.py"), "w").write("#")
if HAVE_NODE:
    os.symlink(os.path.join(REM, "node_modules"), os.path.join(base, "remotion", "node_modules"))
rdir = os.path.join(base, "remotion")
root = os.path.join(base, "Projects", "p")
os.makedirs(os.path.join(root, ck.RIG_DIR))
CAPS = {"heads": ["front"], "eyes": ["neutral", "blink", "angry"], "mouths": ["closed", "oh_round"], "hands": ["mitten", "point"], "legs": ["idle"]}
os.makedirs(os.path.join(root, ck.RIG_DIR, "skater"))
json.dump({"id": "skater", "name": "Skater", "folder": "skater", "ext": "png", "hasBandana": True, "caps": CAPS, "speech": "mouth", "visible": True,
           "kit": {"imported": "2026-01-01"}, "rig": None}, open(os.path.join(root, ck.RIG_DIR, "skater", "character.json"), "w"))
open(os.path.join(root, ck.RIG_DIR, "skater", "BRIEF.md"), "w").write("Skater: loud, short fuse.")
CH = {c["id"]: c for c in ck.list_characters(root)}

GOOD = "// stomp: heavy stomp\nexport const frames = 36;\nexport default (c: {f: number; fps: number; opts: Record<string, unknown>}) => ({hopY: c.f % 12 < 3 ? -20 : 0});\n"
BAD = {
    "rnd": "export default (c) => ({hopY: Math.random() * 5});",
    "net": "export default (c) => { fetch('https://x.y'); return {}; };",
    "imp": "import {Img} from 'remotion';\nexport default (c) => ({});",
    "clock": "export default (c) => ({hopY: Date.now() % 7});",
    "nodef": "export const frames = 5;",
    "syn": "export default (c) => ({hopY: ;",
    "img": "export default (c) => { const x = Img; return {}; };",
    "evl": "export default (c) => { eval('1'); return {}; };",
    "url": "export default (c) => ({note: 'http://evil.example'});",
}
os.makedirs(ca.actions_dir(root))
open(os.path.join(ca.actions_dir(root), "stomp.tsx"), "w").write(GOOD)
for k, v in BAD.items():
    open(os.path.join(ca.actions_dir(root), k + ".tsx"), "w").write(v)

check("action names: lower-case, not a built-in", ca.valid_name("stomp", cperf.ACTIONS) is None and ca.valid_name("Stomp") and ca.valid_name("wave", cperf.ACTIONS) and ca.valid_name("a"))
check("list_actions sees the files", {a["name"] for a in ca.list_actions(root)} == {"stomp"} | set(BAD))

if HAVE_NODE:
    rep = ca.check(root, rdir)
    check("a good action passes and its default length is read", rep["stomp"]["ok"] and rep["stomp"]["frames"] == 36)
    for k in BAD:
        check("rejected with a reason: " + k, not rep[k]["ok"] and rep[k]["errors"])
    check("Math.random message is plain", any("Math.random" in e for e in rep["rnd"]["errors"]) and any("network" in e for e in rep["net"]["errors"]))
    check("import of Img and a missing default export are both named", any("imports" in e for e in rep["imp"]["errors"]) and any("export default" in e for e in rep["nodef"]["errors"]))
    usable, rejected, hashes = ca.resolve(root, rdir, cperf.ACTIONS)
    check("resolve: only the good one is usable, with a hash", set(usable) == {"stomp"} and "stomp" in hashes and set(rejected) == set(BAD))
else:
    print("SKIP the node action checks (node or remotion/node_modules missing)")
    usable, rejected, hashes = {"stomp": 36}, {k: "x" for k in BAD}, {"stomp": ca.file_hash(os.path.join(ca.actions_dir(root), "stomp.tsx"))}
    rep = ca.check(root, rdir)
    check("without node nothing is trusted, in plain words", not any(r["ok"] for r in rep.values()) and "Node.js" in rep["stomp"]["errors"][0])

# staging
ca.stage(rdir, root, ["stomp"])
reg = open(os.path.join(rdir, "src", "generated", "rigActions.ts")).read()
check("stage writes the registry and the file", "stomp" in reg and os.path.isfile(os.path.join(rdir, "src", "generated", "rig_actions", "stomp.ts")))
ca.stage(rdir, root, [])
check("staging none empties the registry and removes the copies", "A0" not in open(os.path.join(rdir, "src", "generated", "rigActions.ts")).read() and not os.listdir(os.path.join(rdir, "src", "generated", "rig_actions")))

# normalize with custom actions
e, m = cperf.normalize_entry({"id": "skater", "cues": [{"action": "stomp", "at": 4}]}, CH, "d_01", 100, {"stomp": "abc123"}, {})
check("a custom cue is kept and carries its code hash", e["cues"][0]["action"] == "stomp" and e["cues"][0]["codeHash"] == "abc123" and not m)
e, m = cperf.normalize_entry({"id": "skater", "cues": [{"action": "rnd", "at": 4}]}, CH, "d_01", 100, {}, {"rnd": "Math.random() is not allowed"})
check("a rejected custom action is skipped with a plain message", not e.get("cues") and any("rejected" in x and "Math.random" in x for x in m))
e, m = cperf.normalize_entry({"id": "skater", "cues": [{"action": "moonwalk", "at": 4}]}, CH, "d_01", 100, {"stomp": "h"}, {})
check("an unknown action lists the custom ones too", any("stomp" in x for x in m))
e, m = cperf.normalize_entry({"id": "skater", "lock": True, "cues": [{"action": "wave", "at": 4, "lock": True}], "face": [{"at": 3, "eyes": "angry", "lock": True}]}, CH, "d_01", 100)
check("lock never reaches timeline.json", "lock" not in json.dumps(e))

# merge with locks
old = [{"id": "skater", "pos": "left", "cues": [{"action": "wave", "at": 10, "lock": True}, {"action": "shrug", "at": 40}], "face": [{"at": 5, "eyes": "angry", "lock": True}]}]
new = [{"id": "skater", "pos": "right", "cues": [{"action": "point", "at": 10}, {"action": "shock", "at": 60}], "face": [{"at": 5, "eyes": "neutral"}, {"at": 50, "look": "left"}]}]
mg = cpass.merge_segment(old, new)
cues = {c["at"]: c["action"] for c in mg[0]["cues"]}
check("merge: a locked cue wins over a new cue on the same frame, other new cues come in, unlocked old ones go", cues == {10: "wave", 60: "shock"} and mg[0]["pos"] == "right")
check("merge: a locked face cue wins too", [f.get("eyes") for f in mg[0]["face"] if f["at"] == 5] == ["angry"] and any(f["at"] == 50 for f in mg[0]["face"]))
check("merge: a locked entry is kept exactly", cpass.merge_segment([{"id": "skater", "lock": True, "pos": "left"}], [{"id": "skater", "pos": "right"}])[0]["pos"] == "left")
check("merge: unlocked content is replaced by nothing", cpass.merge_segment(old[:1] and [{"id": "skater", "cues": [{"action": "wave", "at": 1}]}], False) is False)
check("merge: an entry missing from the answer keeps only its locked cues", cpass.merge_segment(old, [])[0]["cues"] == [{"action": "wave", "at": 10, "lock": True}])
check("merge: short form (action / at) is understood", cpass.merge_segment(None, [{"id": "skater", "action": "wave", "at": 3}])[0]["cues"] == [{"action": "wave", "at": 3}])
allm = cpass.merge_all({"d_01": old, "d_02": [{"id": "skater"}]}, {"d_01": new}, None)
check("merge_all: segments the answer leaves out lose their character", allm["d_02"] is False and allm["d_01"])
one = cpass.merge_all({"d_01": old, "d_02": [{"id": "skater"}]}, {"d_01": new}, "d_01")
check("merge_all with a scope leaves other segments alone", one["d_02"] == [{"id": "skater"}])

# the prompt
tl = {"fps": 24, "segments": [
    {"id": "d_01", "text": "Nobody saw it coming", "startFrame": 0, "durationFrames": 96, "wordMethod": "whisper", "words": [{"word": "Nobody", "startFrame": 4, "endFrame": 14}, {"word": "saw", "startFrame": 16, "endFrame": 22}]},
    {"id": "d_02", "text": "Second one", "startFrame": 96, "durationFrames": 48, "words": []}]}
json.dump(tl, open(os.path.join(root, "timeline.json"), "w"))
cpass.save_raw(root, {"segments": {"d_01": old}})
P = cpass.build_prompt(root, None, "angry at the price")
check("prompt: characters with pose names, speech style and the brief", "id: skater" in P and "oh_round" in P and "short fuse" in P and "mouth moves" in P)
check("prompt: presets, custom actions with their one-line note, face-cue rules, blink rule", "stomp - heavy stomp" in P and "waddle" in P and "face.eyes" in P and "blinks are skipped" in P)
check("prompt: segments with word start frames, estimated timing flagged, the user's instruction", "Nobody@4" in P and "d_02" in P and "ESTIMATED" in P and "angry at the price" in P)
check("prompt: current file and the lock rule are included", '"lock": true' in P and "LOCKED" in P)
P1 = cpass.build_prompt(root, "d_01", "")
check("a one-segment prompt lists only that segment and its current entry", "d_02  (" not in P1 and "CURRENT ENTRY FOR d_01" in P1 and '{"segments": {"d_01"' in P1)

# apply an answer
ans = 'Here you go:\n```json\n{"segments": {"d_01": [{"id": "skater", "pos": "center", "cues": [{"action": "stomp", "at": 20}]}], "d_02": false}}\n```\n'
if HAVE_NODE:
    ans += "ACTION stomp2\n```ts\n" + GOOD + "```\n"
r = cpass.apply_answer(root, rdir, ans, None)
raw = cpass.load_raw(root)
check("apply: the answer is merged, the locked cue and face cue survive", r.get("ok") and {c["at"] for c in raw["segments"]["d_01"][0]["cues"]} == {10, 20} and raw["segments"]["d_01"][0]["face"][0].get("lock") and raw["segments"]["d_02"] is False)
check("apply: the old file was backed up", os.path.isfile(os.path.join(root, cperf.PERF_FILE) + ".bak"))
if HAVE_NODE:
    check("apply: an ACTION block is saved as a file and checked", r["actions"] and r["actions"][0]["name"] == "stomp2" and r["actions"][0]["ok"] and os.path.isfile(os.path.join(ca.actions_dir(root), "stomp2.tsx")))
check("apply: text without JSON gives a plain error and changes nothing", "could not find JSON" in cpass.apply_answer(root, rdir, "sorry, no", None)["error"])
before = open(os.path.join(root, cperf.PERF_FILE)).read()
r = cpass.apply_answer(root, rdir, '{"segments": {"d_01": [{"id": "skater", "pos": "left"}], "d_02": [{"id": "skater"}]}}', "d_01")
check("apply with a scope only touches that segment and says what it ignored", r["ok"] and any("d_02" in m for m in r["messages"]) and cpass.load_raw(root)["segments"]["d_02"] is False)
check("apply: a bare list is accepted for one segment", cpass.apply_answer(root, rdir, '[{"id": "skater", "pos": "right"}]', "d_01")["ok"] and cpass.load_raw(root)["segments"]["d_01"][0]["pos"] == "right")
check("apply: a bare list without a scope is refused", "error" in cpass.apply_answer(root, rdir, '[{"id": "skater"}]', None))

# cache rule
import r7_cache as C
tl2 = {"fps": 24, "width": 1920, "height": 1080, "segments": []}
for i, sid in enumerate(("d_01", "d_02")):
    tl2["segments"].append({"id": sid, "startFrame": i * 48, "durationFrames": 48, "video": "clips/a.mp4", "scene": {"type": "footage"}, "words": []})
tl2["segments"][0]["rig"] = [{"id": "skater", "cues": [{"action": "stomp", "at": 4, "codeHash": "aaa"}]}]
tl2["rigCharacters"] = {"defs": {"skater": ck.timeline_def(CH["skater"])}}
pub = os.path.join(root, "remotion_public"); os.makedirs(pub)
proj_cfg = os.path.join(root, "config.json"); json.dump({}, open(proj_cfg, "w"))
try:
    f1 = {x["id"]: x["key"] for x in C.fingerprints(tl2, root, pub, "E")}
    tl2["segments"][0]["rig"][0]["cues"][0]["codeHash"] = "bbb"
    f2 = {x["id"]: x["key"] for x in C.fingerprints(tl2, root, pub, "E")}
    check("cache: changing a custom action's code re-renders only the segment that uses it", f1["d_01"] != f2["d_01"] and f1["d_02"] == f2["d_02"])
    tl2["segments"][0]["rig"][0]["cues"][0]["at"] = 9
    f3 = {x["id"]: x["key"] for x in C.fingerprints(tl2, root, pub, "E")}
    check("cache: editing one cue re-renders that segment only", f3["d_01"] != f2["d_01"] and f3["d_02"] == f2["d_02"])
    tl2["rigCharacters"]["defs"]["skater"]["speech"] = "bob"
    f4 = {x["id"]: x["key"] for x in C.fingerprints(tl2, root, pub, "E")}
    check("cache: a character's speech style re-renders its segments only", f4["d_01"] != f3["d_01"] and f4["d_02"] == f3["d_02"])
    tl2["segments"][0].pop("rig")
    tl2.pop("rigCharacters")
    f5 = C.fingerprints(tl2, root, pub, "E")
    check("cache: a segment without a character has no rig part (keys of old projects are unchanged)", "rig" not in f5[0]["parts"] and "rig" not in f5[1]["parts"])
except TypeError as ex:
    check("cache fingerprints callable (%s)" % ex, False)

# editor endpoints
spec = importlib.util.spec_from_file_location("studio_under_test_d3", os.path.join(TPL, "..", "studio.py"))
studio = importlib.util.module_from_spec(spec); spec.loader.exec_module(studio)
check("new modules ship with the engine", all(m in studio.ENGINE_MODULES for m in ("character_actions.py", "character_pass.py", "character_preview.py")))
check("character_preview is a standalone step with a label and a --segment flag", "character_preview" in studio.STANDALONE_STEPS and studio.STEP_LABELS.get("character_preview"))
src = open(os.path.join(TPL, "..", "studio.py"), encoding="utf-8").read()
check("the run endpoint accepts the segment flag", '("segment", "--segment")' in src)
proot = os.path.join(W, "SP"); os.makedirs(proot)
shutil.copytree(root, os.path.join(proot, "pp"))
studio.PROJECTS = proot
studio.BASE = base
pd = os.path.join(proot, "pp")
shutil.copyfile(os.path.join(TPL, "config.json"), os.path.join(pd, "config.json"))
v = studio.rigchars_view("pp")
check("view: segments, structured performance, presets, custom actions and caps lists", [s["id"] for s in v["segments"]] == ["d_01", "d_02"] and "d_01" in v["perfSegments"] and "wave" in v["presets"] and v["characters"][0]["capsList"]["eyes"] == CAPS["eyes"] and v["segments"][1]["estimated"])
r = studio.rigchars_update("pp", {"action": "segment_set", "segment": "d_02", "entries": [{"id": "skater", "pos": "left", "face": [{"at": 3, "eyes": "angry", "lock": True}]}]})
check("segment_set saves one segment and keeps the rest", r["perfSegments"]["d_02"][0]["face"][0]["lock"] and r["perfSegments"]["d_01"])
check("segment_set refuses a bad segment name", "error" in studio.rigchars_update("pp", {"action": "segment_set", "segment": "../x", "entries": []}))
r = studio.rigchars_update("pp", {"action": "prompt", "scope": "d_02", "instruction": "more annoyed"})
check("prompt endpoint returns the one-segment prompt", "more annoyed" in r["prompt"] and "CURRENT ENTRY FOR d_02" in r["prompt"])
r = studio.rigchars_update("pp", {"action": "apply", "scope": "d_02", "text": '{"segments": {"d_02": [{"id": "skater", "pos": "right"}]}}'})
check("apply endpoint merges and returns the new view (locked face cue survived)", r["perfSegments"]["d_02"][0]["pos"] == "right" and r["perfSegments"]["d_02"][0]["face"][0]["lock"] and r["applied"]["ok"])
g = studio.rigchars_update("pp", {"action": "action_get", "name": "brandnew"})
check("action_get gives the starter text for a new name", g["isNew"] and "export default" in g["text"])
check("action_save refuses a built-in name", "built-in" in studio.rigchars_update("pp", {"action": "action_save", "name": "wave", "text": GOOD}).get("error", ""))
s = studio.rigchars_update("pp", {"action": "action_save", "name": "brandnew", "text": g["text"]})
if HAVE_NODE:
    check("action_save checks the file and the view lists it", s["saved"]["ok"] and any(a["name"] == "brandnew" and a["ok"] for a in s["customActions"]))
    s = studio.rigchars_update("pp", {"action": "action_save", "name": "brandnew", "text": BAD["rnd"]})
    check("a bad edit is saved but flagged rejected with the reason", not s["saved"]["ok"] and any(a["name"] == "brandnew" and not a["ok"] and a["errors"] for a in s["customActions"]))
check("action_delete removes it", all(a["name"] != "brandnew" for a in studio.rigchars_update("pp", {"action": "action_delete", "name": "brandnew"})["customActions"]))

# UI wiring
js = open(os.path.join(TPL, "..", "web", "rigchars.js"), encoding="utf-8").read()
for fn in ("rigSetV", "rigAdd", "rigDel", "rigPrompt", "rigApply", "rigRegen", "rigPreviewSeg", "rigActEdit", "rigActSave", "rigActDelete"):
    check("editor handler exists: " + fn, "window.%s = " % fn in js)
check("the editor offers lock boxes, a preview button and Regenerate this segment", "lock</label>" in js and "Preview this segment" in js and "Regenerate this segment" in js)

print("\nD3 checks passed: %d" % n_ok)
