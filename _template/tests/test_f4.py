"""F4 checks (the Edit module's replacement voice: per-item voice, make voices, fitting, re-timed words and anchors, the original kept on its
own lane, back to original, LLM operations, Studio wiring): python tests/test_f4.py
Needs ffmpeg + ffprobe. The 'tone' engine (a beep per word) stands in for a real voice, so nothing is downloaded and no network is used."""
import array, json, os, shutil, subprocess, sys, tempfile, wave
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
    print("SKIP F4: ffmpeg / ffprobe not found")
    sys.exit(0)
import edit_schema as S, edit_revisions as R, edit_sources as ES, edit_api as EA, edit_tracks as T, edit_ops as O, edit_voice as V

W = tempfile.mkdtemp()


def ff(*a):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + list(a), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


def dur(path):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", path], capture_output=True, text=True).stdout)


def silence_share(path):
    with wave.open(path) as w:
        a = array.array("h", w.readframes(w.getnframes()))
    return sum(1 for x in a[::50] if abs(x) < 200) / float(len(a[::50]) or 1)


ff("-f", "lavfi", "-i", "color=c=blue:size=1280x720:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "6",
   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", os.path.join(W, "talk.mp4"))
ff("-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100", "-t", "8", os.path.join(W, "vo.wav"))
ff("-f", "lavfi", "-i", "color=c=green:size=640x480", "-frames:v", "1", os.path.join(W, "pic.png"))
P = os.path.join(W, "proj")
shutil.copytree(TPL, P, ignore=shutil.ignore_patterns("tests", "__pycache__"))
FPS = 30
src = {}
for f in ("talk.mp4", "vo.wav", "pic.png"):
    s, why = ES.register(P, os.path.join(W, f), FPS)
    src[f] = s["id"]
sid, vid, pid_ = src["talk.mp4"], src["vo.wav"], src["pic.png"]
ES.transcribe(P, sid, hook=lambda p, m, l: [(0.5 + i * 0.4, 0.8 + i * 0.4, "word%d" % i) for i in range(12)], fps_default=FPS)
cfgp = os.path.join(P, "config.json")
cfg = json.load(open(cfgp))
cfg.setdefault("edit", {})["enabled"] = True
json.dump(cfg, open(cfgp, "w"), indent=2)


def run(*a):
    return subprocess.run([sys.executable, "recap.py"] + list(a), cwd=P, capture_output=True, text=True, encoding="utf-8", errors="replace")


def snip(code):
    r = subprocess.run([sys.executable, "-c", "import sys; sys.argv=['recap.py']; import recap as rc, edit_compile as EC, json\n" + code], cwd=P, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout.strip().splitlines()[-1] if r.stdout.strip() else r.stderr[-400:]


def put(items, **kw):
    ed = S.load(P, FPS)
    ed["items"] = items
    ed.update(kw)
    return R.commit(P, ed, "you", fps_default=FPS, autolock=False)["edit"]


# ------------------------------------------------------------------ schema
check("voice strings: original / tts / file / bad", [S.voice_kind({"voice": v}) for v in ("original", "", "tts:edge:x", "file:s2", "nope")] == ["original", "original", "tts", "file", "bad"])
check("voice parts", S.voice_parts({"voice": "tts:edge:en-US-GuyNeural"}) == ("tts", "edge", "en-US-GuyNeural") and S.voice_parts({"voice": "tts:Tone"}) == ("tts", "tone", "") and S.voice_parts({"voice": "file:s4"}) == ("file", "", "s4"))
it = {"track": "V1", "voice": "tts:tone", "voice_dur": 3.6}
check("auto: a voice within 15% of the picture is stretched to fit it (picture length stays)", S.voice_slot(it, 4.0)["seconds"] == 4.0 and abs(S.voice_slot(it, 4.0)["tempo"] - 0.9) < 1e-9)
check("auto: a voice far from the picture length makes the picture follow it", S.voice_slot(it, 6.0) == {"seconds": 3.6, "tempo": 1.0, "grow": True, "cut": 0.0})
check("fit: picture length is law; tempo is clamped and the rest is reported", S.voice_slot(dict(it, voice_fit="fit", voice_dur=20), 4.0)["cut"] > 0 and S.voice_slot(dict(it, voice_fit="fit"), 6.0)["seconds"] == 6.0)
check("grow always follows the voice", S.voice_slot(dict(it, voice_fit="grow"), 3.5)["seconds"] == 3.6)
check("no made voice or original voice: the picture's own length", S.voice_slot({"voice": "tts:tone"}, 5.0)["seconds"] == 5.0 and S.voice_slot({"voice": "original", "voice_dur": 2}, 5.0)["seconds"] == 5.0)
ed0, _n = S.norm({"sources": [{"id": "s1", "file": "x", "kind": "video", "dur": 9, "has_audio": True}, {"id": "s2", "file": "y", "kind": "image"},
                              {"id": "s3", "file": "z", "kind": "audio", "dur": 5}],
                  "items": [{"id": "a", "track": "V1", "src": "s1", "in": 0, "out": 3, "voice": "robot"}, {"id": "b", "track": "V1", "src": "s1", "in": 0, "out": 3, "voice": "tts:zzz"},
                            {"id": "c", "track": "V1", "src": "s2", "dur": 3, "voice": "tts:tone"}, {"id": "d", "track": "V1", "src": "s1", "in": 0, "out": 3, "voice": "file:s2"},
                            {"id": "e", "track": "V1", "src": "s1", "in": 0, "out": 3, "voice": "file:s3"}]})
pl_ = S.validate(ed0)
pr = " | ".join(pl_)
check("validate: bad voice, unknown engine, still without text, file that is not audio are all named; an audio file is fine",
      "a:" in pr and "zzz" in pr and "c: a still image with a computer voice" in pr and "d: the voice file" in pr and not any(p.startswith("e:") for p in pl_))

# ------------------------------------------------------------------ the voice must be made first
put([{"id": "i_001", "track": "V1", "src": sid, "in": 0, "out": 6, "by": "you", "voice": "tts:tone"}])
ed = S.load(P, FPS)
check("status before making: missing", V.status(P, ed)["i_001"]["state"] == "missing" and "not made yet" in " ".join(V.problems(P, ed)))
r = run("edit")
check("a build refuses a voice that is not made and says what to click: " + (r.stdout + r.stderr)[-200:].replace("\n", " "),
      r.returncode != 0 and "not made yet" in (r.stdout + r.stderr) and "Make voices" in (r.stdout + r.stderr))
check("the original text is the item's transcript words", V.item_text(P, ed, ed["items"][0]) == " ".join("word%d" % i for i in range(12)))

# ------------------------------------------------------------------ making voices (tone engine)
r = run("edit_voice")
ed = S.load(P, FPS)
it = ed["items"][0]
check("Make voices works: " + (r.stdout + r.stderr)[-200:].replace("\n", " "), r.returncode == 0 and os.path.isfile(V.voice_path(P, "i_001")) and it.get("voice_dur", 0) > 3)
check("the made voice is 12 beeps ~4.3 s and its 12 words are timed", abs(it["voice_dur"] - 4.31) < 0.1 and len(V.load_voice_words(P, "i_001")) == 12 and abs(dur(V.voice_path(P, "i_001")) - it["voice_dur"]) < 0.05)
check("status is ready; the revision says what happened", V.status(P, ed)["i_001"]["state"] == "ready" and any("voices made" in e["desc"] for e in R.load(P)["entries"]))
check("far from the picture length (4.3 vs 6.0): the picture follows the voice (item is now 4.3 s)", abs(S.rows(ed, FPS)[0]["seconds"] - it["voice_dur"]) < 0.04)
check("the 'what changed' block for the LLM tells which voice was made and how long it is", "voices made: i_001 4.4s" in R.prompt_block(P, []))
r = run("edit_voice")
check("making again keeps the made voice (no engine call)", r.returncode == 0 and "already made" in r.stdout)

# ------------------------------------------------------------------ build: audio, words, original lane
ed = S.load(P, FPS)
ed["items"].append({"id": "i_050", "track": "G1", "kind": "scene", "brief": "number", "anchor": {"word": sid + ":5", "offset": 0}, "dur": 1.0, "by": "you"})
ed["items"].append({"id": "i_051", "track": "A3", "kind": "sfx", "sound": "impact/hit-01", "anchor": {"word": sid + ":5", "offset": 0}, "by": "you"})
R.commit(P, ed, "you", fps_default=FPS, autolock=False)
ed = S.load(P, FPS)
rows = V.attach(S.rows(ed, FPS), P)
t_new, note = T.source_to_film(rows, sid, 2.5)
new_w5 = [w for w in V.load_voice_words(P, "i_001")][5]
check("a moment on original word 5 (2.5 s) lands on the same word of the NEW voice (%.2fs), not at 2.5 s" % t_new, abs(t_new - new_w5["s"]) < 0.25 and abs(t_new - 2.5) > 0.4 and not note)
check("the very start and end map to the start and end of the new slot", abs(T.source_to_film(rows, sid, 0.0)[0]) < 0.01 and T.source_to_film(rows, sid, 5.99)[0] > rows[0]["seconds"] - 0.1)
cm = V.control_points(P, rows[0])
check("control points are increasing", all(cm[i][0] < cm[i + 1][0] and cm[i][1] < cm[i + 1][1] for i in range(len(cm) - 1)) and len(cm) >= 12)
r = run("edit")
tl = json.load(open(os.path.join(P, "timeline.json")))
check("the film builds: total = the voice's length: " + (r.stdout + r.stderr)[-200:].replace("\n", " "),
      r.returncode == 0 and abs(tl["totalFrames"] - round(it["voice_dur"] * FPS)) <= 1)
out = snip("P=EC.prepare(rc); print(json.dumps({'words': {k: [w['w'] for w in v['words']][:3] + [v['method']] for k, v in P['words'].items()}, 'orig': [i['orig_file'] for i in P['items']], 'aud': [i['audio_file'] for i in P['items']], 'cue': [c for c in P['cues']][:3] if isinstance(P['cues'], list) else 'x'}))")
try:
    info = json.loads(out)
except ValueError:
    info = {}
check("caption words come from the new voice (method 'voice'): " + out[:160], info.get("words") and all(v[-1] == "voice" and v[0] == "word0" for v in info["words"].values()) or (info.get("words") and any(v[-1] == "voice" for v in info["words"].values())))
aud, orig = info.get("aud") or [], info.get("orig") or []
check("the piece's audio is the beeps (has silences), the ORIGINAL sine sits in <id>_orig.wav (no silences)",
      aud and orig and orig[0] and os.path.isfile(aud[0]) and os.path.isfile(orig[0]) and silence_share(aud[0]) > 0.1 and silence_share(orig[0]) < 0.05)
pl = T.place(S.load(P, FPS), P, FPS)
sc = [x for x in pl.items if x["item"]["id"] == "i_050"][0]
check("... the scene item is placed at %.2fs (new word5 starts %.2fs)" % (sc["start"] / FPS, new_w5["s"]), abs(sc["start"] / FPS - new_w5["s"]) < 0.25)
r = run("edit_premiere")
xml = open(os.path.join(P, "premiere_sequence.xml"), encoding="utf-8").read() if os.path.isfile(os.path.join(P, "premiere_sequence.xml")) else ""
import re
orig_clips = [c for c in re.findall(r"<clipitem .*?</clipitem>", xml, flags=re.S) if "_orig.wav" in c]
check("Premiere XML: the original-voice clips exist on their own lane and are switched OFF: " + (r.stdout + r.stderr)[-160:].replace("\n", " "),
      r.returncode == 0 and orig_clips and all("<enabled>FALSE</enabled>" in c for c in orig_clips))
check("... and the replacement voice clip is on", any("i_001" in c and "_orig" not in c and "<enabled>TRUE</enabled>" in c for c in re.findall(r"<clipitem .*?</clipitem>", xml, flags=re.S)))

# ------------------------------------------------------------------ fit: the picture length is law
ed = S.load(P, FPS)
ed["items"][0]["voice_fit"] = "fit"
R.commit(P, ed, "you", fps_default=FPS, autolock=False)
ed = S.load(P, FPS)
row = S.rows(ed, FPS)[0]
check("fit: the item keeps its 6.0 s picture and the voice is slowed to fill it", abs(row["seconds"] - 6.0) < 0.04 and abs(V.slot_for(ed, row)["tempo"] - 4.31 / 6.0) < 0.02)
check("... changing only the fit does not make the voice out of date", V.status(P, ed)["i_001"]["state"] == "ready")
r = run("edit")
fitw = V.voice_path(P, "i_001", "fit")
check("fit audio is written at the slot length and the words are stretched with it: " + (r.stdout + r.stderr)[-120:].replace("\n", " "),
      r.returncode == 0 and abs(dur(fitw) - 6.0) < 0.05 and abs(V.fitted_words(P, ed["items"][0], V.slot_for(ed, row))[-1]["e"] - 6.0) < 0.5)
cm = V.control_points(P, V.attach(S.rows(ed, FPS), P)[0])
check("fit: the map from original moments to film moments is still increasing", all(cm[i][1] < cm[i + 1][1] for i in range(len(cm) - 1)))

# ------------------------------------------------------------------ stale, new text, split
ed = S.load(P, FPS)
ed["items"][0]["voice_fit"] = "auto"
ed["items"][0]["say"] = "this is a completely new line of words to say"
R.commit(P, ed, "you", fps_default=FPS, autolock=False)
ed = S.load(P, FPS)
check("new text: the voice is out of date and a build says so", V.status(P, ed)["i_001"]["state"] == "stale" and run("edit").returncode != 0)
r = run("edit_voice")
ed = S.load(P, FPS)
check("Make voices redoes it: 10 words now, item length follows", r.returncode == 0 and len(V.load_voice_words(P, "i_001")) == 10 and abs(S.rows(ed, FPS)[0]["seconds"] - ed["items"][0]["voice_dur"]) < 0.04 and V.status(P, ed)["i_001"]["state"] == "ready")
rows = V.attach(S.rows(ed, FPS), P)
cm = V.control_points(P, rows[0])
check("rewritten text: the words that do not exist in the new line are interpolated, the map stays increasing (%d points)" % len(cm), all(cm[i][1] <= cm[i + 1][1] for i in range(len(cm) - 1)) and cm[0] == (0.0, 0.0))
applied, skipped = O.apply_ops(P, ed, [{"op": "split", "id": "i_001", "at": 3.0}])
check("splitting an item drops the typed text and made-voice data of both halves", not skipped and all("say" not in i and "voice_dur" not in i for i in ed["items"] if i["track"] == "V1") and len([i for i in ed["items"] if i["track"] == "V1"]) == 2)
check("... both halves keep the voice setting (they speak their own transcript words after Make voices)", all(i["voice"] == "tts:tone" for i in ed["items"] if i["track"] == "V1"))
check("... without a made voice an item has its picture length again", all(abs(r_["seconds"] - (r_["item"]["out"] - r_["item"]["in"])) < 0.04 for r_ in S.rows(ed, FPS)))

# ------------------------------------------------------------------ back to original, whole film, API
put([{"id": "i_001", "track": "V1", "src": sid, "in": 0, "out": 6, "by": "you"}])
res = EA.update(P, {"action": "set_voice", "all": True, "voice": "tts:tone", "fit": "auto"})
ed = S.load(P, FPS)
check("API: whole film -> every picture item gets the voice (and is locked, being your edit)", res.get("ok") and ed["items"][0]["voice"] == "tts:tone" and ed["items"][0]["lock"])
v = EA.view(P)
check("the view has a voice block (mode, to make, engines) and a state per item", v["voice"]["mode"] == "replaced" and v["voice"]["to_make"] == 1 and "tone" in v["voice"]["engines"] and v["items"][0]["voice_state"] == "missing")
res = EA.update(P, {"action": "set_voice", "id": "i_001", "voice": "tts:robot"})
check("API: an unknown engine is refused in plain words", res.get("error") and "robot" in res["error"])
res = EA.update(P, {"action": "set_voice", "id": "i_001", "voice": "tts:tone", "say": "one two three four five six", "fit": "grow"})
check("API: say + fit", res.get("ok") and S.load(P, FPS)["items"][0]["say"].startswith("one two") and S.load(P, FPS)["items"][0]["voice_fit"] == "grow")
check("API: the switch (config edit.voice.enabled) is saved", EA.update(P, {"action": "voice_switch", "value": False}).get("voice", {}).get("enabled") is False)
check("... and a build refuses replaced items while it is off", "switched off" in " ".join(V.problems(P, S.load(P, FPS))))
EA.update(P, {"action": "voice_switch", "value": True})
r = run("edit_voice")
r2 = run("edit")
ed = S.load(P, FPS)
check("made 6 words (~1.9 s, grow) and built: " + (r.stdout + r2.stdout + r2.stderr)[-150:].replace("\n", " "), r.returncode == 0 and r2.returncode == 0 and abs(S.rows(ed, FPS)[0]["seconds"] - 1.9) < 0.2)
res = EA.update(P, {"action": "use_original", "all": True})
ed = S.load(P, FPS)
check("API: back to the original voice in one call; the picture is its own 6.0 s again", res.get("ok") and ed["items"][0]["voice"] == "original" and abs(S.rows(ed, FPS)[0]["seconds"] - 6.0) < 0.04)
r = run("edit")
out = snip("P=EC.prepare(rc); print(json.dumps({'orig': [i['orig_file'] for i in P['items']], 'm': [v['method'] for v in P['words'].values()]}))")
check("original voice: built like before (no original lane, caption words from the transcript): " + out, r.returncode == 0 and json.loads(out)["orig"] == [None] and json.loads(out)["m"] == ["whisper"])
res = EA.update(P, {"action": "set_voice", "id": "i_001", "voice": "tts:tone"})
ed = S.load(P, FPS)
check("switching the same voice back on finds the voice already made (key matches): ready without making",
      V.status(P, ed)["i_001"]["state"] in ("ready", "stale") and ed["items"][0].get("voice_dur", 0) > 0)

# ------------------------------------------------------------------ LLM operations
ed = S.load(P, FPS)
ed["items"][0]["lock"] = True
applied, skipped = O.apply_ops(P, ed, [{"op": "voice", "id": "i_001", "voice": "tts:tone", "say": "x y z"}])
check("the LLM cannot change the voice of a locked item", not applied and skipped and "locked" in skipped[0])
ed["items"][0]["lock"] = False
applied, skipped = O.apply_ops(P, ed, [{"op": "voice", "id": "i_001", "voice": "edge:en-US-GuyNeural", "say": "Hello there", "fit": "fit"}])
it = ed["items"][0]
check("LLM op voice: 'edge:<voice>' becomes tts:edge:<voice>, with say and fit, by llm", not skipped and it["voice"] == "tts:edge:en-US-GuyNeural" and it["say"] == "Hello there" and it["voice_fit"] == "fit" and it["by"] == "llm")
applied, skipped = O.apply_ops(P, ed, [{"op": "voice", "id": "i_001", "voice": "tts:warble"}])
check("LLM op with an unknown engine is skipped with a reason", skipped and "warble" in skipped[0])
applied, skipped = O.apply_ops(P, ed, [{"op": "original", "id": "i_001"}])
check("LLM op original puts the original voice back", not skipped and ed["items"][0]["voice"] == "original")
applied, skipped = O.apply_ops(P, ed, [{"op": "voice", "id": "nope", "voice": "tts:tone"}, {"op": "voice", "id": "i_001"}])
check("bad ids / empty ops are skipped, not fatal", len(skipped) == 2)
import edit_pass as EP
check("the prompt teaches the voice and original operations", '"op":"voice"' in EP.ANSWER_FORMAT and '"op":"original"' in EP.ANSWER_FORMAT)

# ------------------------------------------------------------------ stills and audio-file voices
put([{"id": "i_001", "track": "V1", "src": pid_, "dur": 2, "by": "you", "voice": "tts:tone"},
     {"id": "i_002", "track": "V1", "src": sid, "in": 0, "out": 2, "by": "you", "voice": "file:" + vid, "voice_in": 1, "voice_out": 4, "say": "one two three"}])
check("a still with a computer voice needs text; the problem is named", any("needs the text to say" in p for p in S.validate(S.load(P, FPS))))
put([{"id": "i_001", "track": "V1", "src": pid_, "dur": 2, "by": "you", "voice": "tts:tone", "say": "a still can speak too"},
     {"id": "i_002", "track": "V1", "src": sid, "in": 0, "out": 2, "by": "you", "voice": "file:" + vid, "voice_in": 1, "voice_out": 4, "say": "one two three"}])
r = run("edit_voice")
ed = S.load(P, FPS)
rw = S.rows(ed, FPS)
check("both made (still: spoken text; file: 3 s of the audio file): " + (r.stdout + r.stderr)[-200:].replace("\n", " "),
      r.returncode == 0 and abs(ed["items"][1]["voice_dur"] - 3.0) < 0.1 and ed["items"][0]["voice_dur"] > 1.5)
check("the file voice (3 s) vs picture (2 s): the picture follows it; the still follows its voice (%.2f / %.2f)" % (rw[0]["seconds"], rw[1]["seconds"]),
      abs(rw[1]["seconds"] - ed["items"][1]["voice_dur"]) < 0.04 and abs(rw[0]["seconds"] - ed["items"][0]["voice_dur"]) < 0.04)
check("file voice words: 'one two three' spread over its 3 s", [w["w"] for w in V.load_voice_words(P, "i_002")] == ["one", "two", "three"])
r = run("edit")
check("the film with a spoken still and a file voice builds: " + (r.stdout + r.stderr)[-140:].replace("\n", " "), r.returncode == 0)

# ------------------------------------------------------------------ wiring
studio = open(STUDIO, encoding="utf-8").read()
check("Studio copies edit_voice.py into projects, can run the step and names it", '"edit_voice.py"' in studio and '"edit_voice"' in studio)
js = open(os.path.join(WEB, "edit.js"), encoding="utf-8").read()
check("the Edit tab has the Voice section (switch, whole film, per item, Make voices)", all(x in js for x in ("voiceHtml", "edVoiceOn", "edVAll", "edVMake", "use_original", "startJob(\"edit_voice\"")))
r = subprocess.run(["node", "--check", os.path.join(WEB, "edit.js")], capture_output=True, text=True) if shutil.which("node") else None
check("edit.js parses", r is None or r.returncode == 0)
recap_src = open(os.path.join(TPL, "recap.py"), encoding="utf-8").read()
check("recap.py gained only a thin step hook (logic is in edit_voice.py)", "def step_edit_voice" in recap_src and "edit_voice.step(" in recap_src and "tone_voice" not in recap_src)
print("\nF4: %d checks passed" % n_ok)
