"""Dynamic scene authoring (gameplan Phase 3): Claude writes the scenes, this module does the bookkeeping.

Two passes, both through the user's own Claude chat (no API):
  pass 1  segments.json  with a short  "motion": {"brief": "...", "data": {...}, "cost": "low"}  on the segments that
          deserve a custom motion graphic, plus an optional top-level  "theme": {...}  for the whole film.
  pass 2  this module exports ONE prompt (contract + helper kit + example scenes + theme + all briefs); Claude answers
          with one .tsx code block per scene; this module imports the batch into  scenes/<segment id>.tsx.
  then    scenes.py (Phase 2) statically checks and test-renders them; a scene that fails becomes the keywords scene.

Everything here is plain standard-library Python and takes folders, not the recap module, so the web UI (studio.py)
and the engine steps (recap.py) can both use it.

    root = a project folder       base = the Recap Studio folder (the one holding remotion/ and _template/)
"""

import hashlib
import json
import os
import re
import shutil
import time

SCENES_DIR = "scenes"
RECORD_FILE = os.path.join(SCENES_DIR, "_authoring.json")   # what each imported scene was written for
PROMPT_FILE = "SCENE_AUTHORING_PROMPT.txt"
FIX_PROMPT_FILE = "SCENE_FIX_PROMPT.txt"
REPORT_FILE = "scenes_report.json"
THEME_FILE = "theme.json"
THEME_PROPOSED_FILE = "theme.proposed.json"
PROMPT_TEMPLATE = "PASTE_THIS_TO_CLAUDE_scene_authoring.txt"

COSTS = ("low", "medium", "high")
COMPOSITIONS = ("overlay", "inset", "replace")   # keep in sync with scenes.py and kit/types.ts
ENERGIES = ("calm", "punchy", "chaotic")
SEG_CAPTIONS = ("karaoke", "bold", "clean", "pill", "oneword", "off")   # per-segment captions override (R1); keep in sync with remotion/src/types.ts
SOUND_THEMES = ("cinematic", "minimal", "punchy", "silent")
PALETTE_KEYS = ("bg", "bg2", "fg", "muted", "accent", "accent2", "good", "bad")
TRANSITIONS = ("auto", "cut", "fade", "whip", "zoom", "flash", "glitch", "wipe", "shapereveal", "colorflood")
FIXED_SCENES = ("footage", "keywords", "generated")
MAX_SCENE_BYTES = 60000
HEX_RE = re.compile(r"^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
NAME_RE = re.compile(r"^[A-Za-z0-9_\-]+$")
MARK = "[authoring]"


# --------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------
def _read_json(path, default):
    """Reads JSON tolerantly: UTF-8 with or without a BOM (Windows Notepad), UTF-16 (PowerShell). A missing file gives
    the default silently; a file that exists but cannot be parsed prints one plain warning (it used to fail silently)."""
    if not os.path.exists(path):
        return default
    last = None
    for enc in ("utf-8-sig", "utf-16"):
        try:
            with open(path, "r", encoding=enc) as f:
                return json.load(f)
        except (UnicodeError, ValueError) as e:
            last = e
        except OSError as e:
            last = e
            break
    print(f"[!] {os.path.basename(path)} exists but could not be read ({last}); using the defaults. "
          "Open it in an editor, check for a typo (a trailing comma, a missing quote) and save it as UTF-8.")
    return default


def _write_json(path, data):
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def _read_text(path, default=""):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return default


def _short(s, n=110):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 3] + "..."


def scenes_source(root):
    """Which clips the Scenes tab, the checks and the film packs work on when a project has BOTH a YouTube film and TikTok
    parts: "youtube" (default) or "tiktok" (every TikTok clip). config.json "scenes_source", set by the Scenes tab switcher."""
    cfg = _read_json(os.path.join(root, "config.json"), {})
    v = str(cfg.get("scenes_source") or "").strip().lower() if isinstance(cfg, dict) else ""
    return v if v in ("tiktok", "edit") else "youtube"


def source_info(root):
    """For the Scenes tab: {"has_youtube", "has_tiktok", "both", "source"} (source = what the tab shows now)."""
    data = _read_json(os.path.join(root, "segments.json"), {})
    yt = [s for s in ((data.get("youtube") if isinstance(data, dict) else data) or []) if isinstance(s, dict)]
    tt = _tiktok_clips(data) if isinstance(data, dict) else []
    both = bool(yt and tt)
    src = scenes_source(root) if both else ("tiktok" if tt and not yt else "youtube")
    if scenes_source(root) == "edit":
        src = "edit"
    return {"has_youtube": bool(yt), "has_tiktok": bool(tt), "both": both, "source": src}


def youtube_segments(root):
    """The list of segments scenes can attach to: the main video, or - when the Scenes tab switcher is on TikTok, or the
    project is TikTok-only - the TikTok clips."""
    if scenes_source(root) == "edit":                    # F3: the scenes of an edit (written by the edit build, edit/scene_segments.json)
        lst = _read_json(os.path.join(root, "edit", "scene_segments.json"), [])
        if isinstance(lst, list):
            return [s for s in lst if isinstance(s, dict)]
    data = _read_json(os.path.join(root, "segments.json"), {})
    if isinstance(data, list):
        return [s for s in data if isinstance(s, dict)]
    yt = data.get("youtube") if isinstance(data, dict) else None
    out = [s for s in (yt or []) if isinstance(s, dict)]
    if isinstance(data, dict) and (not out or scenes_source(root) == "tiktok"):
        clips = _tiktok_clips(data)         # a TikTok-only project, or the switcher is on TikTok
        if clips:
            out = clips
    return out


def _tiktok_clips(data):
    """Every TikTok clip dict (a list, or {part: [clips]}), by reference, de-duplicated by id."""
    t = data.get("tiktok") if isinstance(data, dict) else None
    parts = {"tiktok": t} if isinstance(t, list) else (t if isinstance(t, dict) else {})
    seen, out = set(), []
    for clips in parts.values():
        for c in clips or []:
            if isinstance(c, dict) and c.get("id") and c["id"] not in seen:
                seen.add(c["id"])
                out.append(c)
    return out


def load_theme(root):
    """theme.json for the SCENES. The 'sound' key (Phase 4 sound theme) and the 'finish' key (R6 grade / vignette /
    grain) are left out on purpose: they must not make already-checked scenes look stale."""
    t = _read_json(os.path.join(root, THEME_FILE), {})
    return {k: v for k, v in t.items() if k not in ("sound", "finish")} if isinstance(t, dict) else {}


COMIC_KEYS = ("page", "focus", "panel", "panels")


def motion_key(seg):
    """R8: which field holds the Remotion scene brief. Normally "motion" (an object). In a comic recap
    "motion" is the camera move (a word like "push_in"), so the scene brief lives in "motion_scene"."""
    if not isinstance(seg, dict):
        return "motion"
    if isinstance(seg.get("motion_scene"), dict):
        return "motion_scene"
    if any(seg.get(k) is not None for k in COMIC_KEYS):
        return "motion_scene"
    return "motion"


def scene_motion(seg):
    """The scene-brief object of a segment, or None."""
    m = seg.get(motion_key(seg)) if isinstance(seg, dict) else None
    return m if isinstance(m, dict) else None


def _motion(seg):
    return scene_motion(seg) or {}


def wants_scene(seg):
    """True when this segment asks for a Claude-written scene: a motion brief, or scene.type == generated."""
    raw = seg.get("scene")
    if isinstance(raw, str) and raw.strip().lower() == "keywords":
        return False
    if isinstance(raw, dict) and str(raw.get("type") or "").lower() == "keywords":
        return False
    if isinstance(raw, dict) and str(raw.get("type") or "").lower() == "generated":
        return True
    return bool(str(_motion(seg).get("brief") or "").strip())


def forced_fallback(seg):
    raw = seg.get("scene")
    t = raw if isinstance(raw, str) else (raw.get("type") if isinstance(raw, dict) else "")
    return str(t or "").strip().lower() == "keywords"


def scene_file(seg, sid):
    raw = seg.get("scene")
    if isinstance(raw, dict) and raw.get("file"):
        return str(raw["file"]).replace("\\", "/")
    return f"{SCENES_DIR}/{sid}.tsx"


def brief_hash(seg, theme):
    """Changes when the brief, its data, its cost or the theme changes: the scene was written for the OLD one."""
    m = _motion(seg)
    key = [m.get("brief") or "", m.get("data") or {}, m.get("style_notes") or "", m.get("cost") or "", theme]
    if m.get("composition") or m.get("assets"):      # only when used, so scenes written before Phase 3.5 do not turn stale
        key += [m.get("composition") or "", m.get("assets") or []]
    tp = seg.get("theme") if isinstance(seg, dict) else None
    if isinstance(tp, dict) and tp:                  # only when used (R1): a segment theme patch changes how the scene must look
        key += [theme_patch(tp)[0]]
    return hashlib.sha256(json.dumps(key, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------
# per-segment overrides (R1): "captions" and "theme" patch on any segment
# --------------------------------------------------------------------
def caption_override(v):
    """Returns (value or None, message or None). value is one of SEG_CAPTIONS."""
    if v is None or v == "":
        return None, None
    if isinstance(v, bool):                      # captions: false / true are the obvious guesses
        return ("off" if not v else None), None
    t = str(v).strip().lower()
    if t in SEG_CAPTIONS:
        return t, None
    return None, f"captions '{v}' is not one of {', '.join(SEG_CAPTIONS)}; the film's caption style is used"


def theme_patch(v):
    """A segment's 'theme' patch: {accent, fonts{heading,body}, energy} (palette colours also accepted).
    Returns (patch dict, [messages]). Only what is valid is kept; the film theme stays the default."""
    if v is None:
        return {}, []
    if not isinstance(v, dict):
        return {}, ["theme must be an object like {\"accent\": \"#ff4d4d\", \"energy\": \"punchy\"}"]
    src = {k: v[k] for k in ("palette", "fonts", "energy") if k in v}
    msgs = []
    if "accent" in v:
        pal = dict(src.get("palette") or {}) if isinstance(src.get("palette"), dict) else {}
        pal["accent"] = v["accent"]
        src["palette"] = pal
    for k in v:
        if k not in ("accent", "palette", "fonts", "energy"):
            msgs.append(f"theme.{k}: a segment can only change accent, fonts and energy; ignored")
    out, m2 = clean_theme(src)
    out.pop("name", None)
    return out, msgs + m2


# --------------------------------------------------------------------
# pass 1: validate the script (plain messages Claude can act on)
# --------------------------------------------------------------------
def validate_script(obj):
    """Returns {"errors": [...], "warnings": [...], "motion": n, "segments": n}.
    Errors would break the scene engine for that segment; warnings are advice. Unknown fields are never a problem."""
    errors, warnings = [], []
    if isinstance(obj, list):
        yt, tt = obj, {}
    elif isinstance(obj, dict):
        yt, tt = obj.get("youtube") or [], obj.get("tiktok") or {}
    else:
        return {"errors": ["the script is not a JSON object"], "warnings": [], "motion": 0, "segments": 0}
    if not isinstance(yt, list):
        yt = []
    seen = set()
    n_motion = 0
    n_cues = 0
    n_assets = 0
    n_high = 0
    n = len([s for s in yt if isinstance(s, dict)])
    for i, seg in enumerate(yt):
        if not isinstance(seg, dict):
            errors.append(f"segment #{i + 1}: not an object")
            continue
        sid = str(seg.get("id") or f"#{i + 1}")
        if sid in seen:
            errors.append(f"segment {sid}: the id is used twice")
        seen.add(sid)
        if "id" in seg and not NAME_RE.match(str(seg["id"])):
            errors.append(f"segment {sid}: use only letters, digits, _ and - in the id (it becomes the scene file name)")
        mkey = motion_key(seg)
        m = seg.get(mkey)
        if m is not None:
            if not isinstance(m, dict):
                errors.append(f"segment {sid}: '{mkey}' must be an object like {{\"brief\": \"...\", \"data\": {{}}, \"cost\": \"low\"}}")
                m = {}
            brief = m.get("brief")
            if brief is None or not str(brief).strip():
                if m.get("data") is None or seg.get("scene") is None:
                    warnings.append(f"segment {sid}: '{mkey}' has no 'brief', so no scene will be written for it")
            else:
                n_motion += 1
                if len(str(brief)) > 600:
                    warnings.append(f"segment {sid}: the brief is very long ({len(str(brief))} characters); 1-3 sentences work best")
            if "data" in m and not isinstance(m["data"], dict):
                errors.append(f"segment {sid}: motion.data must be an object (for example {{\"value\": 70, \"label\": \"...\"}})")
            if m.get("cost") is not None and m.get("cost") not in COSTS:
                errors.append(f"segment {sid}: motion.cost must be low, medium or high (not '{m.get('cost')}')")
            if m.get("cost") == "high":
                warnings.append(f"segment {sid}: cost 'high' is slow on the laptop; keep it for one standout moment in the whole film")
            if m.get("style_notes") is not None and not isinstance(m.get("style_notes"), str):
                warnings.append(f"segment {sid}: motion.style_notes should be a short text")
            comp = m.get("composition")
            # comic segments (page / focus) and shot-only segments (the collected clip footage/<id>.mp4 arrives later) have a picture too
            has_pic = bool(seg.get("src") or seg.get("image") or seg.get("src_start") or seg.get("shot")
                           or any(seg.get(k) is not None for k in COMIC_KEYS))
            if comp is not None and str(comp).lower() not in COMPOSITIONS:
                errors.append(f"segment {sid}: motion.composition must be overlay, inset or replace (not '{comp}')")
            elif str(comp or "").lower() in ("overlay", "inset") and not has_pic:
                warnings.append(f"segment {sid}: composition '{comp}' needs footage, but the segment has no src / src_start / image; it will be drawn as 'replace'")
            elif str(comp or "").lower() == "replace" and has_pic:
                warnings.append(f"segment {sid}: composition 'replace' hides this segment's footage; use 'overlay' to draw on it")
            if m.get("assets") is not None:
                try:
                    import sceneassets as _sa
                    _reqs, probs = _sa.parse(m)
                    for pr in probs:
                        warnings.append(f"segment {sid}: {pr}")
                    n_assets += len(_reqs)
                except Exception:
                    pass
            if m.get("cost") == "high":
                n_high += 1
        sc = seg.get("scene")
        if sc is not None:
            t = sc if isinstance(sc, str) else (sc.get("type") if isinstance(sc, dict) else None)
            if str(t or "").strip().lower() not in FIXED_SCENES:
                errors.append(f"segment {sid}: unknown scene type '{t}' (use keywords or generated)")
        if seg.get("captions") is not None:
            _v, _msg = caption_override(seg.get("captions"))
            if _msg:
                warnings.append(f"segment {sid}: {_msg}")
        if seg.get("theme") is not None:
            _p, _msgs = theme_patch(seg.get("theme"))
            for _m in _msgs:
                warnings.append(f"segment {sid}: {_m}")
        tr = seg.get("transition")
        if tr is not None and str(tr).lower() not in TRANSITIONS:
            errors.append(f"segment {sid}: unknown transition '{tr}' (use {', '.join(TRANSITIONS)})")
        if seg.get("sfx") not in (None, "", []):          # Phase 4: scripted sound cues (never blocks a render)
            try:
                import sfx as _sfx
                cues, probs = _sfx.parse_cues(seg)
                n_cues += len(cues)
                for p in probs:
                    warnings.append(f"segment {sid}: {p}")
            except Exception:
                pass
    if n and n_motion > max(1, round(n / 3 + 0.5)):
        warnings.append(f"{n_motion} of {n} segments have a motion brief; about a third at most keeps the film varied and the render fast")
    if n_high > max(1, min(2, round(n / 8))):
        warnings.append(f"{n_high} scenes with cost 'high': keep it to about one in eight (never more than two); the laptop renders them slowly")
    if n_assets > 24:
        warnings.append(f"{n_assets} stills for the film is a lot (limit 24); the rest are ignored")
    if n and n_cues > max(3, round(n * 0.4)):
        warnings.append(f"{n_cues} scripted sound cues for {n} segments is a lot; keep the big sounds for the big beats (the automatic ones already cover transitions and titles)")
    if yt and isinstance(yt[0], dict) and _motion(yt[0]).get("brief"):
        warnings.append("the first segment has a motion scene; that is fine for a hook, but make sure the film still opens with a strong line")
    if isinstance(tt, dict):
        tm = sum(1 for part in tt.values() if isinstance(part, list) for s in part if isinstance(s, dict) and _motion(s).get("brief"))
        if tm:
            warnings.append(f"{tm} TikTok segment(s) have a motion brief; custom scenes are only used in the main (youtube) video for now")
    return {"errors": errors, "warnings": warnings, "motion": n_motion, "segments": n}


# --------------------------------------------------------------------
# theme.json from Claude's "theme" key
# --------------------------------------------------------------------
def clean_theme(t):
    """Returns (theme dict, [messages]). Keeps only known keys with valid values."""
    msgs = []
    if not isinstance(t, dict):
        return {}, ["theme must be an object"]
    out = {}
    if isinstance(t.get("name"), str) and t["name"].strip():
        out["name"] = t["name"].strip()[:60]
    pal = t.get("palette")
    if isinstance(pal, dict):
        p = {}
        for k in PALETTE_KEYS:
            v = pal.get(k)
            if v is None:
                continue
            if isinstance(v, str) and HEX_RE.match(v.strip()):
                p[k] = v.strip()
            else:
                msgs.append(f"theme.palette.{k}: '{v}' is not a #rrggbb colour; ignored")
        for k in pal:
            if k not in PALETTE_KEYS:
                msgs.append(f"theme.palette.{k}: unknown colour name; ignored")
        if p:
            out["palette"] = p
    fonts = t.get("fonts")
    if isinstance(fonts, dict):
        f = {k: str(v)[:160] for k, v in fonts.items() if k in ("heading", "body") and isinstance(v, str) and v.strip()}
        if f:
            out["fonts"] = f
    if t.get("energy") is not None:
        if t["energy"] in ENERGIES:
            out["energy"] = t["energy"]
        else:
            msgs.append(f"theme.energy: '{t['energy']}' is not calm, punchy or chaotic; ignored")
    if t.get("sound") is not None:
        if str(t["sound"]).lower() in SOUND_THEMES:
            out["sound"] = str(t["sound"]).lower()
        else:
            msgs.append(f"theme.sound: '{t['sound']}' is not {', '.join(SOUND_THEMES)}; ignored")
    if isinstance(t.get("grain"), (int, float)) and not isinstance(t.get("grain"), bool):
        out["grain"] = max(0.0, min(1.0, float(t["grain"])))
    if isinstance(t.get("mood"), str):
        out["mood"] = t["mood"][:200]
    if t.get("finish") is not None:                  # R6: film-level grade / vignette / grain
        import finish as _finish
        fin, fm = _finish.clean_finish(t["finish"])
        msgs += fm
        if fin:
            out["finish"] = fin
    return out, msgs


def apply_theme(root, obj):
    """Writes theme.json from the script's top-level 'theme'. Never overwrites a theme the user edited by hand:
    in that case the proposal goes to theme.proposed.json. Returns a list of plain messages."""
    if not isinstance(obj, dict) or "theme" not in obj:
        return []
    theme, msgs = clean_theme(obj.get("theme"))
    if not theme:
        return msgs + ["the script's 'theme' had nothing usable; theme.json was not changed"]
    path = os.path.join(root, THEME_FILE)
    old = _read_json(path, None) if os.path.exists(path) else None
    if old is not None and old.get("_source") != "claude":
        _write_json(os.path.join(root, THEME_PROPOSED_FILE), dict(theme, _source="claude"))
        return msgs + [f"{THEME_FILE} already exists (made or edited by you), so it was kept. Claude's proposal is in "
                       f"{THEME_PROPOSED_FILE}; delete {THEME_FILE} and re-import to use the proposal."]
    if old is not None:                          # a restore of one scene file cannot bring an older palette back: keep every theme
        try:
            hist = os.path.join(root, "theme_history")
            os.makedirs(hist, exist_ok=True)
            _write_json(os.path.join(hist, "theme_" + time.strftime("%Y%m%d_%H%M%S") + ".json"), old)
            msgs = msgs + ["the previous theme.json was saved in theme_history/ (restoring a scene version does not restore the theme)"]
        except OSError:
            pass
    _write_json(path, dict(theme, _source="claude"))
    return msgs + [f"theme '{theme.get('name', 'unnamed')}' saved to {THEME_FILE}"]


# --------------------------------------------------------------------
# status of every scene request
# --------------------------------------------------------------------
def _frames_of(report_entry):
    return [f.replace("\\", "/") for f in (report_entry or {}).get("frames", []) if "_portrait" not in f][:4]


def status(root):
    """One row per segment that wants a generated scene (or has a brief):
    state = missing | stale | ready | ok | failed | blocked | unchecked | fallback."""
    theme = load_theme(root)
    record = _read_json(os.path.join(root, RECORD_FILE), {})
    report = _read_json(os.path.join(root, REPORT_FILE), {}).get("scenes", {})
    tl = _read_json(os.path.join(root, "timeline.json"), {})
    dur = {s.get("id"): (s.get("durationFrames") or 0) / float(tl.get("fps") or 24) for s in tl.get("segments", [])} if tl else {}
    rows = []
    for seg in youtube_segments(root):
        sid = str(seg.get("id") or "")
        if not sid:
            continue
        m = _motion(seg)
        fb = forced_fallback(seg)
        if not (wants_scene(seg) or (fb and m.get("brief"))):
            continue
        rel = scene_file(seg, sid)
        exists = os.path.isfile(os.path.join(root, rel.replace("/", os.sep)))
        rec = record.get(sid)
        rep = report.get(sid)
        msg = ""
        if fb:
            state, msg = "fallback", "you chose the keywords scene for this segment"
        elif not exists:
            state, msg = "missing", "scene not written yet (pass 2)"
        elif rec and rec.get("hash") != brief_hash(seg, theme):
            state, msg = "stale", "the brief, data or theme changed after this scene was written"
        elif rep:
            state = rep.get("status") or "unchecked"
            msg = rep.get("message") or ""
        else:
            state, msg = "ready", "written, not checked yet"
        rows.append({
            "id": sid, "brief": str(m.get("brief") or ""), "cost": m.get("cost") or (rep or {}).get("cost") or "",
            "composition": str(m.get("composition") or ""), "file": rel, "exists": exists, "state": state, "message": _short(msg, 220),
            "frames": _frames_of(rep) if state in ("ok", "failed") else [],
            "warnings": [_short(w, 160) for w in (rep or {}).get("warnings", [])][:3],
            "seconds": round(dur.get(sid, 0), 1) or None, "text": _short(seg.get("narration") or "", 160),
        })
    return rows


# --------------------------------------------------------------------
# pass 2: the scene-authoring prompt
# --------------------------------------------------------------------
def _find_remotion(base):
    d = os.path.join(base, "remotion")
    return d if os.path.isdir(d) else None


def _example_sources(base):
    d = _find_remotion(base)
    out = []
    if not d:
        return out
    for name in ("stat_ring", "timeline_reveal", "quote_moment", "pip_commentary", "layered_reveal", "pin_diagram", "title_segment"):
        p = os.path.join(d, "scenes_examples", name + ".tsx")
        if os.path.isfile(p):
            out.append((name, _read_text(p).strip()))
    return out


def _prompt_template(root, base):
    for folder in (root, os.path.join(base, "_template")):
        p = os.path.join(folder, PROMPT_TEMPLATE)
        if os.path.isfile(p):
            return _read_text(p)
    return ("Write one Remotion scene (.tsx) for each brief below. Send each as its own code block whose first line is "
            "// FILE: scenes/<id>.tsx . Follow the contract.\n\n{{THEME}}\n\n{{SCENES}}\n\n{{CONTRACT}}\n\n{{EXAMPLES}}\n")


def _est_seconds(text):
    return max(2.0, round(len(str(text).split()) / 2.5, 1))


def build_prompt(root, base, only=None, force=False):
    """Builds the pass-2 prompt. Scenes that are already written and still match their brief are skipped unless force.
    only = list of segment ids to restrict to. Returns {"text", "count", "skipped": [ids], "ids": [ids]} and writes
    SCENE_AUTHORING_PROMPT.txt."""
    segs = youtube_segments(root)
    theme = load_theme(root)
    rows = {r["id"]: r for r in status(root)}
    tl = _read_json(os.path.join(root, "timeline.json"), {})
    fps = float(tl.get("fps") or 24) if tl else 24.0
    tl_dur = {s.get("id"): (s.get("durationFrames") or 0) / fps for s in tl.get("segments", [])} if tl else {}
    tl_kind = {s.get("id"): s.get("kind") for s in tl.get("segments", [])} if tl else {}
    ids_all = [str(s.get("id")) for s in segs]
    todo, skipped = [], []
    for seg in segs:
        sid = str(seg.get("id") or "")
        r = rows.get(sid)
        if not r or r["state"] == "fallback" or not _motion(seg).get("brief"):
            continue
        if only and sid not in only:
            continue
        if not force and not only and r["state"] in ("ok", "ready", "unchecked"):
            skipped.append(sid)
            continue
        todo.append(seg)
    if not todo:
        return {"text": "", "count": 0, "skipped": skipped, "ids": []}

    blocks = []
    for seg in todo:
        sid = str(seg["id"])
        m = _motion(seg)
        idx = ids_all.index(sid)
        secs = tl_dur.get(sid) or _est_seconds(seg.get("narration") or seg.get("subtitle") or "")
        lines = [f"=== SCENE {sid}   file: scenes/{sid}.tsx ===",
                 f"Length: about {secs:.1f} s ({'measured from the voice-over' if tl_dur.get(sid) else 'estimated from the narration'}); "
                 "it must still work at any length.",
                 f"Brief: {m.get('brief')}"]
        if m.get("data"):
            lines.append("Data (arrives as `props`): " + json.dumps(m["data"], ensure_ascii=False))
        if m.get("style_notes"):
            lines.append("Style notes: " + str(m["style_notes"]))
        _tp = theme_patch(seg.get("theme"))[0]
        if _tp:
            lines.append("Theme patch for THIS scene (use it over the film theme): " + json.dumps(_tp, ensure_ascii=False))
        comp = str(m.get("composition") or "").lower()
        kind = tl_kind.get(sid)
        has_pic = (kind in ("video", "image", "comic")) if kind else bool(seg.get("src") or seg.get("image") or seg.get("src_start"))
        if comp not in COMPOSITIONS:
            comp = "overlay" if has_pic else "replace"
        if comp != "replace" and not has_pic:
            comp = "replace"
        lines.append({"overlay": "Composition: OVERLAY. The segment's footage plays under your scene (SceneFrame is only a scrim, no background). "
                                 "Draw ON the picture. Export `camera` to push in / grade the footage when it helps.",
                      "inset": "Composition: INSET. Your scene has its own background and places the footage itself with <Footage> "
                               "(in a frame, shape or window).",
                      "replace": "Composition: REPLACE. Your scene is the whole picture (<Footage> draws nothing)."}[comp])
        if m.get("assets"):
            try:
                import sceneassets as _sa
                reqs, _p = _sa.parse(m)
            except Exception:
                reqs = []
            if reqs:
                desc = []
                for rq in reqs:
                    how = (f"image {rq['name']}" if rq["kind"] == "image" else
                           f"a frame of this segment's clip at {rq['t']:.1f}s" if rq["kind"] == "clip_at" else f"a frame of the film at {rq['t']:.0f}s")
                    desc.append(f"{rq['id']} ({how})")
                lines.append("Stills you may draw with <Still id=\"...\" />: " + "; ".join(desc) + ". Each can be missing: check assets.<id>?.ok.")
        lines.append("Cost budget: " + (m.get("cost") if m.get("cost") in COSTS else "low"))
        lines.append("Narration over it: " + json.dumps(str(seg.get("narration") or seg.get("subtitle") or ""), ensure_ascii=False))
        if seg.get("chapter"):
            lines.append("Chapter: " + str(seg["chapter"]))
        for label, j in (("Before it", idx - 1), ("After it", idx + 1)):
            if 0 <= j < len(segs):
                nb = segs[j]
                nbm = _motion(nb)
                what = ("custom scene: " + _short(nbm.get("brief"), 90)) if nbm.get("brief") else "footage"
                lines.append(f"{label} ({nb.get('id')}): {what}; narration: " + json.dumps(_short(nb.get("narration") or "", 90), ensure_ascii=False))
        blocks.append("\n".join(lines))

    theme_txt = json.dumps({k: v for k, v in theme.items() if not k.startswith("_")}, indent=2, ensure_ascii=False) if theme else \
        "(no theme.json yet: use the default theme and rely on theme.palette / theme.fonts at run time, never fixed colours)"
    try:
        import scenes as _scenes
        contract = _scenes.read_contract(_find_remotion(base))
        style = _scenes.read_contract(None) or ""
        sg = _read_text(os.path.join(_find_remotion(base) or "", "kit", "STYLE_GUIDE.md")) if _find_remotion(base) else ""
        style = sg
    except Exception:
        contract, style = "", ""
    ex = "\n\n".join(f"--- reference scene: {n}.tsx ---\n```tsx\n{src}\n```" for n, src in _example_sources(base))
    film = ""
    try:
        proj = _read_json(os.path.join(root, "project.json"), {})
        film = str(proj.get("topic") or proj.get("title") or "")
    except Exception:
        pass
    tpl = _prompt_template(root, base)
    if "{{STYLE}}" not in tpl:                      # a project made before Phase 3.5 keeps its old template copy
        tpl = tpl.rstrip() + "\n\nSTYLE GUIDE (design advice: follow it, it is why the film will not look like a slideshow)\n{{STYLE}}\n"
    text = (tpl.replace("{{FILM}}", film or "(not named)")
               .replace("{{COUNT}}", str(len(todo)))
               .replace("{{THEME}}", theme_txt)
               .replace("{{SCENES}}", "\n\n".join(blocks))
               .replace("{{CONTRACT}}", contract.strip() or "(CONTRACT.md was not found next to Recap Studio)")
               .replace("{{STYLE}}", style.strip() or "(no style guide found)")
               .replace("{{EXAMPLES}}", ex or "(reference scenes not found)"))
    with open(os.path.join(root, PROMPT_FILE), "w", encoding="utf-8") as f:
        f.write(text)
    return {"text": text, "count": len(todo), "skipped": skipped, "ids": [str(s["id"]) for s in todo]}


# --------------------------------------------------------------------
# pass 2: import Claude's reply
# --------------------------------------------------------------------
FENCE_RE = re.compile(r"(?P<before>[^\n]*(?:\n[^\n]*){0,2}?)\n?```[^\n]*\n(?P<code>.*?)\n?```", re.S)
FILE_LINE_RE = re.compile(r"^\s*(?://|/\*+|#)?\s*FILE\s*:\s*([^\s*]+)", re.I)
PATH_RE = re.compile(r"([A-Za-z0-9_\-./\\]+\.tsx)")


def _looks_like_scene(code):
    return "export default" in code or "import " in code


def parse_reply(text):
    """Finds the scene files in a pasted Claude reply: [(relative path, code), ...].
    A code block belongs to the file named by '// FILE: scenes/x.tsx' as its first line, or by a path on the line(s) above it.
    A reply without any code fences is also understood when every scene starts with a '// FILE:' line."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    found = []
    for m in FENCE_RE.finditer(text):
        code = m.group("code").strip("\n")
        stripped = code.lstrip()
        first = stripped.split("\n", 1)[0] if stripped else ""
        fm = FILE_LINE_RE.match(first)
        path = None
        if fm:
            path = fm.group(1)
            code = stripped.split("\n", 1)[1] if "\n" in stripped else ""
        else:
            before = [ln for ln in m.group("before").split("\n") if ln.strip()]
            for ln in reversed(before[-2:]):
                pm = PATH_RE.search(ln)
                if pm:
                    path = pm.group(1)
                    break
        if path and _looks_like_scene(code):
            found.append((path.replace("\\", "/"), code.strip("\n") + "\n"))
    if found:
        return found
    # no fences: split on the FILE marker lines
    parts = re.split(r"(?m)^[ \t]*//[ \t]*FILE[ \t]*:[ \t]*(\S+)[ \t]*$", text)
    for i in range(1, len(parts) - 1, 2):
        code = parts[i + 1].strip("\n")
        if _looks_like_scene(code):
            found.append((parts[i].replace("\\", "/"), code + "\n"))
    return found


def import_reply(root, text):
    """Saves the scenes in a pasted reply (fenced '// FILE:' blocks, the old format) into scenes/. See apply_scene_files."""
    if re.search(r"(?mi)^[ \t>*`_#-]*={3,}[ \t]*(FILE|RECAP-REPLY)\b", text or ""):   # the one-block format (R2): packs.py reads it
        try:
            import packs
            return packs.import_text(root, None, text)
        except ImportError:
            pass
    files = parse_reply(text)
    if not files:
        return {"imported": [], "new": [], "changed": [], "unchanged": [], "warnings": [],
                "skipped": [("(reply)", "no scene code blocks were found; each scene must be its own ``` code block with "
                                        "'// FILE: scenes/<id>.tsx' as its first line")]}
    return apply_scene_files(root, files)


def apply_scene_files(root, files):
    """files = [(relative path, code), ...]. Writes scenes/<id>.tsx for each. A file identical to the one on disk is left alone
    ('unchanged'); a different one replaces it and the old version goes to scenes/_old/.
    Returns {"imported": [ids new+changed], "new": [ids], "changed": [ids], "unchanged": [ids],
             "skipped": [(name, why)], "warnings": [...]}."""
    segs = {str(s.get("id")): s for s in youtube_segments(root) if s.get("id")}
    theme = load_theme(root)
    record = _read_json(os.path.join(root, RECORD_FILE), {})
    res = {"imported": [], "new": [], "changed": [], "unchanged": [], "skipped": [], "warnings": []}
    # a scene that appears twice: the last version wins
    last = {}
    order = []
    for rel, code in files:
        base_name = os.path.basename(str(rel).replace("\\", "/"))
        sid = base_name[:-4] if base_name.lower().endswith(".tsx") else base_name
        if not NAME_RE.match(sid) or not base_name.lower().endswith(".tsx"):
            res["skipped"].append((base_name, "the file name may only contain letters, digits, _ and - and must end in .tsx"))
            continue
        if sid in last:
            res["warnings"].append(f"{sid}: appeared twice in the reply; the last version was kept")
        else:
            order.append(sid)
        last[sid] = code
    for sid in order:
        code = last[sid]
        if len(code.encode("utf-8")) > MAX_SCENE_BYTES:
            res["skipped"].append((sid + ".tsx", f"too large ({len(code) // 1000} KB); a scene should be a few KB"))
            continue
        if "export default" not in code:
            res["warnings"].append(f"{sid}: no 'export default'; the check will reject it")
        if sid not in segs:
            res["warnings"].append(f"{sid}: no segment has this id in the script; saved anyway, but nothing uses it")
        dest_dir = os.path.join(root, SCENES_DIR)
        os.makedirs(dest_dir, exist_ok=True)
        dest = os.path.join(dest_dir, sid + ".tsx")
        existed = os.path.isfile(dest)
        if existed:
            old = _read_text(dest)
            if old.replace("\r\n", "\n").strip() == code.replace("\r\n", "\n").strip():
                res["unchanged"].append(sid)
                continue
            old_dir = os.path.join(dest_dir, "_old")
            os.makedirs(old_dir, exist_ok=True)
            stamp, k = time.strftime('%Y%m%d-%H%M%S'), 0
            keep = os.path.join(old_dir, f"{sid}.{stamp}.tsx")
            while os.path.exists(keep):                  # two replacements within one second must not overwrite a backup (extra)
                k += 1
                keep = os.path.join(old_dir, f"{sid}.{stamp}_{k}.tsx")
            shutil.copyfile(dest, keep)
        with open(dest, "w", encoding="utf-8", newline="\n") as f:
            f.write(code)
        if sid in segs:
            record[sid] = {"hash": brief_hash(segs[sid], theme), "when": time.strftime("%Y-%m-%d %H:%M:%S")}
        res["changed" if existed else "new"].append(sid)
        res["imported"].append(sid)
    _write_json(os.path.join(root, RECORD_FILE), record)
    return res


# --------------------------------------------------------------------
# per-scene actions from the UI
# --------------------------------------------------------------------
def _save_segments(root, mutate):
    path = os.path.join(root, "segments.json")
    data = _read_json(path, None)
    if data is None:
        return False
    yt = data if isinstance(data, list) else data.get("youtube", [])
    if isinstance(data, dict):
        yt = list(yt or []) + _tiktok_clips(data)         # scene / sfx edits also reach TikTok clips
    changed = False
    for seg in yt:
        if isinstance(seg, dict) and mutate(seg):
            changed = True
    if changed:
        if os.path.exists(path):
            shutil.copyfile(path, path + ".bak")
        _write_json(path, data)
    return changed


def action(root, sid, what):
    """what = fallback (use the keywords scene) | unfallback (use the written scene again) | retry (re-check it)
    | discard (delete the written scene so pass 2 writes it again). Returns a plain message."""
    sid = str(sid)
    if what == "fallback":
        def f(seg):
            if str(seg.get("id")) != sid:
                return False
            seg["scene"] = "keywords"
            return True
        return "Using the keywords scene for " + sid if _save_segments(root, f) else "segment not found"
    if what == "unfallback":
        def f(seg):
            if str(seg.get("id")) != sid or "scene" not in seg:
                return False
            if forced_fallback(seg):
                del seg["scene"]
                return True
            return False
        _save_segments(root, f)
        return "The written scene will be used again for " + sid
    if what in ("retry", "discard"):
        cache_path = os.path.join(root, SCENES_DIR, "_cache.json")
        cache = _read_json(cache_path, {})
        if isinstance(cache.get("scenes"), dict) and sid in cache["scenes"]:
            del cache["scenes"][sid]
            _write_json(cache_path, cache)
        if what == "discard":
            p = os.path.join(root, SCENES_DIR, sid + ".tsx")
            if os.path.isfile(p):
                os.makedirs(os.path.join(root, SCENES_DIR, "_old"), exist_ok=True)
                shutil.move(p, os.path.join(root, SCENES_DIR, "_old", f"{sid}.{time.strftime('%Y%m%d-%H%M%S')}.tsx"))
            rec = _read_json(os.path.join(root, RECORD_FILE), {})
            rec.pop(sid, None)
            _write_json(os.path.join(root, RECORD_FILE), rec)
            return "Scene file moved to scenes/_old; it will be written again in the next pass-2 prompt"
        return "It will be checked again next time you run 'Check scenes'"
    return "unknown action"


def fix_prompt_text(root):
    return _read_text(os.path.join(root, FIX_PROMPT_FILE))


# --------------------------------------------------------------------
# demo briefs: test the real Claude round trip without a film
# --------------------------------------------------------------------
DEMO_BRIEFS = [   # one per composition (Phase 3.5): overlay, inset, replace + a still
    {"brief": "A huge percentage lands ON the footage while the picture pushes in and loses its colour; a thin ring fills beside it and the label appears underneath.",
     "data": {"value": 70, "label": "of viewers never finish the film"}, "cost": "medium", "composition": "overlay"},
    {"brief": "The footage sits in a slanted frame on one side while three events lock in one after another along a line on the other side.",
     "data": {"events": [{"label": "The heist", "when": "Day 1"}, {"label": "The betrayal", "when": "Day 4"}, {"label": "The chase", "when": "Day 6"}]},
     "cost": "medium", "composition": "inset"},
    {"brief": "Over a dark still from the film, two bars grow side by side to compare the hero's and the villain's body count, a bold number counting up above each.",
     "data": {"left": {"label": "Hero", "value": 3}, "right": {"label": "Villain", "value": 27}}, "cost": "medium", "composition": "replace",
     "assets": [{"id": "hero", "clip_at": 1.0}]},
]
DEMO_THEME = {"name": "demo noir", "palette": {"bg": "#0d0b10", "bg2": "#241a2e", "fg": "#f3eee6", "muted": "#9a8fa8",
              "accent": "#ff6b35", "accent2": "#3ec7c2", "good": "#6ee7a0", "bad": "#ff4d6d"}, "energy": "punchy"}


DEMO_SFX = {  # (segment index, cue) - five scripted cues + one nobody can match, to show the skipped-cue message
    0: [{"cue": "door slam", "at": "start", "vol": 0.9}],
    1: [{"cue": "heartbeat", "at": "mid", "vol": 0.7}],
    2: [{"cue": "glitch", "at": 1.0, "vol": 0.7}, {"cue": "dragon roar", "at": "start", "vol": 0.8}],
    3: [{"cue": "camera shutter", "at": "start", "vol": 0.8}],
    4: [{"cue": "riser", "at": "end", "vol": 0.7}],
}


def demo_sfx_cues(root):
    """Adds five scripted sfx cues (and one that cannot be matched on purpose) to the first segments."""
    path = os.path.join(root, "segments.json")
    data = _read_json(path, None)
    yt = data if isinstance(data, list) else (data.get("youtube") if isinstance(data, dict) else None)
    segs = [s for s in (yt or []) if isinstance(s, dict)]
    if len(segs) < 5:
        return "This needs a project with at least 5 segments (use the demo / test media project)."
    shutil.copyfile(path, path + ".bak")
    for i, cues in DEMO_SFX.items():
        segs[i]["sfx"] = json.loads(json.dumps(cues))
    _write_json(path, data)
    return ("Added 5 scripted sound cues (door slam, heartbeat, glitch, camera shutter, riser) and one 'dragon roar' that the "
            "built-in library cannot match (it shows how a skipped cue is reported; with a Freesound key it is fetched).")


def demo_briefs(root):
    """Adds three motion briefs (no scene files) and a demo theme to the project's first segments."""
    path = os.path.join(root, "segments.json")
    data = _read_json(path, None)
    yt = None
    if isinstance(data, list):
        yt = data
    elif isinstance(data, dict) and isinstance(data.get("youtube"), list):
        yt = data["youtube"]
    segs = [s for s in (yt or []) if isinstance(s, dict)]
    if len(segs) < 3:
        return "This needs a project with at least 3 segments (use the demo / test media project)."
    shutil.copyfile(path, path + ".bak")
    pick = [1, 3, 5] if len(segs) >= 6 else [0, 1, 2]
    for n, i in zip(DEMO_BRIEFS, pick):
        segs[i][motion_key(segs[i])] = json.loads(json.dumps(n))
        if forced_fallback(segs[i]):
            del segs[i]["scene"]
    _write_json(path, data)
    msgs = apply_theme(root, {"theme": DEMO_THEME})
    ids = ", ".join(str(segs[i].get("id")) for i in pick)
    return (f"Added 3 motion briefs ({ids}) and a demo theme. {' '.join(msgs)} "
            "Now: Scenes tab, copy the scene-authoring prompt and paste it to Claude.")
