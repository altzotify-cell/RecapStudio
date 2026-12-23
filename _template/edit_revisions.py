#!/usr/bin/env python3
"""F1: the edit revision log and the "what changed" block (gameplan section 36.2).

The LLM never sees your screen. It knows only what the files say, so every change to `edit/edit.json` goes through `commit()`:

  1. it is compared with the file on disk and turned into plain lines + machine ops (`diff_edits`),
  2. it becomes a numbered revision in `edit/edit_revisions.json` (who: "you" or "llm", when, what),
  3. what YOU touched is auto-locked (you can untick it); an LLM answer can never move, change or delete a locked item
     (`_protect` puts it back and names it in `skipped`),
  4. `prompt_block()` gives the text every prompt carries: the changes since the LLM's last version (`llm_seen`).

A drag is one entry: edits by you with the same key within 2 seconds are merged. Stdlib only.
"""
import json
import os
import time

import edit_schema as S

REV_FILE = os.path.join(S.EDIT_DIR, "edit_revisions.json")
COALESCE_SECONDS = 2.0
KEEP = 500


def _path(root):
    return os.path.join(root, REV_FILE)


def load(root):
    try:
        with open(_path(root), encoding="utf-8-sig") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("entries"), list):
            d.setdefault("rev", d["entries"][-1]["rev"] if d["entries"] else 0)
            d.setdefault("llm_seen", 0)
            return d
    except (OSError, ValueError, KeyError, IndexError):
        pass
    return {"version": 1, "rev": 0, "llm_seen": 0, "entries": []}


def _save(root, d):
    d["entries"] = d["entries"][-KEEP:]
    os.makedirs(os.path.dirname(_path(root)), exist_ok=True)
    tmp = _path(root) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, _path(root))


def current_rev(root):
    return load(root)["rev"]


def record(root, by, desc, ops, key=None, now=None):
    """Adds a revision (or merges into the last one: same `by` "you", same key, within 2 s). Returns the entry."""
    d = load(root)
    now = time.time() if now is None else now
    last = d["entries"][-1] if d["entries"] else None
    if (last and by == "you" and key and last.get("by") == "you" and last.get("key") == key
            and now - float(last.get("ts", 0)) <= COALESCE_SECONDS and last["rev"] > d.get("llm_seen", 0)):
        last["ops"] = list(last.get("ops") or []) + list(ops or [])
        last["desc"] = desc
        last["ts"] = now
        last["t"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
        last["merged"] = int(last.get("merged", 1)) + 1
        d["rev"] = last["rev"]
        _save(root, d)
        return last
    rev = d["rev"] + 1
    e = {"rev": rev, "t": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)), "ts": now, "by": by if by in ("you", "llm") else "you",
         "desc": str(desc or "edit"), "ops": list(ops or []), "key": key}
    d["entries"].append(e)
    d["rev"] = rev
    _save(root, d)
    return e


def mark_seen(root, rev=None):
    """The LLM has now been shown (copied prompt) or has answered (applied answer) at this revision."""
    d = load(root)
    d["llm_seen"] = d["rev"] if rev is None else int(rev)
    _save(root, d)
    return d["llm_seen"]


def diff_since(root, rev=None):
    """Entries after `rev` (default: the LLM's last version)."""
    d = load(root)
    since = d.get("llm_seen", 0) if rev is None else int(rev)
    return {"since": since, "now": d["rev"], "entries": [e for e in d["entries"] if e["rev"] > since]}


def prompt_block(root, locked_ids=()):
    """The 'what changed' text every prompt carries: your hand edits since the LLM's last version, in plain words."""
    dd = diff_since(root)
    if not dd["entries"]:
        txt = "WHAT CHANGED: nothing since your last version (edit revision %d)." % dd["now"]
    else:
        lines = ["WHAT CHANGED SINCE YOUR LAST VERSION (edit revision %d -> %d):" % (dd["since"], dd["now"])]
        for e in dd["entries"]:
            lines.append("- rev %d, %s: %s" % (e["rev"], "you" if e["by"] == "you" else "an earlier LLM pass", e["desc"]))
        txt = "\n".join(lines)
    if locked_ids:
        txt += "\nLOCKED (touched by the user; do not move, change or delete them, plan around them): " + ", ".join(sorted(locked_ids))
    return txt


# ----------------------------------------------------------------------------------------------------------- diff
def _desc_item(it, src=None):
    if it.get("kind") == "layout":
        return "%s (layout %s%s)" % (it["id"], it.get("layout"), " over %s from %s" % (it.get("screen"), S.fmt_t(it.get("screen_in", 0))) if it.get("screen") else "")
    if it.get("dur") is not None and (src or {}).get("kind") == "image":
        return "%s (%s still, %.1fs)" % (it["id"], it.get("src"), float(it["dur"]))
    return "%s (%s %s-%s)" % (it["id"], it.get("src"), S.fmt_t(it.get("in", 0)), S.fmt_t(it.get("out", 0)))


def _single_move(a, b):
    """If list b is list a with exactly one element moved, returns (id, from_pos, to_pos) (1-based); else None."""
    if a == b or sorted(a) != sorted(b):
        return None
    for x in a:
        ra, rb = [i for i in a if i != x], [i for i in b if i != x]
        if ra == rb:
            return x, a.index(x) + 1, b.index(x) + 1
    return None


def diff_edits(old, new):
    """-> (ops, lines): what changed between two normalised edits."""
    ops, lines = [], []
    osrc, nsrc = {s["id"]: s for s in old.get("sources", [])}, {s["id"]: s for s in new.get("sources", [])}
    for sid, s in nsrc.items():
        if sid not in osrc:
            ops.append({"op": "add_source", "id": sid, "name": s.get("name")})
            lines.append("imported %s as %s (%s)" % (s.get("name") or s["file"], sid, s.get("kind")))
    for sid, s in osrc.items():
        if sid not in nsrc:
            ops.append({"op": "remove_source", "id": sid})
            lines.append("removed source %s (%s)" % (sid, s.get("name")))
    ol, nl = (old.get("captions") or {}).get("look") or "", (new.get("captions") or {}).get("look") or ""
    if ol != nl:
        ops.append({"op": "captions", "look": nl})
        lines.append("caption look for the whole film: %s" % (nl or "film style"))
    for sid in [x for x in nsrc if x in osrc]:
        for k in sorted(set(osrc[sid]) | set(nsrc[sid])):
            if osrc[sid].get(k) != nsrc[sid].get(k):
                ops.append({"op": "set_source", "id": sid, "field": k, "from": osrc[sid].get(k), "to": nsrc[sid].get(k)})
                lines.append("source %s: %s changed" % (sid, "word timings added" if k == "words" else k))
    oi, ni = {i["id"]: i for i in old.get("items", [])}, {i["id"]: i for i in new.get("items", [])}
    for iid, it in ni.items():
        if iid not in oi:
            pos = [i["id"] for i in new["items"] if i.get("track") == it.get("track")].index(iid) + 1
            ops.append({"op": "add", "id": iid, "item": it})
            lines.append("added %s on %s at position %d" % (_desc_item(it, nsrc.get(it.get("src"))), it.get("track"), pos))
    for iid, it in oi.items():
        if iid not in ni:
            ops.append({"op": "remove", "id": iid, "was": it})
            lines.append("removed %s" % _desc_item(it, osrc.get(it.get("src"))))
    for iid in [i for i in ni if i in oi]:
        a, b = oi[iid], ni[iid]
        keys = [k for k in set(a) | set(b) if a.get(k) != b.get(k)]
        if not keys:
            continue
        trim = [k for k in ("in", "out") if k in keys]
        if trim:
            ops.append({"op": "trim", "id": iid, "from": {k: a.get(k) for k in trim}, "to": {k: b.get(k) for k in trim}})
            parts = ["%s %s -> %s" % (k, S.fmt_t(a.get(k)), S.fmt_t(b.get(k))) for k in trim]
            lines.append("trimmed %s: %s" % (iid, ", ".join(parts)))
        for k in sorted(keys):
            if k in ("in", "out", "by", "voice_key"):
                continue
            if k == "voice_dur":                       # F4: the made replacement voice changed length
                lines.append("the replacement voice of %s is now %.1fs%s" % (iid, float(b.get(k) or 0), " (was %.1fs)" % float(a.get(k)) if a.get(k) else ""))
                ops.append({"op": "set", "id": iid, "field": k, "from": a.get(k), "to": b.get(k)})
                continue
            if k == "lock":
                ops.append({"op": "lock", "id": iid, "value": bool(b.get("lock"))})
                lines.append("%s %s" % ("locked" if b.get("lock") else "unlocked", iid))
            else:
                ops.append({"op": "set", "id": iid, "field": k, "from": a.get(k), "to": b.get(k)})
                lines.append("changed %s %s: %s -> %s" % (iid, k, a.get(k), b.get(k)))
    for tr in S.TRACKS:
        oo = [i["id"] for i in old.get("items", []) if i.get("track") == tr and i["id"] in ni]
        nn = [i["id"] for i in new.get("items", []) if i.get("track") == tr and i["id"] in oi]
        if oo != nn and sorted(oo) == sorted(nn):
            mv = _single_move(oo, nn)
            ops.append({"op": "order", "track": tr, "from": oo, "to": nn})
            lines.append("moved %s from position %d to %d on %s" % (mv[0], mv[1], mv[2], tr) if mv else "reordered the items on %s" % tr)
    return ops, lines


# ------------------------------------------------------------------------------------------------------- locks, commit
def _core(it):
    return {k: v for k, v in it.items() if k not in ("by",)}


def _autolock(old, new):
    oi = {i["id"]: i for i in old.get("items", [])}
    for it in new.get("items", []):
        o = oi.get(it["id"])
        if o is None:
            it["lock"], it["by"] = True, "you"
        else:
            changed = [k for k in set(o) | set(it) if k not in ("lock", "by") and o.get(k) != it.get(k)]
            if changed and bool(it.get("lock")) == bool(o.get("lock")):
                it["lock"], it["by"] = True, "you"


def _protect(old, new):
    """An LLM answer may not move, change or delete a locked item: put it back, name it. -> (new, skipped)."""
    skipped = []
    ni = {i["id"]: i for i in new.get("items", [])}
    for pos, o in enumerate(old.get("items", [])):
        if not o.get("lock"):
            continue
        n = ni.get(o["id"])
        if n is None:
            new["items"].insert(min(pos, len(new["items"])), dict(o))
            skipped.append("%s was locked; the answer wanted to remove it, so it stays." % o["id"])
        elif _core(n) != _core(o):
            idx = new["items"].index(n)
            new["items"][idx] = dict(o)
            skipped.append("%s was locked; the answer wanted to change it, so it stays as it was." % o["id"])
    # a locked item's POSITION among its track is also protected: restore the old relative order of the locked ones
    for tr in S.TRACKS:
        lock_old = [i["id"] for i in old.get("items", []) if i.get("track") == tr and i.get("lock")]
        cur = [i["id"] for i in new["items"] if i.get("track") == tr and i["id"] in lock_old]
        if lock_old and cur != lock_old:
            slots = [k for k, i in enumerate(new["items"]) if i.get("track") == tr and i["id"] in lock_old]
            byid = {i["id"]: i for i in new["items"]}
            for k, iid in zip(slots, lock_old):
                new["items"][k] = byid[iid]
            skipped.append("the order of the locked items on %s was kept." % tr)
    return new, skipped


def commit(root, new, by="you", desc=None, key=None, fps_default=24, autolock=True, undoable=True):
    """Saves `new` as the edit, with locks and a revision entry. `autolock=False` (F2: an accepted cut suggestion) records the change as
    yours but does not lock what it touched, so the LLM can still refine those cuts. `undoable=False` (F5b: an undo / redo itself) does not
    add an undo step.
    -> {"changed", "rev", "skipped": [...], "notes": [...], "lines": [...], "edit": the saved edit}."""
    old = S.load(root, fps_default)
    new, notes = S.norm(new, fps_default)
    skipped = []
    if by == "llm":
        new, skipped = _protect(old, new)
        was = {i["id"]: i for i in old["items"]}
        for it in new["items"]:
            if it["id"] not in was:
                it["by"] = "llm"
                it["lock"] = False
            elif it.get("lock") and not was[it["id"]].get("lock"):
                it["lock"] = False                      # the LLM cannot lock by itself
                skipped.append("%s: the answer tried to lock it; only you can lock." % it["id"])
    elif autolock:
        _autolock(old, new)
    ops, lines = diff_edits(old, new)
    if not ops:
        return {"changed": False, "rev": old.get("rev", 0), "skipped": skipped, "notes": notes, "lines": [], "edit": old}
    entry = record(root, by, desc or "; ".join(lines)[:400], ops, key)
    if undoable and int(entry.get("merged", 1)) <= 1:          # F5b: a drag that merged into one revision is one undo step (the first "before" stays)
        try:
            import edit_undo
            edit_undo.push(root, old, entry)
        except Exception:
            pass                                                # undo is a convenience; it never stops a save
    new["rev"] = entry["rev"]
    S.save(root, new)
    return {"changed": True, "rev": entry["rev"], "skipped": skipped, "notes": notes, "lines": lines, "edit": new}
