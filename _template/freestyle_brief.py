#!/usr/bin/env python3
"""G2: Freestyle, brief-first (gameplan section 37). You write what the film should be; an LLM writes the script and a SHOT LIST; the tool
helps you find a clip or image for every shot; you approve what was found; the approved shots are built into `edit/edit.json`.

  edit/brief.json   {"version":1, "title", "brief": your words, "voice": "tts:edge:..." (the generated voice), "rev", "llm_seen", "log": [...],
                     "sections":[{"id":"b1","title":"Hook","shots":[SHOT, ...]}]}
  SHOT (generated voice)  {"id":"b1a", "say":"the narration line", "need":"what the picture shows", "kind":"footage|image",
                           "queries":["search words", ...], "dur":4.0 (picture length before the voice is made),
                           "status":"wanted|found|approved|skipped", "src":"s4" (the source that was attached), "url", "in", "out", "built":{"item","sig"}}
  SHOT (your own voice)   {"id":"b2a", "original":{"src":"s1","words":"s1:12-44"} | {"src":"s1","in":3.0,"out":9.5}}   no search, no approval

Flow: Brief prompt -> LLM answer (apply) -> per shot: search links, paste a URL (+ time range) or attach a file -> "found" -> Approve ->
Build into the edit. The build puts one picture item (tag `shot`) per approved shot on V1; generated shots get the replacement voice of F4
(fit "grow": the picture follows the narration); original shots keep the source's own voice, so one film can mix both. Locked items are never
touched; a rebuild keeps unchanged shots, replaces changed ones and inserts new ones after the shot before them.

The tool never downloads anything by itself: a URL goes through the same yt-dlp path as Recap Studio's "collect" step (a Studio job), a file is
copied in. Stdlib only. Plain-English notes, never a traceback.
"""
import copy
import hashlib
import json
import os
import re
import urllib.parse

import edit_ops as O
import edit_revisions as R
import edit_schema as S
import edit_sources as ES
import edit_voice as V

BRIEF_FILE = os.path.join("edit", "brief.json")
STATUSES = ("wanted", "found", "approved", "skipped")
KINDS = ("footage", "image")
MAX_SECTIONS, MAX_SHOTS = 20, 60
DEFAULT_VOICE = "tts:edge"
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")


# ------------------------------------------------------------------------------------------------------------- file
def _empty():
    return {"version": 1, "title": "", "brief": "", "voice": "", "rev": 0, "llm_seen": 0, "log": [], "sections": []}


def load(root):
    try:
        with open(os.path.join(root, BRIEF_FILE), encoding="utf-8") as f:
            b = json.load(f)
        if not isinstance(b, dict) or not isinstance(b.get("sections"), list):
            return _empty()
        for k, v in _empty().items():
            b.setdefault(k, v)
        return b
    except (OSError, ValueError):
        return _empty()


def save(root, b):
    p = os.path.join(root, BRIEF_FILE)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(b, f, indent=2, ensure_ascii=False)
    os.replace(tmp, p)


def settings(root_or_cfg):
    """config.json edit.brief.enabled (default true): the Brief box of the Edit tab and its server actions."""
    cfg = root_or_cfg
    if not isinstance(cfg, dict):
        try:
            with open(os.path.join(root_or_cfg, "config.json"), encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            cfg = {}
    e = cfg.get("edit") if isinstance(cfg.get("edit"), dict) else {}
    b = e.get("brief") if isinstance(e.get("brief"), dict) else {}
    return {"enabled": bool(b.get("enabled", True))}


def log(b, by, desc):
    b["rev"] = int(b.get("rev", 0)) + 1
    b["log"].append({"rev": b["rev"], "by": by, "desc": str(desc)[:300]})
    b["log"] = b["log"][-60:]


def shots(b):
    return [(sec, sh) for sec in b["sections"] for sh in sec["shots"]]


def find_shot(b, sid):
    for sec, sh in shots(b):
        if sh["id"] == sid:
            return sec, sh
    return None, None


def is_original(sh):
    return isinstance(sh.get("original"), dict) and bool(sh["original"].get("src"))


def _num(v, default, lo, hi):
    try:
        x = float(v)
        if x != x:
            raise ValueError
        return min(hi, max(lo, x))
    except (TypeError, ValueError):
        return default


def _sid(v):
    return re.sub(r"[^A-Za-z0-9_\-]", "", str(v or ""))[:12]


# ------------------------------------------------------------------------------------------------------------- the answer
def _norm_shot(raw, notes, lbl):
    if not isinstance(raw, dict):
        notes.append("%s: a shot must be an object; dropped." % lbl)
        return None
    sh = {"id": _sid(raw.get("id"))}
    orig = raw.get("original")
    if orig:
        if not isinstance(orig, dict) or not orig.get("src"):
            notes.append('%s: "original" must look like {"src":"s1","words":"s1:12-44"}; dropped.' % lbl)
            return None
        o = {"src": str(orig["src"]).strip()}
        if orig.get("words"):
            o["words"] = str(orig["words"]).strip()
        elif orig.get("in") is not None and orig.get("out") is not None:
            o["in"] = round(_num(orig["in"], 0.0, 0.0, 1e6), 3)
            o["out"] = round(_num(orig["out"], 0.0, 0.0, 1e6), 3)
            if o["out"] <= o["in"]:
                notes.append("%s: original out must be after in; dropped." % lbl)
                return None
        else:
            notes.append('%s: "original" needs "words" or "in" and "out"; dropped.' % lbl)
            return None
        sh["original"] = o
        sh["status"] = "approved"
        sh["need"] = str(raw.get("need") or "")[:200]
        return sh
    say = str(raw.get("say") or "").strip()
    if not say:
        notes.append("%s: a generated shot needs \"say\" (the narration line); dropped." % lbl)
        return None
    sh["say"] = say[:1200]
    sh["need"] = str(raw.get("need") or "").strip()[:300]
    if not sh["need"]:
        notes.append("%s: no \"need\" (what the picture shows); used the narration line." % lbl)
        sh["need"] = say[:120]
    kind = str(raw.get("kind") or "footage").strip().lower()
    if kind not in KINDS:
        notes.append("%s: kind '%s' is not footage or image; using footage." % (lbl, kind))
        kind = "footage"
    sh["kind"] = kind
    q = raw.get("queries")
    q = [str(x).strip() for x in (q if isinstance(q, list) else [q] if q else []) if str(x).strip()][:3]
    sh["queries"] = q or [sh["need"][:80]]
    words = len(say.split())
    sh["dur"] = round(_num(raw.get("dur"), max(2.0, round(words / 2.5, 1)), 0.5, 120.0), 2)
    if raw.get("voice"):
        pv = V.parse_voice(raw.get("voice"))
        if pv:
            sh["voice"] = pv
    sh["status"] = "wanted"
    return sh


def parse_answer(root, data, edit=None):
    """An LLM answer (parsed JSON) -> (new brief, plain notes). Nothing is saved. Shots that already have a picture keep it while their `need`
    is unchanged; a shot whose `need` changed goes back to 'wanted' (its old picture stays in the sources). Skipped shots stay skipped."""
    notes = []
    old = load(root)
    edit = edit or S.load(root)
    if not isinstance(data, dict) or not isinstance(data.get("sections"), list) or not data["sections"]:
        return None, ['The answer must look like {"title":"...","sections":[{"id":"b1","title":"Hook","shots":[{"id":"b1a","say":"...","need":"...","kind":"footage","queries":["..."]}]}]}.']
    new = copy.deepcopy(old)
    new["sections"] = []
    if data.get("title"):
        new["title"] = str(data["title"]).strip()[:120]
    if data.get("voice"):
        pv = V.parse_voice(data["voice"])
        if pv and pv != "original":
            new["voice"] = pv
        else:
            notes.append("voice '%s' is not usable; kept '%s'." % (data["voice"], new.get("voice") or DEFAULT_VOICE))
    old_shots = {sh["id"]: sh for _s, sh in shots(old)}
    seen, auto, n_shots = set(), 0, 0
    src_ids = {s["id"] for s in edit.get("sources", [])}
    for si, rs in enumerate(data["sections"][:MAX_SECTIONS]):
        if not isinstance(rs, dict) or not isinstance(rs.get("shots"), list):
            notes.append("section %d has no \"shots\" list; dropped." % (si + 1))
            continue
        sec = {"id": _sid(rs.get("id")) or "b%d" % (si + 1), "title": str(rs.get("title") or "").strip()[:80], "shots": []}
        for rj, rsh in enumerate(rs["shots"]):
            if n_shots >= MAX_SHOTS:
                notes.append("more than %d shots; the rest were dropped." % MAX_SHOTS)
                break
            sh = _norm_shot(rsh, notes, "%s shot %d" % (sec["id"], rj + 1))
            if sh is None:
                continue
            if not sh["id"] or sh["id"] in seen:
                while True:
                    auto += 1
                    cand = "%s%s" % (sec["id"], chr(96 + auto) if auto < 27 else str(auto))
                    if cand not in seen and cand not in old_shots:
                        break
                if sh["id"]:
                    notes.append("shot id '%s' was used twice; the second is now '%s'." % (sh["id"], cand))
                sh["id"] = cand
            seen.add(sh["id"])
            if is_original(sh) and sh["original"]["src"] not in src_ids:
                notes.append("%s: source %s does not exist; the shot stays but cannot be built until it does." % (sh["id"], sh["original"]["src"]))
            prev = old_shots.get(sh["id"])
            if prev and not is_original(sh) and not is_original(prev):
                if prev.get("status") == "skipped":
                    sh["status"] = "skipped"
                same = (prev.get("need") or "").strip().lower() == sh["need"].lower() and prev.get("kind") == sh["kind"]
                for k in ("src", "url", "in", "out", "built"):
                    if k in prev and (same or k == "built"):
                        sh[k] = prev[k]
                if same and prev.get("status") in ("found", "approved"):
                    sh["status"] = prev["status"]
                elif prev.get("status") in ("found", "approved") and not same:
                    notes.append("%s: the picture need changed, so its picture goes back to 'wanted'." % sh["id"])
            elif prev and is_original(sh) and prev.get("built"):
                sh["built"] = prev["built"]
            sec["shots"].append(sh)
            n_shots += 1
        if sec["shots"]:
            new["sections"].append(sec)
    if not new["sections"]:
        return None, notes + ["No usable shot in that answer."]
    dropped = [i for i in old_shots if i not in seen]
    if dropped:
        notes.append("shots the answer no longer has (their built items are removed at the next build unless locked): %s." % ", ".join(dropped))
    return new, notes


def _json_blob(text):
    import edit_pass as P
    return P._json_blob(text)


def check_answer(root, text):
    data = _json_blob(text)
    if data is None:
        return {"error": "I could not find JSON in that text. Paste the LLM's whole answer."}
    new, notes = parse_answer(root, data)
    if new is None:
        return {"error": " ".join(notes)}
    return {"ok": True, "dry": True, "report": _summary(new, notes, data)}


def apply_answer(root, text):
    data = _json_blob(text)
    if data is None:
        return {"error": "I could not find JSON in that text. Paste the LLM's whole answer."}
    new, notes = parse_answer(root, data)
    if new is None:
        return {"error": " ".join(notes)}
    old = load(root)
    user_since = [e for e in old["log"] if e["rev"] > old.get("llm_seen", 0) and e["by"] == "you"]
    log(new, "llm", "LLM pass: %s%d shot(s) in %d section(s)" % ((str(data.get("say") or "").strip()[:150] + " | ") if data.get("say") else "",
                                                               len(shots(new)), len(new["sections"])))
    if not user_since:
        new["llm_seen"] = new["rev"]
    save(root, new)
    return {"ok": True, "report": _summary(new, notes, data), "notes": notes}


def _summary(b, notes, data):
    sh = [s for _x, s in shots(b)]
    return {"say": str(data.get("say") or "").strip()[:300], "sections": len(b["sections"]), "shots": len(sh),
            "generated": sum(1 for s in sh if not is_original(s)), "original": sum(1 for s in sh if is_original(s)),
            "wanted": sum(1 for s in sh if s.get("status") == "wanted"), "notes": notes}


# ------------------------------------------------------------------------------------------------------------- the prompt
ANSWER_FORMAT = """== YOUR ANSWER: THE SCRIPT AND THE SHOT LIST (JSON only) ==
{"say": "one line: the idea of the film", "title": "short title", "voice": "tts:edge:en-US-GuyNeural" (optional: the narrator voice),
 "sections": [ {"id": "b1", "title": "Hook", "shots": [
    {"id": "b1a", "say": "the narration line spoken over this picture", "need": "what the viewer should SEE (one plain sentence)",
     "kind": "footage" | "image", "queries": ["search words 1", "search words 2"], "dur": 4},
    {"id": "b2a", "original": {"src": "s1", "words": "s1:12-44"}}        <- ONLY when the user brought their own voice: this part plays as recorded
 ] } ] }

Rules:
- One shot = one picture + one narration line. A narration line is one or two sentences (5 to 30 words). The picture follows the narration length.
- Write "say" exactly as it should be spoken (numbers and names the way a narrator says them). Never put stage directions in it.
- "need" must be something that can be FOUND: a real clip or photo (an event, a place, a person at work, an object), not an idea. "queries" are 1 to 3 search
  phrases a person would type into YouTube or an image search (most specific first). Use "image" for portraits, documents, maps, products, photos; "footage" for motion.
- "dur" is the picture length in seconds if no narration existed (2 to 8). It is a guess; the narration decides the real length.
- Use "original" shots ONLY with a source listed above that has a transcript and only when the user's brief says to keep their voice there. Never rewrite or invent their words.
- Ids: sections b1, b2, ...; shots b1a, b1b, ... Keep the ids of shots you do not change. Shots the user SKIPPED or whose picture is APPROVED are kept as they are unless the instruction says otherwise.
- Do not invent facts, quotes or numbers; if the brief does not give a fact you need, write the line without it and say so in "say".
- Keep the total near the length the brief asks for (about 2.5 spoken words per second)."""


def brief_lines(b):
    out = []
    for sec, sh in shots(b):
        if is_original(sh):
            o = sh["original"]
            out.append("%s  [%s]  ORIGINAL VOICE  %s %s" % (sh["id"], sec["id"], o["src"], o.get("words") or "%.1f-%.1fs" % (o.get("in", 0), o.get("out", 0))))
        else:
            st = sh.get("status", "wanted").upper()
            out.append('%s  [%s]  %s %s  need: %s  say: "%s"%s' % (sh["id"], sec["id"], sh.get("kind", "footage"), st, sh.get("need", "")[:100],
                                                                  sh.get("say", "")[:140], "  (picture: %s)" % sh["src"] if sh.get("src") else ""))
    return out


def prompt_block(root):
    """What the edit prompt (edit_pass) says about the brief: the shot list with its states, and what you changed in it since the LLM's last version."""
    b = load(root)
    if not shots(b):
        return []
    L = ["", "== THE BRIEF AND ITS SHOT LIST (items on the picture track tagged [shot ...] were built from it) =="]
    if b.get("brief"):
        L.append("The user's brief: " + b["brief"][:600])
    L.extend(brief_lines(b))
    new = [e for e in b["log"] if e["rev"] > b.get("llm_seen", 0)]
    if new:
        L.append("CHANGED IN THE BRIEF SINCE YOUR LAST VERSION:")
        L.extend("- rev %d, %s: %s" % (e["rev"], "you" if e["by"] == "you" else "an earlier LLM pass", e["desc"]) for e in new)
    L.append("Shots built from the brief: change them with the operations above (trim, set, voice with new \"say\", remove); do not rewrite shots marked LOCKED. To change the script or the search terms, the user must ask for a new brief pass.")
    return L


def build_prompt(root, brief_text=""):
    """The text to paste to an LLM to write (or revise) the script and shot list. -> {"prompt","chars","rev","warnings"}"""
    import edit_pass as P
    b = load(root)
    edit = S.load(root, P._fps(root))
    text = (brief_text or "").strip() or b.get("brief", "")
    warn = []
    if not text:
        return {"error": "Write what the film should be (topic, length, tone, who it is for) in the Brief box first."}
    L = []
    A = L.append
    A("You are the SCRIPTWRITER and RESEARCHER for a short video. The film is made of SHOTS: each is one picture (a clip or an image that a person will")
    A("find and approve) with one narration line over it. You cannot see anything; you write what the film says and what each picture must show, and how to search for it.")
    A("Answer with JSON only.")
    A("")
    A("== THE USER'S BRIEF ==")
    A(text[:4000])
    sl = P.source_lines(edit, ES and root)
    A("")
    A("== SOURCES THE USER ALREADY HAS (their own recordings and files) ==")
    L.extend(sl or ["(none: every picture will be found, every line will be a generated voice)"])
    if any(s["kind"] != "image" and s.get("words") for s in edit["sources"]):
        tb, cut = P.transcript_block(edit, root, 12000)
        A("")
        A("== TRANSCRIPTS OF THOSE SOURCES (the user's own voice, with word numbers; use them only for \"original\" shots) ==")
        A(tb)
        if cut:
            warn.append("The transcript of %s was shortened." % ", ".join(cut))
    if shots(b):
        A("")
        A("== THE SHOT LIST NOW (revise it, keep ids of shots you do not change) ==")
        L.extend(brief_lines(b))
        new = [e for e in b["log"] if e["rev"] > b.get("llm_seen", 0)]
        if new:
            A("WHAT CHANGED SINCE YOUR LAST VERSION (shot list revision %d -> %d):" % (b.get("llm_seen", 0), b["rev"]))
            L.extend("- rev %d, %s: %s" % (e["rev"], "you" if e["by"] == "you" else "an earlier LLM pass", e["desc"]) for e in new)
    A("")
    A(ANSWER_FORMAT)
    txt = "\n".join(L)
    if text != b.get("brief"):
        b["brief"] = text
    if shots(b):
        b["llm_seen"] = b["rev"]
    save(root, b)
    return {"ok": True, "prompt": txt, "chars": len(txt), "rev": b["rev"], "warnings": warn}


def set_brief(root, text, voice=None):
    b = load(root)
    text = str(text or "").strip()
    if text != b.get("brief"):
        b["brief"] = text[:4000]
        log(b, "you", "wrote the brief")
    if voice:
        pv = V.parse_voice(voice)
        if pv and pv != "original":
            b["voice"] = pv
    save(root, b)
    return b


# ------------------------------------------------------------------------------------------------------------- finding pictures
def search_links(sh):
    """Where to look: search pages to open in a browser (nothing is fetched by the tool)."""
    if is_original(sh):
        return []
    q = sh.get("queries") or [sh.get("need", "")]
    q = [x for x in q if x][:3]
    out = []
    for i, text in enumerate(q):
        qq = urllib.parse.quote_plus(text)
        if sh.get("kind") == "image":
            out.append({"label": "Images: " + text, "url": "https://www.google.com/search?tbm=isch&q=" + qq})
        else:
            out.append({"label": "YouTube: " + text, "url": "https://www.youtube.com/results?search_query=" + qq})
            if i == 0:
                out.append({"label": "X video: " + text, "url": "https://x.com/search?f=video&q=" + qq})
    return out


def _set_found(root, sid, source_id, url="", rng="", fps=24):
    b = load(root)
    _sec, sh = find_shot(b, sid)
    if sh is None or is_original(sh):
        return None, "There is no generated shot '%s'." % sid
    edit = S.load(root, fps)
    s = S.source_by_id(edit, source_id)
    if s is None:
        return None, "Source %s does not exist." % source_id
    if s["kind"] == "audio":
        return None, "That file is audio only; a shot needs a video or an image."
    sh["src"] = source_id
    sh["kind"] = "image" if s["kind"] == "image" else "footage"
    sh["url"] = url
    sh.pop("in", None)
    sh.pop("out", None)
    if s["kind"] == "video" and rng:
        a, bb = _range(rng)
        if a is not None:
            sh["in"], sh["out"] = a, bb
    sh["status"] = "found"
    if not s.get("role"):
        edit["sources"][[x["id"] for x in edit["sources"]].index(source_id)]["role"] = "broll"
        R.commit(root, edit, by="you", desc="source %s is b-roll for shot %s" % (source_id, sid), fps_default=fps, autolock=False)
    log(b, "you", "attached %s (%s) to shot %s: waiting for your approval" % (source_id, s.get("name"), sid))
    save(root, b)
    return sh, ""


def _range(text):
    """'1:42-1:51' / '12-20' -> (in seconds, out seconds) or (None, None)."""
    def sec(p):
        parts = [float(x) for x in p.split(":")]
        t = 0.0
        for x in parts:
            t = t * 60 + x
        return t
    try:
        m = re.split(r"\s*(?:-|to)\s*", str(text).strip())
        if len(m) == 2:
            a, b = sec(m[0]), sec(m[1])
            if b > a >= 0:
                return round(a, 3), round(b, 3)
    except ValueError:
        pass
    return None, None


def attach_file(root, sid, path, fps=24):
    """Copies a video / image into the sources (once) and attaches it to the shot as 'found'."""
    s, why = ES.register(root, path, fps)
    if s is None:
        return {"error": why}
    sh, err = _set_found(root, sid, s["id"], "", "", fps)
    if err:
        return {"error": err}
    return {"ok": True, "source": s["id"], "message": why}


def attach_source(root, sid, source_id, fps=24):
    sh, err = _set_found(root, sid, source_id, "", "", fps)
    return {"error": err} if err else {"ok": True}


def set_status(root, ids, action):
    """approve | reject (picture goes back to 'wanted'; the file stays in the sources) | skip | unskip. -> {"ok","changed":[ids],"notes":[...]}"""
    b = load(root)
    changed, notes = [], []
    for sid in ids:
        _sec, sh = find_shot(b, sid)
        if sh is None:
            notes.append("no shot '%s'." % sid)
            continue
        if is_original(sh):
            notes.append("%s plays your own voice and needs no approval." % sid)
            continue
        st = sh.get("status", "wanted")
        if action == "approve":
            if st != "found":
                notes.append("%s: %s." % (sid, "already approved" if st == "approved" else "attach a picture first" if st == "wanted" else "it is skipped; unskip it first"))
                continue
            sh["status"] = "approved"
        elif action == "reject":
            if st not in ("found", "approved"):
                notes.append("%s has no picture to reject." % sid)
                continue
            for k in ("src", "url", "in", "out"):
                sh.pop(k, None)
            sh["status"] = "wanted"
        elif action == "skip":
            sh["status"] = "skipped"
        elif action == "unskip":
            if st != "skipped":
                continue
            sh["status"] = "found" if sh.get("src") else "wanted"
        else:
            return {"error": "unknown action '%s'." % action}
        changed.append(sid)
    if changed:
        log(b, "you", "%s: %s" % ({"approve": "approved", "reject": "rejected the picture of", "skip": "skipped", "unskip": "unskipped"}[action], ", ".join(changed)))
        save(root, b)
    return {"ok": True, "changed": changed, "notes": notes}


def edit_shot(root, sid, fields):
    """You change a generated shot's narration, need or search words by hand."""
    b = load(root)
    _sec, sh = find_shot(b, sid)
    if sh is None or is_original(sh):
        return {"error": "There is no generated shot '%s'." % sid}
    changed = []
    if "say" in fields and str(fields["say"]).strip() and str(fields["say"]).strip() != sh.get("say"):
        sh["say"] = str(fields["say"]).strip()[:1200]
        changed.append("narration")
    if "queries" in fields:
        q = fields["queries"]
        q = [x.strip() for x in (q.split("\n") if isinstance(q, str) else q) if str(x).strip()][:3]
        if q and q != sh.get("queries"):
            sh["queries"] = q
            changed.append("search words")
    if "need" in fields and str(fields["need"]).strip() and str(fields["need"]).strip() != sh.get("need"):
        sh["need"] = str(fields["need"]).strip()[:300]
        changed.append("what it shows")
    if changed:
        log(b, "you", "changed the %s of shot %s" % (" and ".join(changed), sid))
        save(root, b)
    return {"ok": True, "changed": changed}


# ------------------------------------------------------------------------------------------------------------- the build
def _sig(sh, edit):
    s = S.source_by_id(edit, (sh.get("original") or {}).get("src") or sh.get("src") or "") or {}
    return hashlib.sha1(json.dumps([sh.get("original"), sh.get("src"), sh.get("in"), sh.get("out"), sh.get("dur"), sh.get("say"),
                                    sh.get("voice"), s.get("sig") or s.get("file")], sort_keys=True).encode()).hexdigest()[:12]


def _ops_for(sh, voice, prev, edit):
    """-> (ops, problem or None)"""
    after = prev or "start"
    if is_original(sh):
        o = sh["original"]
        op = {"op": "add", "src": o["src"], "after": after}
        if o.get("words"):
            op["words"] = o["words"]
        else:
            op["in"], op["out"] = o["in"], o["out"]
        return [op], None
    s = S.source_by_id(edit, sh.get("src") or "")
    if s is None:
        return [], "its picture (source %s) is gone" % sh.get("src")
    dur = float(sh.get("dur") or 4.0)
    if s["kind"] == "image":
        add = {"op": "add", "src": s["id"], "dur": dur, "after": after}
    else:
        a = float(sh.get("in") or 0.0)
        b = float(sh.get("out") or 0.0) or min(float(s.get("dur") or 0) or a + dur, a + dur)
        if b <= a:
            b = a + dur
        add = {"op": "add", "src": s["id"], "in": a, "out": b, "after": after}
    return [add, {"op": "voice", "id": "prev", "voice": sh.get("voice") or voice, "say": sh["say"], "fit": "grow"}], None


def build(root, fps=24, image_seconds=S.IMAGE_DEFAULT_SECONDS):
    """Approved shots -> picture items on V1 (see the module doc). Saved as an LLM revision. -> {"ok","report"} or {"error"}."""
    b = load(root)
    edit = S.load(root, fps)
    new = copy.deepcopy(edit)
    voice = b.get("voice") or (edit.get("voice") or {}).get("last") or DEFAULT_VOICE
    if V.parse_voice(voice) in (None, "original"):
        voice = DEFAULT_VOICE
    ready, waiting, skipped, notes = [], [], [], []
    for _sec, sh in shots(b):
        if is_original(sh):
            if S.source_by_id(new, sh["original"]["src"]) is None:
                waiting.append(sh["id"])
                notes.append("%s: your source %s is not in the edit." % (sh["id"], sh["original"]["src"]))
            else:
                ready.append(sh)
        elif sh.get("status") == "approved" and sh.get("src"):
            ready.append(sh)
        elif sh.get("status") == "skipped":
            skipped.append(sh["id"])
        else:
            waiting.append(sh["id"])
    if not ready:
        return {"error": "Nothing can be built yet: approve at least one shot first (attach a picture, then Approve)."}
    keep_ids = {sh["id"] for sh in ready}
    applied, kept, replaced, locked = [], [], [], []
    # stale: built items whose shot is gone, skipped, rejected or changed
    for it in list(new["items"]):
        tag = it.get("shot")
        if it.get("track") != "V1" or not tag:
            continue
        sh = next((s for _x, s in shots(b) if s["id"] == tag), None)
        if tag in keep_ids and sh is not None:
            continue
        if it.get("lock"):
            locked.append(it["id"])
            continue
        new["items"].remove(it)
        applied.append("removed %s (shot %s is no longer in the list or not approved)" % (it["id"], tag))
    prev = None
    n_orig = n_gen = 0
    for sh in ready:
        sig = _sig(sh, new)
        cur = next((i for i in new["items"] if i.get("track") == "V1" and i.get("shot") == sh["id"]), None)
        if cur is not None and cur.get("lock"):
            kept.append(sh["id"])
            locked.append(cur["id"])
            prev = cur["id"]
            continue
        if cur is not None and (sh.get("built") or {}).get("sig") == sig and (sh.get("built") or {}).get("item") == cur["id"]:
            kept.append(sh["id"])
            prev = cur["id"]
            continue
        if cur is not None:
            new["items"].remove(cur)
            replaced.append(sh["id"])
            if prev is None:                                    # keep the place: insert where the old one was
                prev = None
        ops, why = _ops_for(sh, voice, prev, new)
        if why:
            notes.append("%s: %s." % (sh["id"], why))
            continue
        before = {i["id"] for i in new["items"]}
        ap, bad = O.apply_ops(root, new, ops, image_seconds)
        made = [i for i in new["items"] if i["id"] not in before and i.get("track") == "V1"]
        if not made:
            notes.append("%s: %s" % (sh["id"], "; ".join(bad) or "nothing was added."))
            continue
        made[0]["shot"] = sh["id"]
        made[0]["by"] = "llm"
        sh["_item"], sh["_sig"] = made[0]["id"], sig
        prev = made[0]["id"]
        applied.append("added %s for shot %s" % (made[0]["id"], sh["id"]))
        n_orig += 1 if is_original(sh) else 0
        n_gen += 0 if is_original(sh) else 1
        notes.extend(bad)
    if not applied and not replaced:
        return {"ok": True, "changed": False, "report": _report(b, applied, kept, waiting, skipped, locked, notes, edit, new)}
    before_rev = R.load(root)
    seen = before_rev.get("llm_seen", 0)
    user_since = [e for e in before_rev["entries"] if seen < e["rev"] <= before_rev["rev"] and e.get("by") == "you"]
    desc = "Brief build: %d new / changed shot(s) (%d generated voice, %d your voice)%s" % (
        n_gen + n_orig, n_gen, n_orig, ("; waiting: " + ", ".join(waiting)) if waiting else "")
    res = R.commit(root, new, by="llm", desc=desc[:600], fps_default=fps)
    saved = res["edit"]
    b = load(root)
    for _s, sh in shots(b):
        built_item = next((i for i in saved["items"] if i.get("track") == "V1" and i.get("shot") == sh["id"]), None)
        if built_item is not None:
            tmp = next((x for _y, x in shots({"sections": [{"shots": ready}]}) if x["id"] == sh["id"]), {})
            if tmp.get("_item") == built_item["id"]:
                sh["built"] = {"item": built_item["id"], "sig": tmp["_sig"]}
    log(b, "llm", desc)
    b["llm_seen"] = b["rev"] if not user_since else b.get("llm_seen", 0)
    save(root, b)
    if res["changed"] and not user_since:
        R.mark_seen(root, res["rev"])
    rep = _report(b, applied, kept, waiting, skipped, locked, notes + list(res.get("skipped", [])) + list(res.get("notes", [])), edit, saved)
    off = []
    if not V.settings(root)["enabled"] and n_gen:
        off.append("Replacement voices are switched off (config.json edit.voice.enabled): switch them on, then click Make voices.")
    rep["notes"].extend(off)
    rep["voices_to_make"] = sum(1 for x in V.status(root, saved).values() if x["state"] != "ready")
    return {"ok": True, "changed": res["changed"], "rev": res["rev"], "report": rep}


def _report(b, applied, kept, waiting, skipped, locked, notes, old, new):
    return {"applied": applied, "kept": kept, "waiting": waiting, "skipped": skipped, "locked": sorted(set(locked)), "notes": list(notes),
            "seconds_before": round(sum(r["seconds"] for r in S.rows(old)), 2), "seconds_after": round(sum(r["seconds"] for r in S.rows(new)), 2)}


# ------------------------------------------------------------------------------------------------------------- Studio view / step
def problems(root):
    b = load(root)
    edit = S.load(root)
    out = []
    for _s, sh in shots(b):
        if sh.get("src") and S.source_by_id(edit, sh["src"]) is None:
            out.append("%s: its picture (source %s) was removed from the sources; attach another one." % (sh["id"], sh["src"]))
    return out


def view(root, cfg=None):
    b = load(root)
    edit = S.load(root)
    sh_list = []
    for sec in b["sections"]:
        sl = []
        for sh in sec["shots"]:
            d = dict(sh)
            d["original_flag"] = is_original(sh)
            d["links"] = search_links(sh)
            d["src_name"] = (S.source_by_id(edit, sh.get("src") or "") or {}).get("name")
            it = next((i for i in edit["items"] if i.get("shot") == sh["id"]), None)
            d["item"] = it["id"] if it else None
            d["item_locked"] = bool(it and it.get("lock"))
            d["built_now"] = bool(it and (sh.get("built") or {}).get("item") == it["id"] and (sh.get("built") or {}).get("sig") == _sig(sh, edit))
            sl.append(d)
        sh_list.append({"id": sec["id"], "title": sec.get("title", ""), "shots": sl})
    flat = [s for _x, s in shots(b)]
    return {"enabled": settings(cfg if cfg is not None else root)["enabled"], "title": b.get("title", ""), "brief": b.get("brief", ""),
            "voice": b.get("voice") or "", "rev": b["rev"], "sections": sh_list, "log": list(reversed(b["log"][-12:])),
            "counts": {"shots": len(flat), "original": sum(1 for s in flat if is_original(s)),
                       "wanted": sum(1 for s in flat if not is_original(s) and s.get("status") == "wanted"),
                       "found": sum(1 for s in flat if s.get("status") == "found"),
                       "approved": sum(1 for s in flat if not is_original(s) and s.get("status") == "approved"),
                       "skipped": sum(1 for s in flat if s.get("status") == "skipped"),
                       "to_build": sum(1 for s in flat if (is_original(s) or s.get("status") == "approved")
                                       and not any((i.get("shot") == s["id"] and (s.get("built") or {}).get("item") == i["id"]
                                                    and (s.get("built") or {}).get("sig") == _sig(s, edit)) for i in edit["items"]))},
            "problems": problems(root)}


def step(rc, args):
    """Step `brief_collect` (a Studio job): --only <shot id> --source <url> [--range 1:42-1:51]. Downloads with yt-dlp (video) or plainly (image),
    registers the file as a source and marks the shot 'found'."""
    root = os.getcwd()
    sid = str(getattr(args, "only", "") or "").strip()
    url = str(getattr(args, "source", "") or "").strip()
    rng = str(getattr(args, "range", "") or "").strip()
    if not sid or not url:
        rc.die("brief_collect needs a shot id and a URL.")
    b = load(root)
    _s, sh = find_shot(b, sid)
    if sh is None or is_original(sh):
        rc.die("There is no generated shot '%s' in the brief." % sid)
    a, bb = _range(rng) if rng else (None, None)
    ext = os.path.splitext(url.split("?")[0])[1].lower()
    if ext in IMAGE_EXTS:
        import urllib.request
        os.makedirs("images", exist_ok=True)
        dest = os.path.join("images", "brief_%s%s" % (sid, ext))
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as f:
                f.write(r.read())
        except Exception as e:                                  # network trouble is told plainly
            rc.die("The image could not be downloaded (%s). Save it from the browser and attach the file instead." % e)
    else:
        path = rc.download_clip(url, "brief_" + sid, rng.split("-")[0] if a is not None else None, rng.split("-")[-1] if a is not None else None) if a is not None \
            else rc.download_clip(url, "brief_" + sid, None, None)
        if not path:
            rc.die("The download failed. Check the link, or save the clip yourself and attach the file instead.")
        dest = path
    s, why = ES.register(root, dest, S.load(root).get("fps", 24))
    if s is None:
        rc.die(why)
    try:
        os.remove(dest)                                         # the copy under edit/sources/ is the one the edit uses
    except OSError:
        pass
    # a range download is already cut to the section, so the whole file is the shot
    _set_found(root, sid, s["id"], url, "", S.load(root).get("fps", 24))
    print("Attached %s to shot %s. Approve it in the Edit tab (Brief box)." % (s["id"], sid))
