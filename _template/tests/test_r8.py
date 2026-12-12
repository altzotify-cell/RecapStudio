"""R8 checks: python tests/test_r8.py  (stdlib only).
Module presets (module_presets.py), the comic motion / motion_scene split (authoring.py) and the five module prompts."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
T = os.path.join(HERE, "..")
sys.path.insert(0, T)
import authoring, module_presets as mp

n_ok = 0
def check(name, cond):
    global n_ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    n_ok += 1

CFG = json.load(open(os.path.join(T, "config.json"), encoding="utf-8"))

# ---- presets only touch look settings ------------------------------------------------------------------------
ALLOWED = {"captions", "transitions", "overlays"}
for mod, preset in mp.PRESETS.items():
    check(f"{mod}: preset keys are only captions / transitions / overlays", set(preset) <= ALLOWED)
check("movie and show recaps have no preset", "movie_recap" not in mp.PRESETS and "show_recap" not in mp.PRESETS)
check("every preset has a note", set(mp.NOTES) == set(mp.PRESETS))

# ---- apply ---------------------------------------------------------------------------------------------------
new, ch = mp.apply(CFG, "ranking", CFG)
check("ranking: rank_stamp on", new["overlays"]["rank_stamp"] is True and "overlays.rank_stamp" in ch)
check("ranking: whip between items", new["transitions"]["auto"] == "whip")
check("apply does not change its input", CFG["overlays"]["rank_stamp"] is False and CFG["module_presets"]["applied"] == "")
check("state remembers the module", new["module_presets"] == {"enabled": True, "applied": "ranking"})
check("untouched config values stay", new["fps"] == CFG["fps"] and new["captions"] == CFG["captions"])

new, ch = mp.apply(CFG, "nba_story", CFG)
check("nba_story: bold captions + 6 frames", new["captions"]["style"] == "bold" and new["transitions"]["frames"] == 6)
new, ch = mp.apply(CFG, "real_story", CFG)
check("real_story: clean captions + soft fades", new["captions"]["style"] == "clean" and new["transitions"]["auto"] == "fade")
new, ch = mp.apply(CFG, "nba_minidoc", CFG)
check("nba_minidoc: fades, no chapter cards", new["transitions"]["auto"] == "fade" and new["overlays"]["chapter_cards"] is False)
new, ch = mp.apply(CFG, "comic_recap", CFG)
check("comic: hard cuts", new["transitions"]["auto"] == "cut" and new["transitions"]["frames"] == 6)
new, ch = mp.apply(CFG, "movie_recap", CFG)
check("movie recap: nothing but the state marker changes",
      ch == [] and {k: v for k, v in new.items() if k != "module_presets"} == {k: v for k, v in CFG.items() if k != "module_presets"})

# ---- user edits survive; switching module; the off switch ------------------------------------------------------
mine = json.loads(json.dumps(CFG)); mine["captions"]["style"] = "clean"; mine["transitions"]["frames"] = 12
new, ch = mp.apply(mine, "nba_story", CFG)
check("a hand-edited value is not overwritten", new["captions"]["style"] == "clean" and new["transitions"]["frames"] == 12)
check("... but an untouched one still gets the preset", new["transitions"]["auto"] == "cut")

r, _ = mp.apply(CFG, "ranking", CFG)
back, ch = mp.apply(r, "movie_recap", CFG)
check("ranking -> movie: rank_stamp and whip go back to the template", back["overlays"]["rank_stamp"] is False and back["transitions"]["auto"] == "cut")
r2, _ = mp.apply(r, "nba_story", CFG)
check("ranking -> nba_story: rank_stamp goes off, bold captions on", r2["overlays"]["rank_stamp"] is False and r2["captions"]["style"] == "bold")
again, ch = mp.apply(r, "ranking", CFG)
check("applying the same preset twice changes nothing", ch == [] and again == r)

off = json.loads(json.dumps(CFG)); off["module_presets"]["enabled"] = False
new, ch = mp.apply(off, "ranking", CFG)
check("module_presets.enabled=false touches nothing", ch == [] and new == off)
new, ch = mp.apply({}, "ranking", {})
check("an empty config still works", new["overlays"]["rank_stamp"] is True)
new, ch = mp.apply("garbage", "ranking", CFG)
check("a non-dict config does not crash", isinstance(new, dict))

# ---- the timeline reads what the preset writes (same style loader the render uses) -------------------------------
import timeline
class RC: pass
rc = RC(); rc.CFG = mp.apply(CFG, "ranking", CFG)[0]
st = timeline.style_from_cfg(rc)
check("timeline style: rank_stamp + whip from the preset", st["overlays"]["rank_stamp"] is True and st["transitions"]["auto"] == "whip")
check("timeline style: preset transitions are valid names", st["transitions"]["auto"] in timeline.TRANSITIONS)
for mod, preset in mp.PRESETS.items():
    c = preset.get("captions", {}).get("style")
    check(f"{mod}: caption style is a known style", c is None or c in timeline.CAPTION_STYLES)
    t = preset.get("transitions", {}).get("auto")
    check(f"{mod}: transition is a known transition", t is None or t in timeline.TRANSITIONS)

# ---- motion / motion_scene (comic) -------------------------------------------------------------------------------
plain = {"id": "a", "motion": {"brief": "x"}}
comic = {"id": "c", "page": 2, "focus": ["page"], "motion": "push_in", "motion_scene": {"brief": "y"}}
check("normal segment: scene brief lives in motion", authoring.motion_key(plain) == "motion" and authoring.scene_motion(plain) == {"brief": "x"})
check("comic segment: scene brief lives in motion_scene", authoring.motion_key(comic) == "motion_scene" and authoring.scene_motion(comic) == {"brief": "y"})
check("comic camera word is not a scene brief", authoring.scene_motion({"id": "c", "page": 1, "motion": "shake"}) is None)
check("comic wants_scene follows motion_scene", authoring.wants_scene(comic) and not authoring.wants_scene({"id": "c", "page": 1, "motion": "shake"}))
check("a plain segment without motion", authoring.scene_motion({"id": "b"}) is None)

res = authoring.validate_script({"youtube": [comic, {"id": "d", "page": 3, "focus": ["page"], "motion": "pan_down"}]})
check("comic script: camera word + motion_scene validates", res["errors"] == [] and res["motion"] == 1)
check("comic overlay is not flagged as having no footage", not any("needs footage" in w for w in res["warnings"]))
res = authoring.validate_script({"youtube": [{"id": "e", "src": "a.mp4", "motion": "push_in"}]})
check("a non-comic string motion is still an error", any("'motion' must be an object" in e for e in res["errors"]))
res = authoring.validate_script({"youtube": [{"id": "f", "page": 1, "focus": ["page"], "motion_scene": "oops"}]})
check("comic: a string motion_scene is an error that names the field", any("'motion_scene' must be an object" in e for e in res["errors"]))
res = authoring.validate_script({"youtube": [{"id": "g", "shot": {"description": "d"}, "motion": {"brief": "b", "composition": "overlay"}}]})
check("a collected-shot segment is not warned about footage", not any("needs footage" in w for w in res["warnings"]))
res = authoring.validate_script({"youtube": [{"id": "h", "motion": {"brief": "b", "composition": "overlay"}}]})
check("a segment with no picture at all still gets the warning", any("needs footage" in w for w in res["warnings"]))

# ---- the five prompts ---------------------------------------------------------------------------------------
for mod in ("nba_minidoc", "nba_story", "real_story", "ranking", "comic_recap"):
    s = open(os.path.join(T, f"PASTE_THIS_TO_CLAUDE_{mod}.txt"), encoding="utf-8").read()
    check(f"{mod} prompt: has the graphics section", "GRAPHICS: CUSTOM MOTION SCENES" in s)
    check(f"{mod} prompt: says sound cues come from a separate step", "SOUND EFFECTS (a separate step)" in s)
    check(f"{mod} prompt: documents transition / captions / theme / emphasis",
          all(k in s for k in ("- transition ", "- captions ", "- theme ", "- emphasis ")))
    g = s.split("GRAPHICS:")[1].split("GENERAL RULES")[0]
    check(f"{mod} prompt: no source-film 'at' asset", '"at":' not in g)
    check(f"{mod} prompt: no leftover show/movie wording", " show recap" not in g and "the film" not in g.replace("the film's", "") and "episode" not in g)
    check(f"{mod} prompt: the old sections are still there; characters are left to the character pass (D3)", "CHARACTER ANIMATION" not in s and "do NOT put characters in segments" in s and "VOICE TEXT" in s)
    check(f"{mod} prompt: one GENERAL RULES", s.count("GENERAL RULES") == 1)
s = open(os.path.join(T, "PASTE_THIS_TO_CLAUDE_comic_recap.txt"), encoding="utf-8").read()
check("comic prompt: motion_scene is the brief field and motion stays the camera", '"motion_scene": {' in s and "ALREADY the camera move" in s)
check("comic prompt: the camera MOTION section is unchanged", "push_in   slow zoom toward the panel" in s)
for mod in ("nba_minidoc", "nba_story", "real_story", "ranking"):
    s = open(os.path.join(T, f"PASTE_THIS_TO_CLAUDE_{mod}.txt"), encoding="utf-8").read()
    check(f"{mod} prompt: brief field is motion", '"motion": {' in s and "motion_scene" not in s)
r = open(os.path.join(T, "PASTE_THIS_TO_CLAUDE_ranking.txt"), encoding="utf-8").read()
check("ranking prompt: tells Claude the tool stamps the rank", "already stamps the number" in r)
check("movie and show prompts are untouched by R8", "motion_scene" not in open(os.path.join(T, "PASTE_THIS_TO_CLAUDE_movie_recap.txt"), encoding="utf-8").read())

print(f"\n{n_ok} checks passed")
