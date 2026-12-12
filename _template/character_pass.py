#!/usr/bin/env python3
"""D3: the character pass. A second, small LLM job (separate from script / segments / scenes) that writes the character
performance: rig_characters/performance.json. This module builds the text to paste to the LLM (whole film or one segment, with
an optional one-line instruction such as "make him more annoyed here") and merges the LLM's answer back, so that
  * only the asked segments change,
  * a cue or an entry you locked by hand ("lock": true) always survives,
  * mistakes (unknown names) are reported by character_perf's normal checks, never fatal.
Anything the tab can do the LLM can do in the file and the other way round: both edit the same performance.json.
"""
import copy
import json
import os
import re

import character_actions as ca
import character_kit as ck
import character_perf as cp

BRIEF_CHARS = 1800


def _timeline(root):
    try:
        return json.load(open(os.path.join(root, "timeline.json"), encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def load_raw(root):
    """The performance file as written: {"version": 1, "segments": {...}} (empty when missing or unreadable)."""
    p = os.path.join(root, cp.PERF_FILE)
    try:
        d = json.load(open(p, encoding="utf-8-sig"))
        if isinstance(d, dict) and isinstance(d.get("segments"), dict):
            return d
    except (OSError, ValueError):
        pass
    return {"version": 1, "segments": {}}


def save_raw(root, data):
    p = os.path.join(root, cp.PERF_FILE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    if os.path.isfile(p):
        import shutil
        shutil.copyfile(p, p + ".bak")
    data = dict(data)
    data["version"] = 1
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------------------
# locks and merge
# ---------------------------------------------------------------------------
def _entries(spec):
    """A segment's value as a list of dict entries, with the short form (action / at) turned into cues."""
    if isinstance(spec, dict) and "characters" in spec:
        spec = spec["characters"]
    if not isinstance(spec, list):
        return []
    out = []
    for e in spec:
        if isinstance(e, str):
            e = {"id": e}
        if not isinstance(e, dict):
            continue
        e = copy.deepcopy(e)
        if e.get("cues") is None and e.get("action") is not None:
            e["cues"] = [{"action": e.pop("action"), "at": e.pop("at", 0)}]
            for k in ("opts", "until"):
                if k in e:
                    e["cues"][0][k] = e.pop(k)
        out.append(e)
    return out


def _locked(items):
    return [c for c in (items or []) if isinstance(c, dict) and c.get("lock") is True]


def merge_segment(old, new):
    """Merge the LLM's (or tab's) entries `new` over the existing `old` for ONE segment. Returns the value to store
    (a list, or False for no character). Locked entries and locked cues of `old` always survive."""
    olds, news = _entries(old), _entries(new)
    out, seen = [], set()
    for ne in news:
        oe = next((o for o in olds if o.get("id") == ne.get("id")), None)
        seen.add(ne.get("id"))
        if oe is not None and oe.get("lock") is True:
            out.append(oe)                      # a locked entry is kept exactly as it is
            continue
        if oe is not None:
            for key in ("cues", "face"):
                keep = _locked(oe.get(key))
                if keep:
                    # a new cue that starts on the same frame as a locked one of the same list is dropped
                    at = {c.get("at") for c in keep}
                    ne[key] = [c for c in (ne.get(key) or []) if c.get("at") not in at] + keep
                    ne[key].sort(key=lambda c: c.get("at", 0) if isinstance(c.get("at"), (int, float)) else 0)
        out.append(ne)
    for oe in olds:
        if oe.get("id") in seen:
            continue
        if oe.get("lock") is True:
            out.append(oe)
            continue
        cues, face = _locked(oe.get("cues")), _locked(oe.get("face"))
        if cues or face:                        # the entry is gone from the new answer but its locked cues stay
            keep = {k: v for k, v in oe.items() if k not in ("cues", "face", "pose")}
            keep["cues"] = cues
            if face:
                keep["face"] = face
            out.append(keep)
    if not out:
        return False
    return out


def merge_all(old_segments, new_segments, only=None):
    """Whole-film (or `only` = one segment id) merge. Segments the new answer does not list become `false`, except for
    their locked content. Returns the new segments dict."""
    res = dict(old_segments)
    ids = [only] if only else list(set(old_segments) | set(new_segments))
    for sid in ids:
        merged = merge_segment(old_segments.get(sid), new_segments.get(sid))
        if merged is False and sid not in new_segments and sid not in old_segments:
            continue
        res[sid] = merged
    return res


# ---------------------------------------------------------------------------
# the prompt
# ---------------------------------------------------------------------------
def _brief(root, cid):
    p = os.path.join(ck.chars_dir(root), cid, "BRIEF.md")
    try:
        t = open(p, encoding="utf-8").read().strip()
    except OSError:
        return ""
    return t if len(t) <= BRIEF_CHARS else t[:BRIEF_CHARS].rsplit("\n", 1)[0] + "\n[...]"


def _seg_line(s, with_words=True):
    fps = None
    words = s.get("words") or []
    rel = []
    if with_words:
        for w in words[:80]:
            try:
                rel.append("%s@%d" % (w["word"], int(w["startFrame"])))
            except (KeyError, TypeError, ValueError):
                pass
    est = s.get("wordMethod") == "even" or not words
    txt = " ".join(str(s.get("text") or "").split())
    out = '%s  (%d frames)  "%s"' % (s["id"], int(s["durationFrames"]), txt)
    if not rel and with_words:
        out += "\n    (no word timing yet: ESTIMATED, spread the cues by the length of the text)"
    if rel:
        out += "\n    word starts (frame inside the segment%s): %s" % (", ESTIMATED timing" if est else "", " ".join(rel))
    return out


def build_prompt(root, scope=None, instruction="", cfg=None):
    """The text to paste to the LLM. scope = a segment id (regenerate that one) or None (whole film)."""
    chars = [c for c in ck.list_characters(root) if c.get("visible") is not False]
    tl = _timeline(root)
    segs = tl.get("segments", [])
    raw = load_raw(root)
    custom = {a["name"]: first_comment(root, a["name"]) for a in ca.list_actions(root)}
    if scope:
        segs = [s for s in segs if s.get("id") == scope]
    lines = []
    A = lines.append
    A("You are the CHARACTER DIRECTOR for a narrated video. Your only job: decide which character is on screen in which segment and what")
    A("it does. You do not write the script. You do not draw: you only pick names from the lists below. Answer with JSON only.")
    A("")
    A("== THE CHARACTERS (cut-out rig characters; use ONLY these ids and ONLY the pose names listed) ==")
    if not chars:
        A("(none imported yet: tell the user to import a kit in the Characters tab)")
    for c in chars:
        caps = c.get("caps") or {}
        speech = c.get("speech") or "mouth"
        A("- id: %s   name: %s   speech style: %s%s" % (c["id"], c.get("name"), speech,
                                                       {"mouth": " (the mouth moves with the words by itself)",
                                                        "bob": " (mouth is covered: the head bobs on the words by itself)",
                                                        "none": " (silent: never make it the speaker)"}.get(speech, "")))
        for k, label in (("heads", "heads"), ("eyes", "eyes (expressions)"), ("mouths", "mouths"), ("hands", "hands"), ("legs", "legs")):
            if caps.get(k):
                A("    %s: %s" % (label, ", ".join(caps[k])))
        b = _brief(root, c["id"])
        if b:
            A("    brief: " + b.replace("\n", "\n    "))
    A("")
    A("== WHAT THE ENGINE DOES BY ITSELF (never write these) ==")
    A("Lip sync from the words, blinking, idle breathing, safe-zone placement, facing the middle of the frame. Do not write mouth shapes for speech.")
    A("")
    A("== ACTIONS (named, run from a start frame) ==")
    A("Built in: " + ", ".join(cp.ACTIONS) + ".  idle = nothing; waddle = walk hops; shock = hold a shocked hop; point (opts hand: left|right); wave; shrug;")
    A("turn (opts side: l|r, to: profile|back); look (opts target: left|right|up|down|center).")
    if custom:
        A("Custom (this project): " + "; ".join("%s%s" % (n, " - " + d if d else "") for n, d in sorted(custom.items())))
    A("Use an action only when the words call for it. If none fits, do NOT invent a name: leave the cue out, or write ONE small custom action")
    A("(see CUSTOM ACTION at the end).")
    A("")
    A("== THE FILE FORMAT (performance.json, one entry per segment id; a segment that is missing or false has NO character) ==")
    A('{"segments": {')
    A('  "d_01": [ {"id": "<character id>", "pos": "left|center|right", "size": "s|m|l", "speaker": true,')
    A('             "cues": [ {"action": "wave", "at": 12} ],')
    A('             "face": [ {"at": 30, "eyes": "angry", "until": 60}, {"at": 70, "look": "left"}, {"at": 80, "mouth": "oh_round", "hold": 6} ] } ],')
    A('  "d_02": false } }')
    A("- at / until / hold are FRAMES inside the segment (0 = its first frame). Use the word start frames given below to land a cue on a word.")
    A("- speaker: true on the character who is talking in that segment (only that one's mouth / head moves). Two characters = at most one speaker.")
    A("- face.eyes holds an expression (an eyes name from the list) from `at` until `until`. Use neutral to go back. Never use `blink` (automatic).")
    A("  While a non-neutral expression is held, blinks are skipped by the engine so the brows do not pop; do not try to fix that yourself.")
    A("- face.look moves the pupils (left, right, up, down, center). face.mouth + hold is ONE mouth shape for a moment (a shock, an 'oh'), then speech continues.")
    A("- Priority when several things happen at once: an explicit pose > a running action > a face cue > the automatic baseline.")
    A("- Default is NO character. Add one only where the script or the user asks for one, or where it clearly helps. It is fine to leave most segments false.")
    A("- Entries or cues the user has LOCKED (\"lock\": true) are kept by the tool no matter what you write: do not repeat or contradict them.")
    A("")
    A("== THE SEGMENTS ==")
    if not segs:
        A("(no timeline.json yet: ask the user to run Build timeline.json, then paste this again)")
    for s in segs:
        A(_seg_line(s))
    cur = raw["segments"].get(scope) if scope else None
    if scope:
        A("")
        A("== THE CURRENT ENTRY FOR %s (change it as asked; keep what is not mentioned) ==" % scope)
        A(json.dumps(cur if cur is not None else False, ensure_ascii=False))
    elif raw["segments"]:
        A("")
        A("== THE CURRENT performance.json (improve it; keep locked things) ==")
        A(json.dumps(raw["segments"], ensure_ascii=False))
    if instruction.strip():
        A("")
        A("== THE USER'S INSTRUCTION ==")
        A(instruction.strip())
    A("")
    A("== YOUR ANSWER ==")
    if scope:
        A('Reply with JSON only, no commentary: {"segments": {"%s": [ ...entries... ]}}  (or {"segments": {"%s": false}} for no character).' % (scope, scope))
    else:
        A('Reply with JSON only, no commentary: {"segments": { ...every segment you want a character in... }}. Segments you leave out get no character.')
    A("")
    A("== CUSTOM ACTION (only when no built-in or existing action fits; at most one per answer) ==")
    A("After the JSON, you may add ONE file as a second code block, headed by a line `ACTION <name>`. <name> is lower-case letters, digits and _.")
    A("It is one small pure function from the frame to pose props. No imports, no Math.random, no Date, no network, no Img:")
    A("```ts")
    A("// stomp: heavy stomp, one hop per beat")
    A("export const frames = 36;")
    A("export default (c: {f: number; fps: number; opts: Record<string, unknown>}) => ({")
    A("  hopY: c.f % 12 < 3 ? -20 : 0, legs: Math.floor(c.f / 6) % 2 ? 'step_left' : 'step_right',")
    A("});")
    A("```")
    A("Use only pose prop names this character's kit has (head, eyes, mouth, handL, handR, legs, bandana, board, headTilt, headBobY, torsoLean,")
    A("armL, armR, armLenL, armLenR, hopY, hopRot, sideLegFront, sideLegBack, pupilX, pupilY). A file that breaks a rule is rejected and the character stays idle.")
    return "\n".join(lines)


def first_comment(root, name):
    c = ca.first_comment(ca.read_action(root, name) or "")
    return re.sub(r"^%s\s*[:\-]\s*" % re.escape(name), "", c)


# ---------------------------------------------------------------------------
# applying an answer
# ---------------------------------------------------------------------------
def _json_blob(text):
    t = text.strip()
    blocks = re.findall(r"```(?:json|JSON)?\s*\n(.*?)```", t, re.S)
    cands = [b for b in blocks if b.strip().startswith(("{", "["))] or [t]
    for c in cands:
        c = c.strip()
        try:
            return json.loads(c)
        except ValueError:
            m = re.search(r"\{.*\}", c, re.S)
            if m:
                try:
                    return json.loads(m.group(0))
                except ValueError:
                    pass
    return None


def _action_blocks(text):
    """[(name, source)] from `ACTION name` followed by a code block."""
    out = []
    for m in re.finditer(r"ACTION[ \t]+([A-Za-z0-9_]+)[ \t]*\n+```[a-z]*\n(.*?)```", text, re.S):
        out.append((m.group(1).lower(), m.group(2)))
    return out


def apply_answer(root, rdir, text, scope=None):
    """Merge a pasted LLM answer into performance.json. Returns {"ok", "messages", "actions": [...]} or {"error"}."""
    data = _json_blob(text or "")
    if data is None:
        return {"error": "I could not find JSON in that text. Paste the LLM's whole answer (a block starting with { is enough)."}
    if isinstance(data, list):
        if not scope:
            return {"error": "That answer is a list of entries, but it is not for one segment. Use \"Regenerate this segment\", or ask for {\"segments\": {...}}."}
        data = {"segments": {scope: data}}
    segs = data.get("segments") if isinstance(data, dict) else None
    if not isinstance(segs, dict):
        if isinstance(data, dict) and data and all(isinstance(v, (list, bool)) or v is None for v in data.values()):
            segs = data                      # a bare {"d_01": [...], ...}
        else:
            return {"error": 'The answer must look like {"segments": {"d_01": [ ... ], "d_02": false}}.'}
    segs = {k: (v if v is not None else False) for k, v in segs.items()}
    msgs = []
    if scope:
        extra = [k for k in segs if k != scope]
        if extra:
            msgs.append("Only %s was asked for; ignored: %s." % (scope, ", ".join(extra)))
        if scope not in segs:
            segs[scope] = False
    raw = load_raw(root)
    raw["segments"] = merge_all(raw["segments"], {k: v for k, v in segs.items() if not scope or k == scope}, only=scope)
    # a whole-film answer must not drop a segment's locked content: merge_all handles it; segments only in old get merged with nothing
    save_raw(root, raw)
    saved = []
    for name, src in _action_blocks(text or ""):
        r = ca.save_action(root, rdir, name, src, presets=cp.ACTIONS)
        saved.append({"name": name, "ok": bool(r.get("ok")), "errors": r.get("errors") or ([r["error"]] if r.get("error") else [])})
        if not r.get("ok"):
            msgs.append("The custom action '%s' was not accepted: %s" % (name, "; ".join(saved[-1]["errors"])))
    return {"ok": True, "messages": msgs, "actions": saved}
