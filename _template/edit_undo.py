#!/usr/bin/env python3
"""F5b: undo / redo for the edit (gameplan section 36.3: 30 steps).

`edit_revisions.commit` calls `push()` with the edit as it was BEFORE every change (yours, an LLM answer, a drag), so one undo step is one
revision (a drag that coalesces into one revision is one step). `undo()` / `redo()` put a snapshot back THROUGH `commit`, so the revision
log and the "what changed" block say so ("you undid: ...") and the LLM learns about it; they are never silent.

Stored in `edit/edit_undo.json` (items only, no media). Ids are never reused: the counters never go back. Stdlib only.
"""
import copy
import json
import os

import edit_schema as S

UNDO_FILE = os.path.join(S.EDIT_DIR, "edit_undo.json")
MAX_STEPS = 30


def _path(root):
    return os.path.join(root, UNDO_FILE)


def load(root):
    try:
        with open(_path(root), encoding="utf-8-sig") as f:
            d = json.load(f)
        if isinstance(d, dict):
            d["undo"] = [x for x in (d.get("undo") or []) if isinstance(x, dict) and isinstance(x.get("edit"), dict)]
            d["redo"] = [x for x in (d.get("redo") or []) if isinstance(x, dict) and isinstance(x.get("edit"), dict)]
            return d
    except (OSError, ValueError):
        pass
    return {"undo": [], "redo": []}


def _save(root, d):
    d["undo"] = d["undo"][-MAX_STEPS:]
    d["redo"] = d["redo"][-MAX_STEPS:]
    os.makedirs(os.path.dirname(_path(root)), exist_ok=True)
    tmp = _path(root) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, _path(root))


def push(root, old, entry):
    """A change was committed: remember the edit as it was before it. A new change ends the redo line."""
    d = load(root)
    d["undo"].append({"rev": entry.get("rev"), "desc": str(entry.get("desc") or "edit")[:200], "edit": old})
    d["redo"] = []
    _save(root, d)


def state(root):
    d = load(root)
    return {"can_undo": bool(d["undo"]), "can_redo": bool(d["redo"]), "n_undo": len(d["undo"]), "n_redo": len(d["redo"]),
            "undo_desc": d["undo"][-1]["desc"] if d["undo"] else "", "redo_desc": d["redo"][-1]["desc"] if d["redo"] else ""}


def _restore(root, snap, label, fps_default, other_stack):
    import edit_revisions as R
    cur = S.load(root, fps_default)
    new = copy.deepcopy(snap["edit"])
    new["next_item"] = max(int(cur.get("next_item") or 1), int(new.get("next_item") or 1))      # an id is never handed out twice
    new["next_source"] = max(int(cur.get("next_source") or 1), int(new.get("next_source") or 1))
    res = R.commit(root, new, by="you", desc="%s: %s" % (label, snap["desc"]), fps_default=fps_default, autolock=False, undoable=False)
    return cur, res


def undo(root, fps_default=24):
    """-> {"ok", "message"} or {"error"}."""
    d = load(root)
    if not d["undo"]:
        return {"error": "There is nothing to undo."}
    snap = d["undo"].pop()
    cur, res = _restore(root, snap, "you undid", fps_default, "redo")
    d["redo"].append({"rev": res.get("rev"), "desc": snap["desc"], "edit": cur})
    _save(root, d)
    return {"ok": True, "message": "Undid: %s" % snap["desc"]}


def redo(root, fps_default=24):
    d = load(root)
    if not d["redo"]:
        return {"error": "There is nothing to redo."}
    snap = d["redo"].pop()
    cur, res = _restore(root, snap, "you redid", fps_default, "undo")
    d["undo"].append({"rev": res.get("rev"), "desc": snap["desc"], "edit": cur})
    _save(root, d)
    return {"ok": True, "message": "Redid: %s" % snap["desc"]}
