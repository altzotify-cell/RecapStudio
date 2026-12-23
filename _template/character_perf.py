#!/usr/bin/env python3
"""D1: the character track, minimal form. rig_characters/performance.json says who is on screen in which segment and
which preset action they do; this module checks it against the imported characters and writes the result into
timeline.json (Timeline.rigCharacters + SegmentTimeline.rig) for the Remotion CharacterLayer.

performance.json (everything optional; a segment that is not listed has NO character, which is the default):
  {"version": 1,
   "segments": {
     "d_01": [ {"id": "skater", "pos": "right", "size": "m", "speaker": true,
                "cues": [ {"action": "wave", "at": 12} ]} ],
     "d_02": false }}
An entry may use the short form "action" / "at" / "opts" instead of "cues". Frames are counted inside the segment at the
film's fps (a 24 fps frame count is scaled for you only in the preset actions' own timing, never in "at").

Switches (nothing about characters is ever forced on a film):
  1 global      config.json  rig_characters.enabled   (default false: timeline.json stays exactly as before)
  2 project     which characters are imported (an unused one costs nothing in a render)
  3 segment     not listed, `false`, or {"character": false}: no character there
  4 character   character.json "visible": false hides it; "speech": "none" silences it

A mistake never stops a build: an unknown character, action or pose name is dropped and reported in plain words.
"""
import json
import os

import character_kit as ck

PERF_FILE = os.path.join(ck.RIG_DIR, "performance.json")
# must match ACTIONS in remotion/src/characters/actions.ts (tests/test_d1.py compares the two lists)
ACTIONS = ("idle", "waddle", "shock", "point", "wave", "shrug", "turn", "look")
LOOKS = {"left": (-24, 0), "right": (24, 0), "up": (0, -28), "down": (0, 28), "center": (0, 0), "centre": (0, 0)}
POSITIONS = ("left", "center", "right")
SIZES = {"s": "s", "m": "m", "l": "l", "small": "s", "medium": "m", "large": "l"}
EDGES = ("none", "slide", "pop", "fade")
POSE_LISTS = {"head": "heads", "eyes": "eyes", "mouth": "mouths", "handL": "hands", "handR": "hands", "legs": "legs"}
POSE_ENUMS = {"bandana": ("up", "down"), "board": ("hand", "ride", "hidden")}
POSE_NUMBERS = ("headTilt", "headBobY", "torsoLean", "armL", "armR", "armLenL", "armLenR", "hopY", "hopRot", "sideLegFront",
                "sideLegBack", "pupilX", "pupilY")


def load(root):
    """(performance dict, message or None). A missing file is fine (nothing on screen); a broken one is reported."""
    p = os.path.join(root, PERF_FILE)
    if not os.path.isfile(p):
        return {}, None
    try:
        data = json.load(open(p, encoding="utf-8-sig"))
    except ValueError as e:
        return {}, "rig_characters/performance.json is not valid JSON (%s). No characters are drawn until it is fixed." % e
    if not isinstance(data, dict) or not isinstance(data.get("segments", {}), dict):
        return {}, 'rig_characters/performance.json must look like {"version": 1, "segments": {"d_01": [ ... ]}}. No characters are drawn.'
    return data.get("segments", {}), None


def _int(v, default=None):
    if isinstance(v, bool):
        return default
    if isinstance(v, (int, float)) and v == v and abs(v) != float("inf"):
        return int(round(v))
    return default


def clean_pose(raw, caps, who):
    """Keep only pose props the character really has. Returns (pose, messages)."""
    msgs, out = [], {}
    if not isinstance(raw, dict):
        return out, ["%s: 'pose' must be an object like {\"eyes\": \"angry\"}; ignored." % who]
    for k, v in raw.items():
        if k in POSE_LISTS:
            have = (caps or {}).get(POSE_LISTS[k])
            if isinstance(v, str) and (have is None or v in have):
                out[k] = v
            else:
                msgs.append("%s: %s '%s' does not exist for this character; dropped." % (who, k, v))
        elif k in POSE_ENUMS:
            if v in POSE_ENUMS[k]:
                out[k] = v
            else:
                msgs.append("%s: %s must be %s; dropped." % (who, k, " or ".join(POSE_ENUMS[k])))
        elif k in POSE_NUMBERS:
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 5000:
                out[k] = v
            else:
                msgs.append("%s: %s must be a number; dropped." % (who, k))
        else:
            msgs.append("%s: unknown pose prop '%s'; dropped." % (who, k))
    return out, msgs


def clean_face(raw, caps, who, seg_frames):
    """D2 face cues -> (list for timeline.json, messages). Each cue may hold an expression (eyes + until), a look (look: a word
    or [x, y], or pupilX / pupilY) and a one-off mouth override (mouth + hold). Names are checked against the character's kit."""
    msgs, out = [], []
    if not isinstance(raw, list):
        return out, ["%s: 'face' must be a list like [{\"at\": 30, \"eyes\": \"angry\", \"until\": 60}]; ignored." % who]
    for c in raw:
        if not isinstance(c, dict):
            msgs.append("%s: a face cue must be an object; skipped." % who)
            continue
        at = _int(c.get("at"), 0)
        if at < 0 or at >= seg_frames:
            msgs.append("%s: face cue at frame %s is outside the segment (0 to %d); moved inside." % (who, c.get("at"), seg_frames - 1))
            at = max(0, min(at, seg_frames - 1))
        cue = {"at": at}
        until = _int(c.get("until"))
        if until is not None and until > at:
            cue["until"] = until
        eyes = c.get("eyes", c.get("expression"))
        if eyes is not None:
            have = (caps or {}).get("eyes")
            if eyes == "blink":
                msgs.append("%s: 'blink' is automatic and cannot be held as an expression; use neutral. Dropped." % who)
            elif isinstance(eyes, str) and (have is None or eyes in have):
                cue["eyes"] = eyes
            else:
                msgs.append("%s: eyes '%s' does not exist for this character; dropped." % (who, eyes))
        look = c.get("look")
        if isinstance(look, str) and look in LOOKS:
            cue["pupilX"], cue["pupilY"] = LOOKS[look]
        elif isinstance(look, (list, tuple)) and len(look) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in look):
            cue["pupilX"], cue["pupilY"] = max(-30, min(30, look[0])), max(-36, min(36, look[1]))
        elif look is not None:
            msgs.append("%s: look must be left, right, up, down, center or [x, y]; dropped." % who)
        for k, lim in (("pupilX", 30), ("pupilY", 36)):
            v = c.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                cue[k] = max(-lim, min(lim, v))
        mouth = c.get("mouth")
        if mouth is not None:
            have = (caps or {}).get("mouths")
            if isinstance(mouth, str) and (have is None or mouth in have):
                cue["mouth"] = mouth
                h = _int(c.get("hold"), 6)
                cue["hold"] = max(1, min(120, h))
            else:
                msgs.append("%s: mouth '%s' does not exist for this character; dropped." % (who, mouth))
        if len(cue) > 1 and not (set(cue) <= {"at", "until"}):
            out.append(cue)
        else:
            msgs.append("%s: a face cue at frame %s sets nothing usable; skipped." % (who, at))
    return out, msgs


def normalize_entry(raw, chars, seg_id, seg_frames, custom=None, rejected=None):
    """One performance entry -> (entry for timeline.json or None, messages).
    custom: {action name: file hash} of the accepted custom actions (D3); rejected: {name: reason}. A cue using a custom action
    carries its file hash, so the R7 plate cache re-renders the segment when the action's code changes."""
    custom = custom or {}
    rejected = rejected or {}
    msgs = []
    if isinstance(raw, str):
        raw = {"id": raw}
    if not isinstance(raw, dict):
        return None, ["%s: a character entry must be an object like {\"id\": \"skater\"}; skipped." % seg_id]
    cid = raw.get("id")
    meta = chars.get(cid)
    who = "%s/%s" % (seg_id, cid)
    if not meta:
        have = ", ".join(sorted(chars)) or "none imported yet"
        return None, ["%s: there is no character '%s' (imported: %s); skipped." % (seg_id, cid, have)]
    if meta.get("visible") is False:
        return None, []
    pos = raw.get("pos")
    if pos is not None and pos not in POSITIONS:
        msgs.append("%s: pos must be left, center or right (got '%s'); placed automatically." % (who, pos))
        pos = None
    size = SIZES.get(str(raw.get("size", "m")).lower())
    if size is None:
        msgs.append("%s: size must be s, m or l (got '%s'); using m." % (who, raw.get("size")))
        size = "m"
    flip = raw.get("flip")
    flip = flip if isinstance(flip, bool) else None
    cues_raw = raw.get("cues")
    if cues_raw is None and raw.get("action") is not None:
        cues_raw = [{"action": raw.get("action"), "at": raw.get("at", 0), "opts": raw.get("opts"), "until": raw.get("until")}]
    cues = []
    for c in (cues_raw if isinstance(cues_raw, list) else []):
        if not isinstance(c, dict):
            msgs.append("%s: a cue must be an object like {\"action\": \"wave\", \"at\": 12}; skipped." % who)
            continue
        act = c.get("action")
        if act in rejected:
            msgs.append("%s: the custom action '%s' was rejected (%s); that cue is skipped and the character stays idle." % (who, act, rejected[act]))
            continue
        if act not in ACTIONS and act not in custom:
            msgs.append("%s: no action '%s' (choose from: %s); that cue is skipped and the character stays idle." % (who, act, ", ".join(list(ACTIONS) + sorted(custom))))
            continue
        at = _int(c.get("at"), 0)
        if at < 0 or at >= seg_frames:
            msgs.append("%s: cue '%s' at frame %s is outside the segment (0 to %d); moved inside." % (who, act, c.get("at"), seg_frames - 1))
            at = max(0, min(at, seg_frames - 1))
        cue = {"action": act, "at": at}
        if act in custom:
            cue["codeHash"] = custom[act]
        until = _int(c.get("until"))
        if until is not None and until > at:
            cue["until"] = until
        opts = c.get("opts")
        if isinstance(opts, dict):
            cue["opts"] = {k: v for k, v in opts.items() if isinstance(v, (str, int, float, bool))}
        cues.append(cue)
    ent = {"id": cid, "pos": pos, "size": size, "flip": flip, "speaker": bool(raw.get("speaker", False)), "visible": True, "cues": cues}
    if raw.get("face") is not None:
        face, fm = clean_face(raw["face"], meta.get("caps"), who, seg_frames)
        msgs += fm
        if face:
            ent["face"] = face
    if isinstance(raw.get("pose"), dict) and raw["pose"]:
        ent["pose"], pm = clean_pose(raw["pose"], meta.get("caps"), who)
        msgs += pm
    for k in ("enter", "exit"):
        v = raw.get(k)
        if v is not None:
            if v in EDGES:
                ent[k] = v
            else:
                msgs.append("%s: %s must be none, slide, pop or fade (got '%s'); ignored." % (who, k, v))
    return ent, msgs


def attach(root, public_dir, cfg, tl, perf=None):
    """Fill timeline.json. Returns a list of messages (never raises for bad data). Off (the default) = tl is not touched."""
    if not ck.settings(cfg)["enabled"]:
        return []
    chars = {c["id"]: c for c in ck.list_characters(root)}
    err = None
    if perf is None:                       # F3: an edit passes its own performance; the project file is left alone
        perf, err = load(root)
    msgs = [err] if err else []
    if not chars:
        if perf:
            msgs.append("Rig characters are on and performance.json lists segments, but no character is imported yet. "
                        "Import a kit in the Characters tab.")
        return msgs
    custom, rejected = _custom_actions(root, cfg)
    msgs += ["action '%s' (rig_characters/actions): %s" % (n, r) for n, r in sorted(rejected.items())]
    used = {}
    for seg in tl.get("segments", []):
        spec = perf.get(seg["id"])
        if spec is None or spec is False:
            continue
        if isinstance(spec, dict) and spec.get("character") is False:
            continue
        if isinstance(spec, dict):
            spec = spec.get("characters", spec.get("entries"))
        if not isinstance(spec, list):
            msgs.append("%s: the entry must be a list of characters, or false for none; skipped." % seg["id"])
            continue
        ents = []
        for raw in spec:
            ent, m = normalize_entry(raw, chars, seg["id"], int(seg["durationFrames"]), custom, rejected)
            msgs += m
            if ent:
                ents.append(ent)
                used[ent["id"]] = True
        if ents:
            seg["rig"] = ents
    if used:
        pub = public_dir
        for cid in used:
            ck.stage_character(root, pub, cid)
        tl["rigCharacters"] = {"defs": {cid: ck.timeline_def(chars[cid]) for cid in used}}
    return msgs


def _custom_actions(root, cfg, stage=True):
    """D3: (accepted {name: hash}, rejected {name: reason}). Accepted files are staged for the Remotion bundle."""
    import character_actions as ca
    rdir = os.path.join(ck.studio_base(root), "remotion")
    if not ca.list_actions(root):
        if stage and os.path.isdir(os.path.join(rdir, "src", "generated")):
            ca.stage(rdir, root, [])
        return {}, {}
    usable, rejected, hashes = ca.resolve(root, rdir, ACTIONS)
    if stage:
        ca.stage(rdir, root, usable)
    return hashes, rejected


def check(root, cfg=None):
    """A dry run of attach() for the Studio's "Check performance.json" button: the plain-words messages a build would print,
    against the segment ids and lengths of timeline.json (or, without one, the structure only). Writes nothing."""
    chars = {c["id"]: c for c in ck.list_characters(root)}
    perf, err = load(root)
    msgs = [err] if err else []
    tl = {}
    try:
        tl = json.load(open(os.path.join(root, "timeline.json"), encoding="utf-8"))
    except (OSError, ValueError):
        pass
    segs = {s["id"]: int(s.get("durationFrames") or 1) for s in tl.get("segments", [])}
    if perf and not segs:
        msgs.append("There is no timeline.json yet, so segment names and lengths could not be checked. Run Build timeline.json first.")
    ok = 0
    custom, rejected = _custom_actions(root, cfg, stage=False)
    msgs += ["action '%s' (rig_characters/actions): %s" % (n, r) for n, r in sorted(rejected.items())]
    for sid, spec in perf.items():
        if segs and sid not in segs:
            msgs.append("%s: there is no segment with this id in the film; it is ignored." % sid)
            continue
        if spec is None or spec is False or (isinstance(spec, dict) and spec.get("character") is False):
            continue
        if isinstance(spec, dict):
            spec = spec.get("characters", spec.get("entries"))
        if not isinstance(spec, list):
            msgs.append("%s: the entry must be a list of characters, or false for none." % sid)
            continue
        for raw in spec:
            ent, m = normalize_entry(raw, chars, sid, segs.get(sid, 10 ** 6), custom, rejected)
            msgs += m
            ok += 1 if ent else 0
    if not chars and perf:
        msgs.append("No character is imported yet.")
    if cfg is not None and not ck.settings(cfg)["enabled"] and perf:
        msgs.append("Rig characters are switched OFF (Characters tab), so none of this is drawn yet.")
    return msgs


def summary(tl):
    n = sum(1 for s in tl.get("segments", []) if s.get("rig"))
    if not n:
        return ""
    names = sorted((tl.get("rigCharacters") or {}).get("defs", {}))
    return "rig characters: %d segment(s) with %s" % (n, ", ".join(names))
