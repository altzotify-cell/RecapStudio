# -*- coding: utf-8 -*-
"""Fast burned-in captions: an .ass subtitle file made from the word timings, drawn by FFmpeg (`ass` filter).   (stdlib only; does NOT import recap.py)

Why: "Render with Remotion" draws every frame in a headless browser (30-40 minutes for a 3 minute film on a laptop
without a graphics card). "Build full video" and "Build TikTok" take 1-2 minutes because they only cut and join with
FFmpeg, but they had no captions on the picture. This module gives those two builds the same captions look as Remotion's
(config.json "captions": style, size, position, colours, uppercase, background, font) with one extra FFmpeg pass.

What is drawn, per look (same words per page, same page breaks and same timings as Captions.tsx / captions_export.py):
    clean     white text, soft shadow            (dark box when captions.background is set, or overlays.boxes is on)
    bold      big UPPERCASE text, heavy black outline, spoken word in the highlight colour
    karaoke   outlined text, the spoken word in the highlight colour
    pill      like karaoke, on a dark rounded panel
    oneword   one big word at a time in the highlight colour
Not copied: the coloured box / pill that Remotion puts BEHIND the spoken word (an .ass file cannot give one word its own
rounded box); the spoken word is coloured instead. Everything else follows config.json.

Switches in config.json (all optional):
    "burn_captions": {"video": false, "tiktok": false, "font": "", "fonts_dir": ""}
        video   Build full video burns the captions in           (default false; needs captions.enabled)
        tiktok  Build TikTok burns the captions in               (default false)
        font    font family for the .ass file ("" = captions.font, else the film font, else Arial)
        fonts_dir  folder with the font files, for FFmpeg builds that do not find installed fonts ("" = automatic)
    and on the command line:  recap.py video --captions | --no-captions     recap.py tiktok --captions | --no-captions
"""
import os
import re

from captions_export import DEFAULTS as LOOKS, build_pages   # the same page-cutting rules as the Remotion captions

FONT_SCALE = 1.1            # an .ass font size is the font's line height; CSS font-size is the em: ~10% more matches Remotion
HOLD_FADE = 0.1             # seconds of fade-out at the end of a page
DEFAULT_FONT = "Arial"
HEAVY_FONTS = ("black", "impact", "heavy")   # these are already heavy: do not ask for synthetic bold on top

_DEFAULTS = {"video": False, "tiktok": False, "font": "", "fonts_dir": ""}


# --------------------------------------------------------------------
# settings
# --------------------------------------------------------------------
def settings(cfg):
    """config.json "burn_captions" -> {"video": bool, "tiktok": bool, "font": str, "fonts_dir": str}. Junk falls back."""
    out = dict(_DEFAULTS)
    raw = (cfg or {}).get("burn_captions")
    if isinstance(raw, bool):
        out["video"] = out["tiktok"] = raw
    elif isinstance(raw, dict):
        for k in ("video", "tiktok"):
            if raw.get(k) is not None:
                out[k] = bool(raw[k])
        for k in ("font", "fonts_dir"):
            if isinstance(raw.get(k), str):
                out[k] = raw[k].strip()
    return out


def first_family(css_font):
    """'"Arial Black", Impact, sans-serif' -> 'Arial Black'. '' when there is nothing usable."""
    for part in str(css_font or "").split(","):
        name = part.strip().strip("\"'").strip()
        if name and name.lower() not in ("sans-serif", "serif", "monospace", "system-ui", "cursive", "fantasy"):
            return name
    return ""


def pick_font(style, opts):
    """The font family for the .ass style: burn_captions.font, else captions.font, else the film font, else Arial."""
    for cand in (opts.get("font"), (style.get("captions") or {}).get("font"), style.get("font")):
        fam = first_family(cand)
        if fam:
            return fam
    return DEFAULT_FONT


# --------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------
def ass_color(hex_rgb, alpha=0):
    """'#RRGGBB' -> '&HAABBGGRR' (alpha 0 = opaque, 255 = invisible)."""
    h = str(hex_rgb or "#ffffff").lstrip("#")
    if not re.match(r"^[0-9a-fA-F]{6}$", h):
        h = "ffffff"
    return "&H%02X%s%s%s" % (alpha, h[4:6].upper(), h[2:4].upper(), h[0:2].upper())


def ass_time(sec):
    cs = int(round(max(0.0, sec) * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return "%d:%02d:%02d.%02d" % (h, m, s, cs)


def clean_text(word):
    """A caption word made safe for an .ass Dialogue line (no override braces, no backslash sequences, no line breaks)."""
    t = str(word).replace("\\", "/").replace("{", "(").replace("}", ")")
    return " ".join(t.split())


def _num(v, d):
    try:
        return float(v)
    except (TypeError, ValueError):
        return d


# --------------------------------------------------------------------
# the look
# --------------------------------------------------------------------
def look_params(look, caps, accent, overlays, W, H, box=None, font=DEFAULT_FONT):
    """Everything the .ass style needs for one look, in output pixels. Mirrors Captions.tsx."""
    portrait = H > W
    u = min(W, H) / 1080.0
    d_words, d_chars = LOOKS.get(look, LOOKS["karaoke"])
    cfg_words = int(_num(caps.get("max_words"), 0) or 0)
    if look == "oneword":
        max_words = 1
    elif cfg_words > 0:
        max_words = cfg_words
    elif portrait:
        max_words = min(d_words, 5 if look == "clean" else 4)
    else:
        max_words = d_words
    max_chars = int(round(d_chars * 0.75)) if portrait else d_chars

    upper_cfg = caps.get("uppercase")
    upper = (look == "bold") if upper_cfg is None else bool(upper_cfg)
    size_base = {"bold": 86, "oneword": 112, "karaoke": 62, "pill": 58}.get(look, 52)
    css_px = size_base * u * (_num(caps.get("size"), 1.0) or 1.0) * (1.05 if portrait else 1.0)

    text_color = caps.get("color") or "#ffffff"
    hi_color = caps.get("highlight") or accent or "#FFD23F"
    hi_mode = caps.get("highlight_mode") or ("box" if look == "karaoke" else "text")
    panel = caps.get("background") or ("box" if look == "clean" and (overlays or {}).get("boxes") else "none")
    if look == "pill" and panel == "none":
        panel = "pill"                                  # the pill look sits on a dark panel
    boxed = panel != "none"
    outline_cfg = caps.get("outline")

    if boxed:
        border_style, outline, shadow = 3, 0.22 * css_px, 0.0       # BorderStyle 3: the "outline" is the padding of the box
    elif look == "bold":
        border_style, outline, shadow = 1, max(2.0, 3.5 * u), max(2.0, 4.0 * u)
    elif look == "oneword":
        border_style, outline, shadow = 1, (0.0 if outline_cfg is False else max(2.0, 3.0 * u)), 2.0 * u
    elif look == "clean":
        border_style, outline, shadow = 1, (max(1.5, 2.5 * u) if outline_cfg else max(1.0, 1.5 * u)), 2.0 * u
    else:                                                           # karaoke / pill
        border_style, outline, shadow = 1, max(2.0, 3.0 * u) if outline_cfg is not False else 0.0, 1.5 * u
    if outline_cfg is False and not boxed and look in ("bold",):
        outline = 0.0

    bottom_px = (box["bottom"] if box else round(H * (0.24 if portrait else 0.09)))
    if look == "bold":
        bottom_px += round(H * 0.04)
    pos = caps.get("position") or "bottom"
    if pos == "middle":
        bottom_px = round(H * 0.42)
    elif pos == "top":
        bottom_px = round(H * 0.78)
    side = (box["side"] if box else round(W * (0.07 if portrait else 0.06)))

    return {
        "look": look, "font": font, "upper": upper, "max_words": max_words, "max_chars": max_chars,
        "size": css_px * FONT_SCALE, "css_px": css_px,
        "bold": -1 if not any(h in font.lower() for h in HEAVY_FONTS) else 0,
        "text": text_color, "hi": hi_color, "hi_mode": hi_mode, "highlight": hi_mode != "none",
        "boxed": boxed, "border_style": border_style, "outline": outline, "shadow": shadow,
        "spacing": (1.0 * u if look == "bold" else 0.0), "bottom": int(bottom_px), "side": int(side), "pop": look in ("bold", "karaoke"),
    }


def style_line(name, p):
    """One `Style:` line. In BorderStyle 3 libass draws the box with OutlineColour (translucent black here)."""
    primary = ass_color(p["text"])
    outline_col = ass_color("#000000", 0x8C) if p["border_style"] == 3 else ass_color("#000000")
    back_col = ass_color("#000000", 0x60)
    return ("Style: %s,%s,%.1f,%s,%s,%s,%s,%d,0,0,0,100,100,%.1f,0,%d,%.1f,%.1f,2,%d,%d,%d,1"
            % (name, p["font"], p["size"], primary, primary, outline_col, back_col, p["bold"], p["spacing"],
               p["border_style"], p["outline"], p["shadow"], p["side"], p["side"], p["bottom"]))


# --------------------------------------------------------------------
# build
# --------------------------------------------------------------------
def _page_events(page, p, start_s, fps, name):
    """Dialogue lines for one caption page. The spoken word is coloured: one line per spoken-word state, back to back.
    A boxed look (dark panel) is drawn on two layers instead, because libass paints a translucent box once per colour run
    and the runs would overlap into dark seams: layer 0 = the whole page on ONE box, layer 1 = the spoken word only."""
    words = page["words"]
    texts = [clean_text(w["word"]).upper() if p["upper"] else clean_text(w["word"]) for w in words]
    hi = ass_color(p["hi"])
    base = ass_color(p["text"])
    starts = [start_s + w["startFrame"] / fps for w in words]
    page_start = start_s + page["start"] / fps
    page_end = start_s + page["end"] / fps
    bounds = [max(s, page_start) for s in starts]
    bounds[0] = page_start
    edges = bounds[1:] + [page_end]
    last_i = len(words) - 1
    pop = "\\fscx88\\fscy88\\t(0,120,\\fscx100\\fscy100)" if p["pop"] else ""
    fade = p["look"] != "oneword"
    out = []

    def line(layer, t0, t1, tags, body):
        return "Dialogue: %d,%s,%s,%s,,0,0,0,,%s%s" % (layer, ass_time(t0), ass_time(t1), name,
                                                      ("{%s}" % tags) if tags else "", body)

    if p["boxed"]:
        tags = pop + ("\\fad(50,%d)" % int(HOLD_FADE * 1000) if fade else "")
        out.append(line(0, page_start, page_end, tags, " ".join(texts)))
        for i in range(len(words)):
            t0, t1 = bounds[i], edges[i]
            if ass_time(t1) <= ass_time(t0):
                continue
            hide = "{\\1a&HFF&\\3a&HFF&\\4a&HFF&}"
            show = "{\\1a&H00&\\1c%s\\3a&HFF&\\4a&HFF&}" % hi
            parts = [(show if (k == i and p["highlight"]) else hide) + tx for k, tx in enumerate(texts)]
            tags = ""
            if i == 0:
                tags += pop
            if fade:
                tags += "\\fad(%d,%d)" % (50 if i == 0 else 0, int(HOLD_FADE * 1000) if i == last_i else 0)
            out.append(line(1, t0, t1, tags if tags.replace("\\fad(0,0)", "") else "", " ".join(parts)))
        return out

    for i in range(len(words)):
        t0, t1 = bounds[i], edges[i]
        if ass_time(t1) <= ass_time(t0):
            continue                                              # two words start in the same hundredth of a second
        parts = []
        for k, tx in enumerate(texts):
            if (k == i and p["highlight"]) or (p["look"] == "bold" and words[k].get("emphasis")):
                parts.append("{\\1c%s}%s{\\1c%s}" % (hi, tx, base))
            else:
                parts.append(tx)
        tags = pop if not out else ""
        if fade:
            fin = 50 if not out else 0
            fout = int(HOLD_FADE * 1000) if i == last_i else 0
            if fin or fout:
                tags += "\\fad(%d,%d)" % (fin, fout)
        out.append(line(0, t0, t1, tags, " ".join(parts)))
    return out


def build_ass(segments, W, H, fps, style, box=None, opts=None):
    """segments: [{"start": first frame of the segment in the film, "frames": length, "words": [{word, startFrame, endFrame,
    emphasis}] (frames INSIDE the segment), "captions": None | "off" | a look name}].
    style: timeline.style_from_cfg(rc) (the validated "captions" / "overlays" / font / accent). Returns (ass text, event count)."""
    opts = opts or dict(_DEFAULTS)
    caps = style.get("captions") or {}
    accent = style.get("accent") or "#FFD23F"
    overlays = style.get("overlays") or {}
    font = pick_font(style, opts)
    film_look = caps.get("style") if caps.get("style") in LOOKS else "karaoke"

    params, styles, events = {}, [], []
    for seg in segments:
        ov = seg.get("captions")
        if ov == "off":
            continue
        words = [w for w in (seg.get("words") or []) if isinstance(w, dict) and str(w.get("word", "")).strip()]
        if not words:
            continue
        look = ov if ov in LOOKS else film_look
        if look not in params:
            params[look] = look_params(look, caps, accent, overlays, W, H, box, font)
            styles.append(style_line(look.capitalize(), params[look]))
        p = params[look]
        base = int(seg.get("start") or 0)
        start_s = base / float(fps)
        for page in build_pages(words, fps, p["max_words"], p["max_chars"], int(seg.get("frames") or 0)):
            events += _page_events(page, p, start_s, fps, look.capitalize())

    head = ["[Script Info]", "; made by Recap Studio (ass_captions.py) from the word timings", "ScriptType: v4.00+",
            "PlayResX: %d" % W, "PlayResY: %d" % H, "WrapStyle: 0", "ScaledBorderAndShadow: yes", "YCbCr Matrix: None", "",
            "[V4+ Styles]",
            "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
            "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding"]
    head += styles or [style_line("Karaoke", look_params("karaoke", caps, accent, overlays, W, H, box, font))]
    head += ["", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    return "\n".join(head + events) + "\n", len(events)


def write_ass(path, segments, W, H, fps, style, box=None, opts=None):
    """Write the .ass file (UTF-8 with BOM, what every libass build expects). Returns the number of Dialogue lines."""
    text, n = build_ass(segments, W, H, fps, style, box, opts)
    d = os.path.dirname(path)
    if d:
        os.makedirs(d, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="\n") as f:
        f.write(text)
    return n


# --------------------------------------------------------------------
# FFmpeg
# --------------------------------------------------------------------
def _esc(p):
    """Escape a path for a quoted ffmpeg filter option (same rule as recap.ff_path)."""
    return str(p).replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


def filter_arg(ass_path, fonts_dir=""):
    """The -vf value: ass=filename='...'[:fontsdir='...']. Use a path relative to the folder ffmpeg runs in (no drive letter)."""
    s = "ass=filename='%s'" % _esc(ass_path)
    if fonts_dir and os.path.isdir(fonts_dir):
        s += ":fontsdir='%s'" % _esc(os.path.abspath(fonts_dir))
    return s


def burn_command(src, ass_path, out, fonts_dir="", crf=19, preset="veryfast"):
    """ffmpeg command: draw the .ass over `src`, copy the audio. One video encode (x264), nothing else changes."""
    return ["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-vf", filter_arg(ass_path, fonts_dir),
            "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p",
            "-c:a", "copy", "-movflags", "+faststart", out]
