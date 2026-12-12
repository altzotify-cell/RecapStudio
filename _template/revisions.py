"""Revision loop (extra, not the gameplan R4): feedback on a scene -> the chat redoes only that scene -> compare, keep or roll back.

  notes     scenes/_notes.json   what you said about a scene ("too slow", "number to the left"). open -> addressed -> done / dismissed.
  history   scenes/_old/         every replaced scene file is already kept here (authoring.apply_scene_files); this module lists
                                 them, shows a diff against the current file, and restores one (the current file is kept too).
  pack      packs.py asks for the open notes: the film pack gets a FEEDBACK section, the scene code and contact sheets of the
            noted scenes, and the chat answers in mode "revise" with only those files.
  import    a scene that arrives changed while it has open notes moves them to "addressed" (you look at it, then Done or Reopen).

Standard library only; takes folders, never the recap module (like authoring.py and packs.py).
"""

import difflib
import json
import os
import re
import shutil
import time

import authoring as A

NOTES_FILE = os.path.join(A.SCENES_DIR, "_notes.json")
OLD_DIR = os.path.join(A.SCENES_DIR, "_old")
STATES = ("open", "addressed", "done", "dismissed")
MAX_NOTE_CHARS = 800
MAX_NOTES_PER_SCENE = 30
MAX_DIFF_LINES = 400
VERSION_RE = re.compile(r"^(?P<sid>.+)\.(?P<stamp>\d{8}-\d{6})(?:_(?P<n>\d+))?\.tsx$")


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _norm(code):
    return str(code or "").replace("\r\n", "\n").strip()


# --------------------------------------------------------------------
# notes
# --------------------------------------------------------------------
def load_notes(root):
    d = A._read_json(os.path.join(root, NOTES_FILE), None)
    if not isinstance(d, dict) or not isinstance(d.get("notes"), list):
        return {"next": 1, "notes": []}
    d.setdefault("next", 1 + max([int(n.get("n") or 0) for n in d["notes"]] + [0]))
    return d


def _save_notes(root, d):
    A._write_json(os.path.join(root, NOTES_FILE), d)


def _known_ids(root):
    return {r["id"] for r in A.status(root)}


def add_note(root, sid, text):
    """-> {"ok": True, "note": {...}} or {"error": "..."}. A note needs a scene that has a brief and some words."""
    sid, text = str(sid or "").strip(), " ".join(str(text or "").split())
    if not text:
        return {"error": "Write what should change first."}
    if sid not in _known_ids(root):
        return {"error": f"Scene {sid or '?'} was not found (it needs a motion brief)."}
    d = load_notes(root)
    mine = [n for n in d["notes"] if n.get("scene") == sid and n.get("state") in ("open", "addressed")]
    if len(mine) >= MAX_NOTES_PER_SCENE:
        return {"error": f"Scene {sid} already has {MAX_NOTES_PER_SCENE} notes; mark some as done first."}
    if any(n.get("scene") == sid and n.get("state") == "open" and n.get("text") == text[:MAX_NOTE_CHARS] for n in d["notes"]):
        return {"error": "That note is already there."}
    note = {"n": d["next"], "scene": sid, "text": text[:MAX_NOTE_CHARS], "state": "open", "made": _now()}
    d["next"] += 1
    d["notes"].append(note)
    _save_notes(root, d)
    return {"ok": True, "note": note}


def set_note(root, n, state):
    """state = open | addressed | done | dismissed | delete. -> {"ok": True} or {"error"}"""
    d = load_notes(root)
    for i, note in enumerate(d["notes"]):
        if int(note.get("n") or 0) == int(n):
            if state == "delete":
                del d["notes"][i]
            elif state in STATES:
                note["state"] = state
                note["changed"] = _now()
            else:
                return {"error": "unknown state"}
            _save_notes(root, d)
            return {"ok": True}
    return {"error": "note not found"}


def notes_for(root, states=("open",)):
    """{scene id: [note, ...]} in the order they were written."""
    out = {}
    for n in load_notes(root)["notes"]:
        if n.get("state") in states:
            out.setdefault(str(n.get("scene")), []).append(n)
    return out


def open_ids(root):
    """Scene ids with at least one open note, in script order."""
    have = notes_for(root)
    return [r["id"] for r in A.status(root) if r["id"] in have]


def mark_addressed(root, ids):
    """Called after an import: open notes of scenes that arrived changed become 'addressed'. -> [scene ids touched]"""
    ids = {str(i) for i in ids or []}
    if not ids:
        return []
    d = load_notes(root)
    touched = []
    for n in d["notes"]:
        if n.get("state") == "open" and str(n.get("scene")) in ids:
            n["state"] = "addressed"
            n["changed"] = _now()
            if n["scene"] not in touched:
                touched.append(n["scene"])
    if touched:
        _save_notes(root, d)
    return touched


def counts(root):
    """{scene id: {"open": n, "addressed": n}} for the Scenes tab."""
    out = {}
    for n in load_notes(root)["notes"]:
        st = n.get("state")
        if st in ("open", "addressed"):
            c = out.setdefault(str(n.get("scene")), {"open": 0, "addressed": 0})
            c[st] += 1
    return out


def pack_section(root, ids=None):
    """Lines for the film pack (empty list when there is no open feedback)."""
    have = notes_for(root)
    order = [i for i in (ids or open_ids(root)) if i in have]
    if not order:
        return []
    L = ["## FEEDBACK FROM ME (mode: revise)",
         "These are my words about scenes that already exist. In mode `revise` change ONLY what a note asks for, starting from the CURRENT FILE "
         "below, and return only the scenes listed here, complete. Keep everything the notes do not mention (timing, layout, colours). "
         "If two notes on one scene pull in different directions, follow the newest and say so in NOTES. "
         "If a note cannot be done inside the kit, say why in NOTES and leave that scene's file out.", ""]
    for sid in order:
        L.append(f"### {sid}")
        for k, n in enumerate(have[sid], 1):
            L.append(f"{k}. {n['text']}")
        vs = versions(root, sid)
        if len(vs) > 1:
            L.append(f"(this scene has been rewritten {len(vs) - 1} time(s) already)")
        L.append("")
    return L


# --------------------------------------------------------------------
# version history
# --------------------------------------------------------------------
def _old_path(root, name):
    return os.path.join(root, OLD_DIR, name)


def versions(root, sid):
    """Newest first: [{"id": "current" | "<stamp>", "file", "when", "lines", "bytes", "current": bool}]. 'current' is first when it exists."""
    sid = str(sid)
    out = []
    cur = os.path.join(root, A.SCENES_DIR, sid + ".tsx")
    if os.path.isfile(cur):
        txt = A._read_text(cur)
        out.append({"id": "current", "file": f"{A.SCENES_DIR}/{sid}.tsx", "when": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(os.path.getmtime(cur))),
                    "lines": txt.count("\n") + 1, "bytes": len(txt.encode("utf-8")), "current": True})
    d = os.path.join(root, OLD_DIR)
    old = []
    if os.path.isdir(d):
        for name in os.listdir(d):
            m = VERSION_RE.match(name)
            if m and m.group("sid") == sid:
                old.append((m.group("stamp"), int(m.group("n") or 0), name))
    for stamp, n, name in sorted(old, reverse=True):
        txt = A._read_text(_old_path(root, name))
        vid = stamp + (f"_{n}" if n else "")
        when = f"{stamp[:4]}-{stamp[4:6]}-{stamp[6:8]} {stamp[9:11]}:{stamp[11:13]}:{stamp[13:15]}"
        out.append({"id": vid, "file": f"{OLD_DIR}/{name}", "when": when, "lines": txt.count("\n") + 1,
                    "bytes": len(txt.encode("utf-8")), "current": False})
    return out


def _version_text(root, sid, vid):
    """The code of a version, or None. vid is 'current' or a stamp as returned by versions()."""
    sid = str(sid)
    if vid == "current":
        p = os.path.join(root, A.SCENES_DIR, sid + ".tsx")
        return A._read_text(p) if os.path.isfile(p) else None
    if not re.match(r"^\d{8}-\d{6}(_\d+)?$", str(vid)):
        return None
    stamp, _, n = str(vid).partition("_")
    p = _old_path(root, f"{sid}.{stamp}" + (f"_{n}" if n else "") + ".tsx")
    return A._read_text(p) if os.path.isfile(p) else None


def diff(root, sid, vid, against="current"):
    """Unified diff from version `vid` to `against` (default: the current file). -> {"diff", "added", "removed", "truncated"} | {"error"}"""
    a, b = _version_text(root, sid, vid), _version_text(root, sid, against)
    if a is None or b is None:
        return {"error": "That version was not found."}
    al, bl = _norm(a).split("\n"), _norm(b).split("\n")
    lines = list(difflib.unified_diff(al, bl, fromfile=f"{sid} ({vid})", tofile=f"{sid} ({against})", n=2, lineterm=""))
    added = sum(1 for x in lines if x.startswith("+") and not x.startswith("+++"))
    removed = sum(1 for x in lines if x.startswith("-") and not x.startswith("---"))
    cut = len(lines) > MAX_DIFF_LINES
    return {"diff": "\n".join(lines[:MAX_DIFF_LINES]) if lines else "", "added": added, "removed": removed, "truncated": cut, "same": not lines}


def _stamp_for(root, sid):
    """A name for a backup that does not clash with an existing one (two backups in the same second)."""
    base = time.strftime("%Y%m%d-%H%M%S")
    name, n = f"{sid}.{base}.tsx", 0
    while os.path.exists(_old_path(root, name)):
        n += 1
        name = f"{sid}.{base}_{n}.tsx"
    return name


def restore(root, sid, vid):
    """Makes version `vid` the current file. The file it replaces is kept in _old first, so a restore can be undone.
    -> {"ok": True, "message"} | {"error"}"""
    sid = str(sid)
    if not A.NAME_RE.match(sid):
        return {"error": "bad scene id"}
    if vid == "current":
        return {"error": "That is already the current version."}
    code = _version_text(root, sid, vid)
    if code is None:
        return {"error": "That version was not found."}
    dest = os.path.join(root, A.SCENES_DIR, sid + ".tsx")
    if os.path.isfile(dest):
        if _norm(A._read_text(dest)) == _norm(code):
            return {"error": "The current file is already identical to that version."}
        os.makedirs(os.path.join(root, OLD_DIR), exist_ok=True)
        shutil.copyfile(dest, _old_path(root, _stamp_for(root, sid)))
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, "w", encoding="utf-8", newline="\n") as f:
        f.write(code)
    # the cached check belongs to the old code: drop it so 'Check scenes' looks at this one
    cache_path = os.path.join(root, A.SCENES_DIR, "_cache.json")
    cache = A._read_json(cache_path, {})
    if isinstance(cache.get("scenes"), dict) and sid in cache["scenes"]:
        del cache["scenes"][sid]
        A._write_json(cache_path, cache)
    # restoring is a decision about the picture, so notes that were waiting for a look are not 'addressed' any more
    d = load_notes(root)
    changed = False
    for n in d["notes"]:
        if n.get("scene") == sid and n.get("state") == "addressed":
            n["state"], n["changed"] = "open", _now()
            changed = True
    if changed:
        _save_notes(root, d)
    return {"ok": True, "message": f"Scene {sid} is back to the version from {vid}. The version it replaced is still in the history. Run Check scenes to look at it. Only the scene file goes back: the film's colours live in theme.json (older ones are in theme_history/), so if the colours still look wrong, restore the theme too."}


# --------------------------------------------------------------------
# for the Scenes tab
# --------------------------------------------------------------------
def overview(root):
    """{scene id: {"notes": [..open and addressed..], "versions": n_old}} for every scene that has either."""
    out = {}
    for n in load_notes(root)["notes"]:
        if n.get("state") in ("open", "addressed"):
            out.setdefault(str(n["scene"]), {"notes": [], "versions": 0})["notes"].append(n)
    d = os.path.join(root, OLD_DIR)
    if os.path.isdir(d):
        for name in os.listdir(d):
            m = VERSION_RE.match(name)
            if m:
                out.setdefault(m.group("sid"), {"notes": [], "versions": 0})["versions"] += 1
    return out
