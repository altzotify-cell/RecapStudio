#!/usr/bin/env python3
"""F2: edit operations (gameplan section 36). The small set of moves an LLM answer or an accepted cut suggestion is made of.

  add     {"op":"add", "src":"s1", "words":"s1:231-247" | "in":12.4,"out":18.9 (| "dur":3 for a still), "after":"start"|"end"|"prev"|"i_003", "speed", "vol", "fit"}
  trim    {"op":"trim", "id":"i_004", "in":13.0, "out":18.2 | "words":"s1:240-251" | "dur":3}
  split   {"op":"split", "id":"i_004", "at":15.2 (source seconds) | "word":"s1:240"}      -> two items; the second gets a new id
  cut     {"op":"cut", "src":"s1", "from":15.2, "to":16.0 | "words":"s1:240-241"}          -> that source range leaves EVERY unlocked item that has it
  remove  {"op":"remove", "id":"i_004"}                       (anywhere an "id" is asked for, "prev" works too)
  move    {"op":"move", "id":"i_004", "after":"start"|"end"|"prev"|"i_001"}
  set     {"op":"set", "id":"i_004", "speed":1.25, "vol":1, "fit":"fill", "dur":3}
  clear   {"op":"clear"}                                                                   -> removes every UNLOCKED picture item
  broll / scene / captions / character / sfx / music / change   the other tracks (F3): see edit_trackops.py

`words` is a word range written as in the transcript, "s1:231-247" (first word index - last word index), and means "from the start of
the first word to the end of the last, plus `pad` seconds each side" (op key "pad", default 0.1). "prev" means the item the previous
operation made or changed. Locked items are never moved, changed or deleted: the operation is skipped and named in the report.
Everything works on a plain edit dict (edit_schema); nothing here saves. Stdlib only.
"""
import copy
import re

import edit_schema as S
import edit_sources as ES
import edit_trackops as TO
import edit_voice as V

MIN_KEEP = 0.05             # a piece shorter than this after a cut is dropped
DEFAULT_PAD = 0.1
_WORDS_RE = re.compile(r"^\s*([A-Za-z0-9_\-]+):(\d+)(?:\s*-\s*(\d+))?\s*$")


def _num(v):
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def resolve_words(root, ref, pad=DEFAULT_PAD, cache=None):
    """'s1:231-247' -> (src_id, start_seconds, end_seconds, error). Times are padded and kept inside 0..source length."""
    m = _WORDS_RE.match(str(ref or ""))
    if not m:
        return None, None, None, 'a word range must look like "s1:231-247" (first and last word index of the transcript), not "%s".' % ref
    sid, i0 = m.group(1), int(m.group(2))
    i1 = int(m.group(3)) if m.group(3) is not None else i0
    cache = cache if cache is not None else {}
    if sid not in cache:
        cache[sid] = ES.load_words(root, sid)
    words = cache[sid]
    if not words:
        return sid, None, None, "source %s has no word timings, so word ranges cannot be used there (use seconds)." % sid
    if i1 < i0:
        i0, i1 = i1, i0
    if i0 < 0 or i1 >= len(words):
        return sid, None, None, "words %d-%d do not exist in %s (it has words 0-%d)." % (i0, i1, sid, len(words) - 1)
    pad = DEFAULT_PAD if pad is None else max(0.0, min(2.0, pad))
    return sid, max(0.0, words[i0]["s"] - pad), words[i1]["e"] + pad, None


def _v1(edit):
    return [i for i in edit["items"] if i.get("track") == "V1"]


def _insert(edit, item, after, prev_id):
    """Puts `item` into the picture sequence after `after` ('start', 'end', 'prev', an id). -> error text or None."""
    v1 = _v1(edit)
    if after in (None, "", "end"):
        idx = edit["items"].index(v1[-1]) + 1 if v1 else len(edit["items"])
    elif after == "start":
        idx = edit["items"].index(v1[0]) if v1 else len(edit["items"])
    else:
        ref = prev_id if after == "prev" else after
        tgt = S.item_by_id(edit, str(ref or ""))
        if tgt is None or tgt.get("track") != "V1":
            return "there is no picture item '%s' to put it after." % ref
        idx = edit["items"].index(tgt) + 1
    edit["items"].insert(idx, item)
    return None


def _label(it, edit):
    src = S.source_by_id(edit, it.get("src"))
    if src and src.get("kind") == "image":
        return "%s (%s still, %.1fs)" % (it["id"], it.get("src"), float(it.get("dur") or 0))
    return "%s (%s %s-%s)" % (it["id"], it.get("src"), S.fmt_t(it.get("in", 0)), S.fmt_t(it.get("out", 0)))


def _range_of(root, op, cache, need_src=None):
    """The (src, a, b) an operation names, by `words` or by `in`/`out` (or `from`/`to`). -> (src, a, b, error)."""
    pad = _num(op.get("pad"))
    if op.get("words") is not None:
        sid, a, b, err = resolve_words(root, op.get("words"), pad if pad is not None else DEFAULT_PAD, cache)
        return sid, a, b, err
    a = _num(op.get("in") if op.get("in") is not None else op.get("from"))
    b = _num(op.get("out") if op.get("out") is not None else op.get("to"))
    return need_src, a, b, None


def cut_range(edit, sid, a, b):
    """Removes source seconds a..b of source `sid` from every UNLOCKED picture item that has them (a middle cut splits the item).
    -> (lines, locked_ids). `edit` is changed in place. Stills are never cut."""
    lines, locked = [], []
    src = S.source_by_id(edit, sid)
    if src is None or src.get("kind") == "image" or a is None or b is None or b <= a:
        return lines, locked
    for it in list(_v1(edit)):
        if it.get("src") != sid or "in" not in it:
            continue
        lo, hi = float(it["in"]), float(it["out"])
        if b <= lo or a >= hi:
            continue
        if it.get("lock"):
            locked.append(it["id"])
            continue
        pos = edit["items"].index(it)
        if a <= lo + MIN_KEEP and b >= hi - MIN_KEEP:
            edit["items"].remove(it)
            lines.append("cut %s %s-%s: %s is gone" % (sid, S.fmt_t(a), S.fmt_t(b), it["id"]))
        elif a <= lo:
            if hi - b < MIN_KEEP:
                edit["items"].remove(it)
                lines.append("cut %s %s-%s: %s is gone" % (sid, S.fmt_t(a), S.fmt_t(b), it["id"]))
            else:
                it["in"] = round(b, 3)
                lines.append("cut %s %s-%s: %s now starts at %s" % (sid, S.fmt_t(a), S.fmt_t(b), it["id"], S.fmt_t(b)))
        elif b >= hi:
            if a - lo < MIN_KEEP:
                edit["items"].remove(it)
                lines.append("cut %s %s-%s: %s is gone" % (sid, S.fmt_t(a), S.fmt_t(b), it["id"]))
            else:
                it["out"] = round(a, 3)
                lines.append("cut %s %s-%s: %s now ends at %s" % (sid, S.fmt_t(a), S.fmt_t(b), it["id"], S.fmt_t(a)))
        else:
            left = a - lo >= MIN_KEEP
            right = hi - b >= MIN_KEEP
            if left and right:
                nb = copy.deepcopy(it)
                nb["id"] = S.new_item_id(edit)
                nb["in"], nb["lock"], nb["anchor"] = round(b, 3), False, None
                V.after_split(it, nb)
                it["out"] = round(a, 3)
                edit["items"].insert(pos + 1, nb)
                lines.append("cut %s %s-%s out of %s: now %s and %s" % (sid, S.fmt_t(a), S.fmt_t(b), it["id"], _label(it, edit), _label(nb, edit)))
            elif left:
                it["out"] = round(a, 3)
                lines.append("cut %s %s-%s: %s now ends at %s" % (sid, S.fmt_t(a), S.fmt_t(b), it["id"], S.fmt_t(a)))
            elif right:
                it["in"] = round(b, 3)
                lines.append("cut %s %s-%s: %s now starts at %s" % (sid, S.fmt_t(a), S.fmt_t(b), it["id"], S.fmt_t(b)))
            else:
                edit["items"].remove(it)
                lines.append("cut %s %s-%s: %s is gone" % (sid, S.fmt_t(a), S.fmt_t(b), it["id"]))
    return lines, locked


def apply_ops(root, edit, ops, image_seconds=S.IMAGE_DEFAULT_SECONDS):
    """Applies `ops` in order to `edit` (changed in place). -> (applied_lines, skipped_lines). A bad operation is skipped with a
    plain reason; it never stops the others and never raises."""
    applied, skipped = [], []
    cache = {}
    prev = None
    if not isinstance(ops, list):
        return applied, ["the answer's \"ops\" is not a list."]
    for n, op in enumerate(ops, 1):
        tag = "operation %d" % n
        if not isinstance(op, dict):
            skipped.append("%s is not an object; skipped." % tag)
            continue
        kind = str(op.get("op") or "").strip().lower()
        tag = "operation %d (%s)" % (n, kind or "?")

        def bad(why, _tag=tag):
            skipped.append("%s: %s" % (_tag, why))

        try:
            if kind in ("voice", "original"):       # F4: replacement voice / back to the original
                got = V.apply_op(root, edit, op, kind, applied, bad, prev)
                if got:
                    prev = got
                continue
            if kind in TO.OPS:                      # F3: b-roll, scenes, caption looks, characters, music, sound effects
                got = TO.apply(root, edit, op, kind, applied, bad, cache, prev)
                if got:
                    prev = got
                continue
            if kind == "clear":
                keep, gone = [], 0
                for it in edit["items"]:
                    if it.get("track") == "V1" and not it.get("lock"):
                        gone += 1
                    else:
                        keep.append(it)
                edit["items"] = keep
                applied.append("cleared %d picture item(s)%s" % (gone, " (locked ones stay)" if any(i.get("lock") for i in _v1(edit)) else ""))
                prev = None

            elif kind == "add":
                sid, a, b, err = _range_of(root, op, {}, str(op.get("src") or "").strip())
                if err:
                    bad(err)
                    continue
                if op.get("words") is not None and op.get("src") and str(op["src"]).strip() != sid:
                    bad("the words belong to %s but src says %s." % (sid, op["src"]))
                    continue
                sid = sid or str(op.get("src") or "").strip()
                src = S.source_by_id(edit, sid)
                if src is None:
                    bad("source '%s' is not in this edit." % sid)
                    continue
                if src["kind"] == "audio":
                    bad("audio files cannot go on the picture track.")
                    continue
                it = {"id": "i_%03d" % int(edit["next_item"]), "track": "V1", "src": sid, "by": "llm", "lock": False}
                if src["kind"] == "image":
                    d = _num(op.get("dur"))
                    it["dur"] = float(d if d and d > 0 else image_seconds)
                else:
                    if a is None or b is None:
                        bad('give "words" (like "s1:231-247") or "in" and "out" in seconds.')
                        continue
                    dur = float(src.get("dur") or 0)
                    if dur and b > dur:
                        b = dur
                    a = max(0.0, a)
                    if b - a < MIN_KEEP:
                        bad("the range %s-%s is empty or outside the source (%s is %s long)." % (S.fmt_t(a), S.fmt_t(b), sid, S.fmt_t(dur)))
                        continue
                    it["in"], it["out"] = round(a, 3), round(b, 3)
                for k in ("speed", "vol"):
                    if _num(op.get(k)) is not None:
                        it[k] = _num(op.get(k))
                if op.get("fit") in S.FIT_MODES:
                    it["fit"] = op["fit"]
                err = _insert(edit, it, op.get("after"), prev)
                if err:
                    bad(err)
                    continue
                edit["next_item"] = int(edit["next_item"]) + 1
                applied.append("added %s" % _label(it, edit))
                prev = it["id"]

            elif kind in ("trim", "split", "remove", "move", "set"):
                ref = prev if str(op.get("id") or "") == "prev" else str(op.get("id") or "")
                it = S.item_by_id(edit, ref or "")
                if it is None:
                    bad("there is no item '%s'." % op.get("id"))
                    continue
                if it.get("lock"):
                    bad("%s is locked, so it stays as it is." % it["id"])
                    continue
                src = S.source_by_id(edit, it["src"])
                if kind == "remove":
                    edit["items"].remove(it)
                    applied.append("removed %s" % _label(it, edit))
                    prev = None
                elif kind == "move":
                    after = op.get("after")
                    edit["items"].remove(it)
                    err = _insert(edit, it, after, prev)
                    if err:
                        edit["items"].append(it)
                        bad(err + " (it was left at the end of the list; check the order)")
                        continue
                    applied.append("moved %s after %s" % (it["id"], after if after in ("start", "end") else (prev if after == "prev" else after)))
                    prev = it["id"]
                elif kind == "set":
                    done = []
                    for k in ("speed", "vol", "dur"):
                        if _num(op.get(k)) is not None:
                            if k == "dur" and (src or {}).get("kind") != "image":
                                continue
                            it[k] = _num(op.get(k))
                            done.append("%s %s" % (k, op.get(k)))
                    if op.get("fit") in S.FIT_MODES or op.get("fit") == "":
                        it["fit"] = op["fit"]
                        done.append("fit %s" % (op["fit"] or "default"))
                    if not done:
                        bad("nothing to set (use speed, vol, fit or dur).")
                        continue
                    applied.append("set %s: %s" % (it["id"], ", ".join(done)))
                    prev = it["id"]
                elif kind == "trim":
                    if (src or {}).get("kind") == "image":
                        d = _num(op.get("dur"))
                        if not d or d <= 0:
                            bad("a still image is trimmed with \"dur\" (seconds).")
                            continue
                        it["dur"] = d
                        applied.append("set %s to %.1fs" % (it["id"], d))
                        prev = it["id"]
                        continue
                    sid, a, b, err = _range_of(root, op, {}, it["src"])
                    if err:
                        bad(err)
                        continue
                    if sid != it["src"]:
                        bad("those words belong to %s, but %s plays %s." % (sid, it["id"], it["src"]))
                        continue
                    a = float(it["in"]) if a is None else max(0.0, a)
                    b = float(it["out"]) if b is None else b
                    dur = float((src or {}).get("dur") or 0)
                    if dur and b > dur:
                        b = dur
                    if b - a < MIN_KEEP:
                        bad("the new range %s-%s is empty." % (S.fmt_t(a), S.fmt_t(b)))
                        continue
                    old = (it["in"], it["out"])
                    it["in"], it["out"] = round(a, 3), round(b, 3)
                    applied.append("trimmed %s: %s-%s -> %s-%s" % (it["id"], S.fmt_t(old[0]), S.fmt_t(old[1]), S.fmt_t(it["in"]), S.fmt_t(it["out"])))
                    prev = it["id"]
                else:                                            # split
                    if (src or {}).get("kind") == "image" or "in" not in it:
                        bad("a still image cannot be split.")
                        continue
                    at = _num(op.get("at"))
                    if at is None and op.get("word") is not None:
                        w = ES.load_words(root, str(op["word"]).split(":")[0])
                        try:
                            at = w[int(str(op["word"]).split(":")[1])]["s"]
                        except (IndexError, ValueError):
                            bad("word %s does not exist." % op.get("word"))
                            continue
                    if at is None:
                        bad('give "at" (source seconds) or "word" (like "s1:240").')
                        continue
                    if at <= float(it["in"]) + MIN_KEEP or at >= float(it["out"]) - MIN_KEEP:
                        bad("%.2fs is not inside %s (%s-%s)." % (at, it["id"], S.fmt_t(it["in"]), S.fmt_t(it["out"])))
                        continue
                    nb = copy.deepcopy(it)
                    V.after_split(it, nb)
                    nb["id"] = S.new_item_id(edit)
                    nb["in"], nb["anchor"] = round(at, 3), None
                    it["out"] = round(at, 3)
                    edit["items"].insert(edit["items"].index(it) + 1, nb)
                    applied.append("split %s at %s into %s and %s" % (it["id"], S.fmt_t(at), _label(it, edit), _label(nb, edit)))
                    prev = nb["id"]

            elif kind == "cut":
                sid, a, b, err = _range_of(root, op, {}, str(op.get("src") or "").strip())
                if err:
                    bad(err)
                    continue
                sid = sid or str(op.get("src") or "").strip()
                if S.source_by_id(edit, sid) is None:
                    bad("source '%s' is not in this edit." % sid)
                    continue
                if a is None or b is None or b <= a:
                    bad('give "words" or "from" and "to" (seconds, from before to after).')
                    continue
                lines, locked = cut_range(edit, sid, a, b)
                for iid in locked:
                    skipped.append("%s: %s is locked, so the cut %s-%s does not touch it." % (tag, iid, S.fmt_t(a), S.fmt_t(b)))
                if lines:
                    applied.extend(lines)
                elif not locked:
                    skipped.append("%s: %s %s-%s is not in the edit (nothing to cut)." % (tag, sid, S.fmt_t(a), S.fmt_t(b)))
            else:
                bad("unknown operation. Use add, trim, split, cut, remove, move, set, clear, broll, scene, captions, character, sfx, music, layout or change.")
        except Exception as e:                                   # never let one bad operation lose the rest
            bad("could not be applied (%s)." % e)
    return applied, skipped
