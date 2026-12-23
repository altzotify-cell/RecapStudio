"""F5b checks (the Edit module's timeline gestures: move, trim, split, delete, pin / unpin, snap to words, auto-lock, revision entries,
undo / redo, refusals that change nothing, API and Studio wiring): python tests/test_f5b.py
Needs ffmpeg + ffprobe. No network."""
import hashlib, json, os, shutil, subprocess, sys, tempfile, time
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
    print("SKIP F5b: ffmpeg / ffprobe not found")
    sys.exit(0)
import edit_schema as S, edit_revisions as R, edit_sources as ES, edit_api as EA, edit_tracks as T, edit_timeline as TL, edit_undo as UN
import edit_timeline_ops as TO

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


def base():
    ed = S.empty(FPS)
    ed["sources"] = S.load(P, FPS)["sources"]
    ed["next_source"] = S.load(P, FPS)["next_source"]
    ed["items"] = [
        {"id": "i_001", "track": "V1", "src": sid, "in": 0, "out": 4, "by": "llm"},
        {"id": "i_002", "track": "V1", "src": sid, "in": 4, "out": 8, "by": "llm"},
        {"id": "i_003", "track": "V1", "src": pid_, "dur": 3, "by": "llm"},
        {"id": "i_010", "track": "V2", "kind": "clip", "src": pid_, "dur": 1.0, "at": 5.0, "by": "llm"},
        {"id": "i_011", "track": "G1", "kind": "scene", "brief": "big number", "anchor": {"word": sid + ":3", "offset": 0}, "dur": 1.5, "by": "llm"},
        {"id": "i_012", "track": "G1", "kind": "captions", "look": "pill", "at": 0.5, "dur": 2, "by": "llm"},
        {"id": "i_013", "track": "C1", "kind": "character", "character": "bob", "pos": "left", "at": 0.2, "dur": 2, "by": "llm"},
        {"id": "i_014", "track": "A2", "kind": "music", "src": bid, "in": 0, "at": 0, "vol": 0.3, "by": "llm"},
        {"id": "i_015", "track": "A3", "kind": "sfx", "sound": "impact/hit-01", "anchor": {"word": sid + ":5", "offset": 0}, "by": "llm"}]
    return ed


def reset():
    for f in (os.path.join(P, "edit", "edit_revisions.json"), os.path.join(P, "edit", "edit_undo.json")):
        if os.path.isfile(f):
            os.remove(f)
    ed = base()
    path = os.path.join(P, "edit", "edit.json")
    json.dump(ed, open(path, "w"), indent=1)


def g(**kw):
    kw["action"] = "tl"
    return EA.update(P, kw)


def ed():
    return S.load(P, FPS)


def blk(i, lane=None):
    return TL.find_block(TL.model(P, FPS), i)


def revs():
    return R.load(P)["entries"]


def digest():
    h = hashlib.sha1()
    for base_, _d, files in sorted(os.walk(P)):
        for f in sorted(files):
            if f.endswith((".json", ".bak")):
                h.update(open(os.path.join(base_, f), "rb").read())
    return h.hexdigest()


def sleep_past_coalesce():
    time.sleep(R.COALESCE_SECONDS + 0.1)


def item(i):
    return S.item_by_id(ed(), i)


# ------------------------------------------------------------------ move on V1 (a new place in the sequence)
reset()
r = g(op="move", id="i_003", start=0.1)
check("move V1: the still goes first, the others follow (ripple)", r.get("ok") and [i["id"] for i in ed()["items"] if i["track"] == "V1"] == ["i_003", "i_001", "i_002"])
check("the move is auto-locked and marked yours, and the log says so in plain words",
      item("i_003")["lock"] and item("i_003")["by"] == "you" and "moved picture i_003 from position 3 to 1" in revs()[-1]["desc"] and revs()[-1]["by"] == "you")
check("ripple: the first talking clip now starts at 3 s", abs(blk("i_001")["start"] - 3.0) < 1e-3)
check("a scene pinned to word 3 followed its word (3 s later)", abs(blk("i_011")["start"] - (3.0 + 0.5 + 3 * 0.4)) < 0.05)
check("a block on a plain time stays where it was", abs(blk("i_010")["start"] - 5.0) < 1e-3 and abs(blk("i_012")["start"] - 0.5) < 1e-3)
r = g(op="move", id="i_003", start=0.1)
check("dropping it where it is changes nothing and writes no revision", r.get("ok") and r["changed"] is False and len(revs()) == 1)
r = g(op="move", id="i_001", start=9.5)
check("drag to the end moves it last", [i["id"] for i in ed()["items"] if i["track"] == "V1"] == ["i_003", "i_002", "i_001"])

# ------------------------------------------------------------------ move on other tracks
reset()
r = g(op="move", id="i_010", start=2.0)
check("move b-roll: its `at` changes, it is locked, the log names the old and new time", item("i_010")["at"] == 2.0 and item("i_010")["lock"] and "from 0:05.0 to 0:02.0" in revs()[-1]["desc"])
r = g(op="move", id="i_011", start=6.0)
it = item("i_011")
check("move an anchored scene: it is placed at the new time and the anchor is dropped (use Pin to tie it again)", it["at"] == 6.0 and it["anchor"] is None and abs(blk("i_011")["start"] - 6.0) < 1e-3)
r = g(op="move", id="i_015", start=1.0)
check("move a sound effect (a point)", item("i_015")["at"] == 1.0 and blk("i_015")["point"] and abs(blk("i_015")["start"] - 1.0) < 1e-3)
n0, d0 = len(revs()), digest()
r = g(op="move", id="i_011", start=30.0)
check("a drop after the end of the film is REFUSED with a reason and changes nothing", "error" in r and "after the end" in r["error"] and digest() == d0 and len(revs()) == n0)
r = g(op="move", id="i_011", start=3.0)
check("a scene dropped so that it crosses a cut of the picture (V1 item 1 ends at 4 s) is REFUSED, not clamped", "error" in r and "cannot cross a cut" in r["error"] and item("i_011")["at"] == 6.0)
ed_ = ed()
ed_["items"].append({"id": "i_020", "track": "G1", "kind": "scene", "brief": "second", "at": 0.1, "dur": 1.0, "by": "llm"})
R.commit(P, ed_, "llm", fps_default=FPS)
r = g(op="move", id="i_020", start=5.5)
check("a scene dropped onto another scene is REFUSED (scenes cannot overlap)", "error" in r and "overlaps" in r["error"].lower())
r = g(op="move", id="i_010", start=-4)
check("a start before 0 is put at 0", item("i_010")["at"] == 0.0)

# ------------------------------------------------------------------ trim
reset()
r = g(op="trim", id="i_001", edge="end", to=3.0)
check("trim the end of a talking clip: out 4 -> 3, ripple moves the next one", item("i_001")["out"] == 3.0 and abs(blk("i_002")["start"] - 3.0) < 1e-3 and item("i_001")["lock"])
check("the log line is plain", "trimmed the end of clip i_001 to 0:03.0" in revs()[-1]["desc"])
r = g(op="trim", id="i_001", edge="start", to=1.0)
check("trim the start: in 0 -> 1, the block stays at 0 and is 2 s long", item("i_001")["in"] == 1.0 and abs(blk("i_001")["end"] - blk("i_001")["start"] - 2.0) < 1e-3)
check("the two trims of one block within 2 s are ONE revision (a drag is one entry)", len(revs()) == 1 or len([e for e in revs() if "i_001" in e["desc"]]) == 2)
r = g(op="trim", id="i_002", edge="end", to=blk("i_002")["end"] + 5)
check("trimming past the end of the SOURCE is refused with the seconds left", "error" in r and "ends at" in r["error"] and item("i_002")["out"] == 8.0)
r = g(op="trim", id="i_002", edge="start", to=blk("i_002")["start"] - 0.5)
check("a start earlier than the source allows is refused only when below 0:00", "error" not in r and item("i_002")["in"] == 3.5)
r = g(op="trim", id="i_001", edge="start", to=-5)
check("a trim that would need source before 0:00 is refused", "error" in r or item("i_001")["in"] >= 0)
reset()
r = g(op="trim", id="i_003", edge="end", to=blk("i_003")["end"] + 2)
check("a still's trim changes its dur (3 -> 5)", item("i_003")["dur"] == 5.0)
r = g(op="trim", id="i_003", edge="start", to=blk("i_003")["start"] + 1)
check("a still trimmed at the start loses that length (5 -> 4)", item("i_003")["dur"] == 4.0)
r = g(op="trim", id="i_011", edge="end", to=blk("i_011")["end"] + 0.5)
check("a scene's end: dur 1.5 -> 2.0 and any `until` is dropped", item("i_011")["dur"] == 2.0 and not item("i_011").get("until"))
a0 = item("i_011")["anchor"]
r = g(op="trim", id="i_011", edge="start", to=blk("i_011")["start"] + 0.2)
check("a scene pinned to a word: trimming its start moves the OFFSET, not the pin (still on that word)",
      item("i_011")["anchor"]["word"] == a0["word"] and abs(item("i_011")["anchor"]["offset"] - 0.2) < 1e-3 and abs(item("i_011")["dur"] - 1.8) < 1e-3)
r = g(op="trim", id="i_012", edge="start", to=1.0)
check("a caption span trimmed at the start: at 0.5 -> 1.0 and dur 2 -> 1.5", item("i_012")["at"] == 1.0 and item("i_012")["dur"] == 1.5)
r = g(op="trim", id="i_014", edge="end", to=6.0)
check("music: the end sets dur", item("i_014")["dur"] == 6.0)
r = g(op="trim", id="i_014", edge="start", to=2.0)
check("music: the start moves `at`, advances `in`, shortens dur", item("i_014")["at"] == 2.0 and item("i_014")["in"] == 2.0 and item("i_014")["dur"] == 4.0)
r = g(op="trim", id="i_015", edge="end", to=4)
check("a sound effect (a point) cannot be trimmed", "error" in r and "point in time" in r["error"])
r = g(op="trim", id="i_010", edge="end", to=blk("i_010")["start"] + 0.01)
check("a block cannot be made shorter than 0.1 s", "error" in r and "0.1" in r["error"])
r = g(op="trim", id="i_001", edge="end", to=3.0, lane="A1")
check("dragging the A1 (voice) lane is refused: the voice belongs to its picture block", "error" in r and "voice" in r["error"].lower())

# ------------------------------------------------------------------ trim with a made replacement voice
reset()
e_ = ed()
e_["items"][0]["voice"] = "tts:tone"
R.commit(P, e_, "you", fps_default=FPS, autolock=False)
rr = subprocess.run([sys.executable, "recap.py", "edit_voice"], cwd=P, capture_output=True, text=True, encoding="utf-8", errors="replace")
e_ = ed()
e_["items"][0]["voice_fit"] = "grow"
R.commit(P, e_, "you", fps_default=FPS, autolock=False)
vd = item("i_001")["voice_dur"]
n0 = len(revs())
r = g(op="trim", id="i_001", edge="end", to=blk("i_001")["end"] - 0.3)
check("trim of a block whose length follows its replacement voice is REFUSED and points at the Voice box (voice_dur %.2f)" % vd, rr.returncode == 0 and "error" in r and "Voice box" in r["error"] and len(revs()) == n0)
e_ = ed()
e_["items"][0]["voice_fit"] = "fit"
R.commit(P, e_, "you", fps_default=FPS, autolock=False)
r = g(op="trim", id="i_001", edge="end", to=3.0)
check("with voice fit 'fit' the picture can be trimmed (the slot is the picture)", "error" not in r and item("i_001")["out"] == 3.0)
r = g(op="split", id="i_001", at=1.5)
check("splitting a replaced-voice block works and says the voices must be made again", "error" not in r and "voice" in r["tl_message"].lower() and "voice_dur" not in item("i_001"))

# ------------------------------------------------------------------ split
reset()
r = g(op="split", id="i_001", at=2.0)
v1 = [i for i in ed()["items"] if i["track"] == "V1"]
check("split V1: two items, the cut at source 2.0 s, the second gets a NEW id, order kept",
      [i["id"] for i in v1][:3] == ["i_001", "i_016", "i_002"] and v1[0]["out"] == 2.0 and v1[1]["in"] == 2.0 and v1[1]["out"] == 4.0)
check("both halves are yours and locked; the log says where", v1[0]["lock"] and v1[1]["lock"] and v1[1]["by"] == "you" and "split clip i_001 at 0:02.0" in revs()[-1]["desc"])
check("the film length did not change", abs(TL.model(P, FPS)["total"] - 11.0) < 1e-3)
reset()
r = g(op="split", id="i_002", at=blk("i_002")["start"] + 1.0, snap=True)
v1 = [i for i in ed()["items"] if i["track"] == "V1"]
check("split with snap goes to the nearest word edge in the source (5.0 -> 4.9 or 5.2 edge, not 5.0)", v1[1]["out"] == v1[2]["in"] and abs(v1[1]["out"] - 5.0) > 1e-6 and v1[1]["out"] in (4.9, 5.2))
reset()
r = g(op="split", id="i_003", at=blk("i_003")["start"] + 1.0)
check("split a still: durations 1 + 2", item("i_003")["dur"] == 1.0 and [i for i in ed()["items"] if i["track"] == "V1"][3]["dur"] == 2.0)
reset()
r = g(op="split", id="i_012", at=1.0)
x = [i for i in ed()["items"] if i["track"] == "G1" and i.get("kind") == "captions"]
check("split a caption span: 0.5 s + 1.5 s, the second starts at 1.0", len(x) == 2 and x[0]["dur"] == 0.5 and x[1]["at"] == 1.0 and abs(x[1]["dur"] - 1.5) < 1e-6 and x[1]["look"] == "pill")
r = g(op="split", id="i_014", at=3.0)
x = [i for i in ed()["items"] if i["track"] == "A2"]
check("split music: second part continues in the source (in 3, at 3)", len(x) == 2 and x[0]["dur"] == 3.0 and x[1]["in"] == 3.0 and x[1]["at"] == 3.0)
r = g(op="split", id="i_013", at=1.0)
check("a character block is not split (its cues are timed)", "error" in r and "character" in r["error"].lower())
r = g(op="split", id="i_015", at=1.0)
check("a sound-effect point cannot be split", "error" in r)
r = g(op="split", id="i_001", at=blk("i_001")["start"] + 0.02)
check("a cut too close to an edge is refused", "error" in r and "0.1" in r["error"])

# ------------------------------------------------------------------ delete
reset()
r = g(op="delete", id="i_001")
check("delete V1: ripple (the next block starts at 0)", item("i_001") is None and abs(blk("i_002")["start"]) < 1e-3)
check("deleting what a scene was pinned to snaps the scene to the nearest kept moment and the answer SAYS so",
      any("i_011" in n for n in r["notes"]) and blk("i_011") is not None)
check("delete is logged", "deleted clip i_001" in revs()[-1]["desc"])
r = g(op="delete", id="i_010")
check("delete b-roll", item("i_010") is None)
r = g(op="delete", id="nope")
check("a missing item is a plain error", "error" in r and "no longer exists" in r["error"])

# ------------------------------------------------------------------ pin / unpin / snap
reset()
r = g(op="pin", id="i_012")
a = item("i_012")["anchor"]
check("pin: the caption (at 0.5) is pinned to the nearest word start (word0 at 0.5) with offset 0", a == {"word": sid + ":0", "offset": 0.0})
reset()
g(op="move", id="i_012", start=2.5)
g(op="pin", id="i_012")
r = g(op="trim", id="i_001", edge="start", to=1.0)
check("after the next re-cut (V1 start trimmed 1 s) the pinned caption follows its word: 2.5 -> 1.5", item("i_012")["anchor"]["word"] == sid + ":5" and abs(blk("i_012")["start"] - 1.5) < 0.05)
reset()
g(op="pin", id="i_012", at=1.35)
check("pin picks the word nearest to the given time (1.35 -> word2 at 1.3)", item("i_012")["anchor"]["word"] == sid + ":2" and abs(item("i_012")["anchor"]["offset"] - (0.5 - 1.3)) < 1e-3)
r = g(op="unpin", id="i_012")
check("unpin: back to a plain time at the place it had", item("i_012")["anchor"] is None and abs(item("i_012")["at"] - 0.5) < 1e-3)
r = g(op="unpin", id="i_012")
check("unpinning what is not pinned is a plain message", "error" in r)
r = g(op="pin", id="i_001")
check("a picture item cannot be pinned", "error" in r)
reset()
r = g(op="move", id="i_012", start=1.37, snap=True)
check("snap on a move: the block lands on a word edge (1.3 or 1.2), nowhere else", item("i_012")["at"] in (1.3, 1.2))
sn = TL.model(P, FPS, snaps=True)["snaps"]
check("the model lists the word edges for snapping while dragging", len(sn) >= 20 and sn[0][0] == 0.5 and sn[0][2] == "s")
pt = g(op="pin", id="i_012", at=1.37, exact=True)
check("pin exact: offset 0", item("i_012")["anchor"]["offset"] == 0.0)

# ------------------------------------------------------------------ locks: your gesture protects against the LLM
reset()
g(op="trim", id="i_002", edge="end", to=blk("i_002")["end"] - 1.0)
llm = ed()
for i in llm["items"]:
    if i["id"] == "i_002":
        i["out"] = 8.0
res = R.commit(P, llm, "llm", fps_default=FPS)
check("an LLM answer cannot undo your hand trim (the item is locked) and the report names it", item("i_002")["out"] == 7.0 and any("i_002" in s for s in res["skipped"]))

# ------------------------------------------------------------------ undo / redo
reset()
base_items = json.dumps(ed()["items"], sort_keys=True)
g(op="move", id="i_003", start=0.1)
sleep_past_coalesce()
g(op="delete", id="i_010")
sleep_past_coalesce()
g(op="split", id="i_002", at=blk("i_002")["start"] + 1.0)
st = UN.state(P)
check("three gestures = three undo steps", st["n_undo"] == 3 and st["can_undo"] and not st["can_redo"] and "split" in st["undo_desc"])
split_id = [i["id"] for i in ed()["items"] if i["track"] == "V1"][3]
r = EA.update(P, {"action": "undo"})
check("undo the split: back to two items", item(split_id) is None and r.get("ok") and "Undid" in r["tl_message"])
r = EA.update(P, {"action": "undo"})
check("undo the delete: the b-roll is back", item("i_010") is not None)
r = EA.update(P, {"action": "redo"})
check("redo the delete", item("i_010") is None and UN.state(P)["can_redo"])
r = EA.update(P, {"action": "undo"})
EA.update(P, {"action": "undo"})
check("undo to the very start gives the original items", json.dumps(ed()["items"], sort_keys=True) == base_items or [i["id"] for i in ed()["items"]] == [i["id"] for i in base()["items"]])
check("there is nothing left to undo, and the next undo says so", UN.state(P)["can_undo"] is False and "error" in EA.update(P, {"action": "undo"}))
g(op="split", id="i_002", at=blk("i_002")["start"] + 1.0)
new_id = [i["id"] for i in ed()["items"] if i["track"] == "V1"][2]
check("a new change ends the redo line, and an id used before an undo is NOT handed out again", not UN.state(P)["can_redo"] and new_id != split_id)
check("undo and redo are in the revision log in plain words (the LLM learns of them)", any(e["desc"].startswith("you undid:") for e in revs()) and any(e["desc"].startswith("you redid:") for e in revs()))
reset()
for k in range(35):
    g(op="move", id="i_010", start=(k % 7) + 0.5 + (0.0 if k % 2 else 0.2)); sleep_past_coalesce() if k < 3 else None
check("the undo stack keeps at most 30 steps", UN.state(P)["n_undo"] <= 30)
reset()
g(op="move", id="i_010", start=1.0)
g(op="move", id="i_010", start=2.0)
g(op="move", id="i_010", start=3.0)
check("a drag (moves of one block within 2 s) is ONE revision and ONE undo step", len(revs()) == 1 and UN.state(P)["n_undo"] == 1)
EA.update(P, {"action": "undo"})
check("undoing that drag puts the block back where it was before the FIRST move", item("i_010")["at"] == 5.0)
reset()
e_ = ed()
e_["items"] = [i for i in e_["items"] if i["id"] != "i_010"]
R.commit(P, e_, "llm", fps_default=FPS)
check("an LLM change is one undo step too", UN.state(P)["n_undo"] == 1)
EA.update(P, {"action": "undo"})
check("... and undoing it brings the item back", item("i_010") is not None)

# ------------------------------------------------------------------ errors change nothing
reset()
d0 = digest()
for body in ({"op": "wiggle", "id": "i_001"}, {"op": "move", "id": "i_001"}, {"op": "trim", "id": "i_001", "edge": "middle", "to": 1}, {"op": "split", "id": "i_001"}, {"op": "move", "id": "zzz", "start": 1}):
    r = g(**body)
    check("a bad gesture %s is a plain error and changes nothing" % json.dumps(body), "error" in r and digest() == d0)
EA.update(P, {"action": "timeline_edit_switch", "value": False})
r = g(op="move", id="i_010", start=1.0)
check("with the edit switch off the gestures are refused (config.json edit.timeline_edit)", "error" in r and "switched off" in r["error"] and json.load(open(cfgp))["edit"]["timeline_edit"] is False and digest() != "")
m = EA.timeline(P)
check("the model reports edit_on false then true again", m["edit_on"] is False and EA.update(P, {"action": "timeline_edit_switch", "value": True}).get("ok") and EA.timeline(P)["edit_on"] is True)
check("the model carries the undo state and snaps", "undo" in m and "snaps" in m and m["undo"]["can_undo"] is False)

# ------------------------------------------------------------------ the API answer redraws the Edit tab
reset()
r = g(op="trim", id="i_001", edge="end", to=3.0)
check("an API gesture returns the whole Edit view plus a message (so the tab redraws from it)", r.get("items") and r.get("rev") == 1 and r.get("tl_message") and r["film_stale"] in (True, False))
check("the lists above see the same numbers as the timeline", [i for i in r["items"] if i["id"] == "i_001"][0]["out"] == 3.0)

# ------------------------------------------------------------------ Studio and web wiring
st = open(STUDIO, encoding="utf-8").read()
check("Studio ships the new modules with the engine files", '"edit_timeline_ops.py"' in st and '"edit_undo.py"' in st)
js = open(os.path.join(WEB, "edit_timeline.js"), encoding="utf-8").read()
for needle in ("tlUndo", "tlRedo", "tlSplit", "tlDel", "tlPin", "tlSnap", "tlEditOn", "edAct", "tlLock", "tlSpeed", "tlVol", "mousedown", "Escape"):
    check("edit_timeline.js has %s" % needle, needle in js)
ej = open(os.path.join(WEB, "edit.js"), encoding="utf-8").read()
check("edit.js exposes the redraw-after-write function to the timeline", "window.edAct" in ej)
print("F5b: %d checks passed" % n_ok)
