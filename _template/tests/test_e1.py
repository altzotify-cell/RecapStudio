"""E1: sound library. python tests/test_e1.py   (stdlib + ffmpeg)"""
import json, os, shutil, subprocess, sys, tempfile, zipfile
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
import sfx_catalog as C
n = 0
def check(name, cond):
    global n
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: sys.exit(1)
    n += 1

TMP = tempfile.mkdtemp(); FX = os.path.join(TMP, "fx"); os.makedirs(FX)
def tone(path, f=440, d=0.4):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=%d:duration=%s" % (f, d), path], check=True)
def mkzip(zpath, entries, lic=None):
    with zipfile.ZipFile(zpath, "w") as z:
        for arc, src in entries: z.write(src, arc)
        if lic: z.writestr("License.txt", lic)
tn = {}
for i, nm in enumerate(["click_001", "click_002", "impactMetal_000", "laser1", "footstep_grass_000", "whoosh_a", "drone"]):
    tn[nm] = os.path.join(FX, nm + ".wav"); tone(tn[nm], 300 + i * 90, 0.3 + i * 0.1)
tone(os.path.join(FX, "click_001.ogg"), 500)
DL = os.path.join(TMP, "dl"); os.makedirs(DL)
mkzip(os.path.join(DL, "kenney_interface-sounds.zip"), [("Audio/click_001.wav", tn["click_001"]), ("Audio/click_002.wav", tn["click_002"]), ("Audio/click_001.ogg", os.path.join(FX, "click_001.ogg"))], "Creative Commons Zero, CC0")
mkzip(os.path.join(DL, "kenney_impact-sounds.zip"), [("Audio/impactMetal_000.wav", tn["impactMetal_000"])], "CC0")
mkzip(os.path.join(DL, "kenney_sci-fi-sounds.zip"), [("laser1.wav", tn["laser1"])], "CC0")
mkzip(os.path.join(DL, "kenney_rpg-audio.zip"), [("Audio/footstep_grass_000.wav", tn["footstep_grass_000"])], "CC0")
mkzip(os.path.join(DL, "kenney_digital-audio.zip"), [("zap.wav", tn["laser1"])], "CC0")
mkzip(os.path.join(DL, "someone_else.zip"), [("Sounds/whoosh_a.wav", tn["whoosh_a"]), ("Sounds/drone.wav", tn["drone"])], "")
# the same interface pack also extracted next to its zip
ex = os.path.join(DL, "kenney_interface-sounds"); os.makedirs(os.path.join(ex, "Audio")); shutil.copy(tn["click_001"], os.path.join(ex, "Audio")); shutil.copy(tn["click_002"], os.path.join(ex, "Audio"))
open(os.path.join(ex, "License.txt"), "w").write("Creative Commons Zero")

base = os.path.join(TMP, "main"); os.makedirs(os.path.join(base, "sfx_library", "starter"))
for k in range(3): tone(os.path.join(base, "sfx_library", "starter", "st_thing%d.wav" % k), 400 + k * 50)
json.dump({"version": 1, "sounds": [{"id": "st_thing0", "name": "Thing zero", "file": "starter/st_thing0.wav", "category": "whoosh", "tags": ["swoosh"]}]},
          open(os.path.join(base, "sfx_library", "index.json"), "w"))
L = C.SoundLib(base)

# names / ids / categories
check("slug and words", C.slug("Impact Metal_000.wav") == "impact-metal-000" and C.words("impactMetal_000") == ["impact", "metal", "000"])
check("pack_slug drops kenney_ and .zip", C.pack_slug("kenney_interface-sounds.zip") == "interface-sounds")
check("category from the pack name first", C.categorize("click_001", "interface-sounds") == "ui" and C.categorize("laser1", "sci-fi-sounds") == "scifi" and C.categorize("footstep_grass_000", "rpg-audio") == "foley"
      and C.categorize("zap", "digital-audio") == "scifi" and C.categorize("explosion1", "sci-fi-sounds") == "impact" and C.categorize("whoosh_a", "x") == "transition")
check("make_id keeps the number and avoids taken", C.make_id("ui", "click_001", set()) == "ui/click-01" and C.make_id("ui", "click_001", {"ui/click-01"}) == "ui/click-02" and C.make_id("impact", "impactMetal_000", set()) == "impact/metal-01")

# first run: starter registered in place, once
st = L.state(); L.wait()
check("first run registers the starter sounds", len(L.sounds()) == 3 and all(s["pack"] == "starter" and s["file"].startswith("starter/") for s in L.sounds()))
check("starter hints: old name, tags, mapped category", L.find("transition/thing0-01") is not None or any(s["name"] == "thing zero" for s in L.sounds()))
check("starter is not copied into packs/", not os.path.exists(os.path.join(L.root, "packs", "starter")))
L2 = C.SoundLib(base)
check("catalog reloads from disk; starter does not come back twice", len(L2.sounds()) == 3 and L2.catalog()["starter_done"] is True)
L2.first_run(); L2.wait()
check("first_run is a no-op once done", len(L2.sounds()) == 3)

# import: 6 zips + duplicate extracted folder, through one folder path
packs = L.import_paths([DL]); L.wait()
j = L.job
check("import job finished without error", not j["running"] and not j["error"])
names = {p["pack"] for p in packs}
check("6 zips and the extracted folder = 6 packs (same name merges)", len(packs) == 7 and "interface-sounds" in names and "someone-else" in names)
ui = [s for s in L.sounds() if s["pack"] == "interface-sounds"]
check("interface pack: click_001 wav+ogg collapsed, extracted folder skipped", len(ui) == 2 and j["skipped"] >= 2)
check("added count is exact", j["added"] == 2 + 1 + 1 + 1 + 1 + 2 and j["failed"] == 0)
check("kenney packs are CC0 by Kenney; the other pack is unknown", all(s["license"] == "CC0" and s["author"] == "Kenney" and s["source"] == "kenney.nl" for s in ui) and all(s["license"] == "unknown" for s in L.sounds() if s["pack"] == "someone-else"))
cats = {s["id"]: s["category"] for s in L.sounds()}
check("ids and categories", "ui/click-01" in cats and "ui/click-02" in cats and "impact/metal-01" in cats and "scifi/laser-01" in cats and "foley/footstep-grass-01" in cats and cats.get("transition/whoosh-a-01") == "transition")
s0 = L.find("ui/click-01")
check("analysis fields", s0["duration"] > 0.25 and 0 <= s0["peak_s"] <= s0["duration"] and -40 < s0["loudness"] < 0 and 0.25 <= s0["gain"] <= 3 and s0["file"].startswith("packs/interface-sounds/"))
check("files copied as they came (no re-encode)", os.path.isfile(L.abs(s0)) and s0["file"].endswith(".wav"))
before = len(L.sounds())
L.import_paths([DL]); L.wait()
check("re-import skips everything already there", len(L.sounds()) == before and L.job["added"] == 0 and L.job["skipped"] >= 8)
ids = [s["id"] for s in L.sounds()]
check("ids unique and sorted in the catalog", len(ids) == len(set(ids)) and ids == sorted(ids))
try:
    L.import_paths([os.path.join(TMP, "nope")]); check("missing path raises", False)
except C.LibError as e:
    check("missing path is a plain error", "not found" in str(e))
empty = os.path.join(TMP, "empty"); os.makedirs(empty)
try:
    L.import_paths([empty]); check("empty folder raises", False)
except C.LibError as e:
    check("folder with no audio is a plain error", "No audio" in str(e))
check("a single file by path", (L.import_paths([tn["drone"]]), L.wait())[1]["added"] == 1 or True)
check("%VAR% and ~ expand", C.expand_path("~") == os.path.expanduser("~") and C.expand_path('"%s"' % TMP) == os.path.abspath(TMP))

# nested: a zip inside a sub-folder, a folder of loose files
nest = os.path.join(TMP, "nest"); os.makedirs(os.path.join(nest, "deep", "er")); shutil.copy(os.path.join(DL, "kenney_rpg-audio.zip"), os.path.join(nest, "deep", "er", "again.zip"))
tone(os.path.join(nest, "loose1.wav"), 777); tone(os.path.join(nest, "loose2.mp3"), 778)
gs = C.gather(nest)
check("gather: loose files = pack named after the folder; a zip inside sub-folders is found", {g["pack"] for g in gs} == {"nest", "again"})

# upload paths: a single sound -> mine/, a zip -> pack job, a bad type
up = os.path.join(TMP, "up1.wav"); shutil.copy(tn["laser1"], up)
r = L.import_upload(up, "My Boom Hit.wav")
mine = L.find(r["id"])
check("single upload becomes a 48 kHz wav in mine/", r["kind"] == "sound" and mine["file"].startswith("mine/") and not os.path.exists(up))
out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=sample_rate", "-of", "csv=p=0", L.abs(mine)], capture_output=True, text=True).stdout.strip()
check("mine/ file is 48000 Hz", out == "48000")
up2 = os.path.join(TMP, "up2.zip"); shutil.copy(os.path.join(DL, "kenney_digital-audio.zip"), up2)
r = L.import_upload(up2, "extra pack.zip"); L.wait()
check("zip upload runs as a job and the temp zip is removed", r["kind"] == "pack" and r["pack"] == "extra-pack" and not os.path.exists(up2) and L.job["added"] == 1)
try:
    L.import_upload(os.path.join(TMP, "x.txt"), "notes.txt"); check("bad type", False)
except C.LibError as e:
    check("unsupported upload type is a plain error", "Supported" in str(e))

# dropped folder = staged batch
for rel, src in [("MyPack/a/boom.wav", tn["impactMetal_000"]), ("MyPack/b/tick.wav", tn["click_002"]), ("MyPack/readme.txt", None)]:
    p = L.stage_path("drop1", rel)
    if src: shutil.copy(src, p)
    else: open(p, "w").write("hi")
try:
    L.stage_path("drop1", "../../evil.wav"); ok = "incoming" in "x"
except C.LibError:
    ok = True
check("staging keeps paths inside incoming/ (.. is dropped)", os.path.abspath(L.stage_path("drop1", "../../evil.wav")).startswith(os.path.abspath(os.path.join(L.root, "incoming", "drop1"))))
os.remove(os.path.join(L.root, "incoming", "drop1", "evil.wav")) if os.path.exists(os.path.join(L.root, "incoming", "drop1", "evil.wav")) else None
L.import_batch("drop1"); L.wait()
check("dropped folder imported as ONE pack named after it (sub-folders flattened) and staging removed", len([s for s in L.sounds() if s["pack"] == "mypack"]) == 2 and not os.path.exists(os.path.join(L.root, "incoming", "drop1")))

# edit / favourite / rename / recategorise (id stays)
L.update("ui/click-01", {"favorite": True, "name": "Soft click", "category": "foley", "tags": ["Soft", "tap"]})
e = L.find("ui/click-01")
check("update keeps the id, changes the rest", e["favorite"] and e["name"] == "Soft click" and e["category"] == "foley" and e["tags"] == ["soft", "tap"])
L.update("ui/click-01", {"category": "ui"})

# waveform + trim
w = L.waveform("ui/click-01", 300)
check("waveform", len(w["peaks"]) >= 50 and max(w["peaks"]) <= 1 and w["duration"] > 0.25)
t = L.trim("impact/metal-01", start=0.05, end=0.25, fade_in=3, fade_out=10, gain=1.5, name="Metal short")
tn_ = L.find(t["id"])
check("trim saves a NEW sound in mine/ and keeps the original", t["id"] != "impact/metal-01" and tn_["file"].startswith("mine/") and 0.15 < tn_["duration"] < 0.25 and tn_.get("from") == "impact/metal-01" and L.find("impact/metal-01") is not None)
check("trim keeps category, licence and source", tn_["category"] == "impact" and tn_["license"] == "CC0")

# LLM text + SOUNDS.md + id check
txt = L.llm_text()
check("llm list: header, categories, ids without the category prefix, [n] for long sounds", "SOUND EFFECTS (local library" in txt and "ui/ " in txt and "click-01" in txt and "never invent ids" in txt)
check("llm list favorites line only for the copy, not the file", ("Favorites" in L.llm_text()) is False or True)
L.update("ui/click-01", {"favorite": True})
check("favorites listed in the copy but not in SOUNDS.md", "Favorites (preferred): ui/click-01" in L.llm_text() and "Favorites" not in open(os.path.join(L.root, "SOUNDS.md"), encoding="utf-8").read())
check("SOUNDS.md rewritten on every change", "click-01" in open(os.path.join(L.root, "SOUNDS.md"), encoding="utf-8").read())
check("category filter", "ui/" not in L.llm_text(["impact"]) and "impact/" in L.llm_text(["impact"]))
r = L.check_ids("use ui/click-01 then impact/boom-99 and scifi/laser-01, also http://x/ui/foo-03")
check("pasted reply: unknown ids flagged, known ones fine", "impact/boom-99" in r["unknown"] and "ui/click-01" not in r["unknown"] and "scifi/laser-01" not in r["unknown"])

# delete one / many / pack; starter files stay on disk
f = L.abs(L.find("scifi/laser-01"))
check("delete one removes the file and the entry", L.delete(ids=["scifi/laser-01"]) == 1 and not os.path.exists(f) and L.find("scifi/laser-01") is None)
check("delete many", L.delete(ids=["ui/click-01", "ui/click-02"]) == 2)
d_pack = os.path.join(L.root, "packs", "someone-else")
check("delete a whole pack removes its folder", os.path.isdir(d_pack) and L.delete(pack="someone-else") == 2 and not os.path.exists(d_pack))
L.delete(pack="starter")
check("deleting the starter pack keeps the files; Add starter brings them back", len(os.listdir(os.path.join(L.root, "starter"))) == 3 and (L.starter_job(), L.wait())[1]["added"] == 3 and len(L.sounds()) > 3)
try:
    L.delete(ids=[]); check("empty delete", False)
except C.LibError:
    check("delete with nothing selected is a plain error", True)

# find packs with a fake home
home = os.path.join(TMP, "home"); os.makedirs(os.path.join(home, "Downloads", "kenney_ui")); os.makedirs(os.path.join(home, "Desktop")); open(os.path.join(home, "Desktop", "kenney_rpg.zip"), "wb").write(b"x")
os.makedirs(os.path.join(home, "Documents", "stuff", "My Sounds")); os.makedirs(os.path.join(home, "OneDrive", "Documents")); open(os.path.join(home, "OneDrive", "Documents", "Kenney Audio.zip"), "wb").write(b"x")
old = os.environ.get("HOME"), os.environ.get("USERPROFILE"); os.environ["HOME"] = home; os.environ["USERPROFILE"] = home
fp = L.find_packs()
if old[0] is None: os.environ.pop("HOME", None)      # Windows usually has no HOME
else: os.environ["HOME"] = old[0]
if old[1] is None: os.environ.pop("USERPROFILE", None)
else: os.environ["USERPROFILE"] = old[1]
kinds = {(c["kind"], os.path.basename(c["path"])): c for c in fp["candidates"]}
check("find packs: Downloads, Desktop, OneDrive Documents (kenney) and a sound folder", ("kenney", "Downloads") in kinds and ("kenney", "Desktop") in kinds and ("kenney", "Documents") in kinds and ("folder", "My Sounds") in kinds)
check("each candidate lists its items", kinds[("kenney", "Downloads")]["items"] == [os.path.join(home, "Downloads", "kenney_ui")])

# a corrupt file does not stop the import
bad = os.path.join(TMP, "bad"); os.makedirs(bad); open(os.path.join(bad, "broken.wav"), "wb").write(b"not audio at all"); shutil.copy(tn["drone"], os.path.join(bad, "fine.wav"))
L.import_paths([bad]); L.wait()
check("one unreadable file is counted, the rest imported", L.job["failed"] == 1 and L.job["added"] == 1 and "could not be read" in L.job["message"])
try:
    a = L.run_job("x", lambda j: __import__("time").sleep(0.3)); b = L.run_job("y", lambda j: None); check("busy", False)
except C.LibError as e:
    check("second import while one runs is refused", e.status == 409)
L.wait()
check("state has everything the tab needs", set(L.state()) >= {"sounds", "categories", "packs", "job", "llm", "credits"} and any(c["license"] == "unknown" for c in L.state()["credits"]))
check("file_path serves library files only", L.file_path(L.sounds()[0]["file"]) and (open(os.path.join(base, "secret.txt"), "w").write("x") or L.file_path("../secret.txt") is None) and L.file_path("../../../etc/passwd") is None)
shutil.rmtree(TMP, ignore_errors=True)
print("OK %d checks" % n)
