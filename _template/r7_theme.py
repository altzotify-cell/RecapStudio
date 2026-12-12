#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""R7: theme editor + theme restore for Studio.   (imports only authoring.py; never touches scenes, timeline or recap.py)

    list_history(root)            -> [{file, name, saved, palette, ...}] newest first (theme_history/)
    current(root)                 -> the theme.json as an editable dict (or {})
    save_edit(root, patch)        -> (ok, message): validated edit; the old theme goes to theme_history/ first
    restore(root, file)           -> (ok, message): put an older theme back; the current one goes to theme_history/ first
    summarize_change(old, new)    -> short plain text

Edited / restored themes are marked  "_source": "you" / "restored",  so a later pasted Claude theme never silently replaces them
(authoring.apply_theme keeps any theme that is not marked "claude" and writes the proposal to theme.proposed.json).
Scene versions never carry the palette; this is the way back for it.
"""
import json
import os
import re
import time

import authoring as A

HIST = "theme_history"
FILE_RE = re.compile(r"^theme_[0-9_]+(_\d+)?\.json$")


def _read(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _write(path, data):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    os.replace(tmp, path)


def current(root):
    return _read(os.path.join(root, A.THEME_FILE)) or {}


def _archive(root):
    """Save the current theme.json into theme_history/ (unique name). -> file name or ''."""
    cur = _read(os.path.join(root, A.THEME_FILE))
    if cur is None:
        return ""
    hist = os.path.join(root, HIST)
    os.makedirs(hist, exist_ok=True)
    base = "theme_" + time.strftime("%Y%m%d_%H%M%S")
    name, n = base + ".json", 1
    while os.path.exists(os.path.join(hist, name)):
        n += 1
        name = f"{base}_{n}.json"
    _write(os.path.join(hist, name), cur)
    return name


def list_history(root):
    hist = os.path.join(root, HIST)
    out = []
    try:
        names = sorted((f for f in os.listdir(hist) if FILE_RE.match(f)), reverse=True)
    except OSError:
        return out
    for f in names[:30]:
        d = _read(os.path.join(hist, f))
        if d is None:
            continue
        out.append({"file": f, "name": d.get("name") or "unnamed", "palette": d.get("palette") or {},
                    "energy": d.get("energy") or "", "saved": os.path.getmtime(os.path.join(hist, f))})
    return out


def summarize_change(old, new):
    old, new = old or {}, new or {}
    bits = []
    for k, label in (("name", "name"), ("energy", "energy"), ("sound", "sound theme"), ("grain", "grain")):
        if old.get(k) != new.get(k):
            bits.append(f"{label}: {old.get(k, '-')} -> {new.get(k, '-')}")
    op, np_ = old.get("palette") or {}, new.get("palette") or {}
    ch = [k for k in sorted(set(op) | set(np_)) if op.get(k) != np_.get(k)]
    if ch:
        bits.append("colours changed: " + ", ".join(ch))
    if (old.get("fonts") or {}) != (new.get("fonts") or {}):
        bits.append("fonts changed")
    return "; ".join(bits) or "no visible change"


def save_edit(root, patch):
    """Merge a validated patch (same keys as theme.json) into the current theme. Palette keys merge one by one."""
    if not isinstance(patch, dict):
        return False, "nothing to save"
    cleaned, msgs = A.clean_theme(patch)
    if not cleaned:
        return False, "; ".join(msgs) or "the theme had nothing usable"
    cur = current(root)
    new = {k: v for k, v in cur.items() if not k.startswith("_")}
    for k, v in cleaned.items():
        if isinstance(v, dict) and isinstance(new.get(k), dict):
            new[k] = dict(new[k], **v)
        else:
            new[k] = v
    if new == {k: v for k, v in cur.items() if not k.startswith("_")}:
        return True, "nothing changed"
    arch = _archive(root)
    new["_source"] = "you"
    _write(os.path.join(root, A.THEME_FILE), new)
    note = f" The previous theme is in {HIST}/{arch}." if arch else ""
    return True, "Theme saved (" + summarize_change(cur, new) + "). Run Check scenes to redraw the scenes with it." + note + \
        (" Ignored: " + "; ".join(msgs) if msgs else "")


def restore(root, file):
    if not isinstance(file, str) or not FILE_RE.match(file):
        return False, "that is not a saved theme"
    old = _read(os.path.join(root, HIST, file))
    if old is None:
        return False, "that saved theme could not be read"
    cur = current(root)
    arch = _archive(root)
    new = {k: v for k, v in old.items() if not k.startswith("_")}
    new["_source"] = "restored"
    _write(os.path.join(root, A.THEME_FILE), new)
    return True, "Theme '" + str(new.get("name") or "unnamed") + "' is back (" + summarize_change(cur, new) + \
        "). The theme it replaced is saved too" + (f" ({HIST}/{arch})" if arch else "") + ". Run Check scenes to redraw the scenes with it."
