#!/usr/bin/env python3
"""D1: import a South Park Rig Studio kit zip (one character or a whole cast) as rig characters.

The kit format is the one the rig HTML exports ("Export PasteCut Kit (ZIP)" and "Export Entire Cast PasteCut ZIP"):
    public/characters/<id>/<part folders>/<file>.png      transparent part images, same canvas
    src/components/characters/CharacterRig.tsx            the shared rig (same for every character)
    src/lib/characters/<id>.ts                            this character's data
    characters/<id>/BRIEF.md                              the brief for the LLM
Recap gets no second format and no editor: art is made in the rig HTML only.

What it does with a zip
  * images + data go into the PROJECT:   <project>/rig_characters/<id>/...   (+ character.json, BRIEF.md)
  * the shared rig goes into the ENGINE: remotion/src/characters/vendor/CharacterRig.tsx   (one copy for every project)
  * the kit carries no version stamp, so the rig is compared by what it can do (its pose names), see decide_rig().
Nothing here touches the old PNG character system (characters/, char_layers/, config "character").
"""
import hashlib
import io
import json
import os
import re
import shutil
import time
import zipfile

RIG_DIR = "rig_characters"
VENDOR_REL = os.path.join("remotion", "src", "characters", "vendor")
RIG_FILE = "CharacterRig.tsx"
RIG_INFO = "rig_info.json"
PUBLIC_SUB = "rigchars"                      # remotion_public/rigchars/<id>/...
MAX_FILES = 4000
MAX_BYTES = 600 * 1024 * 1024
IMG_EXT = (".png", ".svg")
PART_DIRS = ("body", "eyes", "hands_left", "hands_right", "heads", "legs", "mouths", "pupils")
SPEECH = ("mouth", "bob", "none")


class KitError(Exception):
    """A problem the user can read and act on."""


# ---------------------------------------------------------------------------
# settings and paths
# ---------------------------------------------------------------------------
def settings(cfg):
    b = (cfg or {}).get("rig_characters") if isinstance(cfg, dict) else None
    b = b if isinstance(b, dict) else {}
    return {"enabled": b.get("enabled") is True}


def studio_base(root):
    for d in (root, os.path.dirname(root), os.path.dirname(os.path.dirname(root))):
        if os.path.isfile(os.path.join(d, "SETUP.bat")) or os.path.isfile(os.path.join(d, "studio.py")):
            return d
    return root


def vendor_dir(base):
    return os.path.join(base, VENDOR_REL)


def chars_dir(root):
    return os.path.join(root, RIG_DIR)


def read_json(path, default=None):
    try:
        return json.load(open(path, encoding="utf-8-sig"))
    except (OSError, ValueError):
        return default


def write_json(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)


# ---------------------------------------------------------------------------
# reading the generated TypeScript (it is machine-written, so small regexes are enough)
# ---------------------------------------------------------------------------
def _union(text, name):
    m = re.search(r"export type %s\s*=\s*([^;]+);" % re.escape(name), text)
    return re.findall(r"'([^']+)'", m.group(1)) if m else []


def parse_rig_tsx(text):
    """What a CharacterRig.tsx can do. Raises KitError when it is not a rig export."""
    if "export const CharacterRig" not in text or "export type Pose" not in text:
        raise KitError("CharacterRig.tsx in this zip does not look like a South Park Rig Studio export "
                       "(no CharacterRig component or Pose type). Export the kit again from the rig HTML.")
    pm = re.search(r"export type Pose\s*=\s*\{(.*?)\n\};", text, re.S)
    keys = re.findall(r"^\s*(\w+)\s*:", pm.group(1), re.M) if pm else []
    info = {
        "hash": hashlib.sha256(text.encode("utf-8")).hexdigest()[:16],
        "keys": sorted(set(keys)),
        "heads": _union(text, "HeadName"), "eyes": _union(text, "EyeName"), "mouths": _union(text, "MouthName"),
        "hands": _union(text, "HandName"), "legs": _union(text, "LegName"),
    }
    if not (info["keys"] and info["heads"] and info["mouths"]):
        raise KitError("CharacterRig.tsx in this zip is missing its pose lists (heads / mouths). "
                       "It may be an old or hand-edited file. Export the kit again from the rig HTML.")
    return info


def parse_character_ts(text, slug):
    """The data of one character from src/lib/characters/<id>.ts."""
    def grab(rx, what, conv=None):
        m = re.search(rx, text, re.S)
        if not m:
            raise KitError("The data file for '%s' has no %s. Export the kit again from the rig HTML." % (slug, what))
        return conv(m.group(1)) if conv else m.group(1)

    def block(key):
        i = text.find("%s: {" % key)
        if i < 0:
            return None
        j = text.index("{", i)
        depth, k = 0, j
        while k < len(text):
            depth += (text[k] == "{") - (text[k] == "}")
            if depth == 0:
                break
            k += 1
        try:
            return json.loads(text[j:k + 1])
        except ValueError:
            return None

    name = grab(r"name:\s*(\"(?:[^\"\\]|\\.)*\")", "name", json.loads)
    ext = grab(r"ext:\s*'(png|svg)'", "image type")
    has_b = grab(r"hasBandana:\s*(true|false)", "hasBandana", lambda v: v == "true")
    am = re.search(r"archetype:\s*(\"[^\"]*\")", text)
    return {"name": name, "ext": ext, "hasBandana": has_b, "look": block("look") or {},
            "archetype": json.loads(am.group(1)) if am else "", "rig": block("rig")}


# ---------------------------------------------------------------------------
# which pose names a character really has (the rig lists every name it knows; a kit may lack some art)
# ---------------------------------------------------------------------------
def compute_caps(files, ext, rig_info, has_bandana):
    """files: set of paths relative to the character folder, e.g. 'heads/front.png'."""
    have = lambda d, n: "%s/%s.%s" % (d, n, ext) in files
    caps = {
        "heads": [n for n in rig_info["heads"] if have("heads", n) and (n != "front" or not has_bandana or have("heads", "front_bandana_down"))],
        "eyes": [n for n in rig_info["eyes"] if have("eyes", n)],
        "mouths": [n for n in rig_info["mouths"] if have("mouths", n)],
        "hands": [n for n in rig_info["hands"] if have("hands_left", n) and have("hands_right", n)],
        "legs": [n for n in rig_info["legs"] if have("legs", n)],
    }
    return caps


def required_files(ext, has_bandana):
    """The art the default pose needs. Without these a render would show broken images, so import refuses."""
    r = ["heads/front", "eyes/neutral", "pupils/neutral", "mouths/closed", "body/torso", "body/arm_left", "body/arm_right_free",
         "hands_left/mitten", "hands_right/mitten", "legs/idle"]
    if has_bandana:
        r.append("heads/front_bandana_down")
    return ["%s.%s" % (x, ext) for x in r]


# ---------------------------------------------------------------------------
# the shared rig: one copy in the engine
# ---------------------------------------------------------------------------
def installed_rig(base):
    vd = vendor_dir(base)
    p = os.path.join(vd, RIG_FILE)
    if not os.path.isfile(p):
        return None
    try:
        return parse_rig_tsx(open(p, encoding="utf-8").read())
    except KitError:
        return None


def decide_rig(new, old):
    """The kit carries no version stamp, so a rig is judged by its pose names.
    Returns (action, note): installed | unchanged | newer | older | changed."""
    if not old:
        return "installed", "Installed the rig that came with this kit."
    if new["hash"] == old["hash"]:
        return "unchanged", ""
    lack = [k for k in old["keys"] if k not in new["keys"]]
    for f in ("heads", "eyes", "mouths", "hands", "legs"):
        lack += ["%s:%s" % (f, n) for n in old[f] if n not in new[f]]
    gain = [k for k in new["keys"] if k not in old["keys"]]
    for f in ("heads", "eyes", "mouths", "hands", "legs"):
        gain += ["%s:%s" % (f, n) for n in new[f] if n not in old[f]]
    if lack:
        return "older", ("This kit was exported by an OLDER rig than the one installed here (it lacks: %s). "
                         "Kept the newer rig, so the character still draws; run Check characters to look at it." % ", ".join(lack[:6]))
    if gain:
        return "newer", "This kit is NEWER than the installed rig (it adds: %s). The engine's rig was updated to it." % ", ".join(gain[:6])
    return "changed", "The rig file in this kit differs in details from the installed one. The engine's rig was updated to it."


def _install_rig(base, text, info, source):
    vd = vendor_dir(base)
    os.makedirs(vd, exist_ok=True)
    p = os.path.join(vd, RIG_FILE)
    if os.path.isfile(p):
        bak = p + ".previous"
        shutil.copyfile(p, bak)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    write_json(os.path.join(vd, RIG_INFO), dict(info, installed=time.strftime("%Y-%m-%d %H:%M:%S"), source=source))


# ---------------------------------------------------------------------------
# zip import
# ---------------------------------------------------------------------------
def _safe_names(zf):
    infos = [i for i in zf.infolist() if not i.is_dir()]
    if len(infos) > MAX_FILES:
        raise KitError("This zip has %d files; a rig kit has about 100 per character. Is it the right zip?" % len(infos))
    if sum(i.file_size for i in infos) > MAX_BYTES:
        raise KitError("This zip is too large to be a rig kit (over %d MB unpacked)." % (MAX_BYTES // 1048576))
    out = {}
    for i in infos:
        n = i.filename.replace("\\", "/")
        if n.startswith("/") or re.match(r"^[A-Za-z]:", n) or ".." in n.split("/"):
            raise KitError("This zip has an unsafe file path (%s). It was not imported." % n)
        out[n] = i
    return out


def import_kit(root, base, data, source="upload"):
    """Import a kit zip (bytes or a path). Returns a report dict; raises KitError for a zip it cannot use.
    report: {"characters": [{id, name, files, replaced, caps, warnings}], "rig": {"action", "note", "hash"}, "warnings": []}"""
    try:
        zf = zipfile.ZipFile(io.BytesIO(data) if isinstance(data, (bytes, bytearray)) else data)
    except (zipfile.BadZipFile, OSError):
        raise KitError("That file is not a zip. Choose the *_pastecut_kit.zip (or *_cast_pastecut_kit.zip) the rig HTML exported.")
    names = _safe_names(zf)

    def find(suffix):
        return [n for n in names if n.endswith(suffix)]

    rig_paths = find("src/components/characters/" + RIG_FILE)
    ts_paths = [n for n in names if re.search(r"src/lib/characters/[^/]+\.ts$", n)]
    if not rig_paths and not ts_paths:
        raise KitError("This zip is not a rig kit: it has no src/components/characters/CharacterRig.tsx and no src/lib/characters/<id>.ts. "
                       "In the rig HTML use \"Export PasteCut Kit (ZIP)\" (one character) or \"Export Entire Cast PasteCut ZIP\".")
    if not rig_paths:
        raise KitError("This zip has character data but no CharacterRig.tsx. Export the kit again from the rig HTML (not a single-part export).")
    if not ts_paths:
        raise KitError("This zip has the rig but no character data (src/lib/characters/<id>.ts). Export the kit again from the rig HTML.")
    prefix = rig_paths[0][: -len("src/components/characters/" + RIG_FILE)]
    rig_text = zf.read(names[rig_paths[0]]).decode("utf-8-sig")
    new_info = parse_rig_tsx(rig_text)

    action, note = decide_rig(new_info, installed_rig(base))
    warnings = []
    chars = []
    cdir = chars_dir(root)
    for tp in sorted(ts_paths):
        slug = os.path.splitext(os.path.basename(tp))[0]
        cw = []
        data_ = parse_character_ts(zf.read(names[tp]).decode("utf-8-sig"), slug)
        img_prefix = prefix + "public/characters/" + slug + "/"
        imgs = {n[len(img_prefix):]: n for n in names if n.startswith(img_prefix) and n.lower().endswith(IMG_EXT)}
        if not imgs:
            raise KitError("The zip has the data for '%s' but no images in public/characters/%s/. The export was cut short; export the kit again." % (slug, slug))
        ext = data_["ext"]
        missing = [r for r in required_files(ext, data_["hasBandana"]) if r not in imgs]
        if missing:
            raise KitError("The character '%s' is missing art the default pose needs: %s. Export the kit again from the rig HTML."
                           % (slug, ", ".join(missing[:6]) + (" ..." if len(missing) > 6 else "")))
        caps = compute_caps(set(imgs), ext, new_info, data_["hasBandana"])
        for f, label in (("heads", "head angles"), ("eyes", "eye states"), ("mouths", "mouth shapes"), ("hands", "hand poses"), ("legs", "leg poses")):
            lost = [n for n in new_info[f] if n not in caps[f]]
            if lost:
                cw.append("%s: the rig knows %s but this kit has no art for them (they will not be used)." % (label, ", ".join(lost[:5])))
        dest = os.path.join(cdir, slug)
        old_meta = read_json(os.path.join(dest, "character.json"), {}) or {}
        replaced = os.path.isdir(dest)
        tmp = dest + ".incoming"
        shutil.rmtree(tmp, ignore_errors=True)
        for rel, full in imgs.items():
            out = os.path.join(tmp, *rel.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            with open(out, "wb") as fh:
                fh.write(zf.read(names[full]))
        brief = prefix + "characters/" + slug + "/BRIEF.md"
        if brief in names:
            with open(os.path.join(tmp, "BRIEF.md"), "wb") as fh:
                fh.write(zf.read(names[brief]))
        meta = {"id": slug, "name": data_["name"], "folder": PUBLIC_SUB + "/" + slug, "ext": ext, "hasBandana": data_["hasBandana"],
                "look": data_["look"], "archetype": data_["archetype"], "rig": data_["rig"], "caps": caps,
                "speech": old_meta.get("speech") if old_meta.get("speech") in SPEECH else None,   # D2 asks once per character
                "visible": old_meta.get("visible") is not False,
                "kit": {"rig_hash": new_info["hash"], "imported": time.strftime("%Y-%m-%d %H:%M:%S"), "source": source, "images": len(imgs)}}
        write_json(os.path.join(tmp, "character.json"), meta)
        shutil.rmtree(dest, ignore_errors=True)
        os.replace(tmp, dest)
        chars.append({"id": slug, "name": data_["name"], "files": len(imgs), "replaced": replaced, "caps": {k: len(v) for k, v in caps.items()},
                      "warnings": cw})
        warnings += ["%s: %s" % (data_["name"], w) for w in cw]
    if action in ("installed", "newer", "changed"):
        _install_rig(base, rig_text, new_info, source)
    return {"characters": chars, "rig": {"action": action, "note": note, "hash": new_info["hash"]}, "warnings": warnings}


# ---------------------------------------------------------------------------
# the project's characters
# ---------------------------------------------------------------------------
def list_characters(root):
    out = []
    d = chars_dir(root)
    if not os.path.isdir(d):
        return out
    for slug in sorted(os.listdir(d)):
        meta = read_json(os.path.join(d, slug, "character.json"))
        if isinstance(meta, dict) and meta.get("id") == slug:
            out.append(meta)
    return out


def get_character(root, cid):
    return {c["id"]: c for c in list_characters(root)}.get(cid)


def delete_character(root, cid):
    if not re.match(r"^[a-z0-9][a-z0-9\-]*$", cid or ""):
        raise KitError("Unknown character.")
    d = os.path.join(chars_dir(root), cid)
    if not os.path.isdir(d):
        raise KitError("There is no character '%s' in this project." % cid)
    shutil.rmtree(d)


def update_character(root, cid, changes):
    """Per-character switches: speech (mouth | bob | none | null), visible (bool). Nothing else is editable here."""
    p = os.path.join(chars_dir(root), cid, "character.json")
    meta = read_json(p)
    if not isinstance(meta, dict):
        raise KitError("There is no character '%s' in this project." % cid)
    if "speech" in changes:
        v = changes["speech"]
        if v not in SPEECH and v is not None:
            raise KitError("speech must be mouth, bob or none.")
        meta["speech"] = v
    if "visible" in changes:
        meta["visible"] = bool(changes["visible"])
    write_json(p, meta)
    return meta


def stage_character(root, public_dir, cid, stage_fn=None):
    """Hard-link (or copy) a character's images into remotion_public/rigchars/<id>/ so staticFile() finds them."""
    src_root = os.path.join(chars_dir(root), cid)
    n = 0
    for dp, _dn, fns in os.walk(src_root):
        for fn in fns:
            if fn in ("character.json", "BRIEF.md") or not fn.lower().endswith(IMG_EXT):
                continue
            src = os.path.join(dp, fn)
            rel = PUBLIC_SUB + "/" + cid + "/" + os.path.relpath(src, src_root).replace(os.sep, "/")
            out = os.path.join(public_dir, *rel.split("/"))
            os.makedirs(os.path.dirname(out), exist_ok=True)
            if not os.path.exists(out):
                try:
                    os.link(src, out)
                except OSError:
                    shutil.copyfile(src, out)
            n += 1
    return n


def timeline_def(meta):
    """The character as timeline.json carries it (what CharacterLayer needs, nothing more)."""
    return {"name": meta["name"], "folder": meta["folder"], "ext": meta["ext"], "hasBandana": bool(meta["hasBandana"]),
            "look": {}, "archetype": meta.get("archetype") or "", "rig": meta.get("rig"), "caps": meta.get("caps"),
            "speech": meta.get("speech")}
