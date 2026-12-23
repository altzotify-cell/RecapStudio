#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""G3: Freestyle presets & project start-screen settings (stdlib only).

Presets are pure config values (captions style, fit mode, default voice, starter brief prompt, start mode).
Switch: config.json  edit.freestyle.enabled  (default true). Off = Freestyle tab / preset actions refuse cleanly.
"""
import copy
import json
import os

MODES = ("brief_first", "voice_first")
ASPECTS = ("16:9", "9:16")

PRESETS = {
    "promo": {
        "id": "promo",
        "name": "Promo / launch",
        "mode": "brief_first",
        "tagline": "Fast 30-60s product or channel promo with punchy visuals and big captions.",
        "defaults": {
            "captions": {"enabled": True, "style": "oneword", "position": "bottom", "size": 1.1},
            "edit": {"fit": "fill", "image_seconds": 3.0},
            "transitions": {"enabled": True, "auto": "cut"},
        },
        "voice": "tts:edge",
        "brief_template": (
            "A punchy 45-second promo video. Open with a bold hook in the first 3 seconds, "
            "show 3 concrete benefits with quick visual cuts, and end with a clear call to action."
        ),
        "default_layout": "screen_face",
    },
    "tutorial": {
        "id": "tutorial",
        "name": "Tutorial / screen walkthrough",
        "mode": "voice_first",
        "tagline": "Your facecam over a screen recording with zooms, highlights, and clean captions.",
        "defaults": {
            "captions": {"enabled": True, "style": "clean", "position": "bottom", "size": 0.95},
            "edit": {"fit": "blur-fill", "image_seconds": 4.0},
            "transitions": {"enabled": True, "auto": "cut"},
        },
        "voice": "",
        "brief_template": (
            "A clear step-by-step tutorial walkthrough. Keep my voice from the recording, "
            "show the screen full-size with my face in a bottom-right bubble, and zoom in on key clicks."
        ),
        "default_layout": "screen_face",
    },
    "explainer": {
        "id": "explainer",
        "name": "Explainer",
        "mode": "brief_first",
        "tagline": "60-90s visual explainer mixing narration, sourced clips/images, and karaoke captions.",
        "defaults": {
            "captions": {"enabled": True, "style": "karaoke", "position": "bottom", "size": 1.0},
            "edit": {"fit": "blur-fill", "image_seconds": 4.0},
            "transitions": {"enabled": True, "auto": "cut"},
        },
        "voice": "tts:edge",
        "brief_template": (
            "A 60-second explainer video that breaks down one clear idea in 3 short steps. "
            "Use concrete visual metaphors and one picture or clip per narration line."
        ),
        "default_layout": "split",
    },
    "talking_head": {
        "id": "talking_head",
        "name": "Talking head + b-roll",
        "mode": "voice_first",
        "tagline": "Your own voice and facecam as the spine, cut tight with b-roll and pill captions.",
        "defaults": {
            "captions": {"enabled": True, "style": "pill", "position": "bottom", "size": 1.0},
            "edit": {"fit": "fill", "image_seconds": 3.5},
            "transitions": {"enabled": True, "auto": "cut"},
        },
        "voice": "",
        "brief_template": (
            "Tighten my talking-head recording by removing pauses and retakes, keep my original voice, "
            "and drop in relevant b-roll on V2 to illustrate key points."
        ),
        "default_layout": "face_only",
    },
}

PRESET_ORDER = ("promo", "tutorial", "explainer", "talking_head")


def _cfg_path(root):
    return os.path.join(root, "config.json")


def _read_cfg(root):
    try:
        with open(_cfg_path(root), encoding="utf-8-sig") as f:
            c = json.load(f)
        return c if isinstance(c, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_cfg(root, cfg):
    with open(_cfg_path(root), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def settings(root_or_cfg):
    """config.json edit.freestyle block with safe defaults."""
    cfg = root_or_cfg if isinstance(root_or_cfg, dict) else _read_cfg(root_or_cfg)
    ed = cfg.get("edit") if isinstance(cfg.get("edit"), dict) else {}
    fs = ed.get("freestyle") if isinstance(ed.get("freestyle"), dict) else {}
    mode = fs.get("mode") if fs.get("mode") in MODES else "brief_first"
    aspect = fs.get("aspect") if fs.get("aspect") in ASPECTS else "16:9"
    preset = fs.get("preset") if fs.get("preset") in PRESETS else ""
    return {
        "enabled": fs.get("enabled", True) is not False,
        "mode": mode,
        "aspect": aspect,
        "preset": preset,
    }


def _merge(dst, src):
    changed = []
    for k, v in src.items():
        if isinstance(v, dict):
            sub = dst.get(k) if isinstance(dst.get(k), dict) else {}
            dst[k] = sub
            for c in _merge(sub, v):
                changed.append(f"{k}.{c}")
        else:
            if dst.get(k) != v:
                dst[k] = copy.deepcopy(v)
                changed.append(k)
    return changed


def apply_preset(root, preset_id, overwrite_brief=False):
    """Apply a Freestyle preset's config values (+ starter brief when brief_first and brief is empty).
    Returns {"ok": True, "preset": preset_id, "changed": [...], "brief_prefilled": bool} or {"error": ...}."""
    st = settings(root)
    if not st["enabled"]:
        return {"error": "Freestyle is switched off (config.json edit.freestyle.enabled = false)."}
    p = PRESETS.get(str(preset_id or "").strip())
    if not p:
        return {"error": f"Unknown Freestyle preset: {preset_id!r}. Choose one of: {', '.join(PRESET_ORDER)}."}
    cfg = _read_cfg(root)
    changed = _merge(cfg, p["defaults"])
    ed = cfg.setdefault("edit", {})
    if ed.get("enabled") is not True:
        ed["enabled"] = True
        changed.append("edit.enabled")
    fs = ed.setdefault("freestyle", {})
    fs["enabled"] = True
    fs["preset"] = p["id"]
    fs["mode"] = p["mode"]
    if fs.get("aspect") not in ASPECTS:
        fs["aspect"] = "16:9"
    _write_cfg(root, cfg)

    brief_prefilled = False
    try:
        import freestyle_brief as FB
        if FB.settings(cfg)["enabled"]:
            b = FB.load(root)
            if p["mode"] == "brief_first" and (overwrite_brief or not (b.get("brief") or "").strip()):
                FB.set_brief(root, p["brief_template"], p.get("voice") or b.get("voice") or "tts:edge")
                brief_prefilled = True
            elif p.get("voice") and not (b.get("voice") or "").strip():
                FB.set_brief(root, b.get("brief") or "", p["voice"])
    except Exception:
        pass
    return {"ok": True, "preset": p["id"], "mode": p["mode"], "changed": changed, "brief_prefilled": brief_prefilled}


def set_mode(root, mode):
    """Set the Freestyle start mode (brief_first | voice_first) and enable the Edit module."""
    st = settings(root)
    if not st["enabled"]:
        return {"error": "Freestyle is switched off (config.json edit.freestyle.enabled = false)."}
    if mode not in MODES:
        return {"error": f"Unknown start mode: {mode!r}. Use 'brief_first' or 'voice_first'."}
    cfg = _read_cfg(root)
    ed = cfg.setdefault("edit", {})
    ed["enabled"] = True
    fs = ed.setdefault("freestyle", {})
    fs["enabled"] = True
    fs["mode"] = mode
    if fs.get("aspect") not in ASPECTS:
        fs["aspect"] = "16:9"
    _write_cfg(root, cfg)
    return {"ok": True, "mode": mode}


def set_aspect(root, aspect):
    """Set the Freestyle target aspect ratio ('16:9' | '9:16')."""
    st = settings(root)
    if not st["enabled"]:
        return {"error": "Freestyle is switched off (config.json edit.freestyle.enabled = false)."}
    if aspect not in ASPECTS:
        return {"error": f"Unknown aspect ratio: {aspect!r}. Use '16:9' or '9:16'."}
    cfg = _read_cfg(root)
    ed = cfg.setdefault("edit", {})
    fs = ed.setdefault("freestyle", {})
    fs["enabled"] = True
    fs["aspect"] = aspect
    _write_cfg(root, cfg)
    return {"ok": True, "aspect": aspect}


def view(root, cfg=None):
    """Data for the Freestyle tab."""
    st = settings(cfg if isinstance(cfg, dict) else root)
    items = []
    for pid in PRESET_ORDER:
        p = PRESETS[pid]
        items.append({
            "id": p["id"],
            "name": p["name"],
            "mode": p["mode"],
            "tagline": p["tagline"],
            "caption_style": p["defaults"]["captions"]["style"],
            "fit": p["defaults"]["edit"]["fit"],
            "voice": p["voice"],
            "default_layout": p["default_layout"],
            "brief_template": p["brief_template"],
        })
    return {
        "enabled": st["enabled"],
        "mode": st["mode"],
        "aspect": st["aspect"],
        "preset": st["preset"],
        "presets": items,
        "has_9x16": os.path.isfile(os.path.join(root, "timeline_9x16.json")),
    }
