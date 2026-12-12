# Sound effects: shelved on Nov 30, 2026

**Why:** the sound-effects layer (Phase 4: automatic cues, Freesound, the Sound tab, Trim, swap / mute, auto-rebuild) cost more of your time
than it gave back. It is switched off and hidden, not deleted.

## What still works
- Music ducks under the voice (`music_duck`, `music_open_gain` in `config.json` > `sfx`).
- The final loudness pass (`master_lufs`, default -16 LUFS).
- Voice, music, the clip's own sound (`keep_audio`), captions, every render and every export.

## What was switched off
| Where | What |
|---|---|
| `_template/sfx.py` | `SHELVED = True` forces `enabled` and `in_exports` to false for every project, whatever `config.json` says. The disabled path now still runs the music ducking. |
| `_template/config.json` | new projects start with `sfx.enabled` and `sfx.in_exports` = false |
| `web/index.html` | the **Sound** tab button |
| `web/app.js` | the Sound tab, swap / Trim / search dialogs, auto-rebuild of the sound plan, the *Sound effects plan* run step, the Freesound key row, the sound-theme choice in the theme editor |
| `_template/MENU.bat` | menu items 30 (Sound effects plan) and 31 (Demo sound cues) |
| `_template/PASTE_THIS_TO_CLAUDE_movie_recap.txt`, `..._show_recap.txt` | the SOUND EFFECTS section is now a short "do not write sfx cues" note; the `"sound"` theme key is gone from the example |
| `remotion/kit/CONTRACT.md` | `hits` is marked as not to be used |

## What was left in place (hidden, not reachable from the UI)
- `_template/sfx.py` (the whole engine), `sfx_library/` (65 CC0 sounds), the `/api/.../sfx` routes in `studio.py`, the `sfx` step in `recap.py` / `timeline.py`,
  the sound handling in `remotion/src/MovieRecap.tsx`, scripted-cue validation in `authoring.py`.

## What is in this folder
- `original_files/` : every file that was changed, exactly as it was before (UI, prompts, menu, config, sfx.py, timeline.py, studio.py, README)
- `sound_ui.js` : the Sound-tab code cut out of `web/app.js` (part 1 = tab and settings, part 2 = auto-rebuild, pick / reset / demo, swap, Trim, search)
- `bats/` : `4m_sfx_plan.bat`, `4n_demo_sfx.bat`

## To bring it back
1. `_template/sfx.py`: set `SHELVED = False`. (The `config.json` of each project then decides: set `sfx.enabled` to true.)
2. Put the UI back: copy `original_files/web/index.html` and `original_files/web/app.js` over `web/` **only if you have not changed them since**; otherwise paste the
   two parts of `sound_ui.js` back into `web/app.js` in the place where the old block was (just before the "footage (collect + upload)" banner and after `saveScroll` / `restoreScroll`)
   and re-add the tab button, the `renderTab` / `switchTab` lines, the `sfx` run step and the Freesound key row (see the diff against `original_files/web/app.js`).
3. Copy `bats/*.bat` back into `_template/` and re-add menu items 30 / 31 from `original_files/_template/MENU.bat`.
4. Copy the SOUND EFFECTS section of the two prompts back from `original_files/_template/`.
5. In each project: Settings > Maintenance > update engine (so the project gets the new `sfx.py`).
Honest warning: the old UI had a scroll-jump bug (the page snapped to the top after swapping or muting a sound, and again about 2 s after a mute when the sound plan rebuilt). It was not fixed before shelving.
