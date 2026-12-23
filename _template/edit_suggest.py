#!/usr/bin/env python3
"""F2: cut suggestions (gameplan section 36.4). The tool reads the word timings of every source with speech and PROPOSES cuts; you
accept or reject them. Nothing is cut until you accept. No LLM is involved, so it is instant and free.

  kinds   filler   "um", "uh", "er", "hmm" ... (and, only if you switch it on, "you know", "I mean", "sort of", "kind of")
          silence  a pause longer than `pause` seconds (default 0.8) is shortened to `keep` seconds (0.3); also dead air at the start / end
          retake   a phrase said twice within a few seconds: the FIRST attempt is proposed for cutting (false start / retake)
          stutter  the same word twice in a row ("the the")  [confidence "maybe"]
  Every suggestion: id (stable: same cut = same id), kind, src, a / b (source seconds to remove), the words, the seconds saved, a reason,
  a confidence ("high" or "maybe"). "Accept all" of a kind takes only the "high" ones.

State is edit/suggestions.json (what was found, what you rejected). Accepting goes through edit_revisions.commit as YOUR change without
auto-lock, so the LLM can still refine those cuts later; a locked item is never cut (it is named instead).
Stdlib only.
"""
import hashlib
import json
import os
import re

import edit_ops as O
import edit_revisions as R
import edit_schema as S
import edit_sources as ES

FILE = os.path.join(S.EDIT_DIR, "suggestions.json")
KINDS = ("filler", "silence", "retake", "stutter")
FILLERS = {"um", "umm", "uh", "uhh", "uhm", "er", "erm", "hmm", "hm", "mm", "mhm"}
WEAK = (("you", "know"), ("i", "mean"), ("sort", "of"), ("kind", "of"))
NOT_STUTTER = {"no", "very", "so", "had", "that", "bye", "ha", "yes", "really", "many", "more", "far"}
DEFAULTS = {"pause": 0.8, "keep": 0.3, "retake_window": 15.0, "include_weak": False}


def settings(cfg):
    e = cfg.get("edit") if isinstance(cfg.get("edit"), dict) else {}
    s = e.get("suggest") if isinstance(e.get("suggest"), dict) else {}
    out = dict(DEFAULTS)
    for k in ("pause", "keep", "retake_window"):
        try:
            out[k] = max(0.1, float(s.get(k, DEFAULTS[k])))
        except (TypeError, ValueError):
            pass
    out["keep"] = min(out["keep"], out["pause"])
    out["include_weak"] = bool(s.get("include_weak", False))
    return out


def _tok(w):
    return re.sub(r"[^\w']", "", str(w).lower())


def _sid(kind, src, a, b):
    return "sg_" + hashlib.sha1(("%s|%s|%.2f|%.2f" % (kind, src, a, b)).encode()).hexdigest()[:6]


def _mk(kind, src, a, b, words, i0, i1, reason, conf="high"):
    a, b = round(max(0.0, a), 3), round(b, 3)
    return {"id": _sid(kind, src, a, b), "kind": kind, "src": src, "a": a, "b": b, "i0": i0, "i1": i1,
            "text": " ".join(w["w"] for w in words[i0:i1 + 1]) if i0 is not None and i1 is not None and i1 >= i0 else "",
            "saves": round(b - a, 2), "reason": reason, "confidence": conf}


def detect(words, src, dur=None, st=None):
    """Suggestions for one source's words. Pure function: [{...}] in time order."""
    st = st or DEFAULTS
    out = []
    n = len(words)
    toks = [_tok(w["w"]) for w in words]
    # fillers
    for i, t in enumerate(toks):
        if t in FILLERS:
            lo = words[i - 1]["e"] if i else 0.0
            hi = words[i + 1]["s"] if i + 1 < n else (dur or words[i]["e"] + 0.2)
            a, b = max(words[i]["s"] - 0.02, lo), min(words[i]["e"] + 0.04, hi)
            if b - a >= 0.08:
                out.append(_mk("filler", src, a, b, words, i, i, "filler word"))
    if st.get("include_weak"):
        for i in range(n - 1):
            if (toks[i], toks[i + 1]) in WEAK:
                lo = words[i - 1]["e"] if i else 0.0
                hi = words[i + 2]["s"] if i + 2 < n else (dur or words[i + 1]["e"] + 0.2)
                a, b = max(words[i]["s"] - 0.02, lo), min(words[i + 1]["e"] + 0.04, hi)
                out.append(_mk("filler", src, a, b, words, i, i + 1, "weak filler phrase", "maybe"))
    # silences
    pause, keep = st["pause"], st["keep"]
    if n:
        if words[0]["s"] > pause:
            out.append(_mk("silence", src, 0.0, words[0]["s"] - keep / 2, words, None, None, "silence before the first word (%.1fs)" % words[0]["s"]))
        for i in range(n - 1):
            gap = words[i + 1]["s"] - words[i]["e"]
            if gap > pause:
                out.append(_mk("silence", src, words[i]["e"] + keep / 2, words[i + 1]["s"] - keep / 2, words, None, None,
                               "pause of %.1fs between '%s' and '%s' (kept %.1fs)" % (gap, words[i]["w"], words[i + 1]["w"], keep)))
        if dur and dur - words[-1]["e"] > pause:
            out.append(_mk("silence", src, words[-1]["e"] + keep, dur, words, None, None, "silence after the last word (%.1fs)" % (dur - words[-1]["e"])))
    # retakes: a phrase of 3+ words said again within a few words / seconds -> cut the first attempt
    i = 0
    while i < n:
        best = None
        for L in range(10, 2, -1):
            if i + L > n:
                continue
            ph = toks[i:i + L]
            if not all(ph):
                continue
            for j in range(i + L, min(n - L, i + L + 14) + 1):
                if toks[j:j + L] == ph and words[j]["s"] - words[i]["s"] <= st["retake_window"]:
                    best = (L, j)
                    break
            if best:
                break
        if best:
            L, j = best
            a = max(words[i]["s"] - 0.02, words[i - 1]["e"] if i else 0.0)
            b = max(words[j - 1]["e"], words[j]["s"] - 0.03)
            out.append(_mk("retake", src, a, b, words, i, j - 1, "the phrase '%s' is said again right after" % " ".join(words[i:i + L][k]["w"] for k in range(min(L, 6))),
                           "high" if L >= 4 else "maybe"))
            i = j
        else:
            i += 1
    # stutters: the same word twice in a row (not part of a retake already found)
    taken = [(s["i0"], s["i1"]) for s in out if s["kind"] == "retake"]
    for i in range(n - 1):
        if toks[i] and toks[i] == toks[i + 1] and toks[i] not in NOT_STUTTER and toks[i] not in FILLERS \
                and not any(a <= i <= b for a, b in taken):
            lo = words[i - 1]["e"] if i else 0.0
            a, b = max(words[i]["s"] - 0.02, lo), max(words[i]["e"], words[i + 1]["s"] - 0.03)
            if b - a >= 0.08:
                out.append(_mk("stutter", src, a, b, words, i, i, "'%s' said twice in a row" % words[i]["w"], "maybe"))
    out.sort(key=lambda s: (s["a"], s["b"]))
    return out


# ------------------------------------------------------------------------------------------------------------- state
def load(root):
    try:
        with open(os.path.join(root, FILE), encoding="utf-8-sig") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("items"), list):
            d.setdefault("rejected", [])
            return d
    except (OSError, ValueError):
        pass
    return {"version": 1, "items": [], "rejected": [], "settings": None}


def _save(root, d):
    p = os.path.join(root, FILE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=1, ensure_ascii=False)
    os.replace(tmp, p)


def generate(root, cfg, fps_default=24):
    """Finds suggestions for every source with word timings. Rejected ones stay rejected. -> {"found", "sources", "messages"}."""
    edit = S.load(root, fps_default)
    st = settings(cfg)
    items, msgs, srcs = [], [], 0
    for s in edit["sources"]:
        if s["kind"] == "image":
            continue
        words = ES.load_words(root, s["id"]) if s.get("words") else []
        if not words:
            if s["kind"] == "video" and s.get("has_audio"):
                msgs.append("%s has no word timings yet, so nothing was suggested for it (use Time words)." % s["id"])
            continue
        srcs += 1
        items.extend(detect(words, s["id"], float(s.get("dur") or 0) or None, st))
    d = load(root)
    d["items"], d["settings"] = items, st
    _save(root, d)
    return {"found": len(items), "sources": srcs, "messages": msgs}


def covered(edit, sg):
    """Seconds of the suggested range that are still in the film (summed over the picture items that play that source)."""
    c = 0.0
    for it in edit["items"]:
        if it.get("track") == "V1" and it.get("src") == sg["src"] and "in" in it:
            lo, hi = max(float(it["in"]), sg["a"]), min(float(it["out"]), sg["b"])
            if hi > lo:
                c += hi - lo
    return c


def view(root, edit):
    """Suggestions that still apply (at least half of the range is in the film), with status new / rejected, newest data."""
    d = load(root)
    rej = set(d.get("rejected") or [])
    locked = {}
    for it in edit["items"]:
        if it.get("lock") and it.get("track") == "V1" and "in" in it:
            locked.setdefault(it["src"], []).append((float(it["in"]), float(it["out"]), it["id"]))
    out = []
    for sg in d["items"]:
        cv = covered(edit, sg)
        if cv < 0.5 * (sg["b"] - sg["a"]):
            continue
        x = dict(sg)
        x["status"] = "rejected" if sg["id"] in rej else "new"
        x["locked_by"] = sorted({i for lo, hi, i in locked.get(sg["src"], []) if hi > sg["a"] and lo < sg["b"]})
        out.append(x)
    return out


def counts(items):
    c = {}
    for x in items:
        if x["status"] == "new":
            k = c.setdefault(x["kind"], {"n": 0, "high": 0, "saves": 0.0})
            k["n"] += 1
            k["high"] += 1 if x["confidence"] == "high" else 0
            k["saves"] = round(k["saves"] + x["saves"], 2)
    return c


def reject(root, ids, undo=False):
    d = load(root)
    rej = set(d.get("rejected") or [])
    for i in ids:
        (rej.discard if undo else rej.add)(i)
    d["rejected"] = sorted(rej)
    _save(root, d)
    return len(ids)


def accept(root, ids, fps_default=24):
    """Cuts the suggested ranges out of the edit. One revision, yours, not auto-locked.
    -> {"ok", "cut": n, "saved": seconds, "locked": [names], "lines": [...]} or {"error"}."""
    d = load(root)
    byid = {s["id"]: s for s in d["items"]}
    want = [byid[i] for i in ids if i in byid]
    if not want:
        return {"error": "None of those suggestions exists any more. Press Find suggestions again."}
    edit = S.load(root, fps_default)
    before = sum(r["seconds"] for r in S.rows(edit))
    lines, locked, kinds = [], set(), {}
    for sg in sorted(want, key=lambda s: (s["src"], s["a"])):
        ls, lk = O.cut_range(edit, sg["src"], sg["a"], sg["b"])
        locked.update(lk)
        if ls:
            kinds[sg["kind"]] = kinds.get(sg["kind"], 0) + 1
            lines.extend(ls)
    if not lines:
        return {"ok": True, "cut": 0, "saved": 0.0, "locked": sorted(locked), "lines": [],
                "message": "Nothing was cut" + (": the items there are locked (%s)." % ", ".join(sorted(locked)) if locked else ": those parts are already out of the film.")}
    after = sum(r["seconds"] for r in S.rows(edit))
    desc = "accepted %d cut suggestion(s) (%s): the film is %.1fs shorter" % (sum(kinds.values()), ", ".join("%d %s" % (v, k) for k, v in sorted(kinds.items())), before - after)
    res = R.commit(root, edit, by="you", desc=desc, fps_default=fps_default, autolock=False)
    return {"ok": True, "cut": sum(kinds.values()), "saved": round(before - after, 2), "locked": sorted(locked), "lines": lines, "rev": res["rev"],
            "message": desc + (" (locked, not cut: %s)" % ", ".join(sorted(locked)) if locked else "") + "."}


def accept_kind(root, kind, fps_default=24):
    """'Accept all' of one kind: only the high-confidence suggestions that are still new."""
    edit = S.load(root, fps_default)
    ids = [x["id"] for x in view(root, edit) if x["kind"] == kind and x["status"] == "new" and x["confidence"] == "high"]
    if not ids:
        return {"error": "No sure %s suggestions left. The 'maybe' ones are accepted one by one." % kind}
    return accept(root, ids, fps_default)
