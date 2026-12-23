"""F2 checks (Edit module: LLM-driven editing: operations, prompt, paste-back with locks, cut suggestions, contact sheets, Studio wiring):
python tests/test_f2.py        Needs ffmpeg + ffprobe (+ Pillow for the edit sheet). No LLM, no Whisper: words are written by hand."""
import json, os, shutil, subprocess, sys, tempfile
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
    print("SKIP F2: ffmpeg / ffprobe not found"); sys.exit(0)
import edit_schema as S, edit_revisions as R, edit_sources as ES, edit_api as EA, edit_ops as O, edit_pass as P, edit_suggest as SG

W = tempfile.mkdtemp()
def ff(*a):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + list(a), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
ff("-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "20", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", os.path.join(W, "talk.mp4"))
ff("-f", "lavfi", "-i", "color=c=red:size=640x480", "-frames:v", "1", os.path.join(W, "pic.png"))
ff("-f", "lavfi", "-i", "sine=frequency=300:sample_rate=44100", "-t", "2", os.path.join(W, "voice.wav"))
P_ = os.path.join(W, "proj")
shutil.copytree(TPL, P_, ignore=shutil.ignore_patterns("tests", "__pycache__"))
sd, why = ES.register(P_, os.path.join(W, "talk.mp4"), 30)
pic, _ = ES.register(P_, os.path.join(W, "pic.png"), 30)
wav, _ = ES.register(P_, os.path.join(W, "voice.wav"), 30)
sid = sd["id"]

# a transcript with a filler (um), a retake ("the budget was about" twice), a long pause, a stutter and a long silence at the end
TXT = [("so", .5, .7), ("um", .8, 1.1), ("the", 1.2, 1.4), ("budget", 1.4, 1.9), ("was", 1.9, 2.1), ("about", 2.1, 2.5),
       ("the", 4.0, 4.2), ("budget", 4.2, 4.7), ("was", 4.7, 4.9), ("about", 4.9, 5.3), ("a", 5.3, 5.4), ("million", 5.4, 6.0), ("dollars", 6.0, 6.6),
       ("and", 6.7, 6.8), ("the", 6.9, 7.0), ("the", 7.05, 7.15), ("film", 7.2, 7.7), ("worked", 7.7, 8.2), ("great", 8.2, 8.8)]
words = [{"w": w, "s": s, "e": e} for w, s, e in TXT]
n, msg = ES.import_words(P_, sid, json.dumps(words), 30)
check("a hand-written transcript is imported (%s)" % msg, n == len(TXT))

# ------------------------------------------------------------------ detect
st = SG.settings({})
found = SG.detect(words, sid, 20.0, st)
kinds = {}
for x in found:
    kinds.setdefault(x["kind"], []).append(x)
check("the filler 'um' is found, cut tightly around the word", len(kinds.get("filler", [])) == 1 and kinds["filler"][0]["text"] == "um" and 0.75 <= kinds["filler"][0]["a"] <= 0.8 and 1.1 <= kinds["filler"][0]["b"] <= 1.16)
rt = kinds.get("retake", [])
check("the retake is found: the FIRST attempt is proposed, with high confidence", len(rt) == 1 and rt[0]["text"].startswith("the budget was about") and rt[0]["confidence"] == "high" and rt[0]["a"] < 1.25 and 3.9 < rt[0]["b"] < 4.0)
check("the long pause is shortened (kept 0.3 s) and so is the silence after the last word",
      any(abs(x["a"] - 2.65) < 0.01 and abs(x["b"] - 3.85) < 0.01 for x in kinds["silence"]) and any(x["a"] > 8.8 and x["b"] == 20.0 for x in kinds["silence"]))
check("'the the' is a stutter with confidence 'maybe'", len(kinds.get("stutter", [])) == 1 and kinds["stutter"][0]["confidence"] == "maybe")
check("a suggestion id is stable: the same cut gives the same id", [x["id"] for x in SG.detect(words, sid, 20.0, st)] == [x["id"] for x in found])
yk = [{"w": "you", "s": 0.1, "e": 0.3}, {"w": "know", "s": 0.3, "e": 0.6}]
check("the weak fillers ('you know') are off unless switched on", not [x for x in SG.detect(yk, "s1", 1, st) if x["kind"] == "filler"]
      and [x for x in SG.detect(yk, "s1", 1, dict(st, include_weak=True)) if x["kind"] == "filler"])
check("no words, no suggestions, no crash", SG.detect([], "s1", 5, st) == [])

# ------------------------------------------------------------------ operations (on a plain edit)
def fresh():
    e = S.load(P_, 30)
    e["items"] = []
    return e
e = fresh()
ap, sk = O.apply_ops(P_, e, [{"op": "add", "src": sid, "words": "%s:2-5" % sid}, {"op": "add", "src": sid, "in": 4.0, "out": 99, "after": "start"}], 4.0)
a1 = [i for i in e["items"] if i["src"] == sid]
check("add by words lands 0.1 s before the first word and 0.1 s after the last", abs(a1[1]["in"] - 1.1) < 0.001 and abs(a1[1]["out"] - 2.6) < 0.001)
check("add by seconds is clamped to the source length and can go 'after start'", a1[0]["out"] == 20.0 and a1[0]["in"] == 4.0 and not sk)
check("new items are marked as the LLM's, not locked, with fresh ids", all(i["by"] == "llm" and not i["lock"] for i in a1) and a1[0]["id"] != a1[1]["id"])
e = fresh()
ap, sk = O.apply_ops(P_, e, [{"op": "add", "src": pic["id"], "dur": 2.5}, {"op": "add", "src": wav["id"], "in": 0, "out": 1}, {"op": "add", "src": "s9", "in": 0, "out": 1},
                             {"op": "add", "src": sid, "words": "%s:500-501" % sid}, {"op": "add", "src": sid, "words": "nonsense"}, {"op": "teleport"}, "junk", {"op": "add", "src": sid}], 4.0)
check("a still gets its length; an audio file, an unknown source, bad word numbers, a bad word range, an unknown operation, junk and a missing range are each skipped with a plain reason and nothing else is lost",
      len(ap) == 1 and len(sk) == 7 and e["items"][0]["dur"] == 2.5 and "audio" in sk[0] and "not in this edit" in sk[1] and "do not exist" in sk[2] and "must look like" in sk[3])
e = fresh()
O.apply_ops(P_, e, [{"op": "add", "src": sid, "in": 0, "out": 10}], 4.0)
i1 = e["items"][0]["id"]
ap, sk = O.apply_ops(P_, e, [{"op": "split", "id": i1, "at": 4.0}, {"op": "set", "id": "prev", "speed": 2}], 4.0)
check("split makes a second item that starts where the first ends; 'prev' means the item the last operation touched",
      len(e["items"]) == 2 and e["items"][0]["out"] == 4.0 and e["items"][1]["in"] == 4.0 and e["items"][1]["out"] == 10 and e["items"][1].get("speed") == 2 and not sk)
ap, sk = O.apply_ops(P_, e, [{"op": "cut", "src": sid, "from": 5.0, "to": 6.0}], 4.0)
check("a cut in the middle of an item splits it, closing the gap (3 items now)", len(e["items"]) == 3 and e["items"][1]["out"] == 5.0 and e["items"][2]["in"] == 6.0)
ap, sk = O.apply_ops(P_, e, [{"op": "cut", "src": sid, "from": 3.0, "to": 4.5}], 4.0)
check("a cut across the join of two items trims both", e["items"][0]["out"] == 3.0 and e["items"][1]["in"] == 4.5)
ap, sk = O.apply_ops(P_, e, [{"op": "cut", "src": sid, "from": 50.0, "to": 51.0}], 4.0)
check("cutting something that is not in the film says so", not ap and "nothing to cut" in sk[0])
ap, sk = O.apply_ops(P_, e, [{"op": "move", "id": e["items"][2]["id"], "after": "start"}, {"op": "remove", "id": e["items"][1]["id"]}], 4.0)
check("move to the start and remove work", e["items"][0]["in"] == 6.0 and len(e["items"]) == 2)
e["items"][0]["lock"] = True
lid = e["items"][0]["id"]
ap, sk = O.apply_ops(P_, e, [{"op": "remove", "id": lid}, {"op": "trim", "id": lid, "in": 7}, {"op": "set", "id": lid, "speed": 3}, {"op": "move", "id": lid, "after": "end"},
                             {"op": "split", "id": lid, "at": 8}, {"op": "cut", "src": sid, "from": 6.5, "to": 7.5}], 4.0)
check("a locked item can't be removed, trimmed, set, moved, split or cut: six skips, each naming it, item unchanged",
      not ap and len(sk) == 6 and all("locked" in x for x in sk) and e["items"][0]["in"] == 6.0 and e["items"][0]["id"] == lid)
ap, sk = O.apply_ops(P_, e, [{"op": "clear"}], 4.0)
check("clear removes everything except locked items", len(e["items"]) == 1 and e["items"][0]["id"] == lid and "locked ones stay" in ap[0])

# ------------------------------------------------------------------ prompt
EA.update(P_, {"action": "switch", "value": True})
ed = S.load(P_, 30)
ed["items"] = [{"id": "i_001", "track": "V1", "src": sid, "in": 0.0, "out": 9.0, "by": "you"}]
ed["next_item"] = 2
R.commit(P_, ed, "you", fps_default=30)
R.mark_seen(P_)
ed = S.load(P_, 30); ed["items"][0]["out"] = 8.5
R.commit(P_, ed, "you", fps_default=30)                     # your hand edit AFTER the LLM last saw the edit (auto-locks i_001)
pr = P.build_prompt(P_, "make it under 6 seconds", mark=False)
t = pr["prompt"]
check("the prompt has the sources, the transcript with word numbers, the edit with its words and the LOCKED mark",
      "== SOURCES ==" in t and "talk.mp4" in t and ("%s #0-" % sid) in t and "i_001  %s 0.00-8.50s" % sid in t and "LOCKED" in t and 'words %s:0-' % sid in t)
check("the prompt carries what YOU changed since the LLM's last version, in plain words", "WHAT CHANGED SINCE YOUR LAST VERSION" in t and "trimmed i_001" in t)
check("the prompt has the answer format with every operation, and the user's instruction at the end", all(("\"op\":\"%s\"" % k) in t for k in ("add", "trim", "split", "cut", "remove", "move", "set", "clear")) and t.rstrip().endswith("make it under 6 seconds"))
check("with no instruction the prompt asks for a tighter edit", "tighter" in P.build_prompt(P_, "", mark=False)["prompt"])
rv = R.current_rev(P_)
check("building the prompt with mark=False leaves 'seen' alone; with mark it records the revision", R.load(P_)["llm_seen"] < rv and P.build_prompt(P_, "x")["rev"] == rv and R.load(P_)["llm_seen"] == rv)
check("the next prompt then says nothing changed", "nothing since your last version" in P.build_prompt(P_, "x", mark=False)["prompt"])
P2 = os.path.join(W, "proj_long")
shutil.copytree(P_, P2)
ES.import_words(P2, wav["id"], json.dumps([{"w": "word%d" % k, "s": k * 0.3, "e": k * 0.3 + 0.2} for k in range(3000)]), 30)
tb, cut = P.transcript_block(S.load(P2, 30), P2, 6000)
check("a transcript longer than the cap is cut at a line and says where, with the source named", cut == [wav["id"]] and "cut here" in tb and len(tb) < 6600 and ("%s #0-" % sid) in tb)
check("a project with no sources gets a prompt that says to import first", "no sources yet" in P.build_prompt(tempfile.mkdtemp(), "")["prompt"])

# ------------------------------------------------------------------ paste-back
ed = S.load(P_, 30)
ed["items"] = [{"id": "i_001", "track": "V1", "src": sid, "in": 0.0, "out": 8.5, "by": "you", "lock": True},
               {"id": "i_002", "track": "V1", "src": sid, "in": 9.0, "out": 12.0, "by": "llm", "lock": False}]
ed["next_item"] = 3
R.commit(P_, ed, "you", autolock=False, fps_default=30)
ed = S.load(P_, 30)
check("setup: i_001 locked, i_002 free", ed["items"][0]["lock"] and not ed["items"][1]["lock"])
R.mark_seen(P_)
answer = 'Sure! Here is the edit:\n```json\n{"say": "tightened the intro", "ops": [{"op": "cut", "src": "%s", "words": "%s:1-1", "pad": 0.0}, {"op": "remove", "id": "i_001"}, {"op": "set", "id": "i_002", "speed": 1.5}, {"op": "add", "src": "%s", "words": "%s:13-16", "after": "end"}]}\n```\nHope that helps.' % (sid, sid, sid, sid)
before = open(os.path.join(P_, "edit", "edit.json")).read()
rv = R.current_rev(P_)
chk = P.check_answer(P_, answer)
check("check (dry run) reports what would happen and changes NOTHING on disk or in the revision log",
      chk.get("ok") and chk["dry"] if "dry" in chk else chk.get("ok"))
check("... the report names the locked item it would skip, the applied lines and the length before and after",
      any("i_001 is locked" in x for x in chk["report"]["skipped"]) and len(chk["report"]["applied"]) == 2 and len(chk["report"]["skipped"]) == 2 and chk["report"]["say"] == "tightened the intro"
      and open(os.path.join(P_, "edit", "edit.json")).read() == before and R.current_rev(P_) == rv)
res = P.apply_answer(P_, answer)
after = S.load(P_, 30)
check("apply saves it as ONE revision by the LLM", res["ok"] and res["changed"] and R.current_rev(P_) == rv + 1 and R.load(P_)["entries"][-1]["by"] == "llm")
i1 = S.item_by_id(after, "i_001")
check("the locked item survived the removal AND the cut; the free item got its speed; the new item is the LLM's and not locked",
      i1 is not None and i1["in"] == 0.0 and i1["out"] == 8.5 and S.item_by_id(after, "i_002")["speed"] == 1.5 and after["items"][-1]["by"] == "llm" and not after["items"][-1]["lock"])
check("the LLM's own change counts as seen (nothing changed since its version)", "nothing since your last version" in R.prompt_block(P_))
# a hand edit between prompt and answer must still reach the LLM afterwards
R.mark_seen(P_)
ed = S.load(P_, 30); ed["items"][1]["speed"] = 1.0
R.commit(P_, ed, "you", fps_default=30)
P.apply_answer(P_, '{"ops":[{"op":"set","id":"i_002","vol":0.5}]}')
check("an edit of yours made after the LLM last looked is still in the next 'what changed' block", "i_002" in R.prompt_block(P_) and "speed" in R.prompt_block(P_))
check("an answer that is not JSON is refused in plain words", "could not find JSON" in P.apply_answer(P_, "I think you should cut more").get("error", ""))
check("an answer without ops is refused with the expected shape", "no \"ops\"" in P.apply_answer(P_, '{"items": []}').get("error", ""))
check("a bare list of operations is accepted", P.check_answer(P_, '[{"op":"set","id":"i_002","vol":1}]').get("ok"))
res = P.apply_answer(P_, '{"ops":[{"op":"remove","id":"i_777"}]}')
check("an answer where nothing could be applied changes nothing and says why", res["ok"] and not res["changed"] and "no item" in res["report"]["skipped"][0] or "there is no item" in res["report"]["skipped"][0])

# ------------------------------------------------------------------ suggestions
cfg = json.load(open(os.path.join(P_, "config.json")))
g = SG.generate(P_, cfg, 30)
check("generate finds suggestions in the transcript and says which sources it could not read", g["found"] >= 5 and g["sources"] == 1)
ed = S.load(P_, 30)
ed["items"] = [{"id": "i_001", "track": "V1", "src": sid, "in": 0.0, "out": 9.0, "by": "llm", "lock": False}]
ed["next_item"] = 2
R.commit(P_, ed, "you", autolock=False, fps_default=30)
vw = SG.view(P_, S.load(P_, 30))
check("only suggestions that are still in the film are shown (the end silence 8.8-20 is outside the item, so it is hidden)", vw and not any(x["a"] > 9.0 for x in vw))
um = [x for x in vw if x["kind"] == "filler"][0]
r = SG.accept(P_, [um["id"]], 30)
after = S.load(P_, 30)
check("accepting a filler cuts it out: the item is split in two, the film is shorter, and it is logged as yours",
      r["ok"] and r["cut"] == 1 and len(after["items"]) == 2 and after["items"][0]["out"] < 1.0 and after["items"][1]["in"] > 1.1 and R.load(P_)["entries"][-1]["by"] == "you" and "accepted 1 cut" in R.load(P_)["entries"][-1]["desc"])
check("... and the cut pieces are NOT auto-locked, so the LLM can still refine them", not any(i["lock"] for i in after["items"]))
check("an accepted suggestion no longer shows (it is no longer in the film)", um["id"] not in [x["id"] for x in SG.view(P_, after)])
rj = [x for x in SG.view(P_, after) if x["kind"] == "stutter"][0]
SG.reject(P_, [rj["id"]])
SG.generate(P_, cfg, 30)
check("a rejected suggestion stays rejected after Find suggestions runs again", [x["status"] for x in SG.view(P_, S.load(P_, 30)) if x["id"] == rj["id"]] == ["rejected"])
SG.reject(P_, [rj["id"]], undo=True)
check("rejecting can be undone", [x["status"] for x in SG.view(P_, S.load(P_, 30)) if x["id"] == rj["id"]] == ["new"])
n_before = len(S.load(P_, 30)["items"])
r = SG.accept_kind(P_, "retake", 30)
a2 = S.load(P_, 30)
check("'Accept all' of a kind takes the sure ones: the retake is gone from the film", r["ok"] and "retake" in r["message"] and not any(x["kind"] == "retake" for x in SG.view(P_, a2)))
check("'Accept all' never takes a 'maybe' (the stutter is still new)", any(x["kind"] == "stutter" and x["status"] == "new" for x in SG.view(P_, a2)))
ed = S.load(P_, 30)
for it in ed["items"]:
    it["lock"] = True
R.commit(P_, ed, "you", autolock=False, fps_default=30)
sil = [x for x in SG.view(P_, S.load(P_, 30)) if x["kind"] == "silence"]
r = SG.accept(P_, [x["id"] for x in sil] or ["sg_none"], 30)
check("a locked item is never cut by an accepted suggestion; it is named instead", (r.get("error") or "locked" in r.get("message", "")) and all(i["lock"] for i in S.load(P_, 30)["items"]))
check("the 'what changed' block carries the accepted cuts to the LLM", "accepted" in R.prompt_block(P_) and "cut suggestion" in R.prompt_block(P_))

# ------------------------------------------------------------------ contact sheets (real engine step)
def run(*a):
    return subprocess.run([sys.executable, "recap.py"] + list(a), cwd=P_, capture_output=True, text=True, encoding="utf-8", errors="replace")
ed = S.load(P_, 30)
ed["items"] = [{"id": "i_%03d" % (k + 1), "track": "V1", "src": sid, "in": float(k), "out": float(k) + 0.8, "by": "llm", "lock": k == 1} for k in range(6)]
ed["items"].append({"id": "i_007", "track": "V1", "src": pic["id"], "dur": 2.0, "by": "llm"})
ed["next_item"] = 8
R.commit(P_, ed, "you", autolock=False, fps_default=30)
r = run("edit_sheets")
sh = os.path.join(P_, "edit", "sheets")
files = sorted(os.listdir(sh)) if os.path.isdir(sh) else []
check("the edit_sheets step makes a source sheet and an edit sheet: " + r.stdout[-200:].replace("\n", " "), r.returncode == 0 and any(f.startswith(sid + "_") for f in files) and any(f.startswith("edit_r") for f in files))
from PIL import Image
ef = [f for f in files if f.startswith("edit_r")][0]
with Image.open(os.path.join(sh, ef)) as im:          # close it: an open handle blocks the step's cleanup on Windows
    im_size = im.size
check("the edit sheet is a 4-column grid of tiles (7 items = 2 rows)", im_size == (1600, 2 * (225 + 44)))
check("sheets are listed for the tab with a stale flag", any(x["kind"] == "edit" and not x["stale"] for x in EA.view(P_)["sheets"]) and any(x["kind"] == "source" for x in EA.view(P_)["sheets"]))
ed = S.load(P_, 30); ed["items"] = ed["items"][:3]
R.commit(P_, ed, "you", fps_default=30)
check("after the edit changes the old edit sheet is marked out of date", any(x["kind"] == "edit" and x["stale"] for x in EA.view(P_)["sheets"]))
r = run("edit_sheets")
files = sorted(os.listdir(sh))
check("running the step again replaces the old edit sheet (only one revision's sheets on disk)", len([f for f in files if f.startswith("edit_r")]) == 1 and not any(("edit_r%d_" % (R.current_rev(P_) - 1)) in f for f in files))
r = run("edit_sheets", "--only", sid, "--range", "2-12")
check("a closer look at one range of one source makes its own sheet", r.returncode == 0 and any("_r2-12_" in f for f in os.listdir(sh)))

# ------------------------------------------------------------------ Studio wiring
st = open(STUDIO, encoding="utf-8").read()
check("studio.py ships the four new modules with the engine and allows the edit_sheets step", all(m in st for m in ("edit_ops.py", "edit_pass.py", "edit_suggest.py", "edit_sheets.py")) and '"edit_words", "edit_sheets"' in st)
rec = open(os.path.join(TPL, "recap.py"), encoding="utf-8").read()
check("recap.py only gained one thin hook (the logic is in edit_sheets.py)", "edit_sheets.step(sys.modules[__name__], args)" in rec and "def make_edit_sheet" not in rec)
ed = S.load(P_, 30); ed["items"] = []
R.commit(P_, ed, "you", autolock=False, fps_default=30)
r = EA.update(P_, {"action": "add_item", "source": sid})
check("'+ Add whole' adds raw material UNLOCKED, so the LLM can cut it", r["ok"] and r["items"][-1]["by"] == "you" and not r["items"][-1]["lock"])
r = EA.update(P_, {"action": "add_item", "source": sid, "in": 1.0, "out": 3.0})
check("a range you picked in the transcript is a decision, so it IS locked", r["items"][-1]["lock"])
v = EA.update(P_, {"action": "prompt", "instruction": "shorter"})
check("the API returns the prompt", v.get("ok") and "shorter" in v["prompt"] and v["chars"] == len(v["prompt"]))
check("the API refuses an empty paste in plain words", "Paste" in EA.update(P_, {"action": "apply_answer", "text": "  "}).get("error", ""))
v = EA.update(P_, {"action": "check_answer", "text": '{"ops":[{"op":"set","id":"i_001","vol":0.5}]}'})
check("check_answer returns the report AND the (unchanged) view", v.get("ok") and v["dry"] and "report" in v and "items" in v)
v = EA.update(P_, {"action": "suggest"})
check("the API finds suggestions and returns them with counts", v.get("ok") and isinstance(v["suggestions"], list) and "suggest_counts" in v)
check("the view lists suggestions, counts, sheets and 'words_ready'", all(k in EA.view(P_) for k in ("suggestions", "suggest_counts", "sheets", "words_ready", "suggest_settings")))
if shutil.which("node"):
    check("edit.js parses", subprocess.run(["node", "--check", os.path.join(WEB, "edit.js")]).returncode == 0)
print("\nF2: %d checks passed" % n_ok)
