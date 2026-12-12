"""What the Nov 30 shelving left behind, as changed by E2 (Dec 10, 2026): python tests/test_shelf.py   (stdlib only)"""
import json, os, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__)); BASE = os.path.join(HERE, "..", "..")
sys.path.insert(0, os.path.join(HERE, ".."))
n = 0
def check(name, cond):
    global n
    print(("PASS " if cond else "FAIL ") + name)
    if not cond: sys.exit(1)
    n += 1
import sfx
def rd(*p, enc="utf-8"):
    with open(os.path.join(BASE, *p), encoding=enc, errors="replace") as f: return f.read()

check("SHELVED flag is gone (E2)", not hasattr(sfx, "SHELVED"))
s = sfx.settings({"sfx": {"cues": False, "cues_in_exports": False, "music_duck": True}})
check("config.json sfx.cues / cues_in_exports switch the cue track and its export", s["enabled"] is False and s["in_exports"] is False and sfx.settings({})["enabled"] is True and sfx.settings({})["in_exports"] is True)
check("music ducking setting is untouched", s["music_duck"] is True and s["master_lufs"] == -16.0)

root = tempfile.mkdtemp(); os.makedirs(os.path.join(root, "remotion_public"))
tl = {"fps": 24, "totalFrames": 72, "segments": [{"id": "d_01", "sfx": ["x"]}], "sfx": [{"id": "x"}], "music": {"file": "film/music.wav"}}
calls = []
orig = sfx.apply_music
sfx.apply_music = lambda pub, t, sc, log=print: (calls.append(1) or {"ducked": True, "voice_share": 0.5, "keyframes": 3})
try:
    rep = sfx.apply(root, root, tl, {"d_01": {}}, {"sfx": {"cues": True}}, None, log=lambda *a: None)
finally:
    sfx.apply_music = orig
check("apply(): with no cue file there are no sound effects in the timeline", tl["sfx"] == [] and tl["segments"][0]["sfx"] == [] and rep["cues"] == 0)
check("apply(): the music still ducks", calls == [1] and rep["music"]["ducked"] is True)
check("summary: says only the music line when there are no cues", sfx.summary_lines(rep) == ["Music: ducks under the voice (speech in 50% of the video)"])
check("summary: says the cue track is off when it is", sfx.summary_lines({"enabled": False})[0].startswith("Sound effects: the cue track is switched off"))
sfx.apply_music = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom"))
try:
    rep = sfx.apply(root, root, {"fps": 24, "totalFrames": 0, "segments": [], "sfx": [], "music": {}}, {}, {}, None, log=lambda *a: None)
finally:
    sfx.apply_music = orig
check("a music failure never blocks the timeline", rep["cues"] == 0)

cfg = json.loads(rd("_template", "config.json"))
check("new projects start with the cue track on (no cues = no change)", cfg["sfx"]["cues"] is True and cfg["sfx"]["cues_in_exports"] is True)
check("the old Sound tab ids are still gone (the E1 / E2 tab is a new one)", 'data-tab="sfx"' not in rd("web", "index.html") and "tabSfx" not in rd("web", "index.html"))
js = rd("web", "app.js")
check("app.js has no sound-effects code left", not any(k in js.lower() for k in ("sfx", "freesound", "trimwave", "playsfx")))
check("theme editor has no sound-theme field", "thSound" not in js)
menu = rd("_template", "MENU.bat")
check("menu items 30 and 31 are gone", "Sound effects plan" not in menu and 'if "%C%"=="30"' not in menu and 'if "%C%"=="31"' not in menu)
check("sound bat files moved to the shelf", not os.path.exists(os.path.join(BASE, "_template", "4m_sfx_plan.bat")) and os.path.exists(os.path.join(BASE, "_shelf", "sound_effects", "bats", "4m_sfx_plan.bat")))
for f in ("movie_recap", "show_recap"):
    t = rd("_template", f"PASTE_THIS_TO_CLAUDE_{f}.txt")
    check(f"{f} prompt: tells the chat not to write sfx cues (the sound pass does)", "SOUND EFFECTS (a separate step)" in t and '"cue": "door slam"' not in t and '"sound": "cinematic"' not in t)
sh = os.path.join(BASE, "_shelf", "sound_effects")
check("shelf holds the cut UI code, the originals and RESTORE.md", all(os.path.isfile(os.path.join(sh, x)) for x in ("sound_ui.js", "RESTORE.md", os.path.join("original_files", "web", "app.js"), os.path.join("original_files", "_template", "sfx.py"))))
orig_js = rd("_shelf", "sound_effects", "original_files", "web", "app.js")
ui = rd("_shelf", "sound_effects", "sound_ui.js")
check("every shelved function is still in the original app.js", all(f in orig_js for f in ("function renderSfx(", "async function sfxTrim(", "function sfxSwap(", "function sfxAutoRebuild(")) and "function renderSfx(" in ui and "async function sfxTrim(" in ui)
check("the theme editor and scroll helpers stayed in app.js", all(f in js for f in ("function openThemeEditor(", "async function restoreTheme(", "function saveScroll(", "function restoreScroll(")))
print(f"\n{n} checks passed")
