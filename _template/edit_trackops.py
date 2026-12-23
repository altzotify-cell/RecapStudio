#!/usr/bin/env python3
"""F3: the operations that put things on the OTHER tracks of an edit (gameplan section 36.12). edit_ops.apply_ops hands them over.

  broll      {"op":"broll", "src":"s2", "words":"s2:10-20" | "in":2,"out":5 (| "dur":3 for a still), ("at":12.0 | "word":"s1:231","offset":0)}
             b-roll shown OVER the picture for that time; the voice of V1 goes on.
  scene      {"op":"scene", "brief":"a big number counts up to 40%", "composition":"overlay|inset|replace", "data":{...}, ("at" | "word"), "dur":3 | "until_word":"s1:250"}
  captions   {"op":"captions", "look":"pill", ("at" | "word"), "dur":6}      or  {"op":"captions", "look":"bold", "all":true} for the whole film
  character  {"op":"character", "character":"skater", "pos":"left", "size":"m", "speaker":true, "cues":[{"action":"wave","at":0.5}], ("at" | "word"), "dur":5}
  sfx        {"op":"sfx", "sound":"impact/hit-01", ("at" | "word","offset"), "vol":1}
  music      {"op":"music", "src":"s3", "in":0, "at":0, "dur":60, "vol":0.4, "fade_in":1, "fade_out":3, "loop":true}
  layout     {"op":"layout", "layout":"screen_face|screen_zoom|split|face_only", "screen":"s2", "screen_in":41, "shape":"circle", "corner":"br", "bubble":0.22, "zoom":{x,y,w,h}, ("at" | "word"), "dur":9}   (G1, freestyle.py)
  change     {"op":"change", "id":"i_012", <any field of that item: brief, look, at, dur, vol, sound, cues, ...>, "word":"s1:240"}
Remove any of them with the ordinary {"op":"remove","id":...}. Times are FILM seconds; "word" places an item on a word of a source
(it follows the word when the picture is re-cut). Locked items are never changed. Stdlib only.
"""
import edit_schema as S
import edit_sources as ES

OPS = ("broll", "scene", "captions", "character", "sfx", "music", "layout", "change")
_TRACK = {"broll": "V2", "scene": "G1", "captions": "G1", "character": "C1", "sfx": "A3", "music": "A2", "layout": "G1"}


def _num(v):
    try:
        x = float(v)
        return x if x == x else None
    except (TypeError, ValueError):
        return None


def _timing(op, it, keys=("at", "dur")):
    """Copies at / anchor / until from the op to the item. -> error string or ''."""
    if op.get("word") is not None:
        w = str(op["word"]).strip()
        if S.norm_anchor({"word": w}, [], "x") is None:
            return 'word must look like "s1:231" (source id, a colon, the word number).'
        it["anchor"] = {"word": w, "offset": float(_num(op.get("offset")) or 0.0)}
    if op.get("at") is not None:
        a = _num(op["at"])
        if a is None or a < 0:
            return '"at" must be film seconds (0 or more).'
        it["at"] = round(a, 3)
    if op.get("until_word") is not None:
        w = str(op["until_word"]).strip()
        if S.norm_anchor({"word": w}, [], "x") is None:
            return 'until_word must look like "s1:250".'
        it["until"] = {"word": w, "offset": float(_num(op.get("until_offset")) or 0.0)}
    if op.get("dur") is not None and "dur" in keys:
        d = _num(op["dur"])
        if d is None or d <= 0:
            return '"dur" must be seconds (more than 0).'
        it["dur"] = round(d, 3)
    return ""


def _new(edit, track, kind):
    it = {"id": "i_%03d" % int(edit["next_item"]), "track": track, "kind": kind, "by": "llm", "lock": False}
    return it


def apply(root, edit, op, kind, applied, bad, cache, prev=None):
    """Applies one operation. -> id of the item made or changed (or None)."""
    if kind == "change":
        iid = str(op.get("id") or "")
        it = S.item_by_id(edit, prev if iid == "prev" and prev else iid)
        if it is None:
            bad('there is no item "%s".' % op.get("id"))
            return None
        if it.get("lock"):
            bad("%s is locked; left as it was." % it["id"])
            return None
        k = it.get("kind") or "clip"
        if k == "clip" and it.get("track") == "V1":
            bad("use trim / set for picture items; \"change\" is for the other tracks.")
            return None
        done = []
        err = _timing(op, it)
        if err:
            bad(err)
            return None
        for key in ("at", "dur", "word", "until_word"):
            if op.get(key) is not None:
                done.append(key)
        for key in ("brief", "composition", "look", "character", "pos", "size", "sound", "src", "layout", "screen", "shape", "corner"):
            if op.get(key) is not None:
                it[key] = str(op[key])
                done.append(key)
        for key in ("vol", "fade_in", "fade_out", "in", "screen_in", "screen_speed", "bubble", "face_x"):
            if _num(op.get(key)) is not None:
                it[key] = _num(op[key])
                done.append(key)
        for key in ("speaker", "mute", "loop", "border", "hide_silent", "highlight"):
            if op.get(key) is not None:
                it[key] = bool(op[key])
                done.append(key)
        if isinstance(op.get("cues"), list):
            it["cues"] = op["cues"]
            done.append("cues")
        if isinstance(op.get("data"), dict):
            it["data"] = op["data"]
            done.append("data")
        for key in ("zoom", "zoom_to"):
            if isinstance(op.get(key), dict):
                it[key] = op[key]
                done.append(key)
        if isinstance(op.get("clicks"), list):
            it["clicks"] = op["clicks"]
            done.append("clicks")
        if not done:
            bad("nothing to change (name the fields to change).")
            return None
        it["by"] = "llm"
        applied.append("changed %s: %s" % (it["id"], ", ".join(done)))
        return it["id"]

    track = _TRACK[kind]
    if kind == "captions" and op.get("all"):
        look = str(op.get("look") or "").strip().lower()
        if look not in S.CAPTION_LOOKS:
            bad("look must be one of: %s." % ", ".join(S.CAPTION_LOOKS))
            return None
        edit["captions"] = {"look": look}
        applied.append("caption look for the whole film: %s" % look)
        return None
    it = _new(edit, track, "clip" if kind == "broll" else kind)
    if kind == "broll":
        sid = str(op.get("src") or "").strip()
        a = b = None
        if op.get("words") is not None:
            import edit_ops
            sid2, a, b, err = edit_ops.resolve_words(root, op.get("words"), 0.0, cache)
            if err:
                bad(err)
                return None
            sid = sid2
        src = S.source_by_id(edit, sid)
        if src is None:
            bad("source '%s' is not in this edit." % sid)
            return None
        if src["kind"] == "audio":
            bad("audio cannot be b-roll (it has no picture); use music or sfx.")
            return None
        it["src"] = sid
        if src["kind"] == "image":
            it["dur"] = float(_num(op.get("dur")) or S.IMAGE_DEFAULT_SECONDS)
        else:
            a = a if a is not None else _num(op.get("in"))
            b = b if b is not None else _num(op.get("out"))
            if a is None and b is None and _num(op.get("dur")):
                a, b = 0.0, float(op["dur"])
            if a is None or b is None or b - a < 0.05:
                bad('give "words", or "in" and "out" in seconds, for the b-roll.')
                return None
            if src.get("dur") and b > float(src["dur"]):
                b = float(src["dur"])
            it["in"], it["out"] = round(max(0.0, a), 3), round(b, 3)
        for key in ("speed", "vol"):
            if _num(op.get(key)) is not None:
                it[key] = _num(op[key])
        err = _timing(op, it, keys=())
        if err:
            bad(err)
            return None
        if it.get("at") is None and not it.get("anchor"):
            bad('say where the b-roll goes: "at" (film seconds) or "word" (like "s1:231").')
            return None
    elif kind == "scene":
        brief = str(op.get("brief") or "").strip()
        if not brief:
            bad('a scene needs a "brief".')
            return None
        it["brief"] = brief
        if op.get("composition"):
            it["composition"] = str(op["composition"]).lower()
        if isinstance(op.get("data"), dict):
            it["data"] = op["data"]
        it["dur"] = S.SCENE_DEFAULT_SECONDS
        err = _timing(op, it)
        if err or (it.get("at") is None and not it.get("anchor")):
            bad(err or 'say where the scene goes: "at" (film seconds) or "word".')
            return None
    elif kind == "captions":
        look = str(op.get("look") or "").strip().lower()
        if look not in S.CAPTION_LOOKS:
            bad("look must be one of: %s." % ", ".join(S.CAPTION_LOOKS))
            return None
        it["look"] = look
        it["dur"] = 5.0
        err = _timing(op, it)
        if err or (it.get("at") is None and not it.get("anchor")):
            bad(err or 'say where it starts: "at" (film seconds) or "word", or use "all": true.')
            return None
    elif kind == "character":
        cid = str(op.get("character") or "").strip()
        if not cid:
            bad('a character item needs "character" (its id from the Characters tab).')
            return None
        it["character"] = cid
        for key in ("pos", "size"):
            if op.get(key):
                it[key] = str(op[key]).lower()
        it["speaker"] = bool(op.get("speaker", False))
        if isinstance(op.get("cues"), list):
            it["cues"] = op["cues"]
        it["dur"] = 4.0
        err = _timing(op, it)
        if err or (it.get("at") is None and not it.get("anchor")):
            bad(err or 'say where it starts: "at" (film seconds) or "word".')
            return None
    elif kind == "layout":
        import freestyle
        lay = str(op.get("layout") or "screen_face").strip().lower()
        if lay not in freestyle.LAYOUTS:
            bad("layout must be one of: %s." % ", ".join(freestyle.LAYOUTS))
            return None
        it["layout"] = lay
        if lay != "face_only":
            sid = str(op.get("screen") or "").strip()
            sc = S.source_by_id(edit, sid)
            if sc is None or sc["kind"] == "audio":
                bad('"screen" must be the id of a video or image source in this edit (not "%s").' % sid)
                return None
            it["screen"] = sid
        for key in ("screen_in", "screen_speed", "bubble", "face_x"):
            if _num(op.get(key)) is not None:
                it[key] = _num(op[key])
        for key in ("shape", "corner"):
            if op.get(key):
                it[key] = str(op[key]).lower()
        for key in ("border", "hide_silent", "highlight"):
            if op.get(key) is not None:
                it[key] = bool(op[key])
        for key in ("zoom", "zoom_to"):
            if isinstance(op.get(key), dict):
                it[key] = op[key]
        if isinstance(op.get("clicks"), list):
            it["clicks"] = op["clicks"]
        it["dur"] = 5.0
        err = _timing(op, it)
        if err or (it.get("at") is None and not it.get("anchor")):
            bad(err or 'say where the layout starts: "at" (film seconds) or "word".')
            return None
    elif kind == "sfx":
        snd = str(op.get("sound") or "").strip().lower()
        if not snd:
            bad('a sound effect needs "sound" (an id from the sound library, like impact/hit-01).')
            return None
        it["sound"] = snd
        if _num(op.get("vol")) is not None:
            it["vol"] = _num(op["vol"])
        err = _timing(op, it, keys=())
        if err or (it.get("at") is None and not it.get("anchor")):
            bad(err or 'say where it goes: "at" (film seconds) or "word".')
            return None
    elif kind == "music":
        sid = str(op.get("src") or "").strip()
        src = S.source_by_id(edit, sid)
        if src is None:
            bad("source '%s' is not in this edit." % sid)
            return None
        it["src"] = sid
        for key in ("in", "vol", "fade_in", "fade_out", "dur"):
            if _num(op.get(key)) is not None:
                it[key] = _num(op[key])
        it["at"] = _num(op.get("at")) or 0.0
        it["loop"] = bool(op.get("loop", False))
    edit["next_item"] = int(edit["next_item"]) + 1
    edit["items"].append(it)
    applied.append("added %s %s%s" % (kind, it["id"], " at %.1fs" % it["at"] if it.get("at") is not None and not it.get("anchor") else
                                       (" on word %s" % it["anchor"]["word"] if it.get("anchor") else "")))
    return it["id"]
