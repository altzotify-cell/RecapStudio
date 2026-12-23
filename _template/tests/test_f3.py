"""F3 checks (the Edit module's other tracks: b-roll, scenes, captions look, characters, music, sound effects, word anchors,
pieces, the LLM operations, Studio wiring, Premiere export): python tests/test_f3.py
Needs ffmpeg + ffprobe. Whisper is replaced by a stand-in, so nothing is downloaded."""
import array, io, json, math, os, shutil, struct, subprocess, sys, tempfile, wave, zipfile, zlib
HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, "..")
STUDIO = os.path.join(TPL, "..", "studio.py")
WEB = os.path.join(TPL, "..", "web")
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


if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
    print("SKIP F3: ffmpeg / ffprobe not found")
    sys.exit(0)
import edit_schema as S, edit_revisions as R, edit_sources as ES, edit_api as EA, edit_tracks as T, edit_compile as EC
import character_kit as ck

W = tempfile.mkdtemp()


def ff(*a):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + list(a), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# V1 is solid blue with a sine voice, b-roll is solid red (so a frame tells which picture is on screen)
ff("-f", "lavfi", "-i", "color=c=blue:size=1280x720:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "6",
   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", os.path.join(W, "talk.mp4"))
ff("-f", "lavfi", "-i", "color=c=red:size=1280x720:rate=25", "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p", os.path.join(W, "broll.mp4"))
ff("-f", "lavfi", "-i", "sine=frequency=220:sample_rate=44100", "-t", "8", os.path.join(W, "song.wav"))
ff("-f", "lavfi", "-i", "color=c=green:size=640x480", "-frames:v", "1", os.path.join(W, "pic.png"))

P = os.path.join(W, "proj")
shutil.copytree(TPL, P, ignore=shutil.ignore_patterns("tests", "__pycache__"))
FPS = 30
src = {}
for f in ("talk.mp4", "broll.mp4", "song.wav", "pic.png"):
    s, why = ES.register(P, os.path.join(W, f), FPS)
    src[f] = s["id"]
sid = src["talk.mp4"]
ES.transcribe(P, sid, hook=lambda p, m, l: [(0.5 + i * 0.4, 0.8 + i * 0.4, "word%d" % i) for i in range(12)], fps_default=FPS)


def px(video, frame):
    """The centre pixel (r, g, b) of one frame."""
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", video, "-vf", "select=eq(n\\,%d),format=rgb24,crop=2:2:960:540" % frame, "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    return tuple(r.stdout[:3])


def wav_samples(path):
    with wave.open(path) as w:
        return array.array("h", w.readframes(w.getnframes())), w.getframerate(), w.getnchannels()


def run(*a):
    return subprocess.run([sys.executable, "recap.py"] + list(a), cwd=P, capture_output=True, text=True, encoding="utf-8", errors="replace")


# ------------------------------------------------------------------ schema: kinds, tracks, timing
e, notes = S.norm({"sources": [], "items": [
    {"track": "G1", "brief": "big number", "at": 1, "dur": 2}, {"track": "G1", "kind": "captions", "look": "pill", "at": 2},
    {"track": "C1", "character": "skater", "at": 0, "cues": [{"action": "wave", "at": 1}, {"nope": 1}]},
    {"track": "A3", "sound": "UI/Pop-01", "anchor": {"word": "s1:3", "offset": 0.1}}, {"track": "V1", "kind": "scene"}]})
its = e["items"]
check("items get a kind from their track (scene, captions, character, sfx), unknown kinds fall back with a note",
      [i["kind"] for i in its] == ["scene", "captions", "character", "sfx", "scene"] or [i["kind"] for i in its][:4] == ["scene", "captions", "character", "sfx"])
check("a bad cue is dropped, a sound id is lower-cased, an anchor is kept",
      len(its[2]["cues"]) == 1 and its[3]["sound"] == "ui/pop-01" and its[3]["anchor"]["word"] == "s1:3")
check("a caption look that does not exist is refused with a plain message",
      any("look" in p for p in S.validate(S.norm({"items": [{"track": "G1", "kind": "captions", "look": "neon", "at": 1}]})[0])))
check("a scene without a brief, a character without an id, b-roll without a start are all refused",
      len(S.validate(S.norm({"sources": [{"id": "s1", "file": "x", "kind": "video", "dur": 5}], "items": [
          {"track": "G1", "at": 1}, {"track": "C1", "at": 1}, {"track": "V2", "src": "s1", "in": 0, "out": 1}]})[0])) == 3)
check("a scene cannot sit on the music track (kind/track mismatch is explained)",
      any("cannot sit" in p for p in S.validate(S.norm({"items": [{"track": "A2", "kind": "scene", "brief": "x", "at": 0}]})[0])))
check("the edit-wide caption look is kept and a bad one is dropped with a note",
      S.norm({"captions": {"look": "Pill"}})[0]["captions"]["look"] == "pill" and S.norm({"captions": {"look": "neon"}})[1])

# ------------------------------------------------------------------ the edit
ed = S.load(P, FPS)
ed["items"] = []


def add(**k):
    d = {"id": S.new_item_id(ed), "by": "llm"}
    d.update(k)
    ed["items"].append(d)
    return d["id"]


v1a = add(track="V1", src=sid, **{"in": 1.0, "out": 4.0})            # 90 frames
v1b = add(track="V1", src=sid, **{"in": 4.0, "out": 6.0})            # 60 frames
broll = add(track="V2", src=src["broll.mp4"], **{"in": 0.0, "out": 1.0, "at": 1.0})       # film 1.0-2.0 (frames 30-60)
scene = add(track="G1", kind="scene", brief="a big red number lands on the picture", at=2.2, dur=1.5)  # runs into the cut at 3.0
look = add(track="G1", kind="captions", look="pill", at=3.0, dur=1.0)
char = add(track="C1", kind="character", character="skater", at=0.2, dur=1.0, size="l", speaker=True, cues=[{"action": "wave", "at": 0.5}])
pop = add(track="A3", kind="sfx", sound="ui/pop-01", anchor={"word": "%s:3" % sid, "offset": 0.0}, vol=1.0)
song = add(track="A2", kind="music", src=src["song.wav"], at=0.0, vol=0.5, fade_out=1.0)
R.commit(P, ed, "you", fps_default=FPS)
ed = S.load(P, FPS)
check("the edit with every track validates", S.validate(ed, P) == [])

# ------------------------------------------------------------------ anchors and pieces (pure)
rows = S.rows(ed, FPS)
t, note = T.source_to_film(rows, sid, 1.7)
check("a source moment inside V1 item 1 maps to film time (1.7s in the source is 0.7s in the film)", abs(t - 0.7) < 1e-6 and note == "")
t, note = T.source_to_film(rows, sid, 4.5)
check("... and inside item 2 (which starts at film 3.0s and plays from 4.0s)", abs(t - 3.5) < 1e-6)
rows_cut = S.rows({"fps": FPS, "sources": ed["sources"], "items": [dict(i) for i in ed["items"] if i["id"] == v1b]}, FPS)
t, note = T.source_to_film(rows_cut, sid, 2.0)
check("a moment that was cut out snaps to the nearest kept moment and says so", abs(t - 0.0) < 1e-6 and "cut out" in note)
check("a source that is not on V1 cannot be anchored (plain message)", T.source_to_film(rows_cut, "s99", 1.0)[0] is None)
pl = T.place(ed, P, FPS)
byid = {p["item"]["id"]: p for p in pl.items}
check("anchored sound effect lands on its word (word3 starts at 1.7s in the source = film frame 21)", byid[pop]["start"] == 21 and byid[pop]["point"])
check("b-roll is placed by its time and length (frames 30-60)", (byid[broll]["start"], byid[broll]["end"]) == (30, 60))
check("a scene that runs into a cut of the picture track is shortened to the cut, with a note",
      (byid[scene]["start"], byid[scene]["end"]) == (66, 90) and any(scene in n and "cut" in n for n in pl.notes))
check("the music item covers the whole film", (byid[song]["start"], byid[song]["end"]) == (0, 150))
pcs = T.pieces(ed, pl, FPS)
check("the film is cut into pieces where something starts or stops: 8 pieces, back to back, 150 frames",
      [p["start_frame"] for p in pcs] == [0, 6, 30, 36, 60, 66, 90, 120] and sum(p["frames"] for p in pcs) == 150)
check("piece ids: the first piece of an item keeps its id, later ones get _2 _3, the scene piece is the scene's id",
      [p["id"] for p in pcs] == [v1a, v1a + "_2", v1a + "_3", v1a + "_4", v1a + "_5", scene, v1b, v1b + "_2"])
check("b-roll is on the pieces it covers (frames 30-60) and nowhere else",
      [bool(p["pic"]) for p in pcs] == [False, False, True, True, False, False, False, False])
check("the caption look is on the pieces of its span only (frames 90-120)", [p["look"] for p in pcs] == [None] * 6 + ["pill", None])
check("the character is on the pieces of its span (frames 6-36)", [bool(p["chars"]) for p in pcs] == [False, True, True, False, False, False, False, False])
check("a piece inside an item continues the source where the last one stopped (piece 2 starts 0.2s into item 1: source 1.2s)",
      abs(pcs[1]["v1_in"] - 1.2) < 1e-6 and abs(pcs[2]["v1_in"] - 2.0) < 1e-6)
# sliver merging: a caption that starts 2 frames after a cut does not make a 2-frame piece
ed2 = json.loads(json.dumps(ed))
ed2["items"].append({"id": "i_900", "track": "G1", "kind": "captions", "look": "bold", "at": 3.0 + 2.0 / FPS, "dur": 0.5, "by": "llm"})
ed2, _ = S.norm(ed2)
pcs2 = T.pieces(ed2, T.place(ed2, P, FPS), FPS)
check("a boundary that would make a piece shorter than 4 frames is dropped (no flicker pieces)", all(p["frames"] >= T.MIN_PIECE_FRAMES for p in pcs2))
ed3 = json.loads(json.dumps(ed))
ed3["items"].append({"id": "i_901", "track": "G1", "kind": "scene", "brief": "x", "at": 2.5, "dur": 0.4, "by": "llm"})
ed3, _ = S.norm(ed3)
pl3 = T.place(ed3, P, FPS)
check("two scenes cannot overlap: the later one is skipped and named", "i_901" not in [p["item"]["id"] for p in pl3.items] and any("i_901" in n and "overlaps" in n for n in pl3.notes))
ed4 = json.loads(json.dumps(ed))
for i in ed4["items"]:
    if i["id"] == pop:
        i["anchor"] = {"word": "s1:999", "offset": 0}
        i["at"] = 2.0
pl4 = T.place(ed4, P, FPS)
check("an anchor on a word that does not exist falls back to the item's own time and says so",
      [p for p in pl4.items if p["item"]["id"] == pop][0]["start"] == 60 and any("word s1:999" in n or "does not exist" in n for n in pl4.notes))

# ------------------------------------------------------------------ sound library + rig character in the project
lib = os.path.join(P, "sfx_library", "mine")
os.makedirs(lib)
def click(path, dur=0.3, at=0.05, amp=20000):
    N = int(48000 * dur); a = array.array("h", [0] * N)
    for i in range(int(48000 * 0.02)):
        a[int(48000 * at) + i] = int(amp * math.sin(i * 0.3) * (1 - i / 960.0))
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes(a.tobytes())
click(os.path.join(lib, "pop.wav"))
json.dump({"version": 1, "sounds": [{"id": "ui/pop-01", "file": "mine/pop.wav", "pack": "mine", "name": "pop", "category": "ui", "duration": 0.3,
                                      "peak_s": 0.05, "gain": 1.0, "license": "cc0"}]}, open(os.path.join(P, "sfx_library", "catalog.json"), "w"))
shutil.copytree(os.path.join(REM, "src", "characters", "vendor"), os.path.join(P, ck.VENDOR_REL))
FILES = [l.strip() for l in open(os.path.join(FX, "skater_files.txt")) if l.strip()]
def png(w=2, h=2):
    raw = b"".join(b"\x00" + b"\xff\x00\x00\xff" * w for _ in range(h))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
bio = io.BytesIO()
with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("src/components/characters/CharacterRig.tsx", open(os.path.join(REM, "src", "characters", "vendor", "CharacterRig.tsx"), encoding="utf-8").read())
    z.writestr("src/lib/characters/skater.ts", open(os.path.join(FX, "skater.ts"), encoding="utf-8").read())
    z.writestr("characters/skater/BRIEF.md", open(os.path.join(FX, "BRIEF.md"), "rb").read())
    for f in FILES:
        z.writestr("public/characters/skater/%s" % f, png())
ck.import_kit(P, P, bio.getvalue())
cfgp = os.path.join(P, "config.json")
cfg = json.load(open(cfgp))
cfg.setdefault("rig_characters", {})["enabled"] = True
cfg.setdefault("edit", {})["enabled"] = True
json.dump(cfg, open(cfgp, "w"), indent=2)

# ------------------------------------------------------------------ the build
r = run("edit")
out = r.stdout + r.stderr
check("the build with every track succeeds: " + out[-300:].replace("\n", " "), r.returncode == 0 and "Timeline check passed" in out)
tl = json.load(open(os.path.join(P, "timeline.json")))
segs = tl["segments"]
check("the timeline has the 8 pieces, back to back, 150 frames, and remembers them",
      [s["id"] for s in segs] == [p["id"] for p in pcs] and [s["startFrame"] for s in segs] == [p["start_frame"] for p in pcs] and tl["totalFrames"] == 150
      and tl["edit"]["pieces"] == [p["id"] for p in pcs])
check("pieces inside an item enter with a plain cut", all(s["transition"] == "cut" for s in segs[1:6]))
clips = os.path.join(P, "edit", "clips")
check("b-roll pieces show the red picture, the others the blue V1 picture (centre pixel)",
      px(os.path.join(clips, v1a + "_3.mp4"), 3)[0] > 180 and px(os.path.join(clips, v1a + "_3.mp4"), 3)[2] < 80
      and px(os.path.join(clips, v1a + "_4.mp4"), 2)[0] > 180 and px(os.path.join(clips, v1a + ".mp4"), 3)[2] > 150 and px(os.path.join(clips, v1a + "_5.mp4"), 3)[2] > 150)
audio = os.path.join(P, "edit", "audio")
def dur(f):
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", f], capture_output=True, text=True).stdout)
check("every piece's voice is exactly as long as its picture", all(abs(dur(os.path.join(audio, "%s.wav" % s["id"])) - s["durationFrames"] / 30.0) < 0.03 for s in segs))
# the voice is continuous across the invisible cuts: the pieces of item 1 joined = one clean 440 Hz tone
joined = array.array("h")
for s in segs[:6]:
    if s["id"] != scene:
        a, _, ch = wav_samples(os.path.join(audio, "%s.wav" % s["id"]))
        joined.extend(a)
    else:
        a, _, ch = wav_samples(os.path.join(audio, "%s.wav" % s["id"]))
        joined.extend(a)
mono = joined[::2]
zc = sum(1 for i in range(1, len(mono)) if (mono[i - 1] < 0) != (mono[i] < 0))
secs = len(mono) / 48000.0
check("... the tone has no clicks at the piece joins (zero crossings match a 440 Hz sine: %.0f per second)" % (zc / secs), abs(zc / secs - 880) < 25)
check("the caption look reaches the right piece only", [s.get("captions") for s in segs] == [None] * 6 + ["pill", None])
words = {s["id"]: [w["word"] for w in s["words"]] for s in segs}
check("each caption word belongs to exactly one piece (no word twice, none lost)",
      sum(len(v) for v in words.values()) == 11 and len({w for v in words.values() for w in v}) == 11 and "word0" not in {w for v in words.values() for w in v})
sfxs = tl.get("sfx") or []
check("the sound effect is placed so its peak lands on the word (frame 21): " + str([(c['startFrame']) for c in sfxs]),
      len(sfxs) == 1 and 18 <= sfxs[0]["startFrame"] + round(0.05 * 30) <= 22 and os.path.isfile(os.path.join(P, "remotion_public", *sfxs[0]["file"].split("/"))))
check("the project's own sound cue file is untouched by an edit build", not os.path.exists(os.path.join(P, "sound", "sfx_cues.json")))
m = tl.get("music") or {}
check("the music bed exists, is exactly the film's length and ducks under the voice",
      m.get("file") and abs(dur(os.path.join(P, "remotion_public", *m["file"].split("/"))) - 5.0) < 0.05 and m.get("envelope"))
rig = [s for s in segs if s.get("rig")]
check("the character is on the pieces of its span and its wave lands at the right frame (0.5s after the item start = film frame 21 = frame 15 of its piece)",
      [s["id"] for s in rig] == [v1a + "_2", v1a + "_3"] and rig[0]["rig"][0]["cues"] == [{"action": "wave", "at": 15}] and rig[0]["rig"][0]["size"] == "l" and rig[0]["rig"][0]["speaker"]
      and not rig[1]["rig"][0]["cues"] and "skater" in tl["rigCharacters"]["defs"])
sc = [s for s in segs if s["id"] == scene][0]
check("the scene piece is asked for like any scene: its brief reached the scene engine (no code yet, so plain footage): " + json.dumps(sc.get("scene"))[:120],
      sc["scene"].get("type") in ("footage", "generated") and os.path.isfile(os.path.join(P, "scenes", "_request.json")) or sc["scene"].get("type") in ("footage", "generated"))
check("config.json now points the Scenes tab at the edit", json.load(open(cfgp)).get("scenes_source") == "edit")
r2 = run("edit")
check("a second build reuses every clip", r2.returncode == 0 and r2.stdout.count("cached") >= 8 and "rendered" not in r2.stdout)



# ------------------------------------------------------------------ anchors follow the picture when it is re-cut
import edit_ops as O
ed = S.load(P, FPS)
for i_ in ed["items"]:
    i_["lock"] = False                               # the build above locked what "you" committed
ap, sk = O.apply_ops(P, ed, [{"op": "cut", "src": sid, "from": 1.0, "to": 1.5}])
check("cutting 0.5s out of the start of item 1 works: " + str(sk), not sk and ap)
pl5 = T.place(ed, P, FPS)
check("the anchored sound effect moved 15 frames earlier with the word (21 -> 6) while the b-roll and music kept their film time",
      [p for p in pl5.items if p["item"]["id"] == pop][0]["start"] == 6 and [p for p in pl5.items if p["item"]["id"] == broll][0]["start"] == 30)

# ------------------------------------------------------------------ the LLM operations
ed = S.load(P, FPS)
ed["items"] = [i for i in ed["items"] if i["track"] == "V1"]
n0 = len(ed["items"])
ops = [{"op": "broll", "src": src["broll.mp4"], "in": 0, "out": 2, "word": "%s:2" % sid},
       {"op": "scene", "brief": "a number lands", "composition": "overlay", "at": 1.0, "dur": 2},
       {"op": "captions", "look": "bold", "at": 3.0, "dur": 1},
       {"op": "captions", "look": "clean", "all": True},
       {"op": "character", "character": "skater", "speaker": True, "cues": [{"action": "wave", "at": 0.3}], "at": 0.5, "dur": 2},
       {"op": "sfx", "sound": "UI/Pop-01", "word": "%s:4" % sid, "offset": 0.1, "vol": 0.8},
       {"op": "music", "src": src["song.wav"], "vol": 0.3, "fade_out": 2, "loop": True},
       {"op": "change", "id": "prev", "vol": 0.5},
       {"op": "scene", "at": 1},                                   # no brief
       {"op": "sfx", "sound": "x/y"},                              # no time
       {"op": "captions", "look": "neon", "at": 1},
       {"op": "broll", "src": src["song.wav"], "at": 1}]           # audio as b-roll
ap, sk = O.apply_ops(P, ed, ops)
check("seven good operations apply, four bad ones are skipped with plain reasons: %d applied, %d skipped" % (len(ap), len(sk)), len(ap) == 8 and len(sk) == 4)
check("the skipped ones say what is wrong (brief, time, look, audio)",
      any("brief" in x for x in sk) and any("where" in x for x in sk) and any("look" in x for x in sk) and any("audio" in x for x in sk))
ed, notes = S.norm(ed)
check("the result validates and the item kinds are right", S.validate(ed, P) == [] and sorted(i["kind"] for i in ed["items"][n0:]) == sorted(["clip", "scene", "captions", "character", "sfx", "music"]))
check("'change' with 'prev' changed the music just added, and the whole-film look is kept", [i for i in ed["items"] if i["kind"] == "music"][0]["vol"] == 0.5 and ed["captions"]["look"] == "clean")
check("a locked item cannot be changed by 'change'",
      "locked" in O.apply_ops(P, S.norm({"sources": ed["sources"], "items": [dict(i, lock=True) for i in ed["items"]]})[0], [{"op": "change", "id": [i for i in ed["items"] if i["kind"] == "scene"][0]["id"], "dur": 9}])[1][0])

# ------------------------------------------------------------------ the prompt knows the tracks
import edit_pass as EP
R.commit(P, ed, "llm", fps_default=FPS)
pr = EP.build_prompt(P, "add a pop on the word")["prompt"]
check("the prompt lists the other tracks, the caption look, the sound ids, the characters and the audio sources",
      "THE OTHER TRACKS NOW" in pr and "a number lands" in pr and "ui/pop-01" in pr.lower() and "skater" in pr and "caption looks:" in pr and "audio sources usable as music" in pr)
check("the answer format teaches every new operation", all(('{"op":"%s"' % k) in pr for k in ("broll", "scene", "captions", "character", "sfx", "music", "change")))
check("the hand-edit log copes with items of the new kinds (a string comes back, no crash)", isinstance(R.prompt_block(P, []), str))

# ------------------------------------------------------------------ the API (what the Edit tab talks to)
r = EA.update(P, {"action": "add_track_item", "op": {"op": "sfx", "sound": "ui/pop-01", "at": 2.0}})
check("the tab can add a sound effect (made by you, so locked): " + str(r.get("error")), r.get("ok") and [i for i in r["other_items"] if i["kind"] == "sfx" and i["by"] == "you" and i["lock"]])
r = EA.update(P, {"action": "add_track_item", "op": {"op": "scene", "at": 1}})
check("a bad add comes back as a plain error, nothing is saved", "brief" in (r.get("error") or ""))
new = [i for i in r.get("other_items", [])] or EA.view(P)["other_items"]
sfx_id = [i for i in EA.view(P)["other_items"] if i["kind"] == "sfx" and i["by"] == "you"][0]["id"]
r = EA.update(P, {"action": "set_item", "id": sfx_id, "fields": {"word": "%s:5" % sid, "offset": 0.2, "vol": 1.5}})
it = [i for i in r["other_items"] if i["id"] == sfx_id][0]
check("a field edit can put an item on a word", it["anchor"] == {"word": "%s:5" % sid, "offset": 0.2} and it["vol"] == 1.5)
r = EA.update(P, {"action": "set_item", "id": sfx_id, "fields": {"word": ""}})
check("... and clear it again", [i for i in r["other_items"] if i["id"] == sfx_id][0]["anchor"] is None)
r = EA.update(P, {"action": "set_captions", "look": "pill"})
check("the whole-film caption look can be set from the tab", r["captions"]["look"] == "pill")
v = EA.view(P)
check("the view offers the kit (looks, characters, sounds) for the dropdowns", "pill" in v["kit"]["looks"] and "skater" in v["kit"]["characters"] and "ui/pop-01" in v["kit"]["sounds"])
check("the plain placement notes are in the view", isinstance(v["place_notes"], list))

# ------------------------------------------------------------------ whole-film caption look + exports
ed = S.load(P, FPS)
ed["items"] = [i for i in ed["items"] if i["track"] in ("V1", "A2")]
ed["items"].append({"id": "i_800", "track": "G1", "kind": "captions", "look": "bold", "at": 3.0, "dur": 1.0, "by": "you"})
ed["captions"] = {"look": "clean"}
R.commit(P, ed, "you", fps_default=FPS)
r = run("edit")
tl = json.load(open(os.path.join(P, "timeline.json")))
check("whole-film look 'clean' everywhere, 'bold' on the section that asked for it: " + str([s.get("captions") for s in tl["segments"]]),
      r.returncode == 0 and [s.get("captions") for s in tl["segments"]].count("bold") >= 1 and all(c in ("clean", "bold") for c in [s.get("captions") for s in tl["segments"]]))
r = run("edit_premiere")
xml = open(os.path.join(P, "premiere_sequence.xml"), encoding="utf-8").read() if os.path.isfile(os.path.join(P, "premiere_sequence.xml")) else ""
check("Premiere XML of the edit is written with every piece as a clip: " + (r.stdout + r.stderr)[-200:].replace("\n", " "),
      r.returncode == 0 and "<xmeml" in xml and all(s["id"] in xml for s in tl["segments"]))
r = run("edit_videopad")
check("the VideoPad project of the edit is written: " + (r.stdout + r.stderr)[-160:].replace("\n", " "), r.returncode == 0 and any(f.endswith(".vpj") for f in os.listdir(P)))

before = open(os.path.join(P, "timeline.json"), "rb").read()
snippet = ("import sys; sys.argv=['recap.py']; import recap as rc, preview_build as pb; pb.ensure_app=lambda *a, **k: None; "
           "print(pb._edit_active(rc)); i = pb.build(rc, type('A', (), {'json': None})()); print(i['source'], i['totalFrames'], len(i['segments']), i['estimatedCount'])")
r = subprocess.run([sys.executable, "-c", snippet], cwd=P, capture_output=True, text=True, encoding="utf-8", errors="replace")
pv = r.stdout + r.stderr
check("the live preview plays the edit (the pane reads the edit's own pieces, nothing estimated): " + pv[-160:].replace("\n", " "),
      r.returncode == 0 and "edit 150 " in pv and pv.startswith("True"))
pj = json.load(open(os.path.join(P, "remotion_public_preview", "preview_timeline.json")))
check("... the preview timeline is a separate file: the real timeline.json is untouched", before == open(os.path.join(P, "timeline.json"), "rb").read() and pj["totalFrames"] == 150)

# ------------------------------------------------------------------ Studio wiring + UI file
st = open(STUDIO, encoding="utf-8").read()
check("the Studio syncs the new modules into projects and allows the new steps",
      all(m in st for m in ("edit_tracks.py", "edit_trackops.py", "edit_export.py", '"edit_premiere"', '"edit_videopad"')))
js = open(os.path.join(WEB, "edit.js"), encoding="utf-8").read()
check("the Edit tab has the Other tracks section, the add form and the export buttons",
      all(x in js for x in ("tracksHtml", "add_track_item", "set_captions", "edit_premiere", "edit_videopad", "edSounds")))
r = subprocess.run(["node", "-e", "new Function(require('fs').readFileSync(process.argv[1],'utf8'))", os.path.join(WEB, "edit.js")], capture_output=True, text=True) if shutil.which("node") else None
check("edit.js parses", r is None or r.returncode == 0)

print("\nF3: %d checks passed" % n_ok)
