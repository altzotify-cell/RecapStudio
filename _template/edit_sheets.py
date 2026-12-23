#!/usr/bin/env python3
"""F2: contact sheets for the Edit module (gameplan section 36.4). Runs as the recap.py step `edit_sheets` (ffmpeg + Pillow).

  * SOURCE sheets  edit/sheets/<source>_<from>_<sig>.jpg   frames of a source with the time burned into every tile (like `index`);
                   a long source gets several sheets; `--only s1 --range 60-120` makes one closer 4x4 sheet of that part.
  * EDIT sheets    edit/sheets/edit_r<rev>_<n>.jpg          one tile per picture item in play order: the first frame, the item id,
                   the film time, the source range and the first words said. They show the CUTS as they stand now. Older ones are deleted.

You attach these to the LLM chat (it cannot watch video) or look at them yourself. Never modifies the edit. Needs ffmpeg and Pillow.
"""
import hashlib
import math
import os
import re
import subprocess
import tempfile

import edit_schema as S
import edit_sources as ES

SHEETS = os.path.join(S.EDIT_DIR, "sheets")
TILE_W, COLS, ROWS = 400, 4, 4
MAX_EDIT_SHEETS = 8


def sheet_list(root, edit):
    """What is on disk: [{name, path, kind, label, stale}] newest first (for the Studio card)."""
    d = os.path.join(root, SHEETS)
    out = []
    if not os.path.isdir(d):
        return out
    for n in sorted(os.listdir(d)):
        if not n.lower().endswith(".jpg"):
            continue
        p = os.path.join(d, n)
        m = re.match(r"^edit_r(\d+)_(\d+)\.jpg$", n)
        if m:
            out.append({"name": n, "path": SHEETS.replace(os.sep, "/") + "/" + n, "kind": "edit", "mtime": os.path.getmtime(p),
                        "label": "The edit as it stands (revision %s), sheet %s" % (m.group(1), m.group(2)), "stale": int(m.group(1)) != int(edit.get("rev") or 0)})
            continue
        m = re.match(r"^edit_need_([A-Za-z0-9\-]+?)_(\d+)-(\d+)\.jpg$", n)
        if m:                                                      # G1: a sheet the LLM asked for
            out.append({"name": n, "path": SHEETS.replace(os.sep, "/") + "/" + n, "kind": "source", "mtime": os.path.getmtime(p),
                        "label": "%s - asked for by the LLM: %s to %s s" % (m.group(1), m.group(2), m.group(3)), "stale": S.source_by_id(edit, m.group(1)) is None})
            continue
        sid = n.split("_")[0]
        s = S.source_by_id(edit, sid)
        r = re.search(r"_r(\d+)-(\d+)_", n)
        out.append({"name": n, "path": SHEETS.replace(os.sep, "/") + "/" + n, "kind": "source", "mtime": os.path.getmtime(p),
                    "label": "%s %s%s" % (sid, (s or {}).get("name", "?"), (" - closer look %s to %s s" % (r.group(1), r.group(2))) if r else ""),
                    "stale": s is None})
    out.sort(key=lambda x: (x["kind"] != "edit", x["name"]))
    return out


def _sig(path):
    try:
        st = os.stat(path)
        return hashlib.sha1(("%d|%d" % (st.st_size, int(st.st_mtime))).encode()).hexdigest()[:6]
    except OSError:
        return "000000"


def source_sheets(rc, edit, only, force, rng=None, log=print):
    root = rc.ROOT
    os.makedirs(os.path.join(root, SHEETS), exist_ok=True)
    made = 0
    for s in edit["sources"]:
        if s["kind"] != "video" or (only and s["id"] not in only):
            continue
        full = os.path.join(root, *s["file"].split("/"))
        if not os.path.isfile(full):
            log("[!] %s: the file is missing." % s["id"])
            continue
        dur = float(s.get("dur") or 0)
        sig = _sig(full)
        keep = set()
        if rng:
            a, b = max(0.0, rng[0]), min(dur or rng[1], rng[1])
            if b - a < 1:
                log("[!] %s: the range %s-%s s is too short or outside the source (%.1f s)." % (s["id"], rng[0], rng[1], dur))
                continue
            out = os.path.join(root, SHEETS, "%s_r%d-%d_%s.jpg" % (s["id"], int(a), int(b), sig))
            ok, err = rc.make_sheet(full, a, b - a, 4, 4, TILE_W, out)
            log(("[+] %s closer look %s-%s s" % (s["id"], int(a), int(b))) if ok else "    [!] failed: %s" % err)
            made += 1 if ok else 0
            continue
        n = min(8, max(1, math.ceil(dur / 300.0)))
        chunk = dur / n if dur else 0
        for k in range(n):
            start = k * chunk
            cols, rows, width = (4, 4, TILE_W) if chunk > 40 else (3, 2, 480)
            out = os.path.join(root, SHEETS, "%s_%s_%s.jpg" % (s["id"], rc.fmt_dash(start), sig))
            keep.add(os.path.basename(out))
            if os.path.exists(out) and not force:
                continue
            ok, err = rc.make_sheet(full, start, max(chunk, 1), cols, rows, width, out)
            log(("[+] %s  %s - %s" % (s["id"], rc.fmt_mmss(start), rc.fmt_mmss(start + chunk))) if ok else "    [!] failed: %s" % err)
            made += 1 if ok else 0
        for f in os.listdir(os.path.join(root, SHEETS)):                      # sheets of an older version of this file
            if re.match(r"^%s_(?!r\d)" % re.escape(s["id"]), f) and f not in keep and not f.startswith("edit_"):
                try:
                    os.remove(os.path.join(root, SHEETS, f))
                except OSError:
                    pass
    return made


def _frame(rc, path, t, tmp, k):
    out = os.path.join(tmp, "f%03d.jpg" % k)
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", "%.3f" % max(0.0, t), "-i", path, "-frames:v", "1",
                        "-vf", "scale=%d:-2" % TILE_W, "-q:v", "3", out], capture_output=True, text=True)
    return out if r.returncode == 0 and os.path.exists(out) else None


def edit_sheets(rc, edit, force, log=print):
    """One tile per picture item. -> number of sheets written."""
    from PIL import Image, ImageDraw, ImageFont
    root = rc.ROOT
    rows_ = S.rows(edit)
    if not rows_:
        log("The edit has no picture items yet, so there is nothing to show.")
        return 0
    os.makedirs(os.path.join(root, SHEETS), exist_ok=True)
    rev = int(edit.get("rev") or 0)
    per = COLS * ROWS
    n_sheets = min(MAX_EDIT_SHEETS, int(math.ceil(len(rows_) / float(per))))
    names = ["edit_r%d_%d.jpg" % (rev, k + 1) for k in range(n_sheets)]
    for f in os.listdir(os.path.join(root, SHEETS)):
        if f.startswith("edit_r") and f not in names:
            try:
                os.remove(os.path.join(root, SHEETS, f))
            except OSError:
                pass
    if not force and all(os.path.exists(os.path.join(root, SHEETS, n)) for n in names):
        log("[-] the sheets of this revision already exist (use Force to redo them).")
        return 0
    fp = rc.find_font()
    try:
        f1 = ImageFont.truetype(fp, 15) if fp else ImageFont.load_default()
        f2 = ImageFont.truetype(fp, 13) if fp else ImageFont.load_default()
    except OSError:
        f1 = f2 = ImageFont.load_default()
    th = int(TILE_W * 9 / 16)
    lab = 44
    words_by = {}
    made = 0
    if len(rows_) > per * MAX_EDIT_SHEETS:
        log("[i] %d items: only the first %d are shown (%d sheets)." % (len(rows_), per * MAX_EDIT_SHEETS, MAX_EDIT_SHEETS))
    with tempfile.TemporaryDirectory() as tmp:
        for k in range(n_sheets):
            chunk = rows_[k * per:(k + 1) * per]
            nrow = int(math.ceil(len(chunk) / float(COLS)))
            sheet = Image.new("RGB", (min(COLS, len(chunk)) * TILE_W, nrow * (th + lab)), (24, 24, 28))
            dr = ImageDraw.Draw(sheet)
            for j, r in enumerate(chunk):
                it, src = r["item"], r["src"] or {}
                full = os.path.join(root, *src.get("file", "").split("/")) if src.get("file") else ""
                img = None
                if src.get("kind") == "image" and os.path.isfile(full):
                    try:
                        img = Image.open(full).convert("RGB")
                    except Exception:
                        img = None
                elif src.get("kind") == "video" and os.path.isfile(full):
                    t = float(it.get("in", 0)) + min(0.15, (float(it.get("out", 0)) - float(it.get("in", 0))) / 2)
                    fr = _frame(rc, full, t, tmp, k * per + j)
                    if fr:
                        img = Image.open(fr).convert("RGB")
                x0, y0 = (j % COLS) * TILE_W, (j // COLS) * (th + lab)
                if img is not None:
                    img.thumbnail((TILE_W, th))
                    sheet.paste(img, (x0 + (TILE_W - img.width) // 2, y0 + (th - img.height) // 2))
                else:
                    dr.text((x0 + 10, y0 + th // 2), "(frame not available)", fill=(200, 120, 120), font=f2)
                if src.get("kind") == "image":
                    rng = "still %.1fs" % float(it.get("dur") or 0)
                else:
                    rng = "%s %s-%s" % (it["src"], S.fmt_t(it.get("in")), S.fmt_t(it.get("out")))
                    if abs(float(it.get("speed") or 1) - 1) > 1e-6:
                        rng += " %sx" % it["speed"]
                said = ""
                if src.get("words"):
                    w = words_by.setdefault(it["src"], ES.load_words(root, it["src"]))
                    ws = [x["w"] for x in w if x["e"] > float(it.get("in", 0)) and x["s"] < float(it.get("out", 0))]
                    said = " ".join(ws[:7]) + (" ..." if len(ws) > 7 else "")
                dr.rectangle([x0, y0 + th, x0 + TILE_W - 1, y0 + th + lab - 1], fill=(14, 14, 18))
                dr.text((x0 + 6, y0 + th + 4), "%s%s  film %s  %s" % (it["id"], " LOCKED" if it.get("lock") else "", S.fmt_t(r["start"]), rng), fill=(255, 220, 120) if it.get("lock") else (240, 240, 240), font=f1)
                dr.text((x0 + 6, y0 + th + 24), said[:58], fill=(160, 170, 190), font=f2)
                dr.rectangle([x0, y0, x0 + TILE_W - 1, y0 + th + lab - 1], outline=(50, 50, 58))
            sheet.save(os.path.join(root, SHEETS, names[k]), quality=88)
            made += 1
            log("[+] %s: items %d-%d" % (names[k], k * per + 1, k * per + len(chunk)))
    return made


def step(rc, args):
    rc.need("ffmpeg", "ffprobe")
    root = rc.ROOT
    edit = S.load(root, rc.FPS)
    if not edit["sources"]:
        print("No sources in the Edit tab yet. Import footage first.")
        return
    only = [x.strip() for x in str(getattr(args, "only", "") or "").split(",") if x.strip()]
    force = bool(getattr(args, "force", False))
    if str(getattr(args, "range", "") or "").strip() == "requests":              # G1: the sheets the LLM asked for (need_sheets)
        import freestyle
        n = freestyle.build_requested(rc, edit)
        print("\nDone: %d requested sheet(s) in edit/sheets/. Attach them to the LLM chat and say what you want fixed." % n)
        return
    rng = None
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)\s*$", str(getattr(args, "range", "") or ""))
    if m:
        rng = (float(m.group(1)), float(m.group(2)))
        if len(only) != 1:
            print("A closer look needs exactly one source (--only s1) and a range in seconds (--range 60-120).")
            return
    n = source_sheets(rc, edit, only, force, rng)
    m2 = 0
    if not rng and not only:
        try:
            m2 = edit_sheets(rc, edit, force)
        except ImportError:
            print("[!] Pillow is not installed, so the sheet of the edit cannot be drawn. Run SETUP.bat again (it installs pillow).")
    print("\nDone: %d source sheet(s), %d edit sheet(s) in edit/sheets/. Attach them to the LLM chat; it cannot watch the video." % (n, m2))
