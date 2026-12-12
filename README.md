<div align="center">

# 🎬 Recap Studio

**A local studio for making recap videos** — collect footage, write the script with your LLM,
generate the voice-over, and render a finished video (or a Premiere / VideoPad project for editing).

</div>

> Runs entirely on your PC (Windows). No account, no subscription — bring your own footage and, optionally, an API key for cloud voices.

---

<div align="center">

## ✨ What it does

</div>

| Step | What happens |
|---|---|
| **1. Collect footage** | Drop in a film, download clips (range links, yt-dlp), import comics/manga, pull stills & searched images |
| **2. Write the script** | Subtitles/contact sheets go to Claude (or any LLM) via ready-made prompts → `segments.json` |
| **3. Voice-over** | 6 engines — free online, offline CPU, voice cloning, or paid cloud |
| **4. Scenes & characters** | Animated scenes (Remotion), rig characters with lip sync, motion graphics |
| **5. Sound** | Music bed that ducks under the voice, a 65-sound starter SFX library + per-segment cues, loudness levelling |
| **6. Render** | Finished MP4 (YouTube 16:9 and/or TikTok 9:16), burned-in captions, or a `.xml` / `.vpj` timeline for Premiere / VideoPad |

---

<div align="center">

## 🖥️ The interface

</div>

Double-click **`START_UI.bat`** — a local web UI opens in your browser (no new dependencies, pure Python standard library):

| Tab | Purpose |
|---|---|
| Dashboard | Project overview, status, quick actions |
| Script | Edit narration segments (your LLM writes them, you polish here) |
| Footage | Drag & drop media, collect missing shots, contact sheets |
| Characters | Import rig-character kits, per-segment actions & face/look cues |
| Voice | Engine, voice, cloning clips, pronunciation, Voice Lab |
| Scenes | Scene authoring, preview strips in 16:9 & 9:16 |
| Sound | SFX library (import/trim/search) + cue editor |
| Run steps | The whole pipeline with live logs |

<div align="center">

## 🎥 Video types

</div>

| Module | For | Default target |
|---|---|---|
| Movie recap | Film breakdowns | 10:00 |
| Show recap | Episode / season recaps | 10:00 |
| NBA mini-doc | Documentaries about players & games | 8:00 |
| NBA story | Short stories & moments | 3:00 |
| Real story | True-crime / real-life narratives | 6:00 |
| Ranking / top-N | Countdowns and lists | 6:00 |
| Comic / manga recap | `.cbz` / `.cbr` / `.pdf` — panels decided by your LLM, camera moves over pages | 8:00 |

Each project is self-contained (its own `config.json`, `project.json`, `segments.json`) — existing
projects keep working unchanged.

---

<div align="center">

## 🎙️ Voice engines

</div>

All optional — pick them in `SETUP.bat`, change them any time in the UI.

| Engine | Runs | Cloning | Notes |
|---|---|---|---|
| **Edge-TTS** | Online, free | — | Many Microsoft voices, exact caption timings |
| **Kokoro** | Offline, any CPU | — | ~350 MB model, 20 English voices |
| **Pocket TTS** | Offline, any CPU | ✅ | English, 8 built-in voices; cloning needs a free Hugging Face token |
| **Chatterbox** | Offline | ✅ | Nano 110M / Turbo 350M / Original 500M / Multilingual 500M, emotion + `[laugh]` tags *(needs Python 3.11/3.10)* |
| **ElevenLabs** | Online, paid | ✅ | Multi-key support, premade voices, v3 model with delivery tags |
| **MiniMax** | Online, paid | — | `speech-2.6-hd`, multi-key support |

> Only clone voices you have the right to use. Chatterbox output carries Resemble AI's Perth watermark.

---

<div align="center">

## 🎞️ Rendering & outputs

</div>

- **Finished video** (16:9) and **TikTok / Shorts** (9:16, its own timeline — the 16:9 one is never overwritten)
- **Remotion renderer** (`remotion/`, optional): animated captions, transitions, overlays, rig characters, motion plates, film finish
- **Fast paths:** FFmpeg burned-in captions (word-by-word, ~1–2 min instead of a long Remotion render), `youtube_fast` / `shorts_fast` presets
- **Editors:** Premiere XML (V1 footage · A1 voice · A2 original sound · A3 music, chapter & missing-shot markers) and VideoPad projects
- Music ducks under the voice; final loudness is levelled to your `master_lufs`; SFX cues render into exports

---

<div align="center">

## 🚀 Install (Windows)

</div>

1. Double-click **`SETUP.bat`** — it installs Python packages (incl. yt-dlp), checks FFmpeg, optionally installs Node.js + the Remotion renderer, then asks which voice engines/models to download. Run it again any time to add more.
2. *(Optional)* copy `keys.env.example` → `keys.env` for ElevenLabs / MiniMax / Freesound — or paste keys in the app's **API keys** screen.
3. Double-click **`START_UI.bat`** (or `CREATE_SHORTCUT.bat` once, for a Desktop shortcut).

**Pocket TTS cloning (one-time):** accept the terms at <https://huggingface.co/kyutai/pocket-tts>,
create a Read token at <https://huggingface.co/settings/tokens>, paste it under
**API keys → Hugging Face token** (or `HF_TOKEN=…` in `keys.env`), then re-run `SETUP.bat` and pick Pocket TTS again.

**Reference clips:** use a 16-bit WAV (5–15 s, one speaker). The **Upload clip** button converts
mp3/m4a/flac/ogg to WAV automatically (needs FFmpeg).

---

<div align="center">

## 📁 Project layout

</div>

```
RecapStudio/
├── studio.py            local web UI (START_UI.bat) — http://127.0.0.1:7860
├── setup_engines.py     voice-engine installer (run by SETUP.bat)
├── tts_worker.py        offline TTS worker (Pocket / Chatterbox)
├── web/                 the UI (guide.html = built-in step-by-step guide)
├── _template/           project template + recap.py engine (copied into every new project)
├── remotion/            Remotion renderer (animated scenes, captions, characters)
├── sfx_library/         shared sound-effects library (65-sound starter pack + index)
├── voices/              voice-cloning reference clips (git-ignored)
├── Projects/            your projects (git-ignored)
└── _shelf/              shelved experiments (e.g. the older sound-effects UI + RESTORE.md)
```

Models and engines live in `models/` and `venvs/` (git-ignored, several GB) — don't move the
folder after running setup. API keys live in `keys.env` (git-ignored) or the app's Settings.

---

<div align="center">

## 🧪 Tests & benchmarks

</div>

`_template/tests/` — pipeline tests (`test_*.py`) and JS checks (`click_e2.js`, `d1_ts_check.mjs`, …).
Run the R7 report with **`RUN_R7_TEST_REPORT.bat`**.

---

<div align="center">

## 📝 Notes

</div>

- Each engine and model has its own license — check them before redistributing audio or models.
- Downloading footage may breach some sites' terms; heavy use of copyrighted clips with thin commentary can get claims.
- `STATE.md` is rewritten in each project after every step — paste it into a new LLM chat to resume where you left off.

---

<div align="center">

*Built for making recap videos locally — footage in, finished video out.*

</div>

| Outputs | Renders, exports, burned captions, fast presets |
| Settings | API keys, defaults, paths |

Prefer the terminal? Every step is also a `.bat` in the project folder (`MENU.bat`), and the full
**step-by-step guide** is in the UI (and at `web/guide.html`).

---
