"""R6 checks: python tests/test_r6.py  (from _template/ or anywhere; stdlib + Pillow for the PNG check)."""
import json, os, sys, tempfile, types
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import authoring, finish, scenes, timeline

n_ok = 0
def check(name, cond):
    global n_ok
    print(("PASS " if cond else "FAIL ") + name)
    if not cond:
        sys.exit(1)
    n_ok += 1

# clean_finish
f, m = finish.clean_finish(None); check("none -> empty", f == {} and m == [])
f, m = finish.clean_finish({"grade": {"saturate": 1.0, "contrast": 1.0}, "vignette": 0, "grain": 0}); check("neutral values are dropped", f == {})
f, m = finish.clean_finish({"grade": {"saturate": 1.2, "warmth": 3}, "vignette": 0.3, "grain": 2})
check("clamped + kept", f == {"grade": {"saturate": 1.2, "warmth": 1.0}, "vignette": 0.3, "grain": 1.0} and len(m) == 2)
f, m = finish.clean_finish({"grade": {"hue": 3, "contrast": "high"}, "bogus": 1, "grain": True})
check("unknown / non-numeric / bool ignored", f == {} and len(m) == 4)
f, m = finish.clean_finish("warm"); check("non-object message", f == {} and len(m) == 1)
f, m = finish.clean_finish({"grade": 5}); check("grade not an object", f == {} and len(m) == 1)
f, m = finish.clean_finish({"grain": float("nan")}); check("nan ignored", f == {})

# from_theme: old top-level grain still works
f, m = finish.from_theme({"grain": 0.4}); check("legacy theme.grain", f == {"grain": 0.4})
f, m = finish.from_theme({"grain": 0.4, "finish": {"grain": 0.1}}); check("finish.grain wins", f == {"grain": 0.1})
f, m = finish.from_theme({"palette": {}}); check("no finish -> None", f is None)

# prepare writes a real PNG tile only when grain is on
with tempfile.TemporaryDirectory() as d:
    pub = os.path.join(d, "remotion_public"); os.makedirs(pub)
    fin, msgs = finish.prepare(d, pub, {"finish": {"vignette": 0.3}})
    check("vignette only: no tile", fin == {"vignette": 0.3} and not os.path.exists(os.path.join(pub, "film")))
    fin, msgs = finish.prepare(d, pub, {"finish": {"grain": 0.3, "grade": {"warmth": 0.2}}})
    p = os.path.join(pub, "film", "grain.png")
    check("grain: tile staged", os.path.exists(p) and fin["grainFile"] == "film/grain.png" and fin["grainSize"] == 256)
    from PIL import Image
    im = Image.open(p); check("tile is 256x256 grayscale", im.size == (256, 256) and im.mode == "L")
    px = list(im.getdata()); mean = sum(px) / len(px)
    check("tile centred on mid grey", 120 < mean < 136 and min(px) < 70 and max(px) > 190)
    check("no problems when staged", finish.problems({"finish": fin}, pub) == [])
    os.remove(p)
    check("missing tile is a problem", len(finish.problems({"finish": fin}, pub)) == 1)
    check("no finish -> no problems", finish.problems({"finish": None}, pub) == [])
    check("summary off", finish.summary({}) == "finish: off")
    check("summary on", "grain 0.3" in finish.summary({"finish": fin}) and "warmth 0.2" in finish.summary({"finish": fin}))
    # same seed -> same tile (cache-friendly)
    a = finish._png_gray(64); b = finish._png_gray(64); check("tile deterministic", a == b)
    # prepare never raises
    fin, msgs = finish.prepare(d, os.path.join(d, "nope", "x" * 5), {"finish": {"grain": 0.3}})
    check("prepare creates dirs", fin is not None)
    class Boom(dict):
        def get(self, *a): raise RuntimeError("boom")
    fin, msgs = finish.prepare(d, pub, Boom())
    check("prepare swallows errors", fin is None and "skipped" in msgs[0])

# authoring.clean_theme keeps finish; loaders keep it OUT of the scene theme
t, m = authoring.clean_theme({"name": "x", "energy": "calm", "finish": {"grain": 0.2, "grade": {"saturate": 0.9}}})
check("clean_theme keeps finish", t["finish"] == {"grain": 0.2, "grade": {"saturate": 0.9}})
t, m = authoring.clean_theme({"name": "x", "finish": {"grain": "lots"}})
check("clean_theme: bad finish -> message, no key", "finish" not in t and any("grain" in x for x in m))
with tempfile.TemporaryDirectory() as d:
    json.dump({"name": "x", "sound": "punchy", "finish": {"grain": 0.2}, "energy": "calm"}, open(os.path.join(d, "theme.json"), "w"))
    check("authoring.load_theme drops sound + finish", authoring.load_theme(d) == {"name": "x", "energy": "calm"})
    rc = types.SimpleNamespace(ROOT=d)
    check("scenes.load_theme drops sound + finish", scenes.load_theme(rc) == {"name": "x", "energy": "calm"})
# a segment theme patch cannot carry a finish
patch, msgs = authoring.theme_patch({"accent": "#ff0000", "finish": {"grain": 1}})
check("segment patch cannot set finish", "finish" not in patch and any("finish" in x for x in msgs))

# portrait settings (9:16 render)
ps = timeline.portrait_settings({})
check("portrait defaults", ps == {"width": 1080, "height": 1920, "fill": "blur"})
ps = timeline.portrait_settings({"portrait": {"width": 721, "height": 1281, "fill": "pad"}})
check("portrait: even sizes, fill kept", ps == {"width": 720, "height": 1280, "fill": "pad"})
ps = timeline.portrait_settings({"portrait": {"width": 1920, "height": 1080}})
check("portrait: a landscape size falls back", (ps["width"], ps["height"]) == (1080, 1920))
ps = timeline.portrait_settings({"portrait": {"width": "wide", "height": None, "fill": "crop"}})
check("portrait: junk values fall back", ps == {"width": 1080, "height": 1920, "fill": "blur"})
ps = timeline.portrait_settings({"portrait": "yes"})
check("portrait: non-object config", ps["width"] == 1080)
check("portrait output name", timeline.REMOTION_OUT_PORTRAIT == "recap_remotion_9x16.mp4" and timeline.PORTRAIT_CLIPS == "clips_9x16")

# R8 (part): the show recap prompt has the same graphics / override / finish sections as the movie prompt
here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
show = open(os.path.join(here, "PASTE_THIS_TO_CLAUDE_show_recap.txt"), encoding="utf-8").read()
movie = open(os.path.join(here, "PASTE_THIS_TO_CLAUDE_movie_recap.txt"), encoding="utf-8").read()
for key in ("GRAPHICS: CUSTOM MOTION SCENES", "SOUND EFFECTS", '"finish"', "captions     per-segment", "title_segment", '"theme": { ... optional'):
    check("show prompt has: " + key, key in show)
check("show prompt keeps its episode rules", "EPISODE FILE" in show and "ALL_EPISODES_for_claude.txt" in show)
check("show prompt says nothing about movie recaps", "movie recap" not in show.lower().replace("same as for a movie recap", ""))
check("show prompt: no chapter / title cards unless asked", "Do NOT add title or chapter segments unless I ask" in show)

print(f"\n{n_ok} checks passed")
