# -*- coding: utf-8 -*-
"""R9.3: export presets.   (stdlib only; does NOT import recap.py)

A preset is a named bundle of render options. It adds no render code of its own: `recap.py remotion --preset shorts`
runs the same Remotion step with these values. Choosing NO preset leaves today's render untouched (h264, crf 18,
full size, the film's own finish, the usual file name).

    The two "_fast" presets are the clean 720p options: 1280x720 (16:9) or 720x1280 (9:16), film finish off, crf 22.

    key        meaning
    aspect     "16x9" or "9x16" (9x16 = the stacked 9:16 layouts of section 21, same as 'Render 9:16')
    finish     true / false: the film finish (grade, vignette, grain) on or off
    scale      1.0 = the render size; 0.5 = half the width and height (Remotion --scale)
    codec      "h264" or "gif"
    crf        h264 quality, 0 (best) .. 51; lower = bigger file
    every_nth  GIF only: keep every n-th frame (2 = half the frame rate)
    max_seconds  stop after this many seconds (0 = whole film); the GIF preset uses it to stay small
    portrait_layouts  optional patch over config.json "portrait_layouts" (safe zones) for this preset

Your own values live in config.json "render_presets": {"shorts": {"crf": 22}}; only the keys you list change.
The chosen preset is remembered per project in config.json "render_preset".
"""
import copy

BUILTIN = {
    "youtube": {"label": "YouTube 16:9", "aspect": "16x9", "finish": True, "scale": 1.0, "codec": "h264", "crf": 18, "every_nth": 1, "max_seconds": 0},
    "youtube_fast": {"label": "YouTube 16:9 fast (720p)", "aspect": "16x9", "finish": False, "scale": 0.6667, "codec": "h264", "crf": 22, "every_nth": 1, "max_seconds": 0},
    "shorts": {"label": "YouTube Shorts 9:16", "aspect": "9x16", "finish": True, "scale": 1.0, "codec": "h264", "crf": 20, "every_nth": 1, "max_seconds": 0,
               "portrait_layouts": {"safe": {"top": 0.12, "bottom": 0.22, "side": 0.08}}},
    "shorts_fast": {"label": "Shorts 9:16 fast (720p)", "aspect": "9x16", "finish": False, "scale": 0.6667, "codec": "h264", "crf": 22, "every_nth": 1, "max_seconds": 0,
                    "portrait_layouts": {"safe": {"top": 0.12, "bottom": 0.22, "side": 0.08}}},
    "instagram": {"label": "Instagram Reels 9:16", "aspect": "9x16", "finish": True, "scale": 1.0, "codec": "h264", "crf": 23, "every_nth": 1, "max_seconds": 0,
                  "portrait_layouts": {"safe": {"top": 0.14, "bottom": 0.25, "side": 0.08}}},
    "gif": {"label": "GIF (small, short)", "aspect": "16x9", "finish": False, "scale": 0.35, "codec": "gif", "crf": 0, "every_nth": 2, "max_seconds": 12},
    "draft": {"label": "Draft (fast review)", "aspect": "16x9", "finish": False, "scale": 0.5, "codec": "h264", "crf": 30, "every_nth": 1, "max_seconds": 0},
}
ORDER = ("youtube", "youtube_fast", "shorts", "shorts_fast", "instagram", "gif", "draft")
CODECS = ("h264", "gif")


def _num(v, lo, hi, d):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return d
    return max(lo, min(hi, x))


def clean(p):
    """A validated copy of one preset; bad values fall back to the built-in value of 'youtube'."""
    base = BUILTIN["youtube"]
    out = dict(p)
    out["aspect"] = p.get("aspect") if p.get("aspect") in ("16x9", "9x16") else base["aspect"]
    out["finish"] = bool(p.get("finish", True))
    out["scale"] = round(_num(p.get("scale"), 0.1, 1.0, 1.0), 4)   # 4 places: 0.6667 gives exactly 1280x720 / 720x1280
    out["codec"] = p.get("codec") if p.get("codec") in CODECS else "h264"
    out["crf"] = int(_num(p.get("crf"), 0, 51, 18))
    out["every_nth"] = int(_num(p.get("every_nth"), 1, 10, 1))
    out["max_seconds"] = round(_num(p.get("max_seconds"), 0, 3600, 0), 2)
    if out["codec"] == "gif":
        out["aspect"] = out["aspect"]
    return out


def all_presets(cfg):
    """Built-in presets with the user's overrides from config.json "render_presets" applied (validated)."""
    user = cfg.get("render_presets") if isinstance(cfg.get("render_presets"), dict) else {}
    out = {}
    for name in ORDER:
        p = copy.deepcopy(BUILTIN[name])
        over = user.get(name)
        if isinstance(over, dict):
            for k, v in over.items():
                if k == "portrait_layouts" and isinstance(v, dict):
                    pl = p.setdefault("portrait_layouts", {})
                    for kk, vv in v.items():
                        if kk == "safe" and isinstance(vv, dict):
                            pl.setdefault("safe", {}).update({a: b for a, b in vv.items() if isinstance(b, (int, float))})
                        else:
                            pl[kk] = vv
                elif k != "label":
                    p[k] = v
        out[name] = clean(p)
    return out


def resolve(cfg, name):
    """-> validated preset dict (with "name"), or None when `name` is empty. ValueError for an unknown name."""
    name = str(name or "").strip().lower()
    if not name or name == "none":
        return None
    presets = all_presets(cfg)
    if name not in presets:
        raise ValueError("unknown render preset '%s' (choose from: %s)" % (name, ", ".join(ORDER)))
    p = dict(presets[name])
    p["name"] = name
    return p


def output_name(preset, portrait):
    """File name for a preset render: it never overwrites the normal output."""
    ext = "gif" if preset["codec"] == "gif" else "mp4"
    return "recap_remotion_%s.%s" % (preset["name"], ext)


def total_frames_to_render(preset, total, fps):
    n = int(total)
    if preset["max_seconds"] > 0:
        n = min(n, max(1, int(round(preset["max_seconds"] * fps))))
    return n


def cli_flags(preset, total, fps):
    """Remotion CLI flags for the preset. The caller adds the usual ones (props, public dir, concurrency ...)."""
    f = ["--codec=" + preset["codec"]]
    if preset["codec"] == "h264":
        f.append("--crf=%d" % preset["crf"])
    if preset["scale"] != 1.0:
        f.append("--scale=%g" % preset["scale"])
    if preset["codec"] == "gif" and preset["every_nth"] > 1:
        f.append("--every-nth-frame=%d" % preset["every_nth"])
    n = total_frames_to_render(preset, total, fps)
    if n < int(total):
        f.append("--frames=0-%d" % (n - 1))
    return f


def apply_portrait_layouts(cfg, preset):
    """Patch config's portrait_layouts in memory for this run (safe zones). Returns the same cfg."""
    patch = preset.get("portrait_layouts")
    if isinstance(patch, dict) and patch:
        pl = cfg.setdefault("portrait_layouts", {})
        for k, v in patch.items():
            if k == "safe" and isinstance(v, dict):
                pl.setdefault("safe", {}).update(v)
            else:
                pl[k] = v
    return cfg
