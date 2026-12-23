"""F1 checks (Edit module: edit.json, sources, revisions + locks, compile to timeline.json, Studio wiring): python tests/test_f1.py
Needs ffmpeg + ffprobe. Whisper is replaced by a stand-in, so nothing is downloaded."""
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
    print("SKIP F1: ffmpeg / ffprobe not found"); sys.exit(0)
import edit_schema as S, edit_revisions as R, edit_sources as ES, edit_api as EA

W = tempfile.mkdtemp()
def ff(*a):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + list(a), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
ff("-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", os.path.join(W, "talk.mp4"))
ff("-f", "lavfi", "-i", "testsrc2=size=720x1280:rate=25", "-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", os.path.join(W, "phone_silent.mp4"))
ff("-f", "lavfi", "-i", "color=c=red:size=640x480", "-frames:v", "1", os.path.join(W, "pic.png"))
ff("-f", "lavfi", "-i", "sine=frequency=300:sample_rate=44100", "-t", "2", os.path.join(W, "voice.wav"))
open(os.path.join(W, "notes.txt"), "w").write("not media")

P = os.path.join(W, "proj")
shutil.copytree(TPL, P, ignore=shutil.ignore_patterns("tests", "__pycache__"))

# ------------------------------------------------------------------ schema
e, notes = S.norm({"items": [{"src": "s1", "speed": 99, "fit": "weird", "track": "ZZ"}], "next_item": 1})
it = e["items"][0]
check("norm gives an id to an item without one, clamps speed, drops a bad fit and track, and says so",
      it["id"] == "i_001" and it["speed"] == S.SPEED_MAX and it["fit"] == "" and it["track"] == "V1" and len(notes) >= 3)
e2, _ = S.norm({"items": [{"id": "i_007", "src": "s1"}], "next_item": 2})
check("the id counter never falls below the highest id in use (an id is never handed out twice)", e2["next_item"] == 8)
check("a damaged edit.json (not an object) becomes an empty edit, no traceback", S.norm("junk")[0]["items"] == [])
e3, _ = S.norm({"items": [{"id": "a", "src": "s1", "anchor": {"word": "bad"}}]})
check("a malformed anchor is dropped with a note; a good one is kept", e3["items"][0]["anchor"] is None and S.norm({"items": [{"id": "a", "src": "s1", "anchor": {"word": "s1:12", "offset": -0.1}}]})[0]["items"][0]["anchor"]["word"] == "s1:12")

# ------------------------------------------------------------------ sources (any kind)
got = {}
for f in ("talk.mp4", "phone_silent.mp4", "pic.png", "voice.wav"):
    s, why = ES.register(P, os.path.join(W, f), 30)
    got[f] = s
    check("import %s -> %s" % (f, s and s["kind"]), s is not None)
check("kinds, sizes and audio flags are right (vertical clip is 720x1280, silent clip has no audio, wav is audio)",
      got["talk.mp4"]["kind"] == "video" and got["talk.mp4"]["has_audio"] and got["phone_silent.mp4"]["h"] == 1280 and not got["phone_silent.mp4"]["has_audio"]
      and got["pic.png"]["kind"] == "image" and got["voice.wav"]["kind"] == "audio" and abs(got["talk.mp4"]["dur"] - 6.0) < 0.2)
s, why = ES.register(P, os.path.join(W, "notes.txt"), 30)
check("a text file is refused with a plain message and leaves no copy behind", s is None and "not a video" in why and not os.path.exists(os.path.join(P, "edit", "sources", "notes.txt")))
s, why = ES.register(P, os.path.join(W, "talk.mp4"), 30)
check("importing the same file twice does not add it again", s["id"] == got["talk.mp4"]["id"] and "already" in why)
check("the original is untouched and a copy lives in edit/sources/", os.path.isfile(os.path.join(W, "talk.mp4")) and os.path.isfile(os.path.join(P, "edit", "sources", "talk.mp4")))
shutil.copy(os.path.join(W, "pic.png"), os.path.join(P, "edit", "sources", "dropped.PNG"))
added, _ = ES.scan(P, 30)
check("scan registers a file dropped into edit/sources/ (any case of extension)", [a["name"] for a in added] == ["dropped.PNG"])

# ------------------------------------------------------------------ words
sid = got["talk.mp4"]["id"]
fake = lambda p, m, l: [(0.5 + i * 0.4, 0.8 + i * 0.4, "word%d" % i) for i in range(12)]
n, msg = ES.transcribe(P, sid, hook=fake, fps_default=30)
check("word timings are written and attached to the source", n == 12 and S.source_by_id(S.load(P, 30), sid)["words"].endswith("%s.words.json" % sid))
calls = []
n2, msg2 = ES.transcribe(P, sid, hook=lambda *a: calls.append(1) or [], fps_default=30)
check("a second run reuses the cached words (no new Whisper call)", n2 == 12 and not calls)
check("a silent clip and an image say there is no speech instead of failing", ES.transcribe(P, got["phone_silent.mp4"]["id"], hook=fake, fps_default=30)[0] == 0 and ES.transcribe(P, got["pic.png"]["id"], hook=fake, fps_default=30)[0] == 0)
check("without Whisper (no words come back) the message says how to install it", ES.transcribe(P, sid, hook=lambda *a: [], force=True, fps_default=30)[0] is None)
txt = ES.transcript_text(P, sid)
check("the transcript text carries the first word index and the times for each line", txt.startswith("%s #0-" % sid) and "word0" in txt)
check("a word is addressed as source:index", ES.word_at(P, sid + ":3")["w"] == "word3")
check("import_words refuses out-of-order words and bad JSON in plain words", ES.import_words(P, sid, '[{"w":"b","s":2,"e":3},{"w":"a","s":1,"e":1.5}]', 30)[0] is None and ES.import_words(P, sid, "nope", 30)[0] is None)

# ------------------------------------------------------------------ revisions, locks, "what changed"
def add_item(**k):
    ed = S.load(P, 30)
    d = {"id": S.new_item_id(ed), "track": "V1", "by": "llm"}
    d.update(k)
    ed["items"].append(d)
    return ed, d["id"]
ed, a = add_item(src=sid, **{"in": 1.0, "out": 3.5})
r = R.commit(P, ed, "llm", fps_default=30)
check("an LLM-added item is not locked and the revision says who made it", r["changed"] and not S.item_by_id(r["edit"], a)["lock"] and R.load(P)["entries"][-1]["by"] == "llm")
R.mark_seen(P)
check("with nothing changed since the LLM's version the block says so", "nothing since your last version" in R.prompt_block(P))
ed = S.load(P, 30)
S.item_by_id(ed, a)["out"] = 3.0
r = R.commit(P, ed, "you", fps_default=30)
it = S.item_by_id(r["edit"], a)
check("your trim auto-locks the item and is logged in plain words", it["lock"] and it["by"] == "you" and "trimmed %s" % a in r["lines"][0])
blk = R.prompt_block(P, ["x"])
check("the 'what changed' block lists your edit and the locked ids", "trimmed %s" % a in blk and "LOCKED" in blk and "rev " in blk)
rv = R.load(P)["rev"]
ed = S.load(P, 30); S.item_by_id(ed, a)["out"] = 3.2
R.commit(P, ed, "you", key="set:%s:out" % a, fps_default=30); ed = S.load(P, 30); S.item_by_id(ed, a)["out"] = 3.4
R.commit(P, ed, "you", key="set:%s:out" % a, fps_default=30)
check("a drag (same key within 2 seconds) is one revision, not dozens", R.load(P)["rev"] == rv + 1)
ed = S.load(P, 30); ed["items"] = [i for i in ed["items"] if i["id"] != a]
ed["items"].append({"id": "i_099", "track": "V1", "src": sid, "in": 4.0, "out": 5.0})
r = R.commit(P, ed, "llm", fps_default=30)
after = S.load(P, 30)
check("an LLM answer cannot delete a locked item: it is put back and named", S.item_by_id(after, a) is not None and any(a in x for x in r["skipped"]) and S.item_by_id(after, "i_099") is not None)
ed = S.load(P, 30); S.item_by_id(ed, a)["in"] = 0.0
r = R.commit(P, ed, "llm", fps_default=30)
check("an LLM answer cannot change a locked item", S.item_by_id(S.load(P, 30), a)["in"] == 1.0 and r["skipped"])
ed = S.load(P, 30); S.item_by_id(ed, "i_099")["lock"] = True
R.commit(P, ed, "llm", fps_default=30)
check("the LLM cannot lock an item by itself (only you can)", not S.item_by_id(S.load(P, 30), "i_099")["lock"])
ed = S.load(P, 30); S.item_by_id(ed, a)["lock"] = False
R.commit(P, ed, "you", fps_default=30)
check("you can untick the lock and it stays unticked", not S.item_by_id(S.load(P, 30), a)["lock"])
ed = S.load(P, 30); ed["items"].reverse()
r = R.commit(P, ed, "you", fps_default=30)
check("moving an item is logged as a move", "moved" in r["lines"][0] or "reordered" in r["lines"][0])
check("edit.json.bak keeps the version before the last save", os.path.isfile(os.path.join(P, "edit", "edit.json.bak")))

# ------------------------------------------------------------------ API (what the tab calls)
v = EA.view(P)
check("the view lists sources with word counts, items with derived start times, and the changes block",
      any(s["word_count"] == 12 for s in v["sources"]) and v["items"][0]["start"] == 0 and "WHAT CHANGED" in v["changes_block"])
check("the transcript call returns lines and the word list", EA.transcript(P, sid)["lines"] and not EA.transcript(P, "s99").get("lines"))
check("removing a source that is still used is refused in plain words", "still used" in EA.update(P, {"action": "remove_source", "id": sid}).get("error", ""))
check("adding an audio file to V1 is refused", "Audio files cannot" in EA.update(P, {"action": "add_item", "source": got["voice.wav"]["id"]}).get("error", ""))
r = EA.update(P, {"action": "add_item", "source": got["pic.png"]["id"]})
check("a still image gets the default length", r.get("ok") and r["items"][-1]["dur"] == 4.0)
check("a path import copies a file in", EA.update(P, {"action": "import_path", "path": os.path.join(W, "phone_silent.mp4")}).get("ok"))
check("a bad number in a field is refused", "number" in EA.update(P, {"action": "set_item", "id": a, "fields": {"speed": "fast"}}).get("error", ""))

# ------------------------------------------------------------------ compile (real engine run in the project)
def run(*a):
    return subprocess.run([sys.executable, "recap.py"] + list(a), cwd=P, capture_output=True, text=True, encoding="utf-8", errors="replace")
r = run("edit")
check("the build refuses while the module is off (it would overwrite timeline.json): " + r.stdout[-120:].replace("\n", " "), r.returncode != 0 and "switched off" in r.stdout + r.stderr)
check("switching on writes config.json", EA.update(P, {"action": "switch", "value": True}).get("ok") and json.load(open(os.path.join(P, "config.json")))["edit"]["enabled"])
# a clean edit: speed-up vertical clip (fit), a still, the talk clip with words, a slowed one with fill
ed = S.load(P, 30); ed["items"] = []
for k in (dict(src=sid, **{"in": 1.0, "out": 3.5}), dict(src=got["phone_silent.mp4"]["id"], **{"in": 0.5, "out": 2.5, "speed": 2.0}),
          dict(src=got["pic.png"]["id"], dur=2.0), dict(src=sid, **{"in": 3.0, "out": 5.0, "speed": 0.5, "fit": "fill"})):
    d = {"id": S.new_item_id(ed), "track": "V1", "by": "llm"}; d.update(k); ed["items"].append(d)
R.commit(P, ed, "you", fps_default=30)
r = run("edit")
check("the build succeeds: " + r.stdout[-200:].replace("\n", " "), r.returncode == 0 and "Timeline check passed" in r.stdout)
tl = json.load(open(os.path.join(P, "timeline.json")))
fr = [s["durationFrames"] for s in tl["segments"]]
check("segment lengths follow in/out/speed/dur exactly (2.5s, 1.0s, 2.0s, 4.0s at 30 fps)", fr == [75, 30, 60, 120] and tl["totalFrames"] == 285)
check("segments are back to back from frame 0 (ripple)", [s["startFrame"] for s in tl["segments"]] == [0, 75, 105, 165])
w0 = tl["segments"][0]["words"]
check("caption words inside the cut are moved to item time (word1 is half-way in at the cut: frame 0; word2 starts 0.3s in = frame 9)",
      w0 and w0[0]["word"] == "word1" and w0[0]["startFrame"] == 0 and w0[1]["word"] == "word2" and w0[1]["startFrame"] == 9
      and not tl["segments"][1]["words"] and not tl["segments"][2]["words"])
w3 = tl["segments"][3]["words"]
check("the slowed item stretches its words (0.5x: word7 starts 0.3s into the source = 0.6s on the film = frame 18)", w3[0]["word"] == "word6" and w3[1]["startFrame"] == 18)
check("the timeline remembers which edit revision it was built from", tl["edit"]["rev"] == S.load(P, 30)["rev"])
def dur(f):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f], capture_output=True, text=True).stdout)
check("a built picture clip has the film size (1920x1080) whatever the source shape", all(ES.probe(os.path.join(P, "edit", "clips", f))["w"] == 1920 for f in os.listdir(os.path.join(P, "edit", "clips")) if f.endswith(".mp4")))
check("each voice track is exactly as long as its item (silent source -> silence, still image -> silence)",
      all(abs(dur(os.path.join(P, "edit", "audio", "%s.wav" % i["id"])) - i["seconds"]) < 0.03 for i in EA.view(P)["items"]))
r2 = run("edit")
check("a second build reuses every clip (cached)", r2.returncode == 0 and r2.stdout.count("cached") == 4 and "rendered" not in r2.stdout)
v = EA.view(P)
check("the tab says the film is up to date, then behind after an edit", v["film_built"] and not v["film_stale"])
EA.update(P, {"action": "set_item", "id": v["items"][0]["id"], "fields": {"out": 3.0}})
check("... behind once the edit changed", EA.view(P)["film_stale"])
EA.update(P, {"action": "set_item", "id": v["items"][0]["id"], "fields": {"out": 99}})
r = run("edit")
check("a clip that runs past its source is stopped with a plain message", r.returncode != 0 and "only" in r.stdout and "Fix the problems" in r.stdout + r.stderr)
check("the words step with no Whisper installed says so and does not crash", run("edit_words", "--force").returncode == 0)

# ------------------------------------------------------------------ Studio wiring + files
st = open(STUDIO, encoding="utf-8").read()
check("studio.py syncs the four edit modules into projects", all(m in st for m in ("edit_schema.py", "edit_sources.py", "edit_revisions.py", "edit_compile.py")))
check("studio.py allows the edit and edit_words steps and has the /edit routes", '"edit", "edit_premiere", "edit_videopad", "edit_words"' in st and st.count("/edit$") == 2 and "edit_api_module" in st)
check("the index loads edit.js and has the Edit tab; app.js routes it", "/edit.js" in open(os.path.join(WEB, "index.html"), encoding="utf-8").read() and 'data-tab="edit"' in open(os.path.join(WEB, "index.html"), encoding="utf-8").read() and "renderEdit" in open(os.path.join(WEB, "app.js"), encoding="utf-8").read())
if shutil.which("node"):
    check("edit.js and app.js parse", subprocess.run(["node", "--check", os.path.join(WEB, "edit.js")]).returncode == 0 and subprocess.run(["node", "--check", os.path.join(WEB, "app.js")]).returncode == 0)
rec = open(os.path.join(TPL, "recap.py"), encoding="utf-8").read()
check("recap.py only gained thin hooks (the logic is in edit_*.py)", "edit_compile.step_edit" in rec and "edit_sources.step_words" in rec and "def build_timeline" not in rec.split("def step_edit(")[1][:600])
print("\nF1: %d checks passed" % n_ok)
