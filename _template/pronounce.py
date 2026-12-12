# -*- coding: utf-8 -*-
"""R9.2: pronunciation dictionary.   (stdlib only; does NOT import recap.py)

What it does: before narration goes to the voice engine, names and odd words are replaced by a respelling
("Nguyen" -> "win"). It changes ONLY the text sent to the voice. Captions keep the real spelling, because caption
text comes from the narration, never from this module.

Files (same format as Pastecut's pronunciation.json, so they can be copied across):
    <Studio folder>/pronunciation.json     global rules
    <project>/pronunciation.json           this project's rules; they win over the global ones
    {"Nguyen": "win", "Nginx": {"default": "engine ex", "engines": {"elevenlabs": "engine X"}}}

Rules: one pass, longest entry first (so "Mr Smith" beats "Smith" and a respelling is never replaced again),
case-insensitive, whole words only, text inside [tags] is never touched.
Setting RECAP_NO_PRONOUNCE=1 switches the rules off (the Studio's "Test word" uses it to speak a typed respelling as is).
"""
import json
import os
import re

FILE = "pronunciation.json"
_TAG = re.compile(r"(\[[^\]]*\])")

COMMON = set("The This That These Those There Then Them They Their What When Where Which While With Without Will Would Your You "
             "Yours And But For Not Are Was Were Has Have Had How Why Who Its Our One Two Three Let Here Just Now Also Some Many "
             "Most More Each Every Even Only Over Into From After Before Because Still Never Always Today Tomorrow Yesterday".split())


def studio_base(root):
    for d in (root, os.path.dirname(root), os.path.dirname(os.path.dirname(root))):
        if os.path.isfile(os.path.join(d, "SETUP.bat")) or os.path.isfile(os.path.join(d, "studio.py")):
            return d
    return root


def _read(path):
    try:
        raw = open(path, "rb").read()
    except OSError:
        return {}
    for enc in ("utf-8-sig", "utf-16"):
        try:
            data = json.loads(raw.decode(enc))
            return data if isinstance(data, dict) else {}
        except (UnicodeError, ValueError):
            continue
    return {}


def clean(d):
    """Keeps only usable entries: a non-empty word and a string or {default, engines} value."""
    out = {}
    for k, v in (d or {}).items():
        k = str(k).strip()
        if not k:
            continue
        if isinstance(v, str):
            if v.strip():
                out[k] = v.strip()
        elif isinstance(v, dict):
            eng = {str(e): str(x).strip() for e, x in (v.get("engines") or {}).items() if str(x).strip()} if isinstance(v.get("engines"), dict) else {}
            dflt = str(v.get("default") or "").strip()
            if dflt or eng:
                out[k] = {"default": dflt, "engines": eng}
    return out


def paths(root):
    return {"global": os.path.join(studio_base(root), FILE), "project": os.path.join(root, FILE)}


def load(root):
    p = paths(root)
    return {"global": clean(_read(p["global"])), "project": clean(_read(p["project"]))}


def save(path, rules):
    rules = clean(rules)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(rules, f, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    return rules


def table_for(dicts, engine=None, extra=None):
    """word(lower) -> respelling. Project beats global; `extra` (an unsaved test entry) beats both."""
    merged = {}
    merged.update(dicts.get("global") or {})
    merged.update(dicts.get("project") or {})
    merged.update(clean(extra or {}))
    table = {}
    for word, raw in merged.items():
        val = raw if isinstance(raw, str) else ((raw.get("engines") or {}).get(engine) or raw.get("default"))
        if val and word.strip():
            table[word.lower()] = val
    return table


def apply_table(text, table):
    text = str(text)
    if not table:
        return text
    keys = sorted(table, key=len, reverse=True)
    rx = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(k) for k in keys) + r")(?!\w)", re.IGNORECASE)
    parts = _TAG.split(text)
    for i in range(0, len(parts), 2):                      # even parts are outside [tags]
        parts[i] = rx.sub(lambda m: table[m.group(0).lower()], parts[i])
    return "".join(parts)


def apply(text, root, engine=None, extra=None):
    """The one call the engine makes. Safe: any problem returns the text unchanged."""
    if os.environ.get("RECAP_NO_PRONOUNCE") == "1" and not extra:
        return str(text)
    try:
        return apply_table(text, table_for(load(root), engine, extra))
    except Exception:
        return str(text)


def signature(root, engine=None):
    """Short text that changes when the rules for this engine change (for the voice-over manifest)."""
    t = table_for(load(root), engine)
    return json.dumps(sorted(t.items()), ensure_ascii=False) if t else ""


def suggest(narrations, have=()):
    """Names, acronyms and numbers worth a rule. Sentence-initial words only count if they also appear capitalised
    mid-sentence; common words and words that already have a rule are skipped."""
    text = " ".join(str(n) for n in narrations)
    text = re.sub(r"\[[^\]]*\]", " ", text)
    have = {str(h).lower() for h in have}
    found = {}
    for m in re.finditer(r"(?<=[a-z,;:'\"()]\s)(?:[A-Z]{2,}s?|[A-Z][a-z]*[A-Z][A-Za-z]*|[A-Z][a-z]{2,}|\d[\d,.]*%?)(?!\w)", text):
        found[m.group(0)] = found.get(m.group(0), 0) + 1
    for m in re.finditer(r"\b(?:[A-Z]{2,}s?|[A-Z][a-z]*[A-Z][A-Za-z]*)\b", text):
        found.setdefault(m.group(0), 1)
    return [w for w in found if w not in COMMON and w.lower() not in have][:60]
