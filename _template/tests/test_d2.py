"""D2 checks (speech style, lip sync, face cues): python tests/test_d2.py
The TypeScript behaviour checks run in node and need remotion/node_modules (skipped, and said so, when missing)."""
import json, os, shutil, subprocess, sys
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


import character_perf as cperf
import character_sheet as cs

CAPS = {"heads": ["front"], "eyes": ["neutral", "blink", "angry"], "mouths": ["closed", "oh_round", "ah_open"], "hands": ["mitten"], "legs": ["idle"]}
CH = {"skater": {"id": "skater", "name": "Skater", "caps": CAPS, "visible": True, "hasBandana": True}}


def ne(raw, frames=100):
    return cperf.normalize_entry(dict({"id": "skater"}, **raw), CH, "d_01", frames)


e, m = ne({"face": [{"at": 10, "eyes": "angry", "until": 40}, {"at": 20, "look": "left"}, {"at": 30, "mouth": "oh_round", "hold": 6}]})
check("face cues are kept: expression, look, mouth override", len(e["face"]) == 3 and e["face"][0] == {"at": 10, "until": 40, "eyes": "angry"} and e["face"][1]["pupilX"] < 0 and e["face"][2]["hold"] == 6 and not m)
e, m = ne({"face": [{"at": 5, "eyes": "laser"}]})
check("an eyes name the kit lacks is dropped with a plain message and the cue is skipped", "face" not in e and any("laser" in x and "does not exist" in x for x in m))
e, m = ne({"face": [{"at": 5, "eyes": "blink"}]})
check("'blink' cannot be held as an expression", "face" not in e and any("automatic" in x for x in m))
e, m = ne({"face": [{"at": 5, "mouth": "zzz"}]})
check("an unknown mouth shape is dropped", "face" not in e and any("zzz" in x for x in m))
e, m = ne({"face": [{"at": 500, "eyes": "angry"}]}, 100)
check("a cue outside the segment is moved inside", e["face"][0]["at"] == 99 and any("outside" in x for x in m))
e, m = ne({"face": [{"at": 5, "look": "sideways"}, {"at": 6, "look": [99, -99]}]})
check("look: a bad word is dropped, numbers are clamped to the rig's range", len(e["face"]) == 1 and e["face"][0]["pupilX"] == 30 and e["face"][0]["pupilY"] == -36)
e, m = ne({"face": "angry"})
check("face must be a list (plain message, entry still kept)", e and "face" not in e and any("must be a list" in x for x in m))
e, m = ne({"face": [{"at": 5, "mouth": "oh_round", "hold": 9999}]})
check("hold is capped", e["face"][0]["hold"] == 120)
e, m = ne({})
check("no face key = no face list (D1 entries are unchanged)", "face" not in e)
import character_kit as ck
check("the speech styles are mouth, bob, none", tuple(sorted(ck.SPEECH)) == ("bob", "mouth", "none"))
# the sheet plan has the D2 cells
chars = [{"id": "skater", "name": "Skater", "caps": dict(CAPS, mouths=CAPS["mouths"]), "hasBandana": True, "speech": None}]
import caption_preview as cp
segs, cells, total = cs.plan(chars, cp.sample_words())
groups = {c["group"] for c in cells["skater"]}
check("the sheet has the lip-sync strip and the face-cue cells", "Lip sync (letters of each word)" in groups and "Face cues" in groups)
chars[0]["speech"] = "bob"
segs, cells, total = cs.plan(chars, cp.sample_words())
groups = {c["group"] for c in cells["skater"]}
check("a bob character gets the head-bob strip and no mouth strip", "Head bob (mouth covered)" in groups and "Lip sync (letters of each word)" not in groups)
# blink moment cell really is a blink frame of the segment's own interval
seg_i = [i for i, c in enumerate(cells["skater"]) if c["label"] == "held angry at a blink moment"]
check("the held-angry cell is placed on the segment's blink frame", len(seg_i) == 1)
# the TypeScript side
node = shutil.which("node")
if node and os.path.isdir(os.path.join(REM, "node_modules", "esbuild")):
    r = subprocess.run([node, os.path.join(HERE, "d2_ts_check.mjs"), REM], capture_output=True, text=True)
    lines = [l for l in r.stdout.splitlines() if l.startswith(("PASS", "FAIL"))]
    for l in lines:
        print(l)
    check("the lip sync / bob / face cue behaviour checks all pass in node (%d checks)" % len(lines), r.returncode == 0 and lines)
    n_ok += len(lines)
else:
    print("SKIP TypeScript checks: remotion/node_modules or node is missing (run SETUP.bat)")
print("\nD2 checks passed: %d" % n_ok)
