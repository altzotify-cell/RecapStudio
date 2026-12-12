#!/usr/bin/env python3
"""D1: "Check characters" for rig characters. Draws one picture per head angle, eye state, mouth shape, hand pose, leg pose and
preset action of every imported character, plus the placement checks (16:9 and 9:16 with captions, two characters together),
with the REAL CharacterLayer / CharacterRig the film uses, so what you see is what a render draws.
Output: <project>/character_sheet/*.png + index.json (the Studio shows them as a sheet). Cached by a hash of everything
that can change a picture. Run:  python character_sheet.py [--only skater] [--force]"""
import argparse
import json
import os
import re
import sys
import shutil
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ROOT)
import caption_preview as cp          # the stand-in picture, the still runner and the 9:16 safe data are shared with the caption preview
import character_kit as ck
import character_perf as cperf

OUT_DIR = "character_sheet"
VERSION = 2
STILL_SCALE = 0.30
FPS = 24
PART_FRAME = 14
CODE = ("characters/CharacterLayer.tsx", "characters/actions.ts", "characters/lipsync.ts", "characters/placement.ts", "characters/vendor/CharacterRig.tsx", "MovieRecap.tsx",
        "portraitLayout.ts")


def cperf_hash(s):
    h = 0
    for ch in s:
        h = (h * 31 + ord(ch)) & 0xFFFFFFFF
    return h


def seg_base(i, start, dur, words=None):
    return {
        "id": "sheet_%03d" % i, "kind": "slate", "startFrame": start, "durationFrames": dur,
        "video": cp.PUBLIC_SUB + "/bg.mp4", "audio": cp.PUBLIC_SUB + "/silence.wav", "origAudio": None,
        "text": " ".join(w["word"] for w in (words or [])), "caption": "", "rank": None, "chapter": "",
        "words": words or [], "wordMethod": "preview" if words else None, "captions": None, "theme": None,
        "transition": "cut", "transitionFrames": 0, "scene": {"type": "footage"}, "sfx": [],
        "portrait": {"layout": "full", "framing": None, "focus": None},
    }


def entry(cid, **kw):
    e = {"id": cid, "pos": None, "size": "m", "flip": None, "speaker": False, "visible": True, "cues": []}
    e.update(kw)
    return e


def plan(chars, words):
    """-> (segments, jobs, layout) where cells[cid] = [(group, label, seg_index, frame_in_seg, portrait)]"""
    segs, cells, start = [], {}, 0

    def add(cid, group, label, ents, portrait, dur=36, frame=PART_FRAME, words_=None):
        nonlocal start
        s = seg_base(len(segs), start, dur, words_)
        s["rig"] = ents
        segs.append(s)
        cells.setdefault(cid, []).append({"group": group, "label": label, "abs": start + frame, "portrait": portrait})
        start += dur

    for c in chars:
        cid, caps = c["id"], c.get("caps") or {}
        dn = {"bandana": "down"} if c["hasBandana"] else {}
        free = dict(place="free", pos="center")
        for n in caps.get("heads", []):
            add(cid, "Head angles", n, [entry(cid, pose=dict(dn, head=n), zoom=2.0, **free)], True)
        for n in caps.get("eyes", []):
            add(cid, "Eye states", n, [entry(cid, pose=dict(dn, eyes=n), zoom=2.6, **free)], True)
        for n in caps.get("mouths", []):
            add(cid, "Mouth shapes", n, [entry(cid, pose=dict(dn, mouth=n), zoom=2.6, **free)], True)
        for n in caps.get("hands", []):
            add(cid, "Hand poses", n, [entry(cid, pose=dict(dn, handL=n, handR=n, armL=38, armR=-38), **free)], True)
        for n in caps.get("legs", []):
            add(cid, "Leg poses", n, [entry(cid, pose=dict(dn, legs=n), **free)], True)
        for n, p in (("board in hand", {"board": "hand"}), ("board ride", {"board": "ride", "legs": "idle"})):
            add(cid, "Leg poses", n, [entry(cid, pose=dict(dn, **p), **free)], True)
        for a in cperf.ACTIONS:
            add(cid, "Preset actions (frame 12)", a, [entry(cid, cues=[{"action": a, "at": 0}], **free)], True, frame=12)
        # placement as a film draws it: a speaker with captions on, in 16:9 and in 9:16
        wframe = words[2]["startFrame"] + 2
        dur = words[-1]["endFrame"] + int(FPS * 1.2)
        add(cid, "Placement (speaker, captions on)", "16:9, right", [entry(cid, pos="right", speaker=True)], False, dur, wframe, words)
        add(cid, "Placement (speaker, captions on)", "9:16, right", [entry(cid, pos="right", speaker=True)], True, dur, wframe, words)
        add(cid, "Placement (speaker, captions on)", "9:16, centre, large", [entry(cid, pos="center", size="l", speaker=True)], True, dur, wframe, words)
        # D2: the sentence strip: one frame per word start and one in the pause after, lip sync from the letters (wordMethod "preview")
        if (c.get("speech") or "mouth") == "mouth":
            for i, w in enumerate(words):
                add(cid, "Lip sync (letters of each word)", w["word"], [entry(cid, pos="center", speaker=True, zoom=2.2, place="free")], True, dur, w["startFrame"] + 3, words)
            add(cid, "Lip sync (letters of each word)", "(pause: closed)", [entry(cid, pos="center", speaker=True, zoom=2.2, place="free")], True, dur, words[-1]["endFrame"] + 6, words)
        elif c.get("speech") == "bob":
            for i in (1, 2, 3):
                add(cid, "Head bob (mouth covered)", words[i]["word"], [entry(cid, pos="center", speaker=True, zoom=1.0, place="free")], True, dur, words[i]["startFrame"] + 1, words)
        # D2: a held angry expression across a blink moment, and a one-off mouth override
        if "angry" in caps.get("eyes", []):
            iv = 70 + (cperf_hash("sheet_%03d:%s" % (len(segs), cid)) % 21)
            add(cid, "Face cues", "held angry at a blink moment", [entry(cid, pos="center", zoom=2.6, place="free", face=[{"at": 0, "eyes": "angry"}])], True, iv + 80, iv - 1, None)
        if "oh_round" in caps.get("mouths", []):
            add(cid, "Face cues", "mouth override oh (hold 6)", [entry(cid, pos="center", zoom=2.6, place="free", speaker=True, face=[{"at": 5, "mouth": "oh_round", "hold": 6}])], True, 30, 7, None)
        others = [o for o in chars if o["id"] != cid]
        if others:
            o = others[0]
            add(cid, "Placement (speaker, captions on)", "with %s, 16:9 (only %s talks)" % (o["name"], c["name"]),
                [entry(cid, pos="left", speaker=True), entry(o["id"], pos="right")], False, dur, wframe, words)
    return segs, cells, start


def main(argv=None):
    ap = argparse.ArgumentParser(description="contact sheet of the rig characters")
    ap.add_argument("--only", default="", help="one character id")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    chars = ck.list_characters(root)
    if a.only:
        chars = [c for c in chars if c["id"] == a.only]
    if not chars:
        print("[ERROR] No rig characters are imported yet. In the Characters tab, press 'Import kit (zip)' and choose the zip the rig HTML exported.")
        return 2
    cfg = cp.read_json(os.path.join(root, "config.json"), {}) or {}
    base = ck.studio_base(root)
    rdir = os.path.join(base, "remotion")
    if not os.path.isfile(os.path.join(rdir, "package.json")) or not shutil.which("node"):
        print("[ERROR] Remotion or Node.js is not set up. Run SETUP.bat, then try again.")
        return 2
    if not os.path.isdir(os.path.join(rdir, "node_modules", "remotion")):
        print("[ERROR] Remotion is not installed yet. Run SETUP.bat again, or 'npm install' inside %s" % rdir)
        return 2

    words = cp.sample_words()
    style = cp.film_style(root, cfg)
    style["captions"]["enabled"] = True
    W, H = 1920, 1080
    portrait = cp.portrait_block(cfg, W, H)
    segs, cells, total_frames = plan(chars, words)
    code_hash = cp.sha(*[cp.file_bytes(os.path.join(rdir, "src", p.replace("/", os.sep))) for p in CODE])
    key = cp.sha({"v": VERSION, "chars": [(c["id"], c.get("caps"), (c.get("kit") or {}).get("imported"), c.get("speech")) for c in chars],
                  "code": code_hash, "style": style, "portrait": portrait})
    out_dir = os.path.join(root, OUT_DIR)
    idx_path = os.path.join(out_dir, "index.json")
    old = cp.read_json(idx_path, {}) or {}
    if not a.force and not a.only and old.get("hash") == key and all(
            os.path.isfile(os.path.join(out_dir, c["file"])) for ch in old.get("characters", {}).values() for g in ch["groups"] for c in g["cells"]):
        print("[OK] The sheet for these characters is already drawn. Nothing to do.")
        print("@@PROGRESS 1 1 cached", flush=True)
        return 0

    public = os.path.join(root, cp.PUBLIC_DIR)
    os.makedirs(public, exist_ok=True)
    if not cp.make_assets(public, total_frames / FPS):
        print("[ERROR] ffmpeg could not make the stand-in picture. Is ffmpeg installed (SETUP.bat)?")
        return 2
    for c in chars:
        ck.stage_character(root, public, c["id"])
    tl = {"schema": 4, "module": "character_sheet", "fps": FPS, "width": W, "height": H, "totalFrames": total_frames, "theme": {},
          "style": style, "finish": None, "portrait": portrait, "music": None, "sfx": [], "segments": segs,
          "rigCharacters": {"defs": {c["id"]: ck.timeline_def(c) for c in chars}}, "generated": ""}
    os.makedirs(out_dir, exist_ok=True)
    for f in os.listdir(out_dir):
        if f.endswith(".png") and (not a.only or f.startswith(a.only + "_")):
            os.remove(os.path.join(out_dir, f))
    tpath, mpath, rpath = (os.path.join(root, n) for n in ("_charsheet_timeline.json", "_charsheet_manifest.json", "_charsheet_report.json"))
    json.dump(tl, open(tpath, "w"))
    jobs = []
    for c in chars:
        for ptr in (True, False):
            fr = [x["abs"] for x in cells[c["id"]] if x["portrait"] == ptr]
            if fr:
                jobs.append({"key": "%s_%s" % (c["id"], "v" if ptr else "h"), "portrait": ptr, "frames": fr})
    n = sum(len(j["frames"]) for j in jobs)
    rc_ = cfg.get("remotion") if isinstance(cfg.get("remotion"), dict) else {}
    json.dump({"out": rpath, "outDir": out_dir, "timeline": tpath, "publicDir": public, "browserExecutable": rc_.get("browser_executable") or None,
               "timeoutMs": 60000, "scale": STILL_SCALE, "jobs": jobs}, open(mpath, "w"))
    print("Drawing %d picture(s) for %d character(s) (the first run downloads a headless browser)..." % (n, len(chars)), flush=True)
    t0 = time.time()
    code, tail = cp.run_stills(rdir, mpath)
    rep = cp.read_json(rpath, {}) or {}
    for tmp in (tpath, mpath, rpath):
        try:
            os.remove(tmp)
        except OSError:
            pass
    if code != 0 or not rep.get("ok"):
        print("[ERROR] the pictures could not be drawn: %s" % (rep.get("error") or tail or "unknown error"))
        return 1
    result = {"version": VERSION, "hash": key, "made": time.strftime("%Y-%m-%d %H:%M:%S"), "fps": FPS, "characters": old.get("characters", {}) if a.only else {}}
    failed = 0
    for c in chars:
        groups, byname = [], {}
        done = {}
        for ptr in (True, False):
            rows = rep.get("jobs", {}).get("%s_%s" % (c["id"], "v" if ptr else "h"), [])
            frames = [x for x in cells[c["id"]] if x["portrait"] == ptr]
            for cell, r in zip(frames, rows):
                done[id(cell)] = r
        for cell in cells[c["id"]]:
            r = done.get(id(cell))
            if not (r and r.get("file") and os.path.isfile(r["file"])):
                failed += 1
                print("[!] %s / %s / %s could not be drawn: %s" % (c["name"], cell["group"], cell["label"], (r or {}).get("error") or "no result"))
                continue
            g = byname.get(cell["group"])
            if g is None:
                g = byname[cell["group"]] = {"title": cell["group"], "cells": []}
                groups.append(g)
            g["cells"].append({"label": cell["label"], "file": os.path.basename(r["file"]), "portrait": cell["portrait"]})
        result["characters"][c["id"]] = {"name": c["name"], "groups": groups,
                                         "speech": c.get("speech"), "note": "Sample sentence: \"%s\" (mouth shapes built from the letters of each word; with estimated word timings a plain open / shut rhythm is used instead)." % cp.SAMPLE}
    json.dump(result, open(idx_path, "w"), indent=1)
    if failed:
        print("[!] %d picture(s) could not be drawn." % failed)
    print("[OK] Character sheet drawn in %.0f s: %d picture(s) in %s/" % (time.time() - t0, n - failed, OUT_DIR))
    return 0


if __name__ == "__main__":
    sys.exit(main())
