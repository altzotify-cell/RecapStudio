#!/usr/bin/env python3
"""F1: what the Studio's Edit tab reads and writes (gameplan section 36). Studio-side; the logic lives in edit_schema / edit_sources /
edit_revisions / edit_compile. `view(project_dir)` -> one dict for the tab; `update(project_dir, body)` -> {"ok": True, ...} or {"error": text}.
Every change to the edit goes through `edit_revisions.commit`, so the revision log, the auto-locks and the "what changed" block stay true."""
import json
import os

import edit_compile as EC
import edit_tracks as T
import edit_pass as P
import edit_revisions as R
import edit_schema as S
import edit_sheets as SH
import edit_sources as ES
import edit_suggest as SG
import edit_timeline as TL
import edit_timeline_ops as TO
import edit_undo as UN
import edit_voice as V
import freestyle_brief as FB
import freestyle_presets as FP


def _cfg_path(d):
    return os.path.join(d, "config.json")


def _read_cfg(d):
    try:
        with open(_cfg_path(d), encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def _fps(d):
    try:
        return int(_read_cfg(d).get("fps") or 24)
    except (TypeError, ValueError):
        return 24


def _kit(d):
    """What the other tracks can use: caption looks, characters, sound ids, audio sources."""
    import edit_pass
    k = {"looks": list(S.CAPTION_LOOKS), "compositions": list(S.COMPOSITIONS), "characters": [], "sounds": []}
    try:
        import character_kit as ck
        k["characters"] = [c["id"] for c in ck.list_characters(d)]
    except Exception:
        pass
    try:
        import sfx_cues
        base = d
        for q in (d, os.path.dirname(d), os.path.dirname(os.path.dirname(d))):
            if os.path.isdir(os.path.join(q, "sfx_library")):
                base = q
                break
        k["sounds"] = sorted(sfx_cues.read_catalog(base))
    except Exception:
        pass
    return k


_STR_FIELDS = ("brief", "composition", "look", "character", "pos", "size", "sound", "layout", "screen", "shape", "corner")
_NUM_FIELDS = ("in", "out", "dur", "speed", "vol", "at", "fade_in", "fade_out", "screen_in", "screen_speed", "bubble")
_BOOL_FIELDS = ("speaker", "mute", "loop", "border", "hide_silent", "highlight")


def view(d):
    cfg = _read_cfg(d)
    fps = _fps(d)
    edit = S.load(d, fps)
    st = EC.settings(cfg)
    rows = S.rows(edit)
    items = []
    for r in rows:
        it = dict(r["item"])
        it.update({"start": round(r["start"], 3), "seconds": round(r["seconds"], 3), "frames": r["frames"],
                   "src_name": (r["src"] or {}).get("name"), "kind": (r["src"] or {}).get("kind")})
        items.append(it)
    vst = V.status(d, edit)
    for it in items:
        it["voice_state"] = (vst.get(it["id"]) or {}).get("state", "original")
        if it["id"] in vst:
            it["voice_text"] = vst[it["id"]]["text"]
    rep = len(vst)
    voice = {"enabled": V.settings(cfg)["enabled"], "engines": list(S.VOICE_ENGINES), "last": (edit.get("voice") or {}).get("last") or "tts:tone",
             "mode": "original" if not rep else ("replaced" if rep == len(rows) else "mixed"), "replaced": rep,
             "to_make": sum(1 for x in vst.values() if x["state"] != "ready"), "problems": V.problems(d, edit),
             "audio_sources": [{"id": x["id"], "name": x.get("name")} for x in edit["sources"] if x["kind"] == "audio" or (x["kind"] == "video" and x.get("has_audio"))]}
    other = [dict(i) for i in edit["items"] if i.get("track") != "V1"]
    srcs = []
    for s in edit["sources"]:
        s = dict(s)
        s["word_count"] = len(ES.load_words(d, s["id"])) if s.get("words") else 0
        s["used"] = sum(1 for i in edit["items"] if i["src"] == s["id"] or i.get("screen") == s["id"])
        srcs.append(s)
    rev = R.load(d)
    tl_path = os.path.join(d, "timeline.json")
    stale = True
    try:
        with open(tl_path, encoding="utf-8") as f:
            tl = json.load(f)
        stale = (tl.get("edit") or {}).get("rev") != edit.get("rev")
        built = bool(tl.get("edit"))
    except (OSError, ValueError):
        built = False
    locked = [i["id"] for i in edit["items"] if i.get("lock")]
    sugg = SG.view(d, edit)
    sheets = SH.sheet_list(d, edit)
    for x in sheets:
        x["url"] = x["path"]
    kit, place_notes = _kit(d), []
    import freestyle as FS
    need = FS.load_requests(d)
    try:
        place_notes = T.place(edit, d, edit["fps"]).notes
    except Exception:
        pass
    return {"voice": voice, "kit": kit, "place_notes": place_notes, "suggestions": sugg, "suggest_counts": SG.counts(sugg), "suggest_settings": SG.settings(cfg),
            "sheets": sheets, "words_ready": any(s.get("word_count") for s in srcs), "enabled": st["enabled"], "settings": st, "captions": edit.get("captions") or {}, "fps": edit["fps"], "rev": edit.get("rev", 0), "sources": srcs, "items": items,
            "other_items": other, "total_seconds": round(sum(r["seconds"] for r in rows), 3), "problems": S.validate(edit, d),
            "revisions": list(reversed(rev["entries"][-30:])), "llm_seen": rev.get("llm_seen", 0),
            "need_sheets": need, "roles": list(FS.ROLES), "layouts": list(FS.LAYOUTS), "shapes": list(FS.SHAPES), "corners": list(FS.CORNERS),
            "changes_block": R.prompt_block(d, locked), "film_built": built, "film_stale": bool(built and stale),
            "brief": FB.view(d, cfg), "freestyle": FP.view(d, cfg)}


def timeline(d):
    """F5a: the read-only timeline model for the Edit tab (edit_timeline.model). Writes nothing."""
    try:
        m = TL.model(d, _fps(d), snaps=True)
    except Exception as e:                                  # never a blank panel: say what went wrong
        return {"error": "The timeline could not be built: %s" % e}
    st = EC.settings(_read_cfg(d))
    m["enabled"] = st["timeline"]
    m["edit_on"] = st["timeline_edit"]                      # F5b: may you change the edit from the timeline
    m["undo"] = UN.state(d)
    return m


def transcript(d, sid):
    s = S.source_by_id(S.load(d, _fps(d)), sid)
    if s is None:
        return {"error": "There is no source %s." % sid}
    words = ES.load_words(d, sid)
    return {"source": sid, "name": s.get("name"), "words": words, "lines": ES.transcript_lines(words), "text": ES.transcript_text(d, sid, words)}


def _set_enabled(d, on, key="enabled"):
    cfg = _read_cfg(d)
    e = cfg.get("edit") if isinstance(cfg.get("edit"), dict) else {}
    e[key] = bool(on)
    cfg["edit"] = e
    with open(_cfg_path(d), "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _brief(d, act, body, fps):
    """G2: the Brief box. Every action returns the whole view (with `brief`) so the tab redraws from one answer."""
    if not FB.settings(_read_cfg(d))["enabled"]:
        return {"error": "The brief box is switched off (config.json edit.brief.enabled)."}
    ids = [str(i) for i in (body.get("ids") or ([body["id"]] if body.get("id") else []))]
    extra = {}
    if act == "brief_set":
        FB.set_brief(d, body.get("brief"), body.get("voice"))
    elif act == "brief_prompt":
        r = FB.build_prompt(d, str(body.get("brief") or ""))
        if r.get("error"):
            return r
        out = view(d)
        out.update({k: r[k] for k in ("ok", "prompt", "chars", "warnings")})
        return out
    elif act in ("brief_check", "brief_apply"):
        text = str(body.get("text") or "")
        if not text.strip():
            return {"error": "Paste the LLM's answer first."}
        r = (FB.check_answer if act == "brief_check" else FB.apply_answer)(d, text)
        if r.get("error"):
            return r
        extra = {"brief_report": r["report"], "dry": bool(r.get("dry"))}
    elif act in ("brief_approve", "brief_reject", "brief_skip", "brief_unskip"):
        r = FB.set_status(d, ids, act.split("_", 1)[1])
        if r.get("error"):
            return r
        extra = {"messages": r["notes"]}
    elif act == "brief_approve_all":
        b = FB.load(d)
        r = FB.set_status(d, [s["id"] for _x, s in FB.shots(b) if s.get("status") == "found"], "approve")
        extra = {"messages": r["notes"]}
    elif act == "brief_edit_shot":
        r = FB.edit_shot(d, str(body.get("id") or ""), body)
        if r.get("error"):
            return r
    elif act == "brief_attach_file":
        p = str(body.get("path") or "").strip().strip('"')
        if not p:
            return {"error": "Paste the full path of a video or image file."}
        r = FB.attach_file(d, str(body.get("id") or ""), p, fps)
        if r.get("error"):
            return r
        extra = {"messages": [r["message"]] if r.get("message") else []}
    elif act == "brief_attach_source":
        r = FB.attach_source(d, str(body.get("id") or ""), str(body.get("source") or ""), fps)
        if r.get("error"):
            return r
    elif act == "brief_build":
        r = FB.build(d, fps, P._image_seconds(d))
        if r.get("error"):
            return r
        extra = {"brief_build": r["report"], "changed": r.get("changed", False)}
    else:
        return {"error": "unknown action: %s" % act}
    out = view(d)
    out["ok"] = True
    out.update(extra)
    return out


def update(d, body):
    body = body or {}
    act = body.get("action")
    fps = _fps(d)
    if act == "switch":
        _set_enabled(d, body.get("value"))
        return {"ok": True}
    if act == "timeline_switch":                 # F5a: show / hide the read-only timeline (config.json edit.timeline)
        _set_enabled(d, body.get("value"), "timeline")
        return {"ok": True}
    if act == "timeline_edit_switch":            # F5b: allow / forbid editing on the timeline (config.json edit.timeline_edit)
        _set_enabled(d, body.get("value"), "timeline_edit")
        return {"ok": True}
    if act == "tl":                              # F5b: one timeline gesture (edit_timeline_ops)
        r = TO.apply(d, body, fps, enabled=EC.settings(_read_cfg(d))["timeline_edit"])
        if r.get("error"):
            return r
        out = view(d)
        out.update({"ok": True, "tl_message": r.get("message"), "notes": r.get("notes", []), "changed": r.get("changed", False)})
        return out
    if act in ("undo", "redo"):                  # F5b: 30 steps; goes through the revision log
        r = (UN.undo if act == "undo" else UN.redo)(d, fps)
        if r.get("error"):
            return r
        out = view(d)
        out.update({"ok": True, "tl_message": r["message"]})
        return out
    if isinstance(act, str) and act.startswith("brief_"):          # G2: Freestyle brief-first (freestyle_brief.py)
        return _brief(d, act, body, fps)
    if act == "fs_preset":                                         # G3: Freestyle presets & start screen
        r = FP.apply_preset(d, body.get("preset"), bool(body.get("overwrite_brief")))
        if r.get("error"):
            return r
        out = view(d)
        out.update({"ok": True, "fs_report": r})
        return out
    if act == "fs_mode":
        r = FP.set_mode(d, body.get("mode"))
        if r.get("error"):
            return r
        out = view(d)
        out.update({"ok": True, "fs_report": r})
        return out
    if act == "fs_aspect":
        r = FP.set_aspect(d, body.get("aspect"))
        if r.get("error"):
            return r
        out = view(d)
        out.update({"ok": True, "fs_report": r})
        return out
    if act == "scan":
        added, msgs = ES.scan(d, fps)
        return {"ok": True, "added": [s["id"] for s in added], "messages": msgs}
    if act == "import_path":
        p = str(body.get("path") or "").strip().strip('"')
        if not p:
            return {"error": "Paste the full path of a video, image or audio file."}
        if os.path.isdir(p):
            n, msgs = 0, []
            for name in sorted(os.listdir(p)):
                full = os.path.join(p, name)
                if os.path.isfile(full) and not name.startswith("."):
                    s, why = ES.register(d, full, fps)
                    n += 1 if s and not why else 0
                    if why and not s:
                        msgs.append(why)
            return {"ok": True, "added": n, "messages": msgs}
        s, why = ES.register(d, p, fps)
        if s is None:
            return {"error": why}
        return {"ok": True, "added": [s["id"]], "messages": [why] if why else []}
    if act == "import_words":
        n, msg = ES.import_words(d, str(body.get("source") or ""), str(body.get("text") or ""), fps)
        return {"error": msg} if n is None else {"ok": True, "message": msg}
    if act == "prompt":
        r = P.build_prompt(d, str(body.get("instruction") or ""))
        r["ok"] = True
        return r
    if act in ("check_answer", "apply_answer"):
        text = str(body.get("text") or "")
        if not text.strip():
            return {"error": "Paste the LLM's answer first."}
        res = P.check_answer(d, text) if act == "check_answer" else P.apply_answer(d, text)
        if res.get("error"):
            return res
        out = view(d)
        out.update({"ok": True, "report": res["report"], "dry": bool(res.get("dry")), "changed": res.get("changed", False), "notes": res.get("notes", [])})
        return out
    if act == "suggest":
        r = SG.generate(d, _read_cfg(d), fps)
        out = view(d)
        out.update({"ok": True, "messages": r["messages"] or ([] if r["found"] else ["Nothing to suggest: no sources with word timings, or the speech is already tight."])})
        return out
    if act in ("suggest_accept", "suggest_accept_kind", "suggest_reject", "suggest_unreject"):
        if act == "suggest_accept_kind":
            r = SG.accept_kind(d, str(body.get("kind") or ""), fps)
        elif act == "suggest_accept":
            r = SG.accept(d, [str(i) for i in (body.get("ids") or [])], fps)
        else:
            SG.reject(d, [str(i) for i in (body.get("ids") or [])], undo=(act == "suggest_unreject"))
            r = {"ok": True}
        if r.get("error"):
            return r
        out = view(d)
        out["ok"] = True
        if r.get("message"):
            out["messages"] = [r["message"]]
        return out
    if act == "voice_switch":
        cfg = _read_cfg(d)
        e = cfg.get("edit") if isinstance(cfg.get("edit"), dict) else {}
        v = e.get("voice") if isinstance(e.get("voice"), dict) else {}
        v["enabled"] = bool(body.get("value"))
        e["voice"] = v
        cfg["edit"] = e
        with open(_cfg_path(d), "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        out = view(d)
        out["ok"] = True
        return out
    edit = S.load(d, fps)
    key = None
    desc = None
    autolock = True
    if act in ("set_voice", "use_original"):
        if body.get("all"):
            targets = [i for i in edit["items"] if i["track"] == "V1"]
            if act == "set_voice" and body.get("voice") and not str(body.get("say") or "").strip():
                targets = [i for i in targets if (S.source_by_id(edit, i["src"]) or {}).get("kind") != "image" or i.get("say")]
        else:
            it = S.item_by_id(edit, str(body.get("id") or ""))
            targets = [it] if it is not None and it["track"] == "V1" else []
        if not targets:
            return {"error": "That picture item no longer exists."}
        if act == "use_original":
            changed, probs = V.set_voice(edit, targets, voice="original")
        else:
            nv = body.get("voice")
            fit = body.get("fit") or None
            changed, probs = V.set_voice(edit, targets, voice=nv if nv else None, say=body.get("say") if "say" in body else None, fit=fit,
                                         voice_in=_num(body.get("voice_in")), voice_out=_num(body.get("voice_out")))
            if nv and not probs:
                edit["voice"]["last"] = V.parse_voice(nv)
        if probs and not changed:
            return {"error": " ".join(probs)}
        if not changed:
            out = view(d)
            out.update({"ok": True, "messages": ["Nothing changed."]})
            return out
        autolock = True
        desc = ("original voice back on %s" if act == "use_original" else "replacement voice set on %s") % ", ".join(changed)
        edit["voice"]["mode"] = "original" if not V.replaced(edit) else "replaced"
    elif act == "add_item":
        s = S.source_by_id(edit, str(body.get("source") or ""))
        if s is None:
            return {"error": "Pick a source first."}
        it = {"id": S.new_item_id(edit), "track": "V1", "src": s["id"], "by": "you"}
        if s["kind"] == "image":
            autolock = _num(body.get("dur")) is not None
            it["dur"] = float(_num(body.get("dur")) or EC.settings(_read_cfg(d))["image_seconds"])
        elif s["kind"] == "audio":
            return {"error": "Audio files cannot go on the picture track. They get their own tracks in a later Edit job."}
        else:
            a = _num(body.get("in"))
            b = _num(body.get("out"))
            autolock = a is not None or b is not None          # a range you picked is a decision (locked); a whole source is raw material
            it["in"] = 0.0 if a is None else a
            it["out"] = float(s.get("dur") or 0) if b is None else b
        pos = body.get("index")
        v1 = [i for i in edit["items"] if i["track"] == "V1"]
        if isinstance(pos, int) and 0 <= pos < len(v1):
            edit["items"].insert(edit["items"].index(v1[pos]), it)
        else:
            edit["items"].append(it)
    elif act == "set_captions":
        look = str(body.get("look") or "").strip().lower()
        edit["captions"] = {"look": look if look in S.CAPTION_LOOKS else ""}
        desc = "caption look for the whole film: %s" % (edit["captions"]["look"] or "film style")
    elif act == "add_track_item":
        import edit_ops
        op = dict(body.get("op") or {})
        kind = str(op.get("op") or "")
        if kind not in edit_ops.TO.OPS or kind == "change":
            return {"error": "Pick what to add: %s." % ", ".join(o for o in edit_ops.TO.OPS if o != "change")}
        applied, skipped = edit_ops.apply_ops(d, edit, [op])
        if skipped:
            return {"error": skipped[0].split(": ", 1)[-1]}
        for it in edit["items"]:
            if it.get("by") == "llm" and it["id"] == "i_%03d" % (int(edit["next_item"]) - 1):
                it["by"] = "you"
        desc = "; ".join(applied)
    elif act in ("set_item", "remove_item", "move_item"):
        it = S.item_by_id(edit, str(body.get("id") or ""))
        if it is None:
            return {"error": "That item no longer exists."}
        if act == "remove_item":
            edit["items"].remove(it)
        elif act == "move_item":
            v1 = [i for i in edit["items"] if i["track"] == it["track"]]
            to = max(0, min(len(v1) - 1, int(body.get("to", 0))))
            edit["items"].remove(it)
            v1 = [i for i in edit["items"] if i["track"] == it["track"]]
            if to >= len(v1):
                edit["items"].insert(edit["items"].index(v1[-1]) + 1 if v1 else len(edit["items"]), it)
            else:
                edit["items"].insert(edit["items"].index(v1[to]), it)
        else:
            f = body.get("fields") or {}
            for k in ("in", "out", "dur", "speed", "vol"):
                if k in f:
                    v = _num(f[k])
                    if v is None:
                        return {"error": "%s must be a number." % k}
                    it[k] = v
            if "fit" in f:
                it["fit"] = f["fit"] if f["fit"] in S.FIT_MODES else ""
            for k in _STR_FIELDS:
                if k in f:
                    it[k] = str(f[k] or "")
            for k in _NUM_FIELDS:
                if k in f and k not in ("in", "out", "dur", "speed", "vol"):
                    v = _num(f[k])
                    if v is None:
                        return {"error": "%s must be a number." % k}
                    it[k] = v
            for k in _BOOL_FIELDS:
                if k in f:
                    it[k] = bool(f[k])
            if "word" in f:
                w = str(f["word"] or "").strip()
                it["anchor"] = {"word": w, "offset": float(_num(f.get("offset")) or 0.0)} if w else None
            elif "offset" in f and it.get("anchor"):
                it["anchor"]["offset"] = float(_num(f["offset"]) or 0.0)
            if "lock" in f:
                it["lock"] = bool(f["lock"])
            key = "set:%s:%s" % (it["id"], ",".join(sorted(f)))      # a slider drag is one revision
    elif act == "set_role":                       # G1: what a source is for (informational; the LLM prompt names it)
        s = S.source_by_id(edit, str(body.get("id") or ""))
        if s is None:
            return {"error": "That source no longer exists."}
        import freestyle as FS
        roles = [r for r in (body.get("roles") or []) if r in FS.ROLES]
        if roles:
            s["role"] = ",".join(dict.fromkeys(roles))
        else:
            s.pop("role", None)
        desc = "source %s role: %s" % (s["id"], s.get("role") or "none")
        autolock = False
    elif act == "clear_need_sheets":
        import freestyle as FS
        FS.save_requests(d, [])
        out = view(d)
        out["ok"] = True
        return out
    elif act == "remove_source":
        sid = str(body.get("id") or "")
        if any(i["src"] == sid or i.get("screen") == sid for i in edit["items"]):
            return {"error": "Source %s is still used in the edit. Remove its items first." % sid}
        edit["sources"] = [s for s in edit["sources"] if s["id"] != sid]
    else:
        return {"error": "unknown action: %s" % act}
    res = R.commit(d, edit, by="you", desc=desc, key=key, fps_default=fps, autolock=autolock)
    out = view(d)
    out["ok"] = True
    out["notes"] = res.get("notes", [])
    return out
