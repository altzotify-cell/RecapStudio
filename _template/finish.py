"""R6: the film "finish" (grade, vignette, grain) - one look over the whole picture, below the captions.

theme.json may carry a `finish` block:
    "finish": {"grade": {"saturate": 1.1, "contrast": 1.08, "brightness": 1.0, "warmth": 0.2},
              "vignette": 0.25, "grain": 0.2}
Every value is optional; with no block (or all values neutral) nothing is drawn and nothing is filtered, so a film
made before R6 renders exactly as before. `finish` is NOT part of the theme the scenes see, so changing it never makes
a checked scene stale (authoring.load_theme / scenes.load_theme leave it out).

timeline.json gets  "finish": {"grade": {...}, "vignette": n, "grain": n, "grainFile": "film/grain.png"} or null.
Stdlib only. The grain tile is a small noise PNG written into remotion_public/film/ (no Pillow needed).
"""
import json
import os
import random
import struct
import zlib

GRADE_RANGES = {            # key: (min, max, neutral)
    "saturate": (0.0, 2.0, 1.0),
    "contrast": (0.5, 1.6, 1.0),
    "brightness": (0.6, 1.4, 1.0),
    "warmth": (-1.0, 1.0, 0.0),
}
GRAIN_FILE = "film/grain.png"
GRAIN_SIZE = 256
# a segment may not change the finish (it is a film-level look); only theme.json does


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


def clean_finish(f):
    """-> (finish dict with only valid, non-neutral values, [plain messages]). Never raises."""
    msgs = []
    if f is None:
        return {}, msgs
    if not isinstance(f, dict):
        return {}, ["theme.finish must be an object like {\"grade\": {...}, \"vignette\": 0.25, \"grain\": 0.2}"]
    out = {}
    g = f.get("grade")
    if g is not None and not isinstance(g, dict):
        msgs.append("theme.finish.grade must be an object like {\"saturate\": 1.1, \"warmth\": 0.2}; ignored")
    elif isinstance(g, dict):
        grade = {}
        for k, v in g.items():
            if k not in GRADE_RANGES:
                msgs.append(f"theme.finish.grade.{k}: unknown (use {', '.join(GRADE_RANGES)}); ignored")
                continue
            lo, hi, neutral = GRADE_RANGES[k]
            if not _num(v):
                msgs.append(f"theme.finish.grade.{k}: '{v}' is not a number; ignored")
                continue
            v2 = max(lo, min(hi, float(v)))
            if v2 != float(v):
                msgs.append(f"theme.finish.grade.{k}: {v} is outside {lo}..{hi}; using {v2:g}")
            if abs(v2 - neutral) > 1e-9:
                grade[k] = round(v2, 3)
        if grade:
            out["grade"] = grade
    for k, hi in (("vignette", 1.0), ("grain", 1.0)):
        if k not in f:
            continue
        v = f[k]
        if not _num(v):
            msgs.append(f"theme.finish.{k}: '{v}' is not a number; ignored")
            continue
        v2 = max(0.0, min(hi, float(v)))
        if v2 != float(v):
            msgs.append(f"theme.finish.{k}: {v} is outside 0..{hi:g}; using {v2:g}")
        if v2 > 0:
            out[k] = round(v2, 3)
    for k in f:
        if k not in ("grade", "vignette", "grain"):
            msgs.append(f"theme.finish.{k}: unknown (use grade, vignette, grain); ignored")
    return out, msgs


def from_theme(theme_json):
    """The finish for timeline.json from a loaded theme.json (a dict). Falls back to the old top-level theme.grain.
    Returns (finish or None, [messages])."""
    t = theme_json if isinstance(theme_json, dict) else {}
    fin, msgs = clean_finish(t.get("finish"))
    if "grain" not in fin and _num(t.get("grain")) and t["grain"] > 0:
        fin["grain"] = round(max(0.0, min(1.0, float(t["grain"]))), 3)
    return (fin or None), msgs


def _png_gray(size, seed=7):
    """A size x size 8-bit grayscale noise PNG centred on mid grey (what 'overlay' blending needs)."""
    rnd = random.Random(seed)
    rows = []
    for _ in range(size):
        row = bytearray(size)
        for x in range(size):
            row[x] = max(0, min(255, int(rnd.gauss(128, 46))))
        rows.append(b"\x00" + bytes(row))
    raw = b"".join(rows)

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def prepare(root, pub_dir, theme_json):
    """Builds the timeline's `finish` value and stages the grain tile when grain is on.
    Returns (finish or None, [messages]). Never raises: a failure just means no finish."""
    try:
        fin, msgs = from_theme(theme_json)
        if not fin:
            return None, msgs
        if fin.get("grain"):
            dest = os.path.join(pub_dir, *GRAIN_FILE.split("/"))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, "wb") as fh:
                fh.write(_png_gray(GRAIN_SIZE))
            fin["grainFile"] = GRAIN_FILE
            fin["grainSize"] = GRAIN_SIZE
        return fin, msgs
    except Exception as e:                      # the finish is decoration: never block a timeline
        return None, [f"film finish skipped: {e}"]


def problems(tl, pub_dir):
    """Plain problems for validate_timeline."""
    out = []
    f = tl.get("finish")
    if not f:
        return out
    if not isinstance(f, dict):
        return ["finish must be an object"]
    if f.get("grain") and not os.path.exists(os.path.join(pub_dir, *str(f.get("grainFile") or "x").split("/"))):
        out.append(f"finish: grain tile is missing ({f.get('grainFile')})")
    return out


def summary(tl):
    f = (tl or {}).get("finish")
    if not f:
        return "finish: off"
    bits = []
    for k, v in (f.get("grade") or {}).items():
        bits.append(f"{k} {v:g}")
    for k in ("vignette", "grain"):
        if f.get(k):
            bits.append(f"{k} {f[k]:g}")
    return "finish: " + ", ".join(bits)


if __name__ == "__main__":
    print(json.dumps(clean_finish({"grade": {"saturate": 1.1, "warmth": 5}, "grain": 0.2, "x": 1}), indent=1))
