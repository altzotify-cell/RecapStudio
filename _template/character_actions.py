#!/usr/bin/env python3
"""D3: custom character actions. One small file per action in rig_characters/actions/<name>.tsx, reusable across segments.

    export const frames = 48;                        // optional: default length (missing / 0 = until the next cue)
    export default (c) => ({handR: 'point', armR: -80 + Math.sin(c.f / 6) * 10});

A cue in performance.json names it like a preset ({"action": "stomp", "at": 30}). The file is checked by
remotion/tools/check_rig_actions.mjs (no imports, network, clock, random, Img / staticFile). A rejected action is not run:
the cue is skipped and the character stays on idle, with a plain message. Accepted files are staged into
remotion/src/generated/rig_actions/ and listed in generated/rigActions.ts, which actions.ts reads.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile

import character_kit as ck

ACTIONS_REL = os.path.join(ck.RIG_DIR, "actions")
NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
STARTER = """// A custom action: a pure function from the frame (c.f, 0 = the cue's first frame) to pose props.
// Only pose props the character's kit has are used; anything else is dropped. No imports, no random, no clock.
export const frames = 48; // default length in frames at 24 fps (0 = until the next cue)

export default (c: {f: number; fps: number; opts: Record<string, unknown>}) => ({
  handR: 'point',
  armR: Math.round(-80 + Math.sin((c.f * 2 * Math.PI) / 12) * 10),
});
"""


def actions_dir(root):
    return os.path.join(root, ACTIONS_REL)


def valid_name(name, presets=()):
    if not isinstance(name, str) or not NAME_RE.match(name):
        return "An action name is lower-case letters, digits and _, starting with a letter (2 to 32 characters)."
    if name in presets:
        return "'%s' is one of the built-in actions; choose another name." % name
    return None


def list_actions(root):
    d = actions_dir(root)
    out = []
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".tsx") and NAME_RE.match(fn[:-4]):
            p = os.path.join(d, fn)
            out.append({"name": fn[:-4], "file": p, "size": os.path.getsize(p)})
    return out


def file_hash(path):
    try:
        with open(path, "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()[:12]
    except OSError:
        return ""


def read_action(root, name):
    p = os.path.join(actions_dir(root), name + ".tsx")
    if not NAME_RE.match(name or "") or not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        return f.read()


def first_comment(text):
    for ln in (text or "").splitlines():
        m = re.match(r"^\s*//\s*(.+)$", ln)
        if m:
            return m.group(1).strip()
        if ln.strip():
            break
    return ""


def _node():
    return shutil.which("node")


def check(root, rdir, names=None):
    """-> {name: {"ok": bool, "errors": [plain strings], "frames": int|None}} for the project's action files.
    Without node the files cannot be checked, so none of them is trusted (and the message says why)."""
    acts = [a for a in list_actions(root) if names is None or a["name"] in names]
    res = {}
    if not acts:
        return res
    node = _node()
    script = os.path.join(rdir, "tools", "check_rig_actions.mjs")
    if not node or not os.path.isfile(script) or not os.path.isdir(os.path.join(rdir, "node_modules", "typescript")):
        for a in acts:
            res[a["name"]] = {"ok": False, "frames": None, "errors": ["The action could not be checked (Node.js or the Remotion install is missing: run Install / repair Remotion), so it is not used."]}
        return res
    with tempfile.TemporaryDirectory() as td:
        man = os.path.join(td, "m.json")
        out = os.path.join(td, "r.json")
        with open(man, "w", encoding="utf-8") as f:
            json.dump({"out": out, "actions": [{"name": a["name"], "file": a["file"]} for a in acts]}, f)
        try:
            p = subprocess.run([node, script, man], cwd=rdir, capture_output=True, text=True, timeout=120)
            rep = json.load(open(out, encoding="utf-8"))["actions"]
        except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
            for a in acts:
                res[a["name"]] = {"ok": False, "frames": None, "errors": ["The action check could not run (%s), so it is not used." % e]}
            return res
    for a in acts:
        r = rep.get(a["name"]) or {"errors": [{"line": 0, "message": "not checked"}]}
        errs = ["%s%s" % ("line %d: " % e["line"] if e.get("line") else "", e["message"]) for e in r.get("errors", [])]
        res[a["name"]] = {"ok": not errs, "errors": errs, "frames": r.get("frames")}
    return res


def stage(rdir, root, good):
    """Copy the accepted actions into remotion/src/generated/rig_actions/ and write generated/rigActions.ts (always written,
    empty when there are none, so the bundle never imports a file that is gone). Returns True when anything changed."""
    gen = os.path.join(rdir, "src", "generated")
    sub = os.path.join(gen, "rig_actions")
    os.makedirs(sub, exist_ok=True)
    changed = False
    keep = set()
    lines = ["// AUTO-GENERATED by character_actions.py (custom character actions). Do not edit by hand.",
             "export type CustomAction = {frames: number; run: (c: {f: number; fps: number; opts: Record<string, unknown>; flipSign: number}) => Record<string, unknown>};",
             "const wrap = (m: any): CustomAction => ({frames: typeof m.frames === 'number' ? m.frames : 0, run: (c) => { try { const r = m.default(c); return r && typeof r === 'object' ? r : {}; } catch { return {}; } }});"]
    names = sorted(good)
    for i, n in enumerate(names):
        src = os.path.join(actions_dir(root), n + ".tsx")
        dst = os.path.join(sub, n + ".ts")
        keep.add(n + ".ts")
        if file_hash(src) != file_hash(dst):
            shutil.copyfile(src, dst)
            changed = True
        lines.append("import * as A%d from './rig_actions/%s';" % (i, n))
    lines.append("export const customActions: Record<string, CustomAction> = {")
    for i, n in enumerate(names):
        lines.append("  %s: wrap(A%d)," % (json.dumps(n), i))
    lines.append("};\n")
    text = "\n".join(lines)
    reg = os.path.join(gen, "rigActions.ts")
    old = ""
    if os.path.isfile(reg):
        old = open(reg, encoding="utf-8").read()
    if old != text:
        with open(reg, "w", encoding="utf-8") as f:
            f.write(text)
        changed = True
    for fn in os.listdir(sub):
        if fn not in keep:
            os.remove(os.path.join(sub, fn))
            changed = True
    return changed


def save_action(root, rdir, name, text, presets=()):
    """Write the file (the old one kept once as .bak) and report. A file with errors is still saved (you are editing it);
    it is simply not used until it passes."""
    msg = valid_name(name, presets)
    if msg:
        return {"error": msg}
    if not isinstance(text, str) or not text.strip():
        return {"error": "The action is empty."}
    d = actions_dir(root)
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, name + ".tsx")
    if os.path.isfile(p):
        shutil.copyfile(p, p + ".bak")
    with open(p, "w", encoding="utf-8") as f:
        f.write(text)
    r = check(root, rdir, {name}).get(name, {"ok": False, "errors": ["not checked"], "frames": None})
    return {"ok": r["ok"], "errors": r["errors"], "frames": r["frames"], "name": name}


def delete_action(root, name):
    p = os.path.join(actions_dir(root), name + ".tsx")
    if not NAME_RE.match(name or "") or not os.path.isfile(p):
        return False
    os.remove(p)
    if os.path.isfile(p + ".bak"):
        os.remove(p + ".bak")
    return True


def resolve(root, rdir, presets):
    """-> (usable: {name: frames|None}, rejected: {name: first plain reason}, hashes: {name: file hash of the used ones})."""
    rep = check(root, rdir)
    usable = {n: r["frames"] for n, r in rep.items() if r["ok"] and valid_name(n, presets) is None}
    rejected = {n: (r["errors"][0] if r["errors"] else "rejected") for n, r in rep.items() if n not in usable}
    for n in list(rejected):
        if n in rep and rep[n]["ok"] and valid_name(n, presets):
            rejected[n] = valid_name(n, presets)
    hashes = {n: file_hash(os.path.join(actions_dir(root), n + ".tsx")) for n in usable}
    return usable, rejected, hashes
