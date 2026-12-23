# RecapStudio — Agent Dev Rules & Per-Phase Workflow

This repository is the single working copy of **Recap Studio** (`https://github.com/altzotify-cell/RecapStudio`).
Each development phase runs in a **fresh chat** to keep context clean.

## Protected Local Paths (Never Commit, Never Delete)
These live in this folder on the user's machine and are ignored by `.gitignore`:
- `models/`, `venvs/` (downloaded voice models & Python virtualenvs)
- `Projects/`, `_voicelab/`, `voices/` (user projects & cloned voices)
- `keys.env` (API keys / secrets)
- `sfx_library/packs/`, `sfx_library/_ranges/`, `sfx_library/catalog.json`, `sfx_library/SOUNDS.md`
- `remotion/node_modules/`

## Where Plans & Releases Live
- **Quick handoff state:** `PHASE_STATUS.md` (in this repo root — read this first!).
- **Full gameplan:** latest `Recap_Studio_gameplan_rev*.md` in `C:\Users\user\Downloads\recapstudiobeingactuallybiuilt\`.
- **Release zips:** `C:\Users\user\Downloads\recapstudiobeingactuallybiuilt\RecapStudio-full-<PHASE>.zip`.

## Per-Phase Lifecycle

### 1. Start of Phase
1. Read `PHASE_STATUS.md` and only the relevant sections of the latest gameplan (don't load the whole 300 KB file unnecessarily).
2. Summarize the phase plan in ~10 lines and list the files you'll add or modify.
3. Follow the standing rules in section 22.0 of the gameplan (off-switch in `config.json`, don't break existing segment pipeline, additive engine hooks).

### 2. Build & Verify
- Environment on this Windows machine: `python`, `node`, `ffmpeg` are on `PATH`.
- Run your new phase test suite (`python _template/tests/test_<phase>.py`) and verify existing suites still pass.
- Run the headless browser click-through (`node _template/tests/click_<phase>.js ...`) whenever the phase specifies one.

### 3. End of Phase (Handoff Checklist)
Do all 5 steps before finishing the chat:
1. **Update gameplan:** write the next revision file `C:\Users\user\Downloads\recapstudiobeingactuallybiuilt\Recap_Studio_gameplan_rev<N+1>.md` with the phase result, test counts, Windows checklist, and notes for the next phase.
2. **Update `PHASE_STATUS.md`:** record the finished phase, test counts, latest gameplan path, and what is next.
3. **Commit & push to GitHub (`main`):**
   ```powershell
   git add -A
   git commit -m "<Phase>: <short summary>"
   git push origin main
   ```
   (Run `git` as its own command; never chain with `gh`.)
4. **Build clean release zip:**
   ```powershell
   powershell -ExecutionPolicy Bypass -File tools/package_release.ps1 -Phase <PHASE>
   ```
5. **Give the user a 1-line kickoff prompt** they can paste into a brand-new chat for the next phase.
