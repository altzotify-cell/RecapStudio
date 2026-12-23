#!/usr/bin/env python3
"""F2: the edit pass (gameplan section 36.2). A separate, small LLM job that edits `edit/edit.json`, like the sound pass edits cues.

  build_prompt(root, instruction)  -> the text to paste to an LLM: sources, the transcript with word numbers, the edit as it is now
                                      (locked items marked), "WHAT CHANGED SINCE YOUR LAST VERSION" (your hand edits), the answer format.
  check_answer(root, text)         -> dry run: the plain report of what the answer WOULD do. Nothing is saved.
  apply_answer(root, text)         -> the same, then saved through edit_revisions.commit(by="llm"): locked items cannot be moved,
                                      changed or deleted, the LLM cannot lock, the change is a numbered revision.

The answer is a list of small operations (edit_ops.py), never a whole new edit.json: an LLM that only says what to change cannot
silently lose what it was not asked about. Stdlib only. Plain-English problems, never a traceback.
"""
import json
import os
import re

import edit_ops as O
import edit_revisions as R
import edit_schema as S
import edit_sources as ES

DEFAULT_PROMPT_CHARS = 60000

ANSWER_FORMAT = """== YOUR ANSWER: SMALL OPERATIONS, NOT A NEW EDIT ==
Reply with JSON only (no commentary outside it):
{"say": "one short line: what you did and why", "ops": [ ...operations, applied in order... ], "need_sheets": [optional: closer contact sheets you need, only with screen layouts]}

Operations (times are SOURCE seconds; a word range "s1:231-247" = first and last word number of the transcript above):
  {"op":"add",    "src":"s1", "words":"s1:231-247", "after":"end"}            put that part of a source into the film
  {"op":"add",    "src":"s1", "in":12.4, "out":18.9, "after":"i_003"}          same, by seconds ("after": "start", "end", "prev" = the item the previous operation made, or an item id)
  {"op":"add",    "src":"s2", "dur":3, "after":"end"}                           a still image for 3 seconds
  {"op":"trim",   "id":"i_004", "words":"s1:240-251"}  or  {"op":"trim","id":"i_004","in":13.0,"out":18.2}
  {"op":"split",  "id":"i_004", "at":15.2}  or  {"op":"split","id":"i_004","word":"s1:244"}      into two items (the second is new)
  {"op":"cut",    "src":"s1", "words":"s1:244-246"}  or  {"op":"cut","src":"s1","from":15.2,"to":16.0}   take that part out of whatever item has it (retakes, fillers, dead air)
  {"op":"remove", "id":"i_004"}
  {"op":"move",   "id":"i_004", "after":"i_001"}                               (or "start" / "end")
  {"op":"set",    "id":"i_004", "speed":1.25, "vol":1, "fit":"fill"}            speed 0.25 to 4, vol 0 to 2, fit fill | fit | blur-fill
  {"op":"clear"}                                                                 remove every UNLOCKED picture item (then add what you want)

Other tracks (times are FILM seconds; "word":"s1:231" places the item ON that word of a source and it follows the word when the picture is re-cut; prefer "word"):
  {"op":"broll",     "src":"s2", "in":2, "out":5, "word":"s1:231"}             b-roll shown OVER the picture; the voice goes on ("at":12.0 instead of "word" for a film time; "dur":3 for a still)
  {"op":"scene",     "brief":"big number counting up to 40%", "composition":"overlay", "word":"s1:231", "dur":3}   a motion plate; only the BRIEF now, the code comes later
  {"op":"captions",  "look":"pill", "word":"s1:231", "dur":6}   or  {"op":"captions","look":"bold","all":true}   look = karaoke | bold | clean | pill | oneword | off
  {"op":"character", "character":"skater", "pos":"left", "size":"m", "speaker":true, "cues":[{"action":"wave","at":0.5}], "word":"s1:231", "dur":5}
  {"op":"sfx",       "sound":"impact/hit-01", "word":"s1:231", "offset":0.0, "vol":1}                  a sound effect, its loudest moment lands on the word
  {"op":"music",     "src":"s3", "in":0, "at":0, "dur":60, "vol":0.4, "fade_in":1, "fade_out":3, "loop":true}   an audio source as the music bed (it dips under the voice by itself)
  {"op":"layout",    "layout":"screen_face", "screen":"s2", "screen_in":41.0, "word":"s1:231", "dur":9}   a screen recording around the facecam (only when the edit has a screen source)
  {"op":"voice",     "id":"i_004", "voice":"tts:edge:en-US-GuyNeural", "say":"the line to speak", "fit":"auto"}   a REPLACEMENT voice for one picture item (or "all":true); voice = tts:<engine>[:<voice id>] | file:<audio source id>; "say" is optional (empty = speak the item's own transcript words); fit = auto | grow | fit
  {"op":"original",  "id":"i_004"}                                                                       back to the source's own voice (or "all":true)
  {"op":"change",    "id":"i_012", "brief":"...", "dur":4, "look":"bold", "word":"s1:240"}                 change any field of one of those items (remove them with "remove")

Rules:
- The picture track is a SEQUENCE: items play one after another in list order, no gaps. Cutting something out closes the gap.
- The source's own audio is the voice. Never invent or rewrite speech: you may only choose which parts to keep, in what order, at what speed. EXCEPTION: only when the user's instruction asks for a new / different / rewritten voice, use "voice" (and "say" for rewritten words). The user must still click Make voices before it plays; items marked VOICE below already have one.
- Use word ranges (words) wherever you can; they land on whole words. Leave about 0.1 s of air around a cut (the tool pads word ranges by 0.1 s).
- Items marked LOCKED were touched by the user. They cannot be moved, changed or deleted by you; plan around them. Do not try to lock anything.
- Change only what the instruction needs. Items you do not mention stay exactly as they are.
- A scene is one plate on screen for a few seconds (2 to 5 is typical), never across a cut of the picture track, never two at once. Use b-roll, scenes, characters and sound effects sparingly and only when the user's instruction asks for them or clearly improves the film; with no such instruction leave the other tracks alone.
- B-roll hides the picture under it, not the voice: place it while the speaker says something it illustrates, and keep the speech readable.
- Only use sound ids, character ids and caption looks listed below.
- Only use sources and item ids listed above. If you are unsure, do less and say so in "say"."""


def _cfg(root):
    try:
        with open(os.path.join(root, "config.json"), encoding="utf-8-sig") as f:
            c = json.load(f)
        return c.get("edit") if isinstance(c.get("edit"), dict) else {}
    except (OSError, ValueError):
        return {}


def _fps(root):
    try:
        with open(os.path.join(root, "config.json"), encoding="utf-8-sig") as f:
            return int(json.load(f).get("fps") or 24)
    except (OSError, ValueError, TypeError):
        return 24


def _image_seconds(root):
    try:
        return max(0.5, float(_cfg(root).get("image_seconds", S.IMAGE_DEFAULT_SECONDS)))
    except (TypeError, ValueError):
        return S.IMAGE_DEFAULT_SECONDS


def _words_in(words, a, b):
    """Index range (i0, i1) of the words that overlap a..b, or None."""
    idx = [i for i, w in enumerate(words) if w["e"] > a and w["s"] < b]
    return (idx[0], idx[-1]) if idx else None


def _quote(words, i0, i1, n=7):
    ws = [w["w"] for w in words[i0:i1 + 1]]
    if len(ws) <= 2 * n:
        return " ".join(ws)
    return "%s ... %s" % (" ".join(ws[:n]), " ".join(ws[-n:]))


def source_lines(edit, root):
    out = []
    for s in edit["sources"]:
        n = len(ES.load_words(root, s["id"])) if s.get("words") else 0
        if s["kind"] == "image":
            d = "still image %dx%d" % (s.get("w") or 0, s.get("h") or 0)
        elif s["kind"] == "audio":
            d = "audio, %s (cannot go on the picture track)" % S.fmt_t(s.get("dur"))
        else:
            d = "video %s, %dx%d%s" % (S.fmt_t(s.get("dur")), s.get("w") or 0, s.get("h") or 0, "" if s.get("has_audio") else ", no sound")
        out.append("%s  %s  (%s%s)%s" % (s["id"], s.get("name"), d, ", %d timed words" % n if n else (", no transcript" if s["kind"] != "image" else ""),
                                          "  ROLE: " + str(s["role"]).replace(",", " + ") if s.get("role") else ""))
    return out


def edit_lines(edit, root):
    out = []
    words_by = {}
    for r in S.rows(edit):
        it, src = r["item"], r["src"] or {}
        lock = "  LOCKED" if it.get("lock") else ""
        lock += "  [shot %s]" % it["shot"] if it.get("shot") else ""
        if src.get("kind") == "image":
            body = "%s  %s still %.1fs" % (it["id"], it["src"], float(it.get("dur") or 0))
        else:
            body = "%s  %s %.2f-%.2fs" % (it["id"], it["src"], float(it["in"]), float(it["out"]))
            if abs(float(it.get("speed") or 1) - 1) > 1e-6:
                body += " at %sx" % it["speed"]
        line = "%s  [film %s-%s, %.1fs]%s" % (body, S.fmt_t(r["start"]), S.fmt_t(r["start"] + r["seconds"]), r["seconds"], lock)
        if S.voice_kind(it) in ("tts", "file"):
            line += '  VOICE %s%s' % (it["voice"], ' say "%s"' % it["say"][:120] if it.get("say") else "")
        if src.get("words") and src.get("kind") != "image":
            w = words_by.setdefault(it["src"], ES.load_words(root, it["src"]))
            rng = _words_in(w, float(it["in"]), float(it["out"]))
            if rng:
                line += '\n      words %s:%d-%d: "%s"' % (it["src"], rng[0], rng[1], _quote(w, rng[0], rng[1]))
        out.append(line)
    return out


def transcript_block(edit, root, max_chars):
    parts, used, cut = [], 0, []
    for s in edit["sources"]:
        if s["kind"] == "image" or not s.get("words"):
            continue
        txt = ES.transcript_text(root, s["id"])
        if not txt:
            continue
        head = "-- %s  %s (line format: <source> #<first word>-<last word> <from>-<to>s: text; word k of a line = first + k)\n" % (s["id"], s.get("name"))
        room = max_chars - used - len(head)
        if room < 400:
            cut.append(s["id"])
            continue
        if len(txt) > room:
            lines = txt.split("\n")
            keep, n = [], 0
            for ln in lines:
                if n + len(ln) + 1 > room:
                    break
                keep.append(ln)
                n += len(ln) + 1
            txt = "\n".join(keep) + "\n[... transcript of %s cut here to keep the prompt small: it goes on, ask the user for a part ...]" % s["id"]
            cut.append(s["id"])
        parts.append(head + txt)
        used += len(head) + len(txt)
    return "\n\n".join(parts), cut


def track_lines(edit, root):
    out = []
    for it in edit["items"]:
        k = it.get("kind") or "clip"
        if it["track"] in ("V1", "A1"):
            continue
        t = ("at %.1fs" % it["at"]) if it.get("at") is not None else ""
        if it.get("anchor"):
            t = "on word %s%+.1fs" % (it["anchor"]["word"], it["anchor"].get("offset", 0))
        if k == "scene":
            body = 'scene "%s"%s, %.1fs' % (it.get("brief", ""), " (%s)" % it["composition"] if it.get("composition") else "", float(it.get("dur") or 0))
        elif k == "captions":
            body = "captions %s, %.1fs" % (it.get("look"), float(it.get("dur") or 0))
        elif k == "character":
            body = "character %s%s, %.1fs" % (it.get("character"), " speaking" if it.get("speaker") else "", float(it.get("dur") or 0))
        elif k == "layout":
            body = "layout %s%s%s, %.1fs" % (it.get("layout"), (" over %s from %s" % (it.get("screen"), S.fmt_t(it.get("screen_in", 0)))) if it.get("screen") else "",
                                              (" zoom %s" % json.dumps(it["zoom"])) if it.get("zoom") else "", float(it.get("dur") or 0))
        elif k == "sfx":
            body = "sound %s" % it.get("sound")
        elif k == "music":
            body = "music %s vol %s" % (it.get("src"), it.get("vol", 1))
        else:
            body = "b-roll %s %s" % (it.get("src"), ("still %.1fs" % float(it.get("dur") or 0)) if it.get("dur") and not it.get("out") else "%.1f-%.1fs" % (float(it.get("in", 0)), float(it.get("out", 0))))
        out.append("%s  [%s] %s  %s%s" % (it["id"], it["track"], body, t, "  LOCKED" if it.get("lock") else ""))
    c = (edit.get("captions") or {}).get("look")
    if c:
        out.append("(caption look for the whole film: %s)" % c)
    return out


def kit_lines(root):
    """The ids the LLM may use: caption looks, characters, sounds (only what exists in this project)."""
    out = ["caption looks: " + ", ".join(S.CAPTION_LOOKS)]
    try:
        import character_kit as ck
        ids = [c["id"] for c in ck.list_characters(root)]
        if ids:
            out.append("characters (id): " + ", ".join(ids))
    except Exception:
        pass
    try:
        import sfx_cues
        base = root
        for d in (root, os.path.dirname(root), os.path.dirname(os.path.dirname(root))):
            if os.path.isdir(os.path.join(d, "sfx_library")):
                base = d
                break
        cat = sfx_cues.read_catalog(base)
        if cat:
            by = {}
            for sid in sorted(cat):
                by.setdefault(sid.split("/")[0], []).append(sid.split("/")[-1])
            out.append("sound effects (category/name): " + "; ".join("%s/ %s" % (k, " ".join(v[:40])) for k, v in sorted(by.items())))
    except Exception:
        pass
    aud = [s["id"] for s in S.load(root, 24)["sources"] if s["kind"] == "audio"]
    if aud:
        out.append("audio sources usable as music: " + ", ".join(aud))
    return out


def _freestyle_on(edit):
    """The FREESTYLE help goes into the prompt only when it can matter: a screen source, a layout item or a source with a role."""
    if any(s.get("role") and any(r in str(s["role"]) for r in ("screen", "facecam")) for s in edit.get("sources", [])):
        return True
    return any((i.get("kind") == "layout") for i in edit.get("items", []))


def _brief_block(root):
    """G2: the brief's shot list (only when a brief exists and the switch is on)."""
    try:
        import freestyle_brief as FB
        return FB.prompt_block(root) if FB.settings(root)["enabled"] else []
    except Exception:
        return []


def build_prompt(root, instruction="", mark=True):
    """-> {"prompt", "chars", "rev", "cut": [source ids whose transcript was shortened], "warnings": [...]}"""
    edit = S.load(root, _fps(root))
    cfg = _cfg(root)
    try:
        cap = max(4000, int(cfg.get("prompt_max_chars", DEFAULT_PROMPT_CHARS)))
    except (TypeError, ValueError):
        cap = DEFAULT_PROMPT_CHARS
    locked = [i["id"] for i in edit["items"] if i.get("lock")]
    warn = []
    L = []
    A = L.append
    A("You are the FILM EDITOR for a video made from footage the user brings (talking head, raw takes, screen recordings, images).")
    A("Your job: decide which parts of the sources stay in the film, in what order and at what speed, and (only when asked) what goes on the other")
    A("tracks: b-roll, scenes, caption looks, characters, music, sound effects. You cannot see the video: you read the transcript below and the list of cuts.")
    A("You never write or change speech. Answer with JSON only.")
    A("")
    A("== SOURCES ==")
    sl = source_lines(edit, root)
    if not sl:
        A("(no sources yet: tell the user to import footage in the Edit tab, then paste this again)")
    L.extend(sl)
    if any(s["kind"] != "image" and s.get("has_audio") and not s.get("words") for s in edit["sources"]):
        warn.append("Some sources with sound have no word timings yet (Time words), so the LLM cannot cut them by what is said.")
    A("")
    A("== TRANSCRIPT (the original voice, with word numbers) ==")
    tb, cut = transcript_block(edit, root, cap)
    A(tb or "(no transcript: cut by seconds only, and say that you are guessing)")
    if cut:
        warn.append("The transcript of %s was shortened to keep the prompt under %d characters (config.json edit.prompt_max_chars)." % (", ".join(cut), cap))
    A("")
    A("== THE EDIT NOW (picture track V1, in play order; film times are derived) ==")
    el = edit_lines(edit, root)
    L.extend(el or ["(empty: nothing is in the film yet)"])
    rows = S.rows(edit)
    A("Total: %s in %d item(s)." % (S.fmt_t(sum(r["seconds"] for r in rows)), len(rows)))
    A("")
    A("== THE OTHER TRACKS NOW (film seconds; anchored items follow their word) ==")
    ol = track_lines(edit, root)
    L.extend(ol or ["(nothing yet)"])
    cl = kit_lines(root)
    if cl:
        A("")
        A("== WHAT YOU CAN PUT ON THEM ==")
        L.extend(cl)
    if _freestyle_on(edit):
        import freestyle as FS
        A("")
        L.extend(FS.PROMPT_HELP.split("\n"))
    bl = _brief_block(root)
    if bl:
        L.extend(bl)
    A("")
    A("== THE USER'S HAND EDITS ==")
    A(R.prompt_block(root, locked))
    A("")
    A(ANSWER_FORMAT)
    if instruction.strip():
        A("")
        A("== THE USER'S INSTRUCTION ==")
        A(instruction.strip())
    else:
        A("")
        A("== THE USER'S INSTRUCTION ==")
        A("(none given: make the edit tighter by removing filler words, false starts, retakes and long silences, and say what you did)")
    txt = "\n".join(L)
    rev = R.current_rev(root)
    if mark:
        R.mark_seen(root, rev)
    return {"prompt": txt, "chars": len(txt), "rev": rev, "cut": cut, "warnings": warn}


# ---------------------------------------------------------------------------------------------------------- the answer
def _json_blob(text):
    t = (text or "").strip()
    blocks = re.findall(r"```(?:json|JSON)?\s*\n(.*?)```", t, re.S)
    cands = [b for b in blocks if b.strip().startswith(("{", "["))] or [t]
    for c in cands:
        c = c.strip()
        try:
            return json.loads(c)
        except ValueError:
            for pat in (r"\{.*\}", r"\[.*\]"):
                m = re.search(pat, c, re.S)
                if m:
                    try:
                        return json.loads(m.group(0))
                    except ValueError:
                        pass
    return None


def _total(edit):
    return sum(r["seconds"] for r in S.rows(edit))


def _run(root, text):
    """Parses the answer and applies it to a COPY of the edit. -> (error or None, ctx)."""
    data = _json_blob(text)
    if data is None:
        return "I could not find JSON in that text. Paste the LLM's whole answer (a block starting with { is enough).", None
    if isinstance(data, list):
        data = {"ops": data}
    if not isinstance(data, dict) or not isinstance(data.get("ops"), list):
        return 'The answer must look like {"say": "...", "ops": [ {"op": "cut", "src": "s1", "words": "s1:244-246"} ]}. It has no "ops" list.', None
    old = S.load(root, _fps(root))
    new = json.loads(json.dumps(old))
    applied, skipped = O.apply_ops(root, new, data["ops"], _image_seconds(root))
    before_problems = set(S.validate(old, root))
    new_problems = [p for p in S.validate(new, root) if p not in before_problems]
    import freestyle as FS
    sheet_notes = []
    need = FS.parse_need_sheets(data.get("need_sheets"), new, sheet_notes)
    return None, {"old": old, "new": new, "applied": applied, "skipped": list(skipped) + sheet_notes, "problems": new_problems,
                  "say": str(data.get("say") or "").strip()[:300], "n_ops": len(data["ops"]), "need_sheets": need}


def _report(ctx, locked_notes=()):
    old, new = ctx["old"], ctx["new"]
    return {"say": ctx["say"], "applied": ctx["applied"], "skipped": list(ctx["skipped"]) + list(locked_notes), "problems": ctx["problems"],
            "ops": ctx["n_ops"], "seconds_before": round(_total(old), 2), "seconds_after": round(_total(new), 2),
            "items_before": len(S.rows(old)), "items_after": len(S.rows(new)), "need_sheets": ctx.get("need_sheets") or []}


def check_answer(root, text):
    """Dry run. -> {"ok": True, "report": {...}} or {"error": text}. Nothing is saved."""
    err, ctx = _run(root, text)
    if err:
        return {"error": err}
    return {"ok": True, "dry": True, "report": _report(ctx)}


def apply_answer(root, text):
    """Applies the answer and saves it as an LLM revision. -> {"ok", "report", "rev", "changed"} or {"error"}."""
    err, ctx = _run(root, text)
    if err:
        return {"error": err}
    if ctx["problems"]:
        rep = _report(ctx)
        return {"error": "Nothing was applied, because the answer would leave the edit with problems: " + " ".join(ctx["problems"][:5]), "report": rep}
    if ctx.get("need_sheets"):                                   # G1: the LLM asks for closer sheets; the Edit tab has a button that builds them
        import freestyle as FS
        FS.save_requests(root, ctx["need_sheets"])
    if not ctx["applied"]:
        return {"ok": True, "changed": False, "report": _report(ctx), "rev": R.current_rev(root)}
    fps = _fps(root)
    before = R.load(root)
    seen = before.get("llm_seen", 0)
    rev_before = before["rev"]
    user_since = [e for e in before["entries"] if seen < e["rev"] <= rev_before and e.get("by") == "you"]
    desc = "LLM pass: " + (ctx["say"] + " | " if ctx["say"] else "") + "; ".join(ctx["applied"])
    res = R.commit(root, ctx["new"], by="llm", desc=desc[:600], fps_default=fps)
    # the LLM now knows its own change; it still does not know your edits made after it last saw the edit
    if res["changed"] and not user_since:
        R.mark_seen(root, res["rev"])
    return {"ok": True, "changed": res["changed"], "rev": res["rev"], "report": _report(ctx, res.get("skipped", [])), "notes": res.get("notes", [])}
