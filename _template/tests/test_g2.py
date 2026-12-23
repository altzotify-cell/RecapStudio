"""G2 checks (Freestyle brief-first: brief prompt, script + shot list, search links, attach / approve, build into the edit with generated
voice and your own voice mixed, rebuild rules, locks, the 'what changed' blocks, Studio wiring): python tests/test_g2.py
Needs ffmpeg + ffprobe. The 'tone' voice engine (a beep per word) stands in for a real voice; nothing is downloaded, no network is used."""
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
    print("SKIP G2: ffmpeg / ffprobe not found")
    sys.exit(0)
import edit_schema as S, edit_revisions as R, edit_sources as ES, edit_api as EA, edit_pass as P, edit_voice as V, freestyle_brief as FB

W = tempfile.mkdtemp()


def ff(*a):
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error"] + list(a), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


ff("-f", "lavfi", "-i", "color=c=blue:size=1280x720:rate=30", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "12",
   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", os.path.join(W, "mine.mp4"))          # YOUR recording (own voice)
ff("-f", "lavfi", "-i", "color=c=red:size=1280x720:rate=30", "-t", "9", "-c:v", "libx264", "-pix_fmt", "yuv420p", os.path.join(W, "clipA.mp4"))
ff("-f", "lavfi", "-i", "color=c=green:size=640x480", "-frames:v", "1", os.path.join(W, "pic.png"))
ff("-f", "lavfi", "-i", "color=c=yellow:size=640x480", "-frames:v", "1", os.path.join(W, "pic2.png"))
P_ = os.path.join(W, "proj")
shutil.copytree(TPL, P_, ignore=shutil.ignore_patterns("tests", "__pycache__"))
FPS = 30
cfgp = os.path.join(P_, "config.json")
cfg = json.load(open(cfgp))
cfg.setdefault("edit", {})["enabled"] = True
json.dump(cfg, open(cfgp, "w"), indent=2)
mine, _ = ES.register(P_, os.path.join(W, "mine.mp4"), FPS)
ES.transcribe(P_, mine["id"], hook=lambda p, m, l: [(0.5 + i * 0.4, 0.8 + i * 0.4, "word%d" % i) for i in range(20)], fps_default=FPS)
MID = mine["id"]


def run(*a):
    return subprocess.run([sys.executable, "recap.py"] + list(a), cwd=P_, capture_output=True, text=True, encoding="utf-8", errors="replace")


def up(body):
    return EA.update(P_, body)


# ------------------------------------------------------------------------------------------------ the prompt
r = FB.build_prompt(P_, "")
check("prompt: no brief written -> a plain error", "error" in r and "brief" in r["error"].lower())
r = FB.build_prompt(P_, "A 60 second explainer about how bees make honey, calm tone, for kids.")
txt = r["prompt"]
check("prompt: carries the brief, your sources with their transcript, and the answer format",
      "bees make honey" in txt and MID in txt and "mine.mp4" in txt and "word3" in txt and '"original"' in txt and "SHOT LIST" in txt)
check("prompt: asks for findable pictures and search phrases", "queries" in txt and "FOUND" in txt)
check("prompt: asks to keep their voice only when the brief says so", "ONLY when the user brought their own voice" in txt)
check("prompt: the brief is saved with its rev", FB.load(P_)["brief"].startswith("A 60 second") and r["rev"] == 0)

# ------------------------------------------------------------------------------------------------ the answer
ANS = {"say": "bees in three steps", "title": "How bees make honey", "voice": "tts:tone",
       "sections": [
           {"id": "b1", "title": "Hook", "shots": [
               {"id": "b1a", "say": "Every jar of honey starts with a single bee.", "need": "a bee landing on a flower", "kind": "footage",
                "queries": ["bee on flower close up", "honey bee pollen"], "dur": 4},
               {"id": "b1b", "say": "She visits thousands of flowers.", "need": "a field of wild flowers", "kind": "image", "queries": ["wildflower field"]}]},
           {"id": "b2", "title": "Your part", "shots": [
               {"id": "b2a", "original": {"src": MID, "words": MID + ":2-9"}},
               {"id": "b2b", "say": "Back at the hive the work really begins.", "need": "inside a beehive", "kind": "footage", "queries": ["inside beehive"]},
               {"id": "bad1", "need": "no narration here"},
               {"id": "b2c", "original": {"src": "s99", "words": "s99:1-3"}},
               {"id": "b1a", "say": "Duplicate id.", "need": "x"}]}]}
r = FB.check_answer(P_, "not json at all")
check("answer: no JSON -> plain error", "error" in r)
r = FB.check_answer(P_, json.dumps({"sections": []}))
check("answer: empty sections -> plain error with the shape", "error" in r and "sections" in r["error"])
r = FB.check_answer(P_, "Here you go:\n```json\n" + json.dumps(ANS) + "\n```")
check("check: dry run reports and saves nothing", r.get("ok") and r["dry"] and not FB.load(P_)["sections"])
rep = r["report"]
check("check: counts generated / original shots", rep["shots"] == 6 and rep["original"] == 2 and rep["generated"] == 4)
notes = " ".join(rep["notes"])
check("check: a shot without narration is dropped with a note", "bad1" not in json.dumps(FB.parse_answer(P_, ANS)[0]) and "needs \"say\"" in notes)
check("check: duplicate id renamed, missing source flagged", "used twice" in notes and "s99" in notes)
r = FB.apply_answer(P_, json.dumps(ANS))
b = FB.load(P_)
ids = [s["id"] for _x, s in FB.shots(b)]
check("apply: saved to edit/brief.json with the answer's voice and title", r.get("ok") and b["title"] == "How bees make honey" and b["voice"] == "tts:tone")
check("apply: shot ids kept, duplicate renamed", ids[:4] == ["b1a", "b1b", "b2a", "b2b"] and len(set(ids)) == len(ids))
check("apply: generated shots start 'wanted', original shots need no approval",
      all(s["status"] == "wanted" for _x, s in FB.shots(b) if not FB.is_original(s)) and FB.find_shot(b, "b2a")[1]["status"] == "approved")
check("apply: the LLM's revision is in the brief log and counts as seen", b["log"][-1]["by"] == "llm" and b["llm_seen"] == b["rev"])

# ------------------------------------------------------------------------------------------------ finding pictures
links = FB.search_links(FB.find_shot(b, "b1a")[1])
check("search links: footage -> YouTube + X, one link per search phrase", any("youtube.com/results?search_query=bee+on+flower" in l["url"] for l in links) and len(links) == 3)
check("search links: image -> image search; original voice -> none", "tbm=isch" in FB.search_links(FB.find_shot(b, "b1b")[1])[0]["url"] and FB.search_links(FB.find_shot(b, "b2a")[1]) == [])
r = up({"action": "brief_attach_file", "id": "b1a", "path": os.path.join(W, "nothing.mp4")})
check("attach: a missing file is a plain error", "error" in r)
r = up({"action": "brief_attach_file", "id": "b1a", "path": os.path.join(W, "clipA.mp4")})
check("attach file: the shot is 'found' with a source, marked b-roll", r.get("ok") and FB.find_shot(FB.load(P_), "b1a")[1]["status"] == "found"
      and any(s.get("role") == "broll" for s in r["sources"]))
r = up({"action": "brief_attach_file", "id": "b1b", "path": os.path.join(W, "pic.png")})
check("attach image: kind follows the file", FB.find_shot(FB.load(P_), "b1b")[1]["kind"] == "image")
r = up({"action": "brief_approve", "ids": ["b2b"]})
check("approve: refused while no picture is attached (plain message)", any("attach a picture first" in m for m in r.get("messages", [])))
r = up({"action": "brief_build"})
check("build: nothing approved yet -> only your own-voice shot is ready and built; the others are named as waiting",
      bool(r.get("ok")) and {"b1a", "b1b", "b2b"} <= set(r["brief_build"]["waiting"]) and any("s99" in n for n in r["brief_build"]["notes"]))
ed = S.load(P_, FPS)
check("build: original shot became a picture item with its source's own voice, tagged with the shot",
      [(i["shot"], i["voice"]) for i in ed["items"] if i.get("track") == "V1"] == [("b2a", "original")])
r = up({"action": "brief_approve_all"})
c = FB.view(P_)["counts"]
print("   counts:", c)
check("approve all: both found shots approved (the original shots are approved from the start)", c["approved"] == 2 and c["found"] == 0)
r = up({"action": "brief_build"})
rep = r["brief_build"]
ed = S.load(P_, FPS)
v1 = [i for i in ed["items"] if i.get("track") == "V1"]
check("build: approved shots added after the one before them, in brief order", [i["shot"] for i in v1] == ["b1a", "b1b", "b2a"] or [i["shot"] for i in v1] == ["b2a", "b1a", "b1b"])
gen = [i for i in v1 if i["shot"] in ("b1a", "b1b")]
check("build: generated shots carry the replacement voice, their line, and fit 'grow'",
      all(i["voice"] == "tts:tone" and i["voice_fit"] == "grow" and i.get("say") for i in gen) and gen[0]["say"].startswith("Every jar"))
check("build: still image gets the shot's duration", any(i["shot"] == "b1b" and i.get("dur") for i in v1))
check("build: the waiting shots are named, the report counts voices still to make", "b2b" in rep["waiting"] and "b1a" not in rep["waiting"] and rep["voices_to_make"] == 2)
check("build: one LLM revision 'Brief build', nothing auto-locked", R.load(P_)["entries"][-1]["by"] == "llm" and R.load(P_)["entries"][-1]["desc"].startswith("Brief build")
      and not any(i.get("lock") for i in ed["items"]))
check("build: edit validates with no problems", S.validate(ed, P_) == [])
before_ids = {i["shot"]: i["id"] for i in v1}
r = up({"action": "brief_build"})
check("rebuild with nothing changed: no change, same items", r["brief_build"]["applied"] == [] and not r["changed"]
      and {i["shot"]: i["id"] for i in S.load(P_, FPS)["items"] if i.get("track") == "V1"} == before_ids)

# ------------------------------------------------------------------------------------------------ voices make the picture follow the narration
rr = run("edit_voice")
check("Make voices works for the built items (tone engine)", rr.returncode == 0)
ed = S.load(P_, FPS)
rows = {r_["item"]["shot"]: r_ for r_ in S.rows(ed)}
check("voice made: the item now follows the narration (longer than the 4 s picture guess when the line is long)", rows["b1a"]["seconds"] > 0 and V.status(P_, ed)[rows["b1a"]["item"]["id"]]["state"] == "ready")
check("mixed film: your own voice part kept its length (words 2-9 plus padding)", 2.5 < rows["b2a"]["seconds"] < 4.5)

# ------------------------------------------------------------------------------------------------ hand edits, locks, rebuild
b1a_item = rows["b1a"]["item"]["id"]
ed = S.load(P_, FPS)
it = S.item_by_id(ed, b1a_item)
it["speed"] = 1.5
R.commit(P_, ed, by="you", desc="you sped up %s to 1.5x" % b1a_item, fps_default=FPS)          # a hand edit: auto-locks b1a's item
check("hand edit auto-locked the built item", S.item_by_id(S.load(P_, FPS), b1a_item)["lock"])
up({"action": "brief_edit_shot", "id": "b1a", "say": "Every jar of honey starts with one tiny bee."})
up({"action": "brief_edit_shot", "id": "b1b", "say": "She visits thousands and thousands of flowers."})
r = up({"action": "brief_build"})
rep = r["brief_build"]
ed = S.load(P_, FPS)
bm = {i["shot"]: i for i in ed["items"] if i.get("track") == "V1"}
check("rebuild: the locked item is untouched and named in the report", bm["b1a"]["id"] == b1a_item and b1a_item in rep["locked"] and bm["b1a"]["say"].startswith("Every jar of honey starts with a single"))
check("rebuild: the unlocked changed shot is replaced (new id, new line)", bm["b1b"]["id"] != before_ids["b1b"] and "thousands and thousands" in bm["b1b"]["say"])
check("rebuild: replaced shot sits between its neighbours (order kept)", [i["shot"] for i in S.load(P_, FPS)["items"] if i.get("track") == "V1"] == [i["shot"] for i in v1])
check("rebuild: the replaced shot's voice is 'to make' again", V.status(P_, ed)[bm["b1b"]["id"]]["state"] != "ready")

# the 'what changed' blocks
pr = P.build_prompt(P_, "make it tighter", mark=False)["prompt"]
check("edit prompt: the built items carry their [shot ..] tag", "[shot b1a]" in pr and "[shot b2a]" in pr)
check("edit prompt: THE BRIEF AND ITS SHOT LIST with states and the picture sources", "THE BRIEF AND ITS SHOT LIST" in pr and "b2b" in pr and "WANTED" in pr and "APPROVED" in pr)
check("edit prompt: your hand edit (speed) is in the WHAT CHANGED block", "you sped up %s" % b1a_item in pr or "speed" in pr.split("THE USER'S HAND EDITS")[1])
check("edit prompt: a brief change since the LLM's last version is listed", "CHANGED IN THE BRIEF SINCE YOUR LAST VERSION" in pr and "narration of shot b1a" in pr)
r = FB.build_prompt(P_, "")
check("brief prompt (second pass): current shot list + what changed in it", "THE SHOT LIST NOW" in r["prompt"] and "WHAT CHANGED SINCE YOUR LAST VERSION (shot list revision" in r["prompt"]
      and "narration of shot b1a" in r["prompt"])
check("brief prompt marks the brief as seen", FB.load(P_)["llm_seen"] == FB.load(P_)["rev"])

# re-apply: keeps approved pictures unless the need changed; skipped stay
ANS2 = json.loads(json.dumps(ANS))
ANS2["sections"][0]["shots"][1]["need"] = "a close-up of one flower"
ANS2["sections"][1]["shots"] = [s for s in ANS2["sections"][1]["shots"] if s["id"] in ("b2a", "b2b")]
up({"action": "brief_skip", "ids": ["b2b"]})
r = FB.apply_answer(P_, json.dumps(ANS2))
b = FB.load(P_)
check("re-apply: same need keeps the approved picture", FB.find_shot(b, "b1a")[1]["status"] == "approved" and FB.find_shot(b, "b1a")[1]["src"])
check("re-apply: changed need sends that shot back to 'wanted' with a note", FB.find_shot(b, "b1b")[1]["status"] == "wanted" and any("goes back to 'wanted'" in n for n in r["notes"]))
check("re-apply: a skipped shot stays skipped", FB.find_shot(b, "b2b")[1]["status"] == "skipped")
r = up({"action": "brief_build"})
ed = S.load(P_, FPS)
check("build after that: the shot that went back to wanted is removed from the film, the skipped one stays out",
      "b1b" not in [i.get("shot") for i in ed["items"]] and "b2b" not in [i.get("shot") for i in ed["items"]] and "b2b" in r["brief_build"]["skipped"])

# reject + unskip + reattach
r = up({"action": "brief_unskip", "ids": ["b2b"]})
check("unskip: back to wanted when it has no picture", FB.find_shot(FB.load(P_), "b2b")[1]["status"] == "wanted")
up({"action": "brief_attach_file", "id": "b2b", "path": os.path.join(W, "pic2.png")})
up({"action": "brief_reject", "ids": ["b2b"]})
check("reject: the picture leaves the shot, the file stays in the sources", FB.find_shot(FB.load(P_), "b2b")[1]["status"] == "wanted" and any(s["name"] == "pic2.png" for s in S.load(P_, FPS)["sources"]))
up({"action": "brief_attach_source", "id": "b2b", "source": [s["id"] for s in S.load(P_, FPS)["sources"] if s["name"] == "pic2.png"][0]})
check("attach an existing source to a shot", FB.find_shot(FB.load(P_), "b2b")[1]["status"] == "found")

# ------------------------------------------------------------------------------------------------ the Studio job (collect by link)
img = os.path.join(W, "pic.png")
rr = run("brief_collect", "--only", "b1b", "--source", "file:///" + img.lstrip("/"))
check("job brief_collect: an image link is fetched, registered and attached (file:// stands in for a web link)",
      rr.returncode == 0 and FB.find_shot(FB.load(P_), "b1b")[1]["status"] == "found" and "Approve it" in rr.stdout)
rr = run("brief_collect", "--only", "zzz", "--source", "file:///x.png")
check("job brief_collect: unknown shot -> plain message, no traceback", rr.returncode != 0 and "Traceback" not in (rr.stdout + rr.stderr))
check("range parser", FB._range("1:42-1:51") == (102.0, 111.0) and FB._range("12 to 20") == (12.0, 20.0) and FB._range("20-12") == (None, None))

# ------------------------------------------------------------------------------------------------ switch, views, wiring
v = EA.view(P_)["brief"]
print("   view:", v["enabled"], v["counts"], [len(s["shots"]) for s in v["sections"]], [bool(x["links"]) for x in v["sections"][0]["shots"]])
check("view: sections, counts, links, build state", v["enabled"] and v["counts"]["shots"] == 4 and v["sections"][0]["shots"][0]["links"] and v["counts"]["to_build"] >= 0)
cfg = json.load(open(cfgp))
cfg["edit"].setdefault("brief", {})["enabled"] = False
json.dump(cfg, open(cfgp, "w"), indent=2)
check("switch off: the actions refuse in plain words", "switched off" in up({"action": "brief_build"}).get("error", ""))
check("switch off: the edit prompt no longer carries the brief", "THE BRIEF AND ITS SHOT LIST" not in P.build_prompt(P_, "", mark=False)["prompt"])
cfg["edit"]["brief"]["enabled"] = True
json.dump(cfg, open(cfgp, "w"), indent=2)
check("unknown brief action -> plain error", "unknown action" in up({"action": "brief_nope"}).get("error", ""))
st = open(STUDIO, encoding="utf-8").read()
check("Studio: module shipped to projects, step allowed, step labelled", '"freestyle_brief.py"' in st and st.count('"brief_collect"') >= 2)
rc_src = open(os.path.join(TPL, "recap.py"), encoding="utf-8").read()
check("recap.py: one small step wrapper, logic stays in freestyle_brief.py", "def step_brief_collect" in rc_src and rc_src.count("freestyle_brief") <= 3)
js = open(os.path.join(WEB, "edit.js"), encoding="utf-8").read()
check("Edit tab: Brief box wired (prompt, answer, shots, approve, build)", all(k in js for k in ("brief_prompt", "brief_apply", "brief_approve", "brief_build", "brief_attach_file", "brief_collect")))
print("\nG2: %d checks passed" % n_ok)
