"""R8: per-module presets for the Remotion engine (stdlib only, takes plain dicts).

A preset is only a bundle of config.json values Recap Studio already has (captions, transitions, overlays).
It never adds render code. Movie and show recaps have no preset: they are the baseline and render as before.

  apply(cfg, module, template_cfg)  -> (new_cfg, [changed key paths])
  config.json "module_presets": {"enabled": true, "applied": "<module>"}   (enabled=false: nothing is touched)

A value is only changed while it still equals the template default (or the previous preset's value), so
anything you edited by hand in Settings is left alone.
"""
import json

PRESETS = {
    # documentary pace: soft transitions, chapters stay Premiere markers (no chapter cards over the picture)
    "nba_minidoc": {"transitions": {"auto": "fade", "frames": 10}},
    # short and fast: bold captions, quick cuts
    "nba_story": {"captions": {"style": "bold"}, "transitions": {"auto": "cut", "frames": 6}},
    # mostly stills and news clips: calm look
    "real_story": {"captions": {"style": "clean"}, "transitions": {"auto": "fade", "frames": 10}},
    # countdown: the rank number is drawn on the picture, each item enters with a whip
    "ranking": {"overlays": {"rank_stamp": True}, "transitions": {"auto": "whip", "frames": 8}},
    # panels are pre-rendered camera moves: hard cuts between panels read best
    "comic_recap": {"transitions": {"auto": "cut", "frames": 6}},
}

NOTES = {
    "nba_minidoc": "soft fades between segments; title segments (not chapter cards) mark chapters",
    "nba_story": "bold captions, quick 6-frame transitions",
    "real_story": "clean captions, soft fades",
    "ranking": "rank number stamped on the picture, whip between items",
    "comic_recap": "hard cuts between panels",
}


def _leaves(d, path=()):
    for k, v in (d or {}).items():
        if isinstance(v, dict):
            yield from _leaves(v, path + (k,))
        else:
            yield path + (k,), v


def _get(d, path, default=None):
    for k in path:
        if not isinstance(d, dict) or k not in d:
            return default
        d = d[k]
    return d


def _set(d, path, value):
    for k in path[:-1]:
        if not isinstance(d.get(k), dict):
            d[k] = {}
        d = d[k]
    d[path[-1]] = value


def apply(cfg, module, template_cfg=None):
    """Returns (new config, list of 'a.b' paths that changed). cfg is not modified."""
    out = json.loads(json.dumps(cfg if isinstance(cfg, dict) else {}))
    state = out.get("module_presets") if isinstance(out.get("module_presets"), dict) else {}
    if state.get("enabled") is False:
        return out, []
    template_cfg = template_cfg or {}
    prev = PRESETS.get(state.get("applied") or "", {})
    changed = []
    for path, value in _leaves(PRESETS.get(module, {})):
        cur = _get(out, path)
        base = _get(template_cfg, path)
        old_preset = _get(prev, path)
        untouched = cur is None or cur == base or (old_preset is not None and cur == old_preset)
        if untouched and cur != value:
            _set(out, path, value)
            changed.append(".".join(path))
    # leaves the previous preset set that the new one does not mention go back to the template value
    for path, value in _leaves(prev):
        if _get(PRESETS.get(module, {}), path) is None and _get(out, path) == value:
            base = _get(template_cfg, path)
            if base is not None and base != value:
                _set(out, path, base)
                changed.append(".".join(path))
    state = dict(state)
    state["enabled"] = True
    state["applied"] = module
    out["module_presets"] = state
    return out, changed
