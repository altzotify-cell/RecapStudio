"""Real 9:16 layouts (gameplan R6 rest, next-build item 1). stdlib + ffmpeg; Pillow only for the subject finder.

What it does, only for the 9:16 export (`recap.py remotion --portrait`; the 16:9 render and every other export never
call this module):
  * a STACKED layout: the footage sits in a picture window at the top of the safe area, a themed panel below it holds the
    graphic (scene) and the captions;
  * a FULL layout: the footage fills the frame, either cropped to the subject or on a blurred / black fill whose picture
    sits in the middle of the SAFE band (not of the whole frame);
  * Shorts / TikTok safe zones (top, bottom, sides) drive both, and the captions move inside them.

How it plugs in (timeline.py, a few lines): `settings()` -> build_items renders cheap placeholder clips with fill=FILL_KEY ->
`prepare()` bakes the real 1080x1920 clip of every video segment over the placeholder (and a picture-only clip for
scenes) -> build_timeline stages them -> `attach()` writes the geometry into timeline.json for Remotion
(remotion/src/portraitLayout.ts). Remotion only reads rectangles; all decisions are made here.

Switch: config.json "portrait_layouts": {"enabled": false} gives back the old 9:16 look (blur or pad fill).
Per segment (segments.json): "portrait": {"layout": "stacked|full", "framing": "crop|blur|pad", "focus": 0.3 | [0.3, 0.5]}.
"""
import hashlib
import json
import os
import subprocess

VERSION = 1
LAYOUTS = ("stacked", "full")
FRAMINGS = ("blur", "pad", "crop")
ASPECTS = {"16:9": 16 / 9, "4:3": 4 / 3, "1:1": 1.0, "4:5": 0.8}
FILL_KEY = "pad-lay"                       # fill value for the placeholder clips: cheap (no blur) and never equal to a user's "pad"
LAYOUT_FILE = "_layout.json"               # clips_9x16/_layout.json: what each baked clip was made from
DEFAULTS = {"enabled": True, "layout": "stacked", "framing": "blur", "picture": "16:9",
            "safe": {"top": 0.12, "bottom": 0.22, "side": 0.08}}
MIN_CONF = 1.12                            # subject finder: peak must beat the average by this much, else centre


def _even(n):
    return max(2, int(round(n)) // 2 * 2)


def _num(v, lo, hi, d):
    try:
        if isinstance(v, bool):
            raise ValueError
        v = float(v)
        if v != v:
            raise ValueError
    except (TypeError, ValueError):
        return d
    return max(lo, min(hi, v))


# --------------------------------------------------------------------
# settings
# --------------------------------------------------------------------
def settings(cfg, say=print):
    """config.json "portrait_layouts" -> normalised dict, or None when switched off. Bad values fall back with a message."""
    raw = cfg.get("portrait_layouts") if isinstance(cfg, dict) else None
    raw = raw if isinstance(raw, dict) else {}
    if raw.get("enabled") is False:
        return None
    s = json.loads(json.dumps(DEFAULTS))
    for k, ok in (("layout", LAYOUTS), ("framing", FRAMINGS), ("picture", tuple(ASPECTS))):
        if raw.get(k) is None:
            continue
        if raw[k] in ok:
            s[k] = raw[k]
        else:
            say(f"[!] portrait_layouts.{k} '{raw[k]}' is not one of {', '.join(ok)}; using {s[k]}.")
    sf = raw.get("safe") if isinstance(raw.get("safe"), dict) else {}
    s["safe"] = {"top": _num(sf.get("top"), 0.0, 0.3, DEFAULTS["safe"]["top"]),
                 "bottom": _num(sf.get("bottom"), 0.0, 0.4, DEFAULTS["safe"]["bottom"]),
                 "side": _num(sf.get("side"), 0.0, 0.2, DEFAULTS["safe"]["side"])}
    return s


def seg_spec(S, seg, say=print):
    """The layout / framing / focus of one segment: the film settings, then the segment's own "portrait" override."""
    o = seg.get("portrait") if isinstance(seg, dict) else None
    spec = {"layout": S["layout"], "framing": S["framing"], "focus": None}
    if o is None:
        return spec
    sid = (seg or {}).get("id", "?")
    if not isinstance(o, dict):
        say(f"[!] {sid}: portrait must be an object like {{\"layout\": \"stacked\", \"framing\": \"crop\", \"focus\": 0.3}}; ignored.")
        return spec
    for k, ok in (("layout", LAYOUTS), ("framing", FRAMINGS)):
        if o.get(k) is None:
            continue
        if o[k] in ok:
            spec[k] = o[k]
        else:
            say(f"[!] {sid}: portrait.{k} '{o[k]}' is not one of {', '.join(ok)}; ignored.")
    f = o.get("focus")
    if isinstance(f, (int, float)) and not isinstance(f, bool):
        spec["focus"] = (_num(f, 0, 1, 0.5), None)
    elif isinstance(f, (list, tuple)) and len(f) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in f):
        spec["focus"] = (_num(f[0], 0, 1, 0.5), _num(f[1], 0, 1, 0.5))
    elif f not in (None, "auto"):
        say(f"[!] {sid}: portrait.focus must be a number 0..1, [x, y] or \"auto\"; ignored.")
    return spec


# --------------------------------------------------------------------
# geometry (pixels at the render size)
# --------------------------------------------------------------------
def geometry(W, H, S):
    """Safe zones, the stacked picture window and panel, the caption position. Pure."""
    top = int(round(H * S["safe"]["top"]))
    bottom = int(round(H * S["safe"]["bottom"]))
    side = int(round(W * S["safe"]["side"]))
    line = H - bottom                                   # the lowest y that is still safe
    g = {"safe": {"top": top, "bottom": bottom, "side": side}, "line": line, "band": max(0, line - top),
         "stacked": None, "captions": {"bottom": bottom + int(round(H * 0.018)), "side": side}}
    asp = ASPECTS[S["picture"]]
    ph, pw = _even(W / asp), W
    limit = _even(g["band"] * 0.75)                     # a tall picture window (4:5) may not eat the whole panel
    if ph > limit:
        ph, pw = limit, min(W, _even(limit * asp))
    pic = {"left": (W - pw) // 2, "top": top, "width": pw, "height": ph}
    panel = {"left": 0, "top": top + ph, "width": W, "height": line - (top + ph)}
    if panel["height"] >= int(H * 0.1):                 # a panel that is too small cannot hold a graphic or captions
        g["stacked"] = {"picture": pic, "panel": panel}
    return g


# --------------------------------------------------------------------
# subject finder (heuristic: where is the action?)
# --------------------------------------------------------------------
def _profile_window(prof, n):
    """Best window of n bins over the profile -> (centre 0..1, peak mean / overall mean)."""
    m = len(prof)
    if n >= m or m == 0:
        return 0.5, 1.0
    total = sum(prof) / m
    cur = sum(prof[:n])
    best, bi = cur, 0
    for i in range(1, m - n + 1):
        cur += prof[i + n - 1] - prof[i - 1]
        centre = (i + n / 2) / m
        sc = cur * (1 - 0.06 * abs(centre - 0.5) * 2)          # a slight pull towards the middle
        if sc > best:
            best, bi = sc, i
    mean = best / n
    return (bi + n / 2) / m, (mean / total if total > 0 else 1.0)


def find_focus(rc, path, start, dur, sw, sh, wfx, wfy, say=print):
    """(fx, fy) 0..1 of the crop window centre. wfx / wfy = window size as a fraction of the source on each axis (1 = no crop
    on that axis). Samples about 18 small frames, adds up edge and motion energy and slides the window to the most active
    place. Falls back to the centre when the picture is flat, when Pillow is missing or on any error."""
    if wfx >= 0.999 and wfy >= 0.999:
        return 0.5, 0.5
    try:
        from PIL import Image, ImageChops, ImageFilter
    except ImportError:
        say("    [i] Pillow is missing: subject finder skipped, cropping at the centre.")
        return 0.5, 0.5
    cw = 96
    chh = max(8, int(round(sh * cw / max(1, sw))))
    cmd = ["ffmpeg", "-loglevel", "error", "-ss", f"{max(0.0, start):.3f}", "-t", f"{max(0.5, dur):.3f}", "-i", path,
           "-vf", f"fps=3,scale={cw}:{chh},format=gray", "-frames:v", "18", "-f", "rawvideo", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120)
        buf = r.stdout
        fs = cw * chh
        n = len(buf) // fs
        if r.returncode != 0 or n < 1:
            return 0.5, 0.5
        cols, rows, prev = [0.0] * (cw - 4), [0.0] * (chh - 4), None
        for i in range(n):
            im = Image.frombytes("L", (cw, chh), buf[i * fs:(i + 1) * fs])
            e = im.filter(ImageFilter.FIND_EDGES)
            if prev is not None:
                e = ImageChops.add(e, ImageChops.difference(im, prev).point(lambda v: min(255, v * 2)))
            prev = im
            e = e.crop((2, 2, cw - 2, chh - 2))
            cols = [a + b for a, b in zip(cols, e.resize((cw - 4, 1), Image.BOX).getdata())]
            rows = [a + b for a, b in zip(rows, e.resize((1, chh - 4), Image.BOX).getdata())]
        fx, fy = 0.5, 0.5
        if wfx < 0.999:
            c, conf = _profile_window(cols, max(1, int(round(wfx * len(cols)))))
            fx = c if conf >= MIN_CONF else 0.5
        if wfy < 0.999:
            c, conf = _profile_window(rows, max(1, int(round(wfy * len(rows)))))
            fy = c if conf >= MIN_CONF else 0.5
        return round(fx, 2), round(fy, 2)
    except Exception as e:                                  # never stop a render for a heuristic
        say(f"    [i] subject finder failed ({e}); cropping at the centre.")
        return 0.5, 0.5


# --------------------------------------------------------------------
# ffmpeg graphs
# --------------------------------------------------------------------
def _cover(sw, sh, tw, th, fx, fy):
    k = max(tw / sw, th / sh)
    cw, ch = max(tw, int(round(sw * k))), max(th, int(round(sh * k)))
    x = min(max(0, int(round(fx * cw - tw / 2))), cw - tw)
    y = min(max(0, int(round(fy * ch - th / 2))), ch - th)
    return f"scale={cw}:{ch}:flags=lanczos,crop={tw}:{th}:{x}:{y}"


def _contain_size(sw, sh, tw, th):
    k = min(tw / sw, th / sh)
    return _even(sw * k), _even(sh * k)


def _blur_bg(src, tw, th, dst):
    return (f"{src}scale={tw}:{th}:force_original_aspect_ratio=increase,crop={tw}:{th},boxblur=25:5,"
            f"eq=brightness=-0.16:saturation=0.9{dst}")


def fit_graph(src, sw, sh, tw, th, framing, fx, fy, tag):
    """Graph that turns the source into exactly tw x th. tag keeps the labels unique. Returns (graph, out label)."""
    out = f"[{tag}]"
    if sw <= 0 or sh <= 0:
        return f"{src}scale={tw}:{th}:force_original_aspect_ratio=decrease,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2{out}", out
    if abs((sw / sh) / (tw / th) - 1.0) < 0.02:
        return f"{src}scale={tw}:{th}{out}", out
    if framing == "crop":
        return f"{src}{_cover(sw, sh, tw, th, fx, fy)}{out}", out
    fw, fh = _contain_size(sw, sh, tw, th)
    if framing == "blur":
        return (f"{src}split[{tag}a][{tag}b];" + _blur_bg(f"[{tag}a]", tw, th, f"[{tag}bg]") +
                f";[{tag}b]scale={fw}:{fh}[{tag}fg];[{tag}bg][{tag}fg]overlay=(W-w)/2:(H-h)/2{out}"), out
    return f"{src}scale={fw}:{fh},pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2{out}", out


def canvas_graph(sw, sh, W, H, geo, spec, fx, fy):
    """The whole 9:16 frame. stacked: blurred backdrop + the picture window at the top of the safe band.
    full: crop to the subject, or the picture centred in the SAFE band on a blur / black fill."""
    top, band = geo["safe"]["top"], geo["band"]
    if spec["layout"] == "stacked" and geo["stacked"]:
        p = geo["stacked"]["picture"]
        pg, pl = fit_graph("[p]", sw, sh, p["width"], p["height"], spec["framing"], fx, fy, "pic")
        return (f"[0:v]split[bgs][p];" + _blur_bg("[bgs]", W, H, "[bg]") + f";{pg};"
                f"[bg]{pl}overlay={p['left']}:{p['top']}[f]")
    if abs((sw / sh) / (W / H) - 1.0) < 0.02:
        return f"[0:v]scale={W}:{H}[f]"
    if spec["framing"] == "crop":
        return f"[0:v]{_cover(sw, sh, W, H, fx, fy)}[f]"
    fw, fh = _contain_size(sw, sh, W, H)
    x = (W - fw) // 2
    y = int(min(max(0, top + (band - fh) / 2), H - fh))
    if spec["framing"] == "pad":
        return f"[0:v]scale={fw}:{fh},pad={W}:{H}:{x}:{y}[f]"
    return (f"[0:v]split[bgs][fgs];" + _blur_bg("[bgs]", W, H, "[bg]") +
            f";[fgs]scale={fw}:{fh}[fg];[bg][fg]overlay={x}:{y}[f]")


def _bake(rc, m, frames, F, out, graph):
    total = frames / F
    loop = bool(m.get("loop"))
    use = total if loop else min(m["avail"], total)
    g = graph + f";[f]fps={F},setsar=1,tpad=stop_mode=clone:stop_duration={total + 1:.3f}[v]"
    rc.ffrun(["ffmpeg", "-y", "-loglevel", "error"] + (["-stream_loop", "-1"] if loop else [])
             + ["-ss", f"{m['start']:.3f}", "-t", f"{use:.3f}", "-i", m["file"], "-filter_complex", g,
                "-map", "[v]", "-frames:v", str(frames)] + rc.X264 + [out], out)


# --------------------------------------------------------------------
# prepare (before build_timeline) and attach (after scenes.resolve)
# --------------------------------------------------------------------
def _sig(path):
    try:
        st = os.stat(path)
        return [st.st_size, st.st_mtime_ns]
    except OSError:
        return None


def _key(parts):
    return hashlib.sha1(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()[:14]


def prepare(rc, items, S, W, H, F, clips_dir, say=print):
    """Bake the real 9:16 clip of every video segment over its placeholder, and the picture-only clip next to it for
    stacked segments. Sets item["portrait"] = {layout, framing, focus, pic_file}. Cached in clips_dir/_layout.json."""
    geo = geometry(W, H, S)
    if not geo["stacked"] and S["layout"] == "stacked":
        say("[!] portrait_layouts: the stacked layout does not fit this size / safe zone; using the full layout.")
    cpath = os.path.join(clips_dir, LAYOUT_FILE)
    try:
        cache = json.load(open(cpath, "r", encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}
    nb = nc = 0
    for it in items:
        sid, m, seg = it["id"], it.get("media") or {}, it.get("seg") or {}
        spec = seg_spec(S, seg, say)
        if spec["layout"] == "stacked" and not geo["stacked"]:
            spec["layout"] = "full"
        it["portrait"] = {"layout": "full", "framing": spec["framing"], "focus": None, "pic_file": None, "baked": False}
        if it.get("kind") != "video" or not m.get("file") or not os.path.isfile(m["file"]):
            continue                                        # stills / slates / comics keep their R6 fill
        info = rc.probe_media(m["file"])
        sw, sh = info["w"], info["h"]
        if sw <= 0 or sh <= 0:
            continue
        stacked = spec["layout"] == "stacked"
        if stacked:
            p = geo["stacked"]["picture"]
            tw, th = p["width"], p["height"]
        else:
            tw, th = W, H
        fx, fy = 0.5, 0.5
        if spec["framing"] == "crop" and abs((sw / sh) / (tw / th) - 1.0) >= 0.02:
            k = max(tw / sw, th / sh)
            wfx, wfy = min(1.0, tw / (sw * k)), min(1.0, th / (sh * k))
            f = spec["focus"]
            if f:
                fx, fy = f[0], (f[1] if f[1] is not None else 0.5)
            else:
                fx, fy = find_focus(rc, m["file"], m["start"], min(m.get("avail", 4) or 4, it["frames"] / F), sw, sh, wfx, wfy, say)
        canvas = it["video_file"]
        pic = os.path.join(clips_dir, f"{sid}_pic.mp4") if stacked else None
        key = _key([VERSION, spec["layout"], spec["framing"], round(fx, 2), round(fy, 2), S["picture"], geo["safe"], W, H, F,
                    it["frames"], m.get("start"), m.get("avail"), bool(m.get("loop")), _sig(m["file"]), ""])      # "" = the old character-layer slot (D3 removed PNG characters; kept so existing cache keys stay valid)
        rec = cache.get(sid) or {}
        ok = (rec.get("key") == key and rec.get("canvas") == _sig(canvas) and os.path.isfile(canvas)
              and (not stacked or os.path.isfile(pic)))
        if not ok:
            _bake(rc, m, it["frames"], F, canvas, canvas_graph(sw, sh, W, H, geo, spec, fx, fy))
            if stacked:
                pg, pl = fit_graph("[0:v]", sw, sh, tw, th, spec["framing"], fx, fy, "pp")
                _bake(rc, m, it["frames"], F, pic, pg.replace(pl, "[f]"))
            cache[sid] = {"key": key, "canvas": _sig(canvas)}
            nb += 1
        else:
            nc += 1
        it["portrait"] = {"layout": spec["layout"], "framing": spec["framing"], "focus": [round(fx, 2), round(fy, 2)],
                          "pic_file": pic if stacked else None, "baked": True}
    try:
        with open(cpath, "w", encoding="utf-8") as f:
            json.dump(cache, f, indent=1)
    except OSError:
        pass
    say(f"[9:16 layouts] {nb} clip(s) made, {nc} reused. Default layout {S['layout']}, framing {S['framing']}.")
    return geo


def attach(tl, items, S, geo, stage, pub, say=print):
    """Write the geometry Remotion needs into the timeline and stage the picture-only clips. Returns problems (list)."""
    by_id = {i["id"]: i.get("portrait") or {} for i in items}
    problems = []
    n_st = n_full = 0
    for s in tl["segments"]:
        p = by_id.get(s["id"]) or {}
        d = {"layout": p.get("layout", "full"), "framing": p.get("framing"), "focus": p.get("focus")}
        if d["layout"] == "stacked" and geo["stacked"] and p.get("pic_file") and os.path.isfile(p["pic_file"]):
            d["picture"], d["panel"] = geo["stacked"]["picture"], geo["stacked"]["panel"]
            d["pic"] = stage(p["pic_file"], f"clips/{s['id']}_pic.mp4", pub)
            n_st += 1
        else:
            if d["layout"] == "stacked":
                problems.append(f"{s['id']}: the stacked picture clip is missing")
            d["layout"] = "full"
            n_full += 1
        s["portrait"] = d
    tl["portrait"] = {"v": VERSION, "layout": S["layout"], "safe": geo["safe"], "captions": geo["captions"]}
    say(f"    9:16 layouts: {n_st} stacked, {n_full} full; safe zone top {geo['safe']['top']}px, bottom {geo['safe']['bottom']}px, "
        f"sides {geo['safe']['side']}px; captions inside it.")
    return problems


# --------------------------------------------------------------------
# a picture of the layout (no Remotion needed)
# --------------------------------------------------------------------
def guide_png(path, W, H, S):
    """PNG showing the safe zone, the stacked picture window, the panel and the caption line. Pillow only."""
    from PIL import Image, ImageDraw
    g = geometry(W, H, S)
    im = Image.new("RGB", (W, H), (20, 22, 28))
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 0, W, g["safe"]["top"]], fill=(255, 60, 60, 70))
    d.rectangle([0, g["line"], W, H], fill=(255, 60, 60, 70))
    d.rectangle([0, 0, g["safe"]["side"], H], fill=(255, 160, 0, 40))
    d.rectangle([W - g["safe"]["side"], 0, W, H], fill=(255, 160, 0, 40))
    if g["stacked"]:
        p, q = g["stacked"]["picture"], g["stacked"]["panel"]
        d.rectangle([p["left"], p["top"], p["left"] + p["width"], p["top"] + p["height"]], fill=(60, 140, 255, 110), outline=(255, 255, 255, 200))
        d.rectangle([q["left"], q["top"], q["left"] + q["width"], q["top"] + q["height"]], fill=(60, 220, 140, 60), outline=(255, 255, 255, 200))
    cb = H - g["captions"]["bottom"]
    d.line([g["captions"]["side"], cb, W - g["captions"]["side"], cb], fill=(255, 255, 0, 255), width=4)
    im.save(path)
    return g


if __name__ == "__main__":                                  # python portrait_layouts.py guide out.png [W H]
    import sys
    if len(sys.argv) >= 3 and sys.argv[1] == "guide":
        w, h = (int(sys.argv[3]), int(sys.argv[4])) if len(sys.argv) >= 5 else (1080, 1920)
        print(json.dumps(guide_png(sys.argv[2], w, h, settings({})), indent=1))
