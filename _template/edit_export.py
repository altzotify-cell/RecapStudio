#!/usr/bin/env python3
"""F3: Premiere XML (and VideoPad project) of an EDIT (gameplan section 36.12).

Builds the film from edit/edit.json exactly like "Build film from edit" (cached clips are reused), then hands the SAME pieces to the
recap exporters: V1 = every piece as a real clip (b-roll already in the right pieces), A1 = the original voice per piece, the music
bed, the sound-effect clips. Behind every V1 clip Premiere also gets the untouched ORIGINAL source (disabled), so you can re-cut by
hand. Scenes / characters / caption looks are Remotion things: they are in the rendered film, not in the XML. Stdlib only.
"""
import os
import re

import edit_compile as EC


def _prep(rc):
    P = EC.prepare(rc)
    EC.compile_edit(rc, P["edit"], prepared=P)          # also refreshes timeline.json and the sound plan, so the export matches the film
    return P


def disable_original_lane(xml_path):
    """F4: items with a replacement voice carry their ORIGINAL sound as `<id>_orig.wav` clips (lane A2). Switch those clips off in the
    Premiere XML, so the new voice is what plays and the original is one click (Enable) away. -> number of clips switched off."""
    try:
        with open(xml_path, encoding="utf-8") as f:
            txt = f.read()
    except OSError:
        return 0
    n = [0]

    def one(m):
        c = m.group(0)
        if "_orig.wav" in c and "<enabled>TRUE</enabled>" in c:
            n[0] += 1
            return c.replace("<enabled>TRUE</enabled>", "<enabled>FALSE</enabled>", 1)
        return c
    new = re.sub(r"<clipitem .*?</clipitem>", one, txt, flags=re.S)
    if n[0]:
        with open(xml_path, "w", encoding="utf-8") as f:
            f.write(new)
    return n[0]


def step_edit_premiere(rc, args):
    P = _prep(rc)
    items = P["items"]
    total = sum(i["frames"] for i in items)
    sfxbed = rc.sfx_bed_for(total)
    n, markers = rc.write_premiere_xml(items, P["music"], sfxbed)
    print("\nDone. '%s' written: %d clip(s), %s." % (rc.XML_OUT, len(items), rc.fmt_mmss(n / float(rc.FPS))))
    off = disable_original_lane(rc.XML_OUT)
    if off:
        print("%d original-voice clip(s) on lane A2 are switched off (right-click > Enable to hear them); A1 plays the replacement voice." % off)
    print("In Premiere: File > Import > pick the XML. Double-click the sequence in the Project panel.\n" + rc.track_help(items, sfxbed))
    print("Keep edit/ (clips, audio, sources) where it is. Scenes, characters and caption looks are not in the XML: they are in the Remotion render.")
    rc.reveal(".")


def step_edit_videopad(rc, args):
    P = _prep(rc)
    items = P["items"]
    simple = bool(getattr(args, "simple", False))
    total = sum(i["frames"] for i in items)
    sfxbed = None if simple else rc.sfx_bed_for(total)
    total_ms, problems = rc.write_videopad_project(items, None if simple else P["music"], simple, sfxbed=sfxbed)
    print("\nDone. '%s' written: %d clip(s), %s%s." % (rc.VPJ_OUT, len(items), rc.fmt_mmss(total_ms / 1000.0), " (simple: picture + voice only)" if simple else ""))
    if problems:
        print("[!] The project failed its own consistency check - please send this to whoever maintains the tool:")
        for p in problems[:12]:
            print("    -", p)
    print("In VideoPad: File > Open Project > pick the .vpj. VideoPad will say 'The provided file may be damaged' - that is expected, click Try Load.\n"
          + ("Tracks: V1 picture | A1 voice." if simple else rc.track_help(items, sfxbed)))
    if any(i.get("orig_file") for i in items) and not simple:
        print("Replaced voices: A1 is the new voice, A2 'original sound' is the original voice - mute the A2 lane in VideoPad.")
    print("Keep edit/ where it is (the project stores paths, not media). Scenes, characters and caption looks are in the Remotion render only.")
    rc.reveal(".")
