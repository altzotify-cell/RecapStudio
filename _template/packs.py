"""Session workflow (gameplan R2): teach the chatbot once, then paste once.

  manual pack  static: the rules, kit reference, style guide and reference scenes that explain the tool to any LLM.
               Upload it once (Claude web: Project knowledge + instructions; Google AI Studio: system instructions + files).
  film pack    dynamic, per film: segments + briefs, theme, neighbours, the scene files that exist, the failed-scene
               report and any images (contact sheets / test frames). One file you upload or drag into the chat.
  plan gate    (R3, optional) design mode first returns a storyboard (=== PLAN ===), you edit / approve it, then the scenes follow it
  one reply    the LLM answers with ONE block:   === RECAP-REPLY kit=2 mode=design ===
                                                  === FILE scenes/d_04.tsx ===  <code>  === FILE scenes/d_05.tsx === ...
                                                  === END ===
               import_text / import_files parse it, refuse a reply written for an older kit, keep only complete files
               when the reply was cut off, and apply only new or changed files.

Standard library only; takes folders, not the recap module (like authoring.py). The old '```tsx // FILE:' format still imports.

    root = a project folder       base = the Recap Studio folder (the one holding remotion/ and _template/)
"""

import base64
import io
import json
import os
import re
import shutil
import time
import zipfile

import authoring as A
try:                                    # R3: the contact sheets of the scenes; the pack works without it
    import sheets_scenes as SH
except Exception:                       # pragma: no cover
    SH = None
try:                                    # extra: feedback notes and version history; the pack works without it
    import revisions as RV
except Exception:                       # pragma: no cover
    RV = None

MANUAL_DIR = "manual_pack"
PACK_DIR = "film_pack"
PACK_FILE = "FILM_PACK.md"
PLAN_FILE = os.path.join(A.SCENES_DIR, "_plan.json")            # the storyboard (plan gate, R3): {"rows": [{"id", "text"}], "approved": bool}
REQUEST_FILE = os.path.join(A.SCENES_DIR, "_request.json")      # which scenes the last pack asked for, and which arrived (kept out of the upload folder)
MANUAL_SOURCE = "MANUAL.md"
MAX_ZIP_BYTES = 8 * 1024 * 1024
MAX_ZIP_ENTRIES = 300
MAX_PACK_IMAGES = 12
SCENES_PER_REPLY = 6
FALLBACK_KIT_VERSION = 3

MARKER_RE = re.compile(r"^[ \t>*`_#-]*={3,}[ \t]*(FILE|END|NOTES|PLAN|RECAP-REPLY)\b(.*?)[ \t]*={3,}[ \t*`_]*$", re.I)
KIT_IN_HEADER_RE = re.compile(r"kit\s*=\s*(\d+)", re.I)
MODE_IN_HEADER_RE = re.compile(r"mode\s*=\s*([A-Za-z_-]+)", re.I)
KIT_VERSION_RE = re.compile(r"kit version\s+(\d+)", re.I)
FENCE_LINE_RE = re.compile(r"^[ \t]*```[^\n`]*$")


# --------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------
def _remotion(base):
    d = os.path.join(base, "remotion") if base else ""
    return d if d and os.path.isdir(d) else None


def kit_version(base):
    """The kit version the tool is on. One source: the '(kit version N)' in remotion/kit/CONTRACT.md."""
    rd = _remotion(base)
    if rd:
        m = KIT_VERSION_RE.search(A._read_text(os.path.join(rd, "kit", "CONTRACT.md"))[:400])
        if m:
            return int(m.group(1))
    return FALLBACK_KIT_VERSION


def _sorted_ids(rows):
    return [r["id"] for r in rows]


def _write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


# --------------------------------------------------------------------
# manual pack (static, once)
# --------------------------------------------------------------------
def build_manual(root, base):
    """Writes <project>/manual_pack/ and returns {"dir", "files", "version", "all_text", "instructions"}.
      00_MANUAL.md        the short rules: workflow, modes, reply format (this is also the 'instructions' text)
      01_CONTRACT.md ...  the enforced rules, the kit reference, the style guide, the reference scenes
      MANUAL_ALL.md       everything in one file (for a chat without Projects: send it first, once)
    """
    rd = _remotion(base)
    if not rd:
        return {"error": "remotion/ was not found next to Recap Studio, so the manual cannot be built."}
    ver = kit_version(base)
    manual = A._read_text(os.path.join(rd, "kit", MANUAL_SOURCE)).replace("{{KIT_VERSION}}", str(ver)).replace("{{SCENES_PER_REPLY}}", str(SCENES_PER_REPLY))
    if not manual.strip():
        return {"error": "remotion/kit/MANUAL.md is missing."}
    parts = [("00_MANUAL.md", manual.strip())]
    for i, name in enumerate(("CONTRACT.md", "KIT.md", "STYLE_GUIDE.md"), start=1):
        txt = A._read_text(os.path.join(rd, "kit", name)).strip()
        if txt:
            parts.append((f"0{i}_{name}", txt))
    ex = A._example_sources(base)
    if ex:
        parts.append(("04_REFERENCE_SCENES.md", "# Reference scenes\n\nThey teach the kit and how each composition is built. Do NOT copy their layouts.\n\n" +
                      "\n\n".join(f"## {n}.tsx\n\n```tsx\n{src}\n```" for n, src in ex)))
    out = os.path.join(root, MANUAL_DIR)
    shutil.rmtree(out, ignore_errors=True)
    files = []
    for name, txt in parts:
        _write_text(os.path.join(out, name), txt + "\n")
        files.append(name)
    all_text = ("# RECAP STUDIO MANUAL (kit version %d)\n\nSend this once at the top of a new chat. Then send a FILM PACK and say a mode.\n\n" % ver +
                "\n\n---\n\n".join(t for _n, t in parts) + "\n")
    _write_text(os.path.join(out, "MANUAL_ALL.md"), all_text)
    files.append("MANUAL_ALL.md")
    how = (
        "HOW TO LOAD THE MANUAL (once)\n"
        "- Claude web: create a Project. Paste 00_MANUAL.md into the Project instructions and add the other files "
        "(01 to 04) to the Project knowledge. Every chat in that Project then knows the tool.\n"
        "- Google AI Studio: paste 00_MANUAL.md into System instructions and upload files 01 to 04 in the first message.\n"
        "- Any other chat: send MANUAL_ALL.md as the first message (file or paste), once per chat.\n"
        "Then, for each film: use 'Film pack' in the Scenes tab, upload FILM_PACK.md (and the images next to it) and say what you want: "
        "design / tweak scene X / review.\n"
        "Kit version %d: if the tool is updated, upload the manual again. A reply written for an older manual is refused with a plain message.\n" % ver)
    _write_text(os.path.join(out, "README.txt"), how)
    files.append("README.txt")
    return {"dir": out, "rel": MANUAL_DIR, "files": files, "version": ver, "bytes": len(all_text.encode("utf-8")),
            "instructions": manual.strip(), "all_text": all_text, "how": how}


# --------------------------------------------------------------------
# film pack (dynamic, per film)
# --------------------------------------------------------------------
def _composition_of(seg, kind, has_pic_default):
    m = A._motion(seg)
    comp = str(m.get("composition") or "").lower()
    has_pic = (kind in ("video", "image", "comic")) if kind else has_pic_default
    if comp not in A.COMPOSITIONS:
        comp = "overlay" if has_pic else "replace"
    if comp != "replace" and not has_pic:
        comp = "replace"
    return comp


def _neighbour(segs, j):
    if not (0 <= j < len(segs)):
        return None
    nb = segs[j]
    nbm = A._motion(nb)
    what = ("custom scene: " + A._short(nbm.get("brief"), 80)) if nbm.get("brief") else "footage"
    return f"{nb.get('id')}: {what}; narration: " + json.dumps(A._short(nb.get("narration") or "", 80), ensure_ascii=False)


def _asset_line(m):
    if not m.get("assets"):
        return ""
    try:
        import sceneassets as _sa
        reqs, _p = _sa.parse(m)
    except Exception:
        return ""
    desc = []
    for rq in reqs:
        how = (f"image {rq['name']}" if rq["kind"] == "image" else
               f"a frame of this segment's clip at {rq['t']:.1f}s" if rq["kind"] == "clip_at" else f"a frame of the film at {rq['t']:.0f}s")
        desc.append(f"{rq['id']} ({how})")
    return "Stills: " + "; ".join(desc) if desc else ""


def build_film_pack(root, base, include="auto", ids=None, plan_gate=False):
    """Writes <project>/film_pack/FILM_PACK.md (+ images) and returns
    {"dir", "rel", "file", "files", "images", "text", "count", "code_files": [ids], "bytes"}.
      include = "auto"  scene code for scenes that failed, are blocked or are stale (what the LLM must fix)
                "all"   every scene file that exists
                "none"  no code (design mode for a film with nothing written yet)
      ids     = scene ids to include code for in addition (Tweak / Copy current state of a chosen scene), and to put at the top.
      plan_gate = True: design mode must answer with a storyboard first (mode=plan), no scene files yet.
                  An approved storyboard (scenes/_plan.json) is always included, and the scenes must follow it.
    """
    ids = [str(i) for i in (ids or [])]
    rows = A.status(root)
    if not rows:
        return {"error": "No segment has a motion brief yet, so there is nothing to put in a film pack."}
    noted = []
    if RV is not None:                  # extra: scenes with open feedback travel first, with their code and sheets
        try:
            noted = [i for i in RV.open_ids(root) if i not in ids]
        except Exception:
            noted = []
        ids = ids + noted
    segs = A.youtube_segments(root)
    seg_by_id = {str(s.get("id")): s for s in segs}
    seg_ids = [str(s.get("id")) for s in segs]
    theme = A.load_theme(root)
    tl = A._read_json(os.path.join(root, "timeline.json"), {})
    kind = {s.get("id"): s.get("kind") for s in tl.get("segments", [])} if tl else {}
    ver = kit_version(base)
    film = ""
    try:
        proj = A._read_json(os.path.join(root, "project.json"), {})
        film = str(proj.get("topic") or proj.get("title") or "")
    except Exception:
        pass

    want_code = []
    for r in rows:
        if not r["exists"]:
            continue
        if include == "all" or r["id"] in ids or (include == "auto" and r["state"] in ("failed", "blocked", "stale")):
            want_code.append(r["id"])
    todo = [r["id"] for r in rows if r["state"] in ("missing", "stale", "failed", "blocked")]

    out_dir = os.path.join(root, PACK_DIR)
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)

    # images: test frames of scenes that failed (what went wrong), plus any contact sheets already made (R3 writes sheets/)
    images, image_notes = [], []

    def add_image(src_rel, label):
        if len(images) >= MAX_PACK_IMAGES:
            return
        src = os.path.join(root, src_rel.replace("/", os.sep))
        if not os.path.isfile(src):
            return
        name = f"img_{len(images) + 1:02d}_{os.path.basename(src_rel)}"
        shutil.copyfile(src, os.path.join(out_dir, name))
        images.append(name)
        image_notes.append(f"- {name}: {label}")

    # R3: the contact sheets of the SCENES (sheets/review/). The footage-selection sheets in sheets/ are not review material.
    if SH is not None:
        for rel, label in SH.review_images(root, limit=MAX_PACK_IMAGES, ids=ids or todo):
            add_image(rel, label)
    for r in rows:
        if r["state"] == "failed" or r["id"] in ids:
            for fr in r.get("frames", [])[:2]:
                add_image(fr, f"test frame of scene {r['id']} ({r['state']})")

    L = [f"# FILM PACK: {film or 'untitled film'}",
         f"kit version {ver} · made {time.strftime('%Y-%m-%d %H:%M')} · {len(segs)} segments · {len(rows)} with a motion brief · {len(todo)} to write or fix",
         "",
         "You already know the tool from the manual. Tell me which MODE you are in: design (write the missing scenes), "
         "tweak (change only what I name), review (judge the images, then fix only the failing scenes)"
         + (" or revise (act on the FEEDBACK section, only for the scenes it lists). " if noted else ". ") +
         
         "Reply in the one-block format of the manual, starting with the line `=== RECAP-REPLY kit=%d mode=<mode> ===`." % ver]
    # Say the mode outright. Before this the pack only asked the chat to "tell me which MODE you are in", and a chat with
    # earlier scene history picked revise for a film whose other scenes were not written yet (test report, Test 6B).
    missing = [r["id"] for r in rows if r["state"] in ("missing", "stale", "failed", "blocked", "pending") and (not ids or r["id"] in ids)]
    if noted:
        mode_line = f"MODE FOR THIS PACK: revise (the FEEDBACK section lists the scenes). Touch only those scenes."
    elif missing:
        mode_line = (f"MODE FOR THIS PACK: design. Not written yet: {', '.join(missing[:12])}" + (" ..." if len(missing) > 12 else "") +
                     ". Write exactly these scenes, in full, even if you have written or revised other scenes earlier in this chat. "
                     "Do not answer with revise unless the pack has a FEEDBACK section.")
    else:
        mode_line = "MODE FOR THIS PACK: every scene exists. Wait for my word (tweak, review or revise); do not rewrite anything unasked."
    L += ["", mode_line + " If I say a different mode in my message, mine wins."]
    plan = load_plan(root)
    if plan and plan.get("approved") and plan.get("rows"):
        L += ["", "PLAN GATE: the storyboard below is APPROVED (by me). In design mode write the scenes exactly as planned; "
                  "a line of the plan overrides the brief where they differ. Do not return a new plan unless I ask."]
    elif plan_gate:
        L += ["", "PLAN GATE: ON. In design mode do NOT write scene files yet. Reply with a storyboard only "
                  "(`=== RECAP-REPLY kit=%d mode=plan ===`, one `=== PLAN ===` section with one line per scene: `<id> | <composition> | <what appears> | <what moves>`, then `=== END ===`). "
                  "I will edit and approve it, then ask for the scenes." % ver]
    if RV is not None and noted:
        try:
            L += [""] + RV.pack_section(root, noted)
        except Exception:
            pass
    L += [
         "",
         "## THEME",
         "```json",
         json.dumps({k: v for k, v in theme.items() if not str(k).startswith("_")}, indent=2, ensure_ascii=False) if theme else
         '(no theme.json yet: use theme.palette / theme.fonts at run time, never fixed colours)',
         "```", ""]

    L.append("## SCENES (one block per segment with a motion brief)")
    ordered = ids + [r["id"] for r in rows if r["id"] not in ids]
    by_row = {r["id"]: r for r in rows}
    for sid in ordered:
        r = by_row.get(sid)
        seg = seg_by_id.get(sid)
        if not r or not seg:
            continue
        m = A._motion(seg)
        idx = seg_ids.index(sid)
        secs = r.get("seconds") or A._est_seconds(seg.get("narration") or seg.get("subtitle") or "")
        comp = _composition_of(seg, kind.get(sid), bool(seg.get("src") or seg.get("image") or seg.get("src_start")))
        head = f"### {sid}   [{r['state']}]   about {secs:.1f} s · composition {comp} · cost {m.get('cost') or 'low'}"
        cap, th = A.caption_override(seg.get("captions"))[0], A.theme_patch(seg.get("theme"))[0]
        if cap:
            head += f" · captions {cap}"
        L.append(head)
        L.append("Brief: " + str(m.get("brief") or ""))
        if m.get("data"):
            L.append("Data (arrives as `props`): " + json.dumps(m["data"], ensure_ascii=False))
        if m.get("style_notes"):
            L.append("Style notes: " + str(m["style_notes"]))
        if th:
            L.append("Theme patch for THIS scene (use it over the film theme): " + json.dumps(th, ensure_ascii=False))
        al = _asset_line(m)
        if al:
            L.append(al + ". Each can be missing: check assets.<id>?.ok.")
        L.append("Narration over it: " + json.dumps(str(seg.get("narration") or seg.get("subtitle") or ""), ensure_ascii=False))
        if plan and plan.get("approved"):
            pl = next((x["text"] for x in plan.get("rows", []) if x.get("id") == sid), "")
            if pl:
                L.append("APPROVED PLAN: " + pl)
        for label, j in (("Before", idx - 1), ("After", idx + 1)):
            nbt = _neighbour(segs, j)
            if nbt:
                L.append(f"{label} it, {nbt}")
        if r.get("message") and r["state"] not in ("ok", "ready"):
            L.append("Tool message: " + str(r["message"]))
        if r.get("warnings"):
            L.append("Notes: " + " · ".join(r["warnings"]))
        L.append("File: scenes/%s.tsx %s" % (sid, "(code below)" if sid in want_code else "(exists, not included: ask me to include it for a tweak)" if r["exists"] else "(not written yet)"))
        L.append("")

    L.append("## STORY SO FAR (all segments, for context)")
    for s in segs:
        sid = str(s.get("id"))
        mark = " [scene]" if A._motion(s).get("brief") else ""
        L.append(f"- {sid}{mark}: " + json.dumps(A._short(s.get("narration") or s.get("subtitle") or "", 110), ensure_ascii=False))
    L.append("")

    if want_code:
        L.append("## CURRENT SCENE FILES (edit these, do not rewrite from memory)")
        for sid in want_code:
            code = A._read_text(os.path.join(root, A.SCENES_DIR, sid + ".tsx")).rstrip("\n")
            L += [f"=== CURRENT FILE scenes/{sid}.tsx ===", code, f"=== END CURRENT FILE ===", ""]
    if image_notes:
        L.append("## IMAGES SENT WITH THIS PACK")
        L += image_notes
        L.append("")
    text = "\n".join(L)
    _write_text(os.path.join(out_dir, PACK_FILE), text)

    todo_ids = ids + [i for i in todo if i not in ids]
    _write_text(os.path.join(root, REQUEST_FILE), json.dumps({"requested": todo_ids, "received": [], "made": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=2))
    return {"dir": out_dir, "rel": PACK_DIR, "file": PACK_FILE, "files": [PACK_FILE] + images, "images": images, "text": text,
            "count": len(rows), "todo": todo, "code_files": want_code, "bytes": len(text.encode("utf-8")), "version": ver, "feedback": noted}


# --------------------------------------------------------------------
# one-block reply: parse
# --------------------------------------------------------------------
def _strip_fences(code):
    lines = code.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    if lines and FENCE_LINE_RE.match(lines[0]):
        lines.pop(0)
    if lines and lines[-1].strip() == "```":
        lines.pop()
    return "\n".join(lines).strip("\n")


def _looks_complete(code):
    """A file that lost its END marker is kept only if it looks finished: it has an export default and balanced brackets."""
    if "export default" not in code:
        return False
    for a, b in (("{", "}"), ("(", ")"), ("[", "]")):
        if code.count(a) != code.count(b):
            return False
    tail = code.rstrip().rsplit("\n", 1)[-1].strip()
    return bool(tail) and tail[-1] in ";})"


def parse_marked(text):
    """Parses the one-block format. Returns
    {"marked": bool, "kit": int|None, "mode": str|None, "files": [(path, code)], "ended": bool,
     "incomplete": path|None, "notes": str}.  'files' holds only files believed complete."""
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    res = {"marked": False, "kit": None, "mode": None, "files": [], "ended": False, "incomplete": None, "notes": "", "plan": []}
    cur = None            # ("FILE", path) | ("NOTES", None) | None
    buf = []
    chunks = []           # (kind, path, [lines])

    def flush():
        if cur is not None:
            chunks.append((cur[0], cur[1], buf[:]))

    for line in text.split("\n"):
        m = MARKER_RE.match(line)
        if not m:
            buf.append(line)
            continue
        kind = m.group(1).upper()
        arg = (m.group(2) or "").strip().strip("`*_ ")
        if kind == "RECAP-REPLY":
            res["marked"] = True
            km, mm = KIT_IN_HEADER_RE.search(arg), MODE_IN_HEADER_RE.search(arg)
            res["kit"] = int(km.group(1)) if km else res["kit"]
            res["mode"] = mm.group(1).lower() if mm else res["mode"]
            flush(); cur = None; buf = []
        elif kind == "FILE" and arg:
            res["marked"] = True
            flush(); cur = ("FILE", arg.replace("\\", "/")); buf = []
        elif kind == "NOTES":
            res["marked"] = True
            flush(); cur = ("NOTES", None); buf = []
        elif kind == "PLAN":
            res["marked"] = True
            flush(); cur = ("PLAN", None); buf = []
        elif kind == "END":
            res["marked"] = True
            res["ended"] = True
            flush(); cur = None; buf = []
            break
        else:
            buf.append(line)
    else:
        flush()
    files = [(p, _strip_fences("\n".join(b))) for k, p, b in chunks if k == "FILE"]
    res["notes"] = "\n".join("\n".join(b).strip() for k, _p, b in chunks if k == "NOTES").strip()
    res["plan"] = parse_plan("\n".join("\n".join(b) for k, _p, b in chunks if k == "PLAN"))
    files = [(p, c) for p, c in files if c.strip()]
    if res["marked"] and not res["ended"] and files:
        lp, lc = files[-1]
        if not _looks_complete(lc):
            res["incomplete"] = lp
            files = files[:-1]
    res["files"] = [(p, c + "\n") for p, c in files]
    return res


# --------------------------------------------------------------------
# plan gate (R3): the storyboard before any scene code
# --------------------------------------------------------------------
PLAN_LINE_RE = re.compile(r"^[ \t>*`_|-]*([A-Za-z0-9][A-Za-z0-9_.-]*)[ \t*`_]*(?:\||:|\u2192|->|\u2013|\u2014)[ \t]*(.+?)[ \t*`_]*$")


def parse_plan(text):
    """'d_04 | overlay | a big 70 lands on the shot | ring fills, number counts' per line -> [{"id", "text"}] (order kept, last line per id wins)."""
    rows = {}
    for line in str(text or "").replace("\r", "").split("\n"):
        line = line.strip()
        if not line or set(line) <= set("|-: "):                # blank lines and markdown table rules
            continue
        m = PLAN_LINE_RE.match(line)
        if not m or m.group(1).lower() in ("id", "scene", "segment", "no", "nr"):
            continue
        body = " | ".join(p.strip() for p in m.group(2).strip().strip("|").split("|") if p.strip())
        if body:
            rows[m.group(1)] = body
    return [{"id": k, "text": v} for k, v in rows.items()]


def load_plan(root):
    p = A._read_json(os.path.join(root, PLAN_FILE), None)
    return p if isinstance(p, dict) else None


def save_plan(root, rows, approved=False):
    """rows: [{"id", "text"}] (the UI sends the edited table). Only ids that have a motion brief are kept. -> the saved plan."""
    known = {r["id"] for r in A.status(root)}
    clean, seen = [], set()
    for r in rows or []:
        sid, txt = str((r or {}).get("id") or "").strip(), str((r or {}).get("text") or "").strip()
        if sid in known and txt and sid not in seen:
            clean.append({"id": sid, "text": txt[:600]})
            seen.add(sid)
    plan = {"rows": clean, "approved": bool(approved and clean), "saved": time.strftime("%Y-%m-%d %H:%M:%S")}
    _write_text(os.path.join(root, PLAN_FILE), json.dumps(plan, indent=2, ensure_ascii=False))
    return plan


def clear_plan(root):
    try:
        os.remove(os.path.join(root, PLAN_FILE))
    except OSError:
        pass


# --------------------------------------------------------------------
# request tracking (what is still missing from a long film)
# --------------------------------------------------------------------
def _request(root):
    r = A._read_json(os.path.join(root, REQUEST_FILE), None)
    return r if isinstance(r, dict) else None


def _note_received(root, ids):
    r = _request(root)
    if not r:
        return None
    got = list(dict.fromkeys(list(r.get("received") or []) + list(ids)))
    r["received"] = got
    _write_text(os.path.join(root, REQUEST_FILE), json.dumps(r, indent=2))
    return r


def remaining_ids(root):
    r = _request(root)
    if r:
        return [i for i in r.get("requested", []) if i not in set(r.get("received") or [])]
    return [x["id"] for x in A.status(root) if x["state"] in ("missing", "stale")]


def continue_message(root, base, cut_after=None, incomplete=None):
    """One line to send back to the chat when a reply was cut off."""
    ver = kit_version(base)
    rest = remaining_ids(root)
    if incomplete and incomplete not in rest:
        rest = [incomplete] + rest
    if not rest:
        return ""
    first = rest[0]
    batch = rest[:SCENES_PER_REPLY]
    return (f"Your last reply was cut off{' after scene ' + cut_after if cut_after else ''}. Continue from scene {first}: "
            f"send these scenes in full, in the same one-block format (start with `=== RECAP-REPLY kit={ver} mode=continue ===`, "
            f"at most {SCENES_PER_REPLY} scenes, end with `=== END ===`): {', '.join(batch)}."
            + (f" After that, {len(rest) - len(batch)} more will remain." if len(rest) > len(batch) else ""))


# --------------------------------------------------------------------
# import
# --------------------------------------------------------------------
def _empty_result():
    return {"imported": [], "new": [], "changed": [], "unchanged": [], "skipped": [], "warnings": [], "refused": "",
            "truncated": False, "incomplete": None, "continue_message": "", "remaining": [], "notes": "", "mode": None,
            "kit": None, "kit_current": None, "format": "", "plan": []}


def _merge(res, part):
    for k in ("imported", "new", "changed", "unchanged"):
        res[k] += [x for x in part.get(k, []) if x not in res[k]]
    res["skipped"] += part.get("skipped", [])
    res["warnings"] += part.get("warnings", [])


def import_text(root, base, text):
    """Imports one pasted reply (one-block format or the old fenced format). Never raises for bad input."""
    res = _empty_result()
    cur = kit_version(base) if base else None
    res["kit_current"] = cur
    pm = parse_marked(text)
    if pm["marked"]:
        res["format"] = "block"
        res["kit"], res["mode"], res["notes"] = pm["kit"], pm["mode"], pm["notes"]
        if cur is not None and pm["kit"] is not None and pm["kit"] < cur:
            res["refused"] = (f"The chat wrote this for kit version {pm['kit']}, but the tool is on version {cur}. "
                              f"The manual in the chat is older than the tool: upload the new manual pack (Scenes tab > Manual pack), "
                              f"then ask again. Nothing was imported.")
            return res
        if cur is not None and pm["kit"] is not None and pm["kit"] > cur:
            res["warnings"].append(f"the reply is for kit version {pm['kit']} but the tool is on {cur}; update Recap Studio if scenes fail")
        if pm["kit"] is None:
            res["warnings"].append("the reply has no '=== RECAP-REPLY kit=N ===' line, so its kit version could not be checked")
        files = pm["files"]
        if pm["plan"]:
            known = {r["id"] for r in A.status(root)}
            keep = [r for r in pm["plan"] if r["id"] in known]
            for r in pm["plan"]:
                if r["id"] not in known:
                    res["warnings"].append(f"plan line for '{r['id']}' ignored: no segment with a motion brief has that id")
            if keep:
                save_plan(root, keep, approved=False)
                res["plan"] = keep
            if not files:
                _finish(root, base, res)
                return res
        if pm["incomplete"]:
            res["truncated"] = True
            res["incomplete"] = os.path.basename(pm["incomplete"])[:-4] if pm["incomplete"].lower().endswith(".tsx") else pm["incomplete"]
        elif not pm["ended"]:
            res["truncated"] = True
            res["warnings"].append("the reply has no '=== END ===' line, but its last file looks complete, so it was kept")
        if not files:
            res["skipped"].append(("(reply)", "no complete '=== FILE scenes/<id>.tsx ===' sections were found" +
                                   ("; the reply seems to have been cut off in the first file" if pm["incomplete"] else "")))
        else:
            _merge(res, A.apply_scene_files(root, files))
    else:
        res["format"] = "fenced"
        legacy = A.parse_reply(text)
        if not legacy:
            res["skipped"].append(("(reply)", "no scenes were found. Expected the block format ('=== FILE scenes/<id>.tsx ===' ... '=== END ===') "
                                              "or one ```tsx block per scene that starts with '// FILE: scenes/<id>.tsx'"))
        else:
            _merge(res, A.apply_scene_files(root, legacy))
    _finish(root, base, res)
    return res


def _finish(root, base, res):
    _note_received(root, res["imported"] + res["unchanged"])
    res["addressed"] = []
    if RV is not None and res.get("changed"):       # extra: a changed scene with open feedback is waiting for your look
        try:
            res["addressed"] = RV.mark_addressed(root, res["changed"])
        except Exception:
            pass
    res["remaining"] = remaining_ids(root)
    if res["truncated"]:
        got = (res["new"] + res["changed"] + res["unchanged"])
        res["continue_message"] = continue_message(root, base, cut_after=got[-1] if got else None, incomplete=res["incomplete"])


def import_files(root, base, items):
    """items = [(file name, bytes)]: .txt / .md (a saved reply), .tsx (one scene, named by the file), .zip (any of those).
    Several replies at once are fine; the files are applied in order, later versions win."""
    res = _empty_result()
    res["kit_current"] = kit_version(base) if base else None
    texts, raw = [], []

    def take(name, data):
        low = name.lower()
        base_name = os.path.basename(name.replace("\\", "/"))
        if low.endswith(".tsx"):
            raw.append((base_name, data.decode("utf-8", errors="replace")))
        elif low.endswith((".txt", ".md", ".reply")):
            texts.append((base_name, data.decode("utf-8", errors="replace")))
        else:
            res["skipped"].append((base_name, "not a .txt, .md, .tsx or .zip file"))

    for name, data in items:
        if str(name).lower().endswith(".zip"):
            if len(data) > MAX_ZIP_BYTES:
                res["skipped"].append((name, "the zip is too large (limit %d MB)" % (MAX_ZIP_BYTES // 1048576)))
                continue
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    entries = [i for i in zf.infolist() if not i.is_dir()][:MAX_ZIP_ENTRIES]
                    total = 0
                    for info in sorted(entries, key=lambda i: i.filename):
                        total += info.file_size
                        if total > MAX_ZIP_BYTES * 2:
                            res["skipped"].append((name, "the zip expands to too much data; the rest was ignored"))
                            break
                        if "_old/" in info.filename.replace("\\", "/") or "__MACOSX" in info.filename:
                            continue
                        take(info.filename, zf.read(info))          # in memory only: nothing is extracted to disk
            except zipfile.BadZipFile:
                res["skipped"].append((name, "this is not a valid zip file"))
        else:
            take(str(name), data)

    ver = res["kit_current"]
    files = []
    truncated_ids = []
    for name, t in texts:
        pm = parse_marked(t)
        if pm["marked"]:
            res["format"] = "block"
            res["kit"], res["mode"] = pm["kit"], pm["mode"] or res["mode"]
            if ver is not None and pm["kit"] is not None and pm["kit"] < ver:
                res["skipped"].append((name, f"written for kit version {pm['kit']}, the tool is on {ver}: upload the new manual pack and ask again"))
                res["refused"] = res["refused"] or "Some files were written for an older manual and were refused. Upload the new manual pack."
                continue
            files += pm["files"]
            if pm["incomplete"] or not pm["ended"]:
                res["truncated"] = True
                if pm["incomplete"]:
                    res["incomplete"] = os.path.basename(pm["incomplete"])[:-4]
        else:
            legacy = A.parse_reply(t)
            if legacy:
                files += legacy
            else:
                res["skipped"].append((name, "no scenes found in this file"))
    for name, code in raw:
        if "export default" not in code:
            res["warnings"].append(f"{name}: no 'export default'; saved anyway, the check will reject it")
        files.append(("scenes/" + name, code.rstrip("\n") + "\n"))
    if files:
        _merge(res, A.apply_scene_files(root, files))
    elif not res["skipped"]:
        res["skipped"].append(("(drop)", "nothing usable was found"))
    _finish(root, base, res)
    return res


def import_payload(root, base, body):
    """The web UI sends {"text": "..."} (paste) or {"files": [{"name": "...", "text": "..."} | {"name": "...", "b64": "..."}]}."""
    body = body or {}
    items = []
    for f in body.get("files") or []:
        if not isinstance(f, dict):
            continue
        name = str(f.get("name") or "file.txt")
        try:
            data = base64.b64decode(f["b64"]) if f.get("b64") else str(f.get("text") or "").encode("utf-8")
        except Exception:
            continue
        items.append((name, data))
    pasted = str(body.get("text") or "")
    if items:
        if pasted.strip():
            items.insert(0, ("pasted.txt", pasted.encode("utf-8")))
        return import_files(root, base, items)
    return import_text(root, base, pasted)


def summary_lines(res):
    """A plain-language summary of an import result (the UI shows it; the CLI can print it)."""
    out = []
    if res.get("refused"):
        return [res["refused"]]
    if res.get("plan"):
        out.append(f"Storyboard received for {len(res['plan'])} scene(s). Read it in the Scenes tab, edit any line, then press Approve.")
    if res["new"]:
        out.append("New: " + ", ".join(res["new"]))
    if res["changed"]:
        out.append("Changed: " + ", ".join(res["changed"]) + " (the old versions are in scenes/_old)")
    if res["unchanged"]:
        out.append("Already up to date: " + ", ".join(res["unchanged"]))
    if res.get("addressed"):
        out.append("Your feedback was applied to: " + ", ".join(res["addressed"]) + ". Look at the scene, then mark the note Done, or Reopen it (Versions lets you go back).")
    if res.get("truncated"):
        out.append("The reply was cut off" + (f" in {res['incomplete']}" if res.get("incomplete") else "") + "; the complete scenes were kept.")
    if res.get("remaining") and not res.get("plan"):
        out.append("Still to come: " + ", ".join(res["remaining"]))
    return out
