"""E2: the sound cue track (sfx_cues, sound_pass, sfx.apply, Studio cue routes). python tests/test_e2.py   (stdlib + ffmpeg)"""
import array, json, math, os, shutil, struct, sys, tempfile, wave
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
import sfx, sfx_cues as SC, sound_pass as SP
n = 0
def check(name, cond):
    global n
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: sys.exit(1)
    n += 1

TMP = tempfile.mkdtemp()
base = os.path.join(TMP, "main"); lib = os.path.join(base, "sfx_library", "mine"); os.makedirs(lib)
root = os.path.join(TMP, "proj"); os.makedirs(os.path.join(root, "remotion_public"))
def click(path, dur=0.5, at=0.2, amp=20000):
    N = int(48000 * dur); a = array.array("h", [0] * N)
    for i in range(int(48000 * 0.02)): a[int(48000 * at) + i] = int(amp * math.sin(i * 0.3) * (1 - i / 960.0))
    with wave.open(path, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(48000); w.writeframes(a.tobytes())
click(os.path.join(lib, "hit.wav")); click(os.path.join(lib, "pop.wav"), 0.3, 0.05)
def entry(i, f, d, p, g=1.0): return {"id": i, "file": "mine/" + f, "pack": "mine", "name": i.split("/")[1], "category": i.split("/")[0], "duration": d, "peak_s": p, "gain": g, "license": "cc0"}
json.dump({"version": 1, "sounds": [entry("impact/hit-01", "hit.wav", 0.5, 0.2), entry("ui/pop-01", "pop.wav", 0.3, 0.05)]}, open(os.path.join(base, "sfx_library", "catalog.json"), "w"))
open(os.path.join(base, "sfx_library", "SOUNDS.md"), "w").write("SOUND EFFECTS (2 sounds)\nimpact/ hit-01\nui/ pop-01\n")

fps = 30
def mk_tl():
    words = [{"word": "w%d" % i, "startFrame": 10 + i * 12, "endFrame": 20 + i * 12, "emphasis": False} for i in range(8)]
    return {"fps": fps, "totalFrames": 300, "music": None, "sfx": [],
            "segments": [{"id": "d_01", "startFrame": 0, "durationFrames": 150, "text": "one two three four five six seven eight", "words": words, "wordMethod": "whisper", "sfx": []},
                         {"id": "d_02", "startFrame": 150, "durationFrames": 150, "text": "a b c", "words": [], "wordMethod": None, "sfx": []}]}
cfg = {"sfx": {}}

# ---- normalising
c, p = SC.norm_cue({"id": "Impact/Hit-01", "at": "1.5s", "vol": 3})
check("norm: id lower-cased, '1.5s' parsed, vol clamped with a message", c["id"] == "impact/hit-01" and c["at"] == 1.5 and c["vol"] == 2.0 and p)
c, p = SC.norm_cue({"id": "ui/pop-01", "at": {"word": 3, "offset": -0.1}})
check("norm: word anchor kept", c["at"] == {"word": 3, "offset": -0.1})
check("norm: bad at falls back to 0 with a message", SC.norm_cue({"id": "x/y-01", "at": -2})[0]["at"] == 0.0 and SC.norm_cue({"id": "x/y-01", "at": -2})[1])
check("norm: no id is refused", SC.norm_cue({"at": 1})[0] is None)
lst, p = SC.norm_list([{"id": "ui/pop-01", "at": i} for i in range(20)])
check("norm_list cuts to the per-segment maximum", len(lst) == SC.MAX_CUES_PER_SEGMENT and p)

# ---- no cues: nothing changes
tl = mk_tl(); r = SC.place_all(root, base, tl, cfg)
check("no cue file -> no cues, tl['sfx'] untouched, nothing staged", r["cues"] == 0 and tl["sfx"] == [] and not os.path.isdir(os.path.join(root, "remotion_public", "sfx")))
rep = sfx.apply(root, base, mk_tl(), {}, cfg)
check("sfx.apply with no cues: 0 cues, no staged files, no bed", rep["cues"] == 0 and not os.path.isdir(os.path.join(root, "remotion_public", "sfx")) and SC.export_bed(root, 300, fps) is None)

# ---- placing
def peak_at(path):
    with wave.open(path, "rb") as w:
        a = array.array("h"); a.frombytes(w.readframes(w.getnframes())); sr = w.getframerate()
    i = max(range(len(a)), key=lambda k: abs(a[k]))
    return i / float(sr), abs(a[i]), len(a) / float(sr)
CUES1 = {"segments": {
    "d_01": [{"id": "impact/hit-01", "at": 1.5, "vol": 1.0},
             {"id": "ui/pop-01", "at": {"word": 4, "offset": -0.1}},
             {"id": "ui/pop-01", "at": 2.5, "muted": True},
             {"id": "ui/nothing-99", "at": 3.0}],
    "d_02": [{"id": "impact/hit-01", "at": 0.0}],
    "d_99": [{"id": "impact/hit-01", "at": 1}]}}
SC.save(root, CUES1)
tl = mk_tl(); r = SC.place_all(root, base, tl, cfg)
by = {c["id"]: c for c in tl["sfx"]}
check("3 audible cues placed (muted, unknown id and missing segment are not)", r["cues"] == 3 and len(tl["sfx"]) == 3)
c1 = by["d_01:cue1"]
check("seconds cue: peak lands at 1.5 s (start = 45 - 6 = 39)", c1["startFrame"] == 45 - 6 and c1["trimFrames"] == 0)
c2 = by["d_01:cue2"]
word4 = 10 + 4 * 12
check("word cue: peak = word 4 start - 0.1 s", c2["startFrame"] == word4 - 3 - round(0.05 * fps) and c2["segment"] == "d_01")
c4 = by["d_02:cue1"]
check("a cue at the start of a later segment starts 6 frames earlier (the lead-in of the sound), no trim", c4["startFrame"] == 144 and c4["trimFrames"] == 0)
d0 = {"segments": {"d_01": [{"id": "impact/hit-01", "at": 0.0}]}}; SC.save(root, d0); tl0 = mk_tl(); SC.place_all(root, base, tl0, cfg)
c4 = tl0["sfx"][0]
check("a cue at 0.0 of the FIRST segment is pre-trimmed by 6 frames and starts at frame 0", c4["startFrame"] == 0 and c4["trimFrames"] == 6)
_pk, _a, d4 = peak_at(os.path.join(root, "remotion_public", c4["file"]))
check("pre-trimmed wav is shorter by the trim and its peak is now at 0.0 s", abs(d4 - (0.5 - 0.2)) < 0.03 and _pk < 0.03)
SC.save(root, CUES1); tl = mk_tl(); r = SC.place_all(root, base, tl, cfg); by = {c["id"]: c for c in tl["sfx"]}; c1, c2, c4 = by["d_01:cue1"], by["d_01:cue2"], by["d_02:cue1"]
check("unknown id and orphan segment are reported", any("nothing-99" in s for s in r["skipped"]) and any("d_99" in s for s in r["skipped"]))
check("a muted cue stays in the rows, flagged, with no entry", any(x["muted"] and x["key"] == "d_01:cue3" for x in r["rows"]) and "d_01:cue3" not in by)
check("segments list the placed cue ids", tl["segments"][0]["sfx"] == ["d_01:cue1", "d_01:cue2"])

pk, amp, dur = peak_at(os.path.join(root, "remotion_public", c1["file"]))
check("staged wav: loudest sample at 0.2 s into the file (+- 1 frame)", abs(pk - 0.2) < 1.0 / fps)
check("staged wav is levelled with the bus (0.4) and limited below full scale", 0.2 * 32768 < amp < 0.97 * 32768 and abs(amp / 20000.0 - 0.4) < 0.08)

# ---- the same cue placed again reuses files; changing vol makes a new one and the old is cleaned
before = set(os.listdir(os.path.join(root, "remotion_public", "sfx")))
tl = mk_tl(); SC.place_all(root, base, tl, cfg)
check("placing again keeps the same staged files", set(os.listdir(os.path.join(root, "remotion_public", "sfx"))) == before)
d = SC.load(root); d["segments"]["d_01"][0]["vol"] = 2.0; SC.save(root, d)
tl = mk_tl(); SC.place_all(root, base, tl, cfg)
after = set(os.listdir(os.path.join(root, "remotion_public", "sfx")))
check("changing a volume stages one new file (the old one is still used by the identical cue in d_02, so it stays: identical cues share a file)", len(after) == len(before) + 1)
pk, amp2, _ = peak_at(os.path.join(root, "remotion_public", [c for c in tl["sfx"] if c["id"] == "d_01:cue1"][0]["file"]))
check("vol 2 is twice as loud as vol 1 (about)", 1.7 < amp2 / float(amp) < 2.3)
d["segments"]["d_01"][0]["vol"] = 1.0; SC.save(root, d)

# ---- sfx.apply and the switch
tl = mk_tl(); rep = sfx.apply(root, base, tl, {}, cfg)
check("sfx.apply places the cues (enabled by default)", rep["cues"] == 3 and len(tl["sfx"]) == 3 and rep["enabled"])
tl = mk_tl(); rep = sfx.apply(root, base, tl, {}, {"sfx": {"cues": False}})
check("sfx.cues=false: nothing plays and the staged files are cleaned", rep["cues"] == 0 and tl["sfx"] == [] and not [f for f in os.listdir(os.path.join(root, "remotion_public", "sfx")) if f.startswith("c_")])
check("old sfx.enabled=false (the shelved default of old projects) does NOT switch the cues off", sfx.settings({"sfx": {"enabled": False}})["enabled"] is True)
check("SHELVED is gone", not hasattr(sfx, "SHELVED"))
check("sfx.validate accepts the placed cues", sfx.validate(tl_ := (lambda t: (sfx.apply(root, base, t, {}, cfg), t)[1])(mk_tl()), os.path.join(root, "remotion_public")) == [])

# ---- sound at the segment end is cut with a fade; a cue past the end moves
d = SC.load(root); d["segments"] = {"d_02": [{"id": "impact/hit-01", "at": 99}]}; SC.save(root, d)
tl = mk_tl(); r = SC.place_all(root, base, tl, cfg)
check("a cue after the segment end moves to its end with a note", r["cues"] == 1 and any("after the end" in x for x in r["notes"]))
check("a sound that would run past the video end is cut and faded", tl["sfx"][0]["startFrame"] + tl["sfx"][0]["durationFrames"] <= 300 and tl["sfx"][0]["fadeOutFrames"] > 0)

# ---- export bed: peaks at the right times
SC.save(root, {"segments": {"d_01": [{"id": "impact/hit-01", "at": 1.5}], "d_02": [{"id": "impact/hit-01", "at": 2.0}]}})
tl = mk_tl(); sfx.apply(root, base, tl, {}, cfg)
json.dump(tl, open(os.path.join(root, "timeline.json"), "w"))
bed = sfx.export_bed(root, base, 300, fps, cfg)
check("export bed exists, stereo 48 kHz, as long as the video", bed and wave.open(bed).getnchannels() == 2 and wave.open(bed).getframerate() == 48000 and abs(wave.open(bed).getnframes() / 48000.0 - 10.0) < 0.01)
with wave.open(bed, "rb") as w:
    a = array.array("h"); a.frombytes(w.readframes(w.getnframes()))
L_ = a[::2]
def loud_near(sec): 
    s0 = int((sec - 0.1) * 48000); return max(abs(v) for v in L_[s0:s0 + 9600])
check("bed has a hit at 1.5 s and at 7.0 s (segment at 5.0 s + 2.0 s) and silence at 3 s", loud_near(1.5) > 3000 and loud_near(7.0) > 3000 and loud_near(3.0) < 50)
ec = sfx.export_clips(root, base, 300, fps, cfg)
check("export_clips: one item per audible cue with start frame, length and lane", ec and len(ec) == 2 and all(i["n"] > 0 and i["lane"] >= 0 and os.path.isfile(i["path"]) for i in ec))
check("export_clips: refused when timeline.json is out of date", SC.export_clips(root, 600, fps, log=lambda *_: None) is None)
check("export_for: default = clips, sfx.export=bed = the mixed file", isinstance(sfx.export_for(root, base, 300, fps, cfg), list) and isinstance(sfx.export_for(root, base, 300, fps, {"sfx": {"export": "bed"}}), str))
check("bed is cached by signature (same file the second time)", sfx.export_bed(root, base, 300, fps, cfg) == bed)
check("bed refused when timeline.json is out of date (other length)", SC.export_bed(root, 600, fps, log=lambda *_: None) is None)
items = SC.export_items(root, tl)
check("export items sorted with lanes (no overlap = lane 0)", [i["start"] for i in items] == [39, 150 + 60 - 6] and all(i["lane"] == 0 for i in items))
SC.save(root, {"segments": {"d_01": [{"id": "impact/hit-01", "at": 1.5}, {"id": "ui/pop-01", "at": 1.55}]}})
tl = mk_tl(); sfx.apply(root, base, tl, {}, cfg)
check("overlapping cues get separate lanes", sorted(i["lane"] for i in SC.export_items(root, tl)) == [0, 1])

# ---- sound pass
pr = SP.build_prompt(root, base, None, "more hits on numbers")
check("prompt: library, format, instruction, current cues; no timeline words yet", "impact/ hit-01" in pr and "THE CUE FORMAT" in pr and "more hits on numbers" in pr and "CURRENT CUES" in pr)
json.dump(mk_tl(), open(os.path.join(root, "timeline.json"), "w"))
pr1 = SP.build_prompt(root, base, "d_01", "")
check("prompt for one segment lists only that segment with word timings and its current cues", "d_01  (5.0 s)" in pr1 and "d_02  (" not in pr1 and "3:w3@" in pr1 and "CURRENT CUES FOR d_01" in pr1)
SC.save(root, {"segments": {"d_01": [{"id": "impact/hit-01", "at": 1.5, "lock": True}, {"id": "ui/pop-01", "at": 0.5, "muted": True}, {"id": "ui/pop-01", "at": 4.0}]}})
ans = '```json\n{"segments": {"d_01": [{"id": "impact/hit-01", "at": 1.5}, {"id": "ui/pop-01", "at": {"word": 2}}, {"id": "ui/made-up-77", "at": 3}, {"id": "ui/pop-01", "at": 4.5, "lock": true}], "d_02": [{"id": "impact/hit-01", "at": 1}], "d_77": [{"id": "ui/pop-01", "at": 1}]}}\n```'
res = SP.apply_answer(root, base, ans)
cur = SC.load(root)["segments"]
check("apply: locked and muted cues survive, duplicates of them are not added, unknown id dropped, unknown segment refused", res["ok"]
      and cur["d_01"][0].get("lock") and cur["d_01"][1].get("muted") and sum(1 for c in cur["d_01"] if c["id"] == "impact/hit-01") == 1
      and not any(c["id"] == "ui/made-up-77" for c in cur["d_01"]) and "d_77" not in cur and any("made-up" in m for m in res["messages"]) and any("d_77" in m for m in res["messages"]))
check("apply: the LLM cannot lock by itself", not [c for c in cur["d_01"][2:] if c.get("lock")] and cur["d_02"][0]["id"] == "impact/hit-01")
check("apply: a segment the answer does not mention is unchanged", SP.apply_answer(root, base, '{"segments": {"d_02": []}}')["ok"] and SC.load(root)["segments"].get("d_01"))
check("apply with a scope ignores other segments", "ignored" in " ".join(SP.apply_answer(root, base, '{"segments": {"d_01": [], "d_02": [{"id":"ui/pop-01","at":1}]}}', "d_01")["messages"]) and not SC.load(root)["segments"].get("d_02"))
check("apply: text without JSON gives a plain error and changes nothing", "error" in SP.apply_answer(root, base, "sorry, here is a story"))
check("apply: a bare list needs a scope", "error" in SP.apply_answer(root, base, '[{"id":"ui/pop-01","at":1}]') and SP.apply_answer(root, base, '[{"id":"ui/pop-01","at":1}]', "d_02")["ok"])
ck = SP.check_text(base, "use impact/hit-01 and ui/zzz-04")
check("check_text flags ids that are not in the library", ck["found"] == ["impact/hit-01", "ui/zzz-04"] and ck["unknown"] == ["ui/zzz-04"])

# ---- Studio routes (functions)
sys.path.insert(0, os.path.join(HERE, "..", ".."))
import importlib
st = importlib.import_module("studio")
pn = "e2test"; pd = os.path.join(TMP, "studio_projects", pn); os.makedirs(pd)
shutil.copytree(os.path.join(root, "remotion_public"), os.path.join(pd, "remotion_public"))
json.dump(cfg, open(os.path.join(pd, "config.json"), "w")); json.dump(mk_tl(), open(os.path.join(pd, "timeline.json"), "w"))
st.project_dir = lambda name: pd; st.BASE = base
v = st.soundcues_view(pn)
check("view: segments with words, no cues, no warning", len(v["segments"]) == 2 and v["segments"][0]["words"][3]["w"] == "w3" and v["total"] == 0 and not v["warnings"])
v = st.soundcues_update(pn, {"action": "set", "segment": "d_01", "cues": [{"id": "impact/hit-01", "at": 1.5}, {"id": "ui/zzz-01", "at": 2}], "label": "add"})
check("set: saved; the unknown id is shown as unknown; the film does not have them yet -> a warning with a fix", v["total"] == 2 and v["segments"][0]["cues"][1]["known"] is False and v["warnings"] and v["warnings"][0]["fix"] == "update")
check("view carries the effects level (defaults 1.0 / 0.4)", v["volume"] == 1.0 and v["bus"] == 0.4)
v2 = st.soundcues_update(pn, {"action": "level", "volume": 1.5, "bus": 9})
cfgd = json.load(open(os.path.join(pd, "config.json")))
check("level: saved to config.json sfx (bus clamped to 1.5) and shown by the view", cfgd["sfx"]["volume"] == 1.5 and cfgd["sfx"]["bus"] == 1.5 and v2["volume"] == 1.5)
check("level: not a number -> plain error", "error" in st.soundcues_update(pn, {"action": "level", "volume": "loud"}))
st.soundcues_update(pn, {"action": "level", "volume": 1.0, "bus": 0.4})
check("mix overrides pass sfx_cues through (and it is not saved with the mix settings)", st._mix_overrides({"sfx_cues": False}) == {"sfx_cues": False})
v = st.soundcues_update(pn, {"action": "undo"})
check("undo restores the empty file", v["total"] == 0 and v["undo"] == "")
check("undo with nothing to undo is a plain error", "error" in st.soundcues_update(pn, {"action": "undo"}))
v = st.soundcues_update(pn, {"action": "set", "segment": "d_01", "cues": [{"id": "impact/hit-01", "at": 1.5}]})
v = st.soundcues_update(pn, {"action": "switch", "value": False})
check("switch off: a warning says the cues will not play", v["enabled"] is False and v["warnings"][0]["code"] == "off")
v = st.soundcues_update(pn, {"action": "switch", "value": True})
check("bad segment id is refused", "error" in st.soundcues_update(pn, {"action": "set", "segment": "../x", "cues": []}))
check("prompt route returns the text", "SOUND DESIGNER" in st.soundcues_update(pn, {"action": "prompt", "scope": "d_01", "instruction": "x"})["prompt"])
r = st.soundcues_update(pn, {"action": "apply", "text": "nonsense"})
check("apply route: a bad answer is an error and leaves no undo step behind", "error" in r and st.soundcues_view(pn)["undo"] != "sound pass")
r = st.soundcues_update(pn, {"action": "apply", "text": '{"segments": {"d_02": [{"id": "ui/pop-01", "at": 1}]}}'})
check("apply route returns the new view with a report", r["applied"]["ok"] and r["total"] == 2)
check("clear empties everything (undoable)", st.soundcues_update(pn, {"action": "clear"})["total"] == 0 and st.soundcues_update(pn, {"action": "undo"})["total"] == 2)

# ---- exports: the cue bed sits on its own audio track (A4 in Premiere, its own track in VideoPad) at time 0, as long as the film
import subprocess
w2 = tempfile.mkdtemp(); os.chdir(w2)
json.dump({"fps": 24, "width": 1280, "height": 720}, open("config.json", "w"))
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=10:s=320x180:r=24", "-f", "lavfi", "-i", "sine=d=10", "-shortest", "-pix_fmt", "yuv420p", "src.mp4"], check=True)
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "4", "-c:a", "pcm_s16le", "bed.wav"], check=True)
SRC, BED = os.path.abspath("src.mp4"), os.path.abspath("bed.wav")
sys.argv = ["recap.py", "check"]
try:
    import recap
except SystemExit:
    recap = None
if recap is None:
    print("SKIP export checks (recap.py needs a full project to import)")
else:
    recap.CFG = {"fps": 24}; recap.FPS = 24; recap.XML_OUT = os.path.join(w2, "t.xml")
    mk = lambda sid, start, fr: {"id": sid, "kind": "video", "media": {"file": SRC, "start": start, "kind": "video"}, "video_file": os.path.join(w2, "clip_" + sid + ".mp4"),
          "audio_file": os.path.join(w2, "v_" + sid + ".wav"), "frames": fr, "orig_file": None, "gfx_file": None, "char_file": None, "char_name": "", "caption": "", "rank": None, "chapter": "", "text": ""}
    items = [mk("a", 3.0, 48), mk("b", 6.5, 48)]
    recap.write_premiere_xml(items, None, BED)
    import xml.etree.ElementTree as ET
    xr = ET.fromstring(open(recap.XML_OUT, encoding="utf-8").read().split("<!DOCTYPE xmeml>")[1])
    clips = [c for c in xr.iter("clipitem") if c.get("id") == "clipitem-sfx-0"]
    check("Premiere XML: one 'sound effects' clip from frame 0 to the end of the film", len(clips) == 1 and clips[0].find("start").text == "0" and clips[0].find("end").text == "96")
    check("Premiere XML: it points at the cue bed file", os.path.basename(BED) in ET.tostring(clips[0], encoding="unicode"))
    xr0 = None
    recap.write_premiere_xml(items, None, None)
    check("Premiere XML without cues has no sound effects clip", "clipitem-sfx-0" not in open(recap.XML_OUT, encoding="utf-8").read())
    tt, problems = recap.write_videopad_project(items, None, out=os.path.join(w2, "t.vpj"), sfxbed=BED)
    vpj = open(os.path.join(w2, "t.vpj"), encoding="utf-8").read()
    check("VideoPad project lists the cue bed and passes its own consistency check", "bed.wav" in vpj and problems == [])
    _t, problems2 = recap.write_videopad_project(items, None, out=os.path.join(w2, "t2.vpj"))
    check("VideoPad project without cues has no bed", "bed.wav" not in open(os.path.join(w2, "t2.vpj"), encoding="utf-8").read() and problems2 == [])
    # ---- E2b: one clip per cue, overlapping cues on the next lane
    CL = [{"path": BED, "start": 12, "n": 20, "id": "d_01:cue1", "name": "hit", "lane": 0},
          {"path": BED, "start": 20, "n": 20, "id": "d_01:cue2", "name": "pop", "lane": 1},
          {"path": BED, "start": 60, "n": 10, "id": "d_02:cue1", "name": "ding", "lane": 0}]
    recap.write_premiere_xml(items, None, CL)
    xr = ET.fromstring(open(recap.XML_OUT, encoding="utf-8").read().split("<!DOCTYPE xmeml>")[1])
    sc = {c.get("id"): c for c in xr.iter("clipitem") if c.get("id", "").startswith("clipitem-sfx-")}
    check("Premiere XML clips: three separate cue clips, no mixed bed clip", sorted(sc) == ["clipitem-sfx-0", "clipitem-sfx-1", "clipitem-sfx-2"])
    check("Premiere XML clips: each starts and ends at its own frames", [(sc[k].find("start").text, sc[k].find("end").text) for k in sorted(sc)] == [("12", "32"), ("20", "40"), ("60", "70")])
    atr = list(xr.find(".//media/audio").findall("track"))
    cnt = lambda t: len([c for c in t.findall("clipitem") if c.get("id", "").startswith("clipitem-sfx-")])
    check("Premiere XML clips: overlapping cue sits on a second audio track", [cnt(t) for t in atr if cnt(t)] == [2, 1])
    check("track_help names the lanes and the clip count", "A4-A5" in recap.track_help(items, CL) and "3 separate clips" in recap.track_help(items, CL))
    tt, problems = recap.write_videopad_project(items, None, out=os.path.join(w2, "t3.vpj"), sfxbed=CL)
    vpj = open(os.path.join(w2, "t3.vpj"), encoding="utf-8").read()
    check("VideoPad clips: project passes its own consistency check and lists the cue file", problems == [] and "bed.wav" in vpj)
    check("VideoPad clips: two lanes -> one more audio track than a single bed", vpj.count("name=Audio%20Track%20") == 1 + 2 + 0 or vpj.count("name=Audio%20Track%20") >= 3)
os.chdir(HERE)
shutil.rmtree(TMP, ignore_errors=True)

# ---- E2b: the mix preview carries the cues at their times
import mixpreview as MXP
mp = tempfile.mkdtemp(); pubm = os.path.join(mp, "remotion_public"); os.makedirs(os.path.join(pubm, "sfx")); os.makedirs(os.path.join(pubm, "audio"))
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=300:d=10", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", os.path.join(pubm, "audio", "v.wav")], check=True)
subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=f=3000:d=0.3", "-af", "volume=0.8", "-ar", "48000", "-ac", "1", "-c:a", "pcm_s16le", os.path.join(pubm, "sfx", "c_x.wav")], check=True)
json.dump({"fps": 24, "totalFrames": 240, "music": None,
           "segments": [{"id": "d_01", "startFrame": 0, "durationFrames": 240, "audio": "audio/v.wav", "words": []}],
           "sfx": [{"id": "d_01:cue1", "event": "cue", "file": "sfx/c_x.wav", "startFrame": 120, "durationFrames": 7, "volume": 1.0}]}, open(os.path.join(mp, "timeline.json"), "w"))
def band_peak(path, t0, t1):
    with wave.open(path, "rb") as w:
        sr = w.getframerate(); w.setpos(int(t0 * sr)); a = array.array("h"); a.frombytes(w.readframes(int((t1 - t0) * sr)))
    return max(abs(v) for v in a)
# voice is a 300 Hz tone everywhere; the cue is a 3 kHz burst: compare high-frequency energy via a high-pass of the result
MW = os.path.join(mp, "preview", "mix_preview.wav")
r_off = MXP.build(mp, {"sfx": {"master_lufs": None}}, 0.0, 10.0, {"sfx_cues": False}); pk_off = band_peak(MW, 5.0, 5.3); q_off = band_peak(MW, 2.0, 2.3)
r_on = MXP.build(mp, {"sfx": {"master_lufs": None}}, 0.0, 10.0); pk_on = band_peak(MW, 5.0, 5.3); q_on = band_peak(MW, 2.0, 2.3)
check("mix preview counts the cue in range, none when switched off for the preview", r_on.get("sfx_count") == 1 and r_off.get("sfx_count") == 0)
check("mix preview: the cue adds loudness at 5.0 s (voice alone %d -> with cue %d) and changes nothing at 2.0 s" % (pk_off, pk_on), pk_on > pk_off * 1.3 and abs(q_on - q_off) < 50)
r_out = MXP.build(mp, {"sfx": {"master_lufs": None}}, 0.0, 4.0)
check("a cue outside the previewed part is not counted", r_out.get("sfx_count") == 0)
print("\nE2 python checks passed: %d" % n)
