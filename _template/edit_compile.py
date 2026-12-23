#!/usr/bin/env python3
"""F1: edit.json -> timeline.json (gameplan section 36.1), the simplest case: cuts on the picture track V1, the ORIGINAL voice.

Each V1 item becomes one segment of the ordinary timeline, so Remotion, the live preview and the exports read it as they read any
film. The picture clip is cut from the source (`-ss in`, speed, fitted to the film size, exactly the item's frames); the voice is the
source's own audio cut the same way (a silent track when the source has none); the caption words are the source's words that fall
inside the item, moved to the item's own time. Originals are never touched; every clip is cached by what it depends on.

F3 (section 36.12): the other tracks are built too. `edit_tracks` cuts each V1 item into PIECES wherever b-roll (V2), a scene or caption
look (G1) or a character (C1) starts or stops; each piece is an ordinary segment (its picture from V2 when b-roll is on, its voice
always from V1). Music (A2) becomes one bed file, sound-effect items (A3) become cues keyed by piece id, characters become a
performance dict; the engine's own modules (`scenes.resolve`, `sfx.apply`, `character_perf.attach`) place them. Not built: the
replacement voice (A1, F4). `recap.py` only has a thin `step_edit` that calls `step_edit` here. Switch: config.json `edit.enabled`.
"""
import json
import os
import re

import edit_schema as S
import edit_sources as ES
import edit_voice as V
import edit_tracks as T

CLIPS = os.path.join(S.EDIT_DIR, "clips")
AUDIO = os.path.join(S.EDIT_DIR, "audio")
CACHE_VERSION = "f1v1"
CACHE_VERSION_F3 = "f3v1"


def settings(cfg):
    e = cfg.get("edit") if isinstance(cfg.get("edit"), dict) else {}
    fit = e.get("fit") if e.get("fit") in S.FIT_MODES else "blur-fill"
    try:
        img = max(0.5, float(e.get("image_seconds", S.IMAGE_DEFAULT_SECONDS)))
    except (TypeError, ValueError):
        img = S.IMAGE_DEFAULT_SECONDS
    return {"enabled": bool(e.get("enabled", False)), "fit": fit, "image_seconds": img, "timeline": bool(e.get("timeline", False)),
            "timeline_edit": bool(e.get("timeline_edit", True))}


def atempo_chain(speed):
    """ffmpeg's atempo takes 0.5 to 2 per filter; chain them for other speeds."""
    parts, s = [], float(speed)
    while s > 2.0 + 1e-9:
        parts.append("atempo=2.0")
        s /= 2.0
    while s < 0.5 - 1e-9:
        parts.append("atempo=0.5")
        s /= 0.5
    parts.append("atempo=%.5f" % s)
    return ",".join(parts)


def fit_filter(rc, info, W, H, mode, src="[0:v]", dst="[f]"):
    """Any picture -> W x H. fit = whole picture with black bars, blur-fill = blurred copy behind it, fill = crop to fill."""
    if mode == "fill" and info["w"] and info["h"] and abs((info["w"] / float(info["h"])) / (W / float(H)) - 1.0) >= 0.02:
        return "%sscale=%d:%d:force_original_aspect_ratio=increase,crop=%d:%d%s" % (src, W, H, W, H, dst)
    return rc.fit_graph(info["w"], info["h"], W, H, "blur" if mode == "blur-fill" else "pad", src, dst)


def _video_clip(rc, src_path, info, it, frames, fps, W, H, mode, out):
    total = frames / float(fps)
    speed = float(it.get("speed") or 1.0)
    need = total * speed                                           # seconds of source the item consumes
    start = float(it.get("in", 0))
    avail = max(0.05, (info["dur"] or need + start) - start)
    use = min(need, avail)
    g = "[0:v]setpts=PTS/%.5f[s];" % speed if abs(speed - 1.0) > 1e-6 else "[0:v]null[s];"
    g += fit_filter(rc, info, W, H, mode, "[s]", "[f]")
    g += ";[f]fps=%s,setsar=1,tpad=stop_mode=clone:stop_duration=%.3f[v]" % (fps, total + 1)
    rc.ffrun(["ffmpeg", "-y", "-loglevel", "error", "-ss", "%.3f" % start, "-t", "%.3f" % use, "-i", src_path,
              "-filter_complex", g, "-map", "[v]", "-frames:v", str(frames)] + rc.X264 + [out], out)


def _audio_clip(rc, src_path, has_audio, it, frames, fps, out, kind):
    total = frames / float(fps)
    sr = str(rc.SAMPLE_RATE)
    base = ["-c:a", "pcm_s16le", "-ar", sr, "-ac", "2"]
    if has_audio and kind != "image":
        speed = float(it.get("speed") or 1.0)
        vol = float(it.get("vol", 1.0))
        af = []
        if abs(speed - 1.0) > 1e-6:
            af.append(atempo_chain(speed))
        if abs(vol - 1.0) > 1e-6:
            af.append("volume=%.3f" % vol)
        af.append("apad=whole_dur=%.6f" % total)
        rc.ffrun(["ffmpeg", "-y", "-loglevel", "error", "-ss", "%.3f" % float(it.get("in", 0)), "-t", "%.3f" % (total * speed + 0.1),
                  "-i", src_path, "-vn", "-af", ",".join(af), "-t", "%.6f" % total] + base + [out], out)
    else:
        rc.ffrun(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=%s:cl=stereo" % sr,
                  "-t", "%.6f" % total] + base + [out], out)


def words_for(words, it, speed, total):
    """The source words that fall inside the item (by their middle), moved to item time: [{"w","s","e"}] in seconds."""
    a, b = float(it.get("in", 0)), float(it.get("out", 0))
    out = []
    for w in words:
        mid = (w["s"] + w["e"]) / 2.0
        if a <= mid < b:
            s = max(0.0, (w["s"] - a) / speed)
            e = min(total, max(s + 0.02, (w["e"] - a) / speed))
            out.append({"w": w["w"], "s": round(s, 3), "e": round(e, 3)})
    return out


def _pieces_default(edit, fps):
    """No other tracks: one piece per V1 item (exactly what F1 built)."""
    out = []
    for r in S.rows(edit, fps):
        it = r["item"]
        out.append({"id": it["id"], "start_frame": r["start_frame"], "frames": r["frames"], "row": r, "first_of_row": True,
                    "v1_in": float(it.get("in", 0)) if (r["src"] or {}).get("kind") != "image" else None,
                    "pic": None, "scene": None, "look": (edit.get("captions") or {}).get("look") or None, "chars": []})
    return out


def _picture(rc, edit, root, cache, pc, fps, W, H, cfgs, clips_dir):
    """The picture clip of one piece (from V2 when b-roll is on it, else from its V1 item). -> (clip path, tag)."""
    row = pc["row"]
    it, src = row["item"], row["src"]
    pid, frames = pc["id"], pc["frames"]
    clip = os.path.join(clips_dir, pid + ".mp4")
    if pc["pic"] is not None:
        it, src = pc["pic"]["item"], S.source_by_id(edit, pc["pic"]["item"]["src"])
        off = pc["pic"]["off"]
        sp = float(it.get("speed") or 1.0)
        v_in = float(it.get("in", 0)) + off * sp if src["kind"] != "image" else None
    else:
        sp = float(it.get("speed") or 1.0)
        v_in = pc["v1_in"]
    full = os.path.join(root, *src["file"].split("/"))
    mode = it.get("fit") or cfgs["fit"]
    sig = rc.file_sig(full)
    if src["kind"] == "image":
        key = "%s|img|%s|%d|%s|%dx%d|%s" % (CACHE_VERSION, sig, frames, fps, W, H, mode)
        if not cache.fresh(pid, key, clip):
            rc.render_image_clip({"file": full}, frames, W, H, fps, clip)
            cache.set(pid, key)
            return clip, "rendered"
        return clip, "cached  "
    info = rc.probe_media(full)
    if not info["dur"]:
        info["dur"] = float(src.get("dur") or 0)
    key = "%s|vid|%s|%.3f|%d|%.4f|%s|%dx%d|%s" % (CACHE_VERSION, sig, float(v_in), frames, sp, fps, W, H, mode)
    if not cache.fresh(pid, key, clip):
        _video_clip(rc, full, info, {"in": v_in, "speed": sp}, frames, fps, W, H, mode, clip)
        cache.set(pid, key)
        return clip, "rendered"
    return clip, "cached  "


def _replaced_audio(rc, root, edit, pc, row, it, src, sig, v_in, sp, frames, fps, wav, audio_dir, cache, pid):
    """F4: the piece's sound from the fitted replacement voice (cut at the piece's offset in its item), and the ORIGINAL sound of the
    same span as <pid>_orig.wav (it goes on its own, switched-off export lane). -> path of the original-sound wav (or None)."""
    slot = V.slot_for(edit, row)
    total = frames / float(fps)
    off = (pc["start_frame"] - row["start_frame"]) / float(fps)
    fit = V.voice_path(root, it["id"], "fit")
    nat = V.voice_path(root, it["id"])
    fkey = "%s|vfit|%s|%.5f|%.5f|%.3f|%s" % (V.FIT_CACHE_VERSION, rc.file_sig(nat), slot["seconds"], slot["tempo"], float(it.get("vol", 1)), rc.SAMPLE_RATE)
    if not cache.fresh("%s#vfit" % it["id"], fkey, fit):
        V.fit_audio(rc, root, it, slot, fit)
        cache.set("%s#vfit" % it["id"], fkey)
    akey = "%s|vaud|%s|%.4f|%d|%s|%s" % (V.FIT_CACHE_VERSION, rc.file_sig(fit), off, frames, fps, rc.SAMPLE_RATE)
    if not cache.fresh(pid + "#a", akey, wav):
        rc.ffrun(["ffmpeg", "-y", "-loglevel", "error", "-ss", "%.4f" % off, "-t", "%.6f" % total, "-i", fit, "-af", "apad=whole_dur=%.6f" % total,
                  "-t", "%.6f" % total, "-c:a", "pcm_s16le", "-ar", str(rc.SAMPLE_RATE), "-ac", "2", wav], wav)
        cache.set(pid + "#a", akey)
    # the original sound: what the source plays under the piece's picture (pic-length, original speed rules), not stretched
    orig = os.path.join(audio_dir, pid + "_orig.wav")
    full = os.path.join(root, *src["file"].split("/"))
    pic_total = total
    okey = "%s|orig|%s|%.3f|%d|%.4f|%s|%s" % (V.FIT_CACHE_VERSION, sig, v_in, frames, sp, fps, rc.SAMPLE_RATE)
    if not cache.fresh(pid + "#o", okey, orig):
        _audio_clip(rc, full, src.get("has_audio"), {"in": v_in, "speed": sp, "vol": 1.0}, frames, fps, orig, src["kind"])
        cache.set(pid + "#o", okey)
    return orig


def build_items(rc, edit, root, fps, W, H, cfgs, log=print, pcs=None, clips_dir=None):
    """edit.json V1 (+ V2 b-roll, in pieces) -> the item dicts timeline.build_timeline reads (the shape recap.build_items returns)."""
    clips_dir, audio_dir = os.path.join(root, clips_dir or CLIPS), os.path.join(root, AUDIO)
    os.makedirs(clips_dir, exist_ok=True)
    os.makedirs(audio_dir, exist_ok=True)
    cache = rc.Cache(os.path.join(clips_dir, "_cache.json"))
    pcs = pcs if pcs is not None else _pieces_default(edit, fps)
    items, words = [], {}
    for pc in pcs:
        row = pc["row"]
        it, src, frames = row["item"], row["src"], pc["frames"]
        pid = pc["id"]
        full = os.path.join(root, *src["file"].split("/"))
        wav = os.path.join(audio_dir, pid + ".wav")
        sig = rc.file_sig(full)
        clip, tag = _picture(rc, edit, root, cache, pc, fps, W, H, cfgs, clips_dir)
        fs = None
        if pc.get("layout") is not None:                         # G1 Freestyle: the screen recording under / around the facecam
            import freestyle as FS
            if pc["pic"] is not None:
                log("[i] %s: b-roll is on this part, so the layout %s is not shown here." % (pid, pc["layout"]["item"]["id"]))
            else:
                sclip, why = FS.build_screen_clip(rc, edit, root, cache, pc, W, H, fps, clips_dir, log)
                if sclip is None:
                    log("[!] %s: layout %s skipped: %s." % (pid, pc["layout"]["item"]["id"], why))
                else:
                    fx = pc["layout"]["item"].get("face_x")
                    fs = {"pc": pc, "clip": os.path.abspath(sclip), "face_x": float(fx) if fx is not None else FS.find_face_x(rc, root, edit, pc, fps, log)}
        sp = float(it.get("speed") or 1.0)
        v_in = pc["v1_in"] if pc["v1_in"] is not None else 0.0
        total = frames / float(fps)
        orig_wav = None
        if S.voice_kind(it) in ("tts", "file") and float(it.get("voice_dur") or 0) > 0:
            orig_wav = _replaced_audio(rc, root, edit, pc, row, it, src, sig, v_in, sp, frames, fps, wav, audio_dir, cache, pid)
        else:
            akey = "%s|aud|%s|%.3f|%d|%.4f|%.3f|%s|%s" % (CACHE_VERSION, sig, v_in, frames, sp, float(it.get("vol", 1)), fps, rc.SAMPLE_RATE)
            if not cache.fresh(pid + "#a", akey, wav):
                _audio_clip(rc, full, src.get("has_audio"), {"in": v_in, "speed": sp, "vol": it.get("vol", 1.0)}, frames, fps, wav, src["kind"])
                cache.set(pid + "#a", akey)
        text = ""
        if orig_wav is not None:
            slot = V.slot_for(edit, row)
            off = (pc["start_frame"] - row["start_frame"]) / float(fps)
            wl = [dict(w, s=round(max(0.0, w["s"] - off), 3), e=round(min(total, w["e"] - off), 3)) for w in V.fitted_words(root, it, slot)
                  if off <= (w["s"] + w["e"]) / 2.0 < off + total]
            if wl:
                words[pid] = {"method": "voice", "words": wl}
                text = " ".join(w["w"] for w in wl)
        elif src["kind"] != "image" and src.get("words"):
            wl = words_for(ES.load_words(root, src["id"]), {"in": v_in, "out": v_in + total * sp}, sp, total)
            if wl:
                words[pid] = {"method": "whisper", "words": wl}
                text = " ".join(w["w"] for w in wl)
        seg = {"id": pid}
        if not pc["first_of_row"] or (pcs is not None and pc.get("force_cut")):
            seg["transition"] = "cut"
        if pc.get("look"):
            seg["captions"] = pc["look"]
        log("[+] %s %-10s %6.2fs  %s %s%s%s" % (tag, pid, total, src["id"], src["name"],
                                                 "" if src["kind"] == "image" else "  %s-%s" % (S.fmt_t(v_in), S.fmt_t(v_in + total * sp)),
                                                 "  + b-roll %s" % pc["pic"]["item"]["id"] if pc["pic"] else ""))
        kind = "image" if (src["kind"] == "image" and pc["pic"] is None) else "video"
        items.append({"id": pid, "kind": kind, "media": {"file": full}, "video_file": os.path.abspath(clip),
                      "audio_file": os.path.abspath(wav), "frames": frames, "text": text, "caption": "", "rank": None, "chapter": "",
                      "orig_file": os.path.abspath(orig_wav) if orig_wav else None, "gfx_file": None, "seg": seg, "fps": fps, "fs": fs})
    return items, words


def build_music(rc, edit, pl, root, total_frames, fps, log=print):
    """A2 items -> one music bed wav of exactly the film's length (or None). Each item is cut, looped, faded and placed; several are mixed."""
    ms = [p for p in pl.items if p["kind"] == "music"]
    if not ms:
        return None
    audio_dir = os.path.join(root, AUDIO)
    os.makedirs(audio_dir, exist_ok=True)
    total = total_frames / float(fps)
    sr = str(rc.SAMPLE_RATE)
    parts = []
    for p in ms:
        it = p["item"]
        src = S.source_by_id(edit, it["src"])
        full = os.path.join(root, *src["file"].split("/"))
        start = p["start"] / float(fps)
        length = p["frames"] / float(fps)
        v_in = float(it.get("in", 0))
        vol = float(it.get("vol", 1.0))
        fi, fo = float(it.get("fade_in", 0)), float(it.get("fade_out", 0))
        loop = bool(it.get("loop"))
        out = os.path.join(audio_dir, "music_%s.wav" % it["id"])
        key = "%s|music|%s|%.3f|%.3f|%.3f|%.3f|%.3f|%.3f|%s|%.3f|%s" % (CACHE_VERSION_F3, rc.file_sig(full), v_in, start, length, vol, fi, fo, loop, total, rc.SAMPLE_RATE)
        cache = rc.Cache(os.path.join(audio_dir, "_music_cache.json"))
        if not cache.fresh(it["id"], key, out):
            af = []
            if loop:
                af.append("aloop=loop=-1:size=2147483647")
            af.append("atrim=duration=%.4f" % length)
            af.append("asetpts=PTS-STARTPTS")
            if fi > 0:
                af.append("afade=t=in:st=0:d=%.3f" % min(fi, length))
            if fo > 0:
                af.append("afade=t=out:st=%.3f:d=%.3f" % (max(0.0, length - fo), min(fo, length)))
            if abs(vol - 1.0) > 1e-6:
                af.append("volume=%.3f" % vol)
            ms_ = int(round(start * 1000))
            if ms_ > 0:
                af.append("adelay=%d|%d" % (ms_, ms_))
            af.append("apad=whole_dur=%.4f" % total)
            rc.ffrun(["ffmpeg", "-y", "-loglevel", "error", "-ss", "%.3f" % v_in, "-i", full, "-vn", "-af", ",".join(af),
                      "-t", "%.4f" % total, "-ar", sr, "-ac", "2", "-c:a", "pcm_s16le", out], out)
            cache.set(it["id"], key)
        parts.append(out)
    if len(parts) == 1:
        return parts[0]
    bed = os.path.join(audio_dir, "music_bed.wav")
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    for q in parts:
        cmd += ["-i", q]
    cmd += ["-filter_complex", "amix=inputs=%d:normalize=0:duration=longest" % len(parts), "-t", "%.4f" % total, "-ar", sr, "-ac", "2", "-c:a", "pcm_s16le", bed]
    rc.ffrun(cmd, bed)
    return bed


def sfx_cues_for(pl, pcs, fps):
    """A3 items -> {"version": 1, "segments": {piece id: [cue]}} in the shape sfx_cues.place_all reads."""
    segs = {}
    for p in pl.items:
        if p["kind"] != "sfx":
            continue
        it = p["item"]
        pc = T.film_to_piece(pcs, p["start"])
        if pc is None:
            continue
        cue = {"id": it["sound"], "at": round((p["start"] - pc["start_frame"]) / float(fps), 3), "vol": float(it.get("vol", 1.0))}
        if it.get("mute"):
            cue["muted"] = True
        segs.setdefault(pc["id"], []).append(cue)
    return {"version": 1, "segments": segs}


def performance_for(pl, pcs, fps):
    """C1 items -> {piece id: [entry]} in the shape character_perf.attach reads (cue frames are inside the piece)."""
    perf = {}
    for p in pl.items:
        if p["kind"] != "character":
            continue
        it = p["item"]
        for pc in pcs:
            a, b = pc["start_frame"], pc["start_frame"] + pc["frames"]
            if not (p["start"] < b and p["end"] > a):
                continue
            cues = []
            for c in it.get("cues") or []:
                f = p["start"] + int(round(float(c.get("at", 0)) * fps))
                if a <= f < b:
                    cues.append({"action": c["action"], "at": f - a})
            ent = {"id": it["character"], "size": it.get("size") or "m", "speaker": bool(it.get("speaker")), "cues": cues}
            if it.get("pos"):
                ent["pos"] = it["pos"]
            perf.setdefault(pc["id"], []).append(ent)
    return perf


def scene_requests(pcs):
    """{piece id: {"motion": {...}}} for the pieces that carry a scene (what segments.json would say)."""
    out = {}
    for pc in pcs:
        sc = pc["scene"]
        if sc is None:
            continue
        m = {"brief": sc.get("brief") or ""}
        if sc.get("composition"):
            m["composition"] = sc["composition"]
        if sc.get("data"):
            m["data"] = sc["data"]
        out[pc["id"]] = {"motion": m}
    return out


def prepare(rc, edit=None, log=print, portrait=False):
    """Everything the film and the exports need from the edit: validated edit, placed items, pieces, clip items, words, music bed,
    cue / performance / scene data. Dies (plain message) on problems."""
    root = rc.ROOT
    cfgs = settings(rc.CFG)
    edit = edit or S.load(root, rc.FPS)
    if not cfgs["enabled"]:
        rc.die("The Edit module is switched off. Open the Edit tab and switch it on (config.json edit.enabled) before building a film "
               "from an edit, because this writes timeline.json.")
    skipped_tracks = sorted({i["track"] for i in edit["items"] if i["track"] not in S.COMPILED_TRACKS})
    if skipped_tracks:
        log("[i] Track(s) %s are not built into the film yet (A1 is the replacement voice, a later Edit job)." % ", ".join(skipped_tracks))
    probs = S.validate(edit, root)
    if probs:
        log("[!] The edit has problems:")
        for p in probs[:25]:
            log("    - " + p)
        rc.die("Fix the problems above (Edit tab), then build again.")
    vp = V.problems(root, edit)
    if vp:
        log("[!] The replacement voices are not ready:")
        for p in vp:
            log("    - " + p)
        rc.die("Make the voices first (see above), then build again.")
    if not S.rows(edit):
        rc.die("The edit has nothing on the picture track yet. Add a source and put it in the edit (Edit tab).")
    fps = int(edit.get("fps") or rc.FPS)
    if portrait:
        import timeline
        ps = timeline.portrait_settings(rc.CFG)
        W, H = ps["width"], ps["height"]
        cdir = CLIPS + "_9x16"
    else:
        W, H = rc.WIDTH, rc.HEIGHT
        cdir = CLIPS
    pl = T.place(edit, root, fps)
    pcs = T.pieces(edit, pl, fps)
    for n in pl.notes:
        log("[i] " + n)
    log("Building %d item(s) in %d piece(s) at %dx%d %dfps from edit/edit.json (revision %s)..." % (len(S.rows(edit)), len(pcs), W, H, fps, edit.get("rev", 0)))
    items, words = build_items(rc, edit, root, fps, W, H, cfgs, log, pcs, clips_dir=cdir)
    total = sum(i["frames"] for i in items)
    music = build_music(rc, edit, pl, root, total, fps, log)
    return {"edit": edit, "fps": fps, "W": W, "H": H, "portrait": bool(portrait), "pl": pl, "pcs": pcs, "items": items, "words": words, "music": music,
            "cues": sfx_cues_for(pl, pcs, fps), "perf": performance_for(pl, pcs, fps), "scenes": scene_requests(pcs), "notes": list(pl.notes)}


def _use_edit_scenes(rc, has_scenes, log):
    """The Scenes tab / scene packs list the segments of one source (segments.json or the edit); point them at the edit's scenes."""
    path = os.path.join(rc.ROOT, "config.json")
    try:
        with open(path, encoding="utf-8-sig") as f:
            cfg = json.load(f)
        want = "edit" if has_scenes else None
        cur = cfg.get("scenes_source")
        if has_scenes and cur != "edit":
            cfg["scenes_source"] = "edit"
        elif not has_scenes and cur == "edit":
            cfg["scenes_source"] = "youtube"
        else:
            return
        with open(path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
        log("[i] Scenes tab: now works on the edit's scenes." if has_scenes else "[i] Scenes tab: back to the script's segments (the edit has no scenes).")
    except (OSError, ValueError):
        pass


def _attach_freestyle(rc, tl, items, fps, log=print):
    """G1: stage the screen clips into remotion_public/screen/ and give each layout segment its `freestyle` object."""
    import freestyle as FS
    import timeline
    pub = os.path.join(rc.ROOT, timeline.PUBLIC_DIR)
    by = {s["id"]: s for s in tl["segments"]}
    n = 0
    for it in items:
        fs = it.get("fs")
        seg = by.get(it["id"])
        if not fs or seg is None:
            continue
        rel = timeline._stage(fs["clip"], "screen/%s.mp4" % it["id"], pub)
        seg["freestyle"] = FS.seg_spec(fs["pc"], rel, fs["face_x"], fps)
        n += 1
    if n:
        log("[+] Freestyle: %d part(s) of the film use a screen layout." % n)


def compile_edit(rc, edit=None, log=print, prepared=None, portrait=False):
    """Builds timeline.json (or timeline_9x16.json when portrait=True) from edit/edit.json. -> the timeline dict."""
    import timeline
    import scenes
    import finish
    import sfx
    import character_perf
    root = rc.ROOT
    P = prepared or prepare(rc, edit, log, portrait=portrait)
    portrait = bool(P.get("portrait", portrait))
    edit, fps, W, H, pcs, items = P["edit"], P["fps"], P["W"], P["H"], P["pcs"], P["items"]
    style = timeline.style_from_cfg(rc)
    # Only redirect to timeline_9x16.json when not already redirected by preview_build.py
    use_9x16_paths = portrait and timeline.TIMELINE_FILE == "timeline.json"
    with timeline.portrait_paths(rc, use_9x16_paths):
        tl = timeline.build_timeline(rc, items, P["music"], fps, W, H, P["words"], style)
        tl["source"] = {"platform": "edit", "part": ("edit 9:16 rev %s" if portrait else "edit rev %s") % edit.get("rev", 0)}
        _attach_freestyle(rc, tl, items, fps, log)
        tl["edit"] = {"rev": edit.get("rev", 0), "items": [r["item"]["id"] for r in S.rows(edit)], "pieces": [p["id"] for p in pcs], "portrait": portrait}
        segs_by_id = {i["id"]: P["scenes"].get(i["id"], {}) for i in items}
        text_of = {i["id"]: i["text"] for i in items}
        seg_list = [{"id": pid, "narration": text_of.get(pid, ""), "motion": v["motion"]} for pid, v in P["scenes"].items()]
        with open(os.path.join(root, "edit", "scene_segments.json"), "w", encoding="utf-8") as f:
            json.dump(seg_list, f, indent=2)
        _use_edit_scenes(rc, bool(P["scenes"]), log)
        try:
            scenes.resolve(rc, tl, segs_by_id, "check", assets={})
        except Exception as e:                                   # never block the film
            log("[!] Scenes were skipped: %s" % e)
        try:
            tl["sfx"] = []
            sfx.apply(rc.ROOT, rc.studio_base(), tl, segs_by_id, rc.CFG, sfx.load_theme_json(rc.ROOT), cues_data=P["cues"])
        except Exception as e:
            tl["sfx"] = []
            log("[i] Sound effects were skipped: %s" % e)
        if P["perf"]:
            try:
                for m in character_perf.attach(rc.ROOT, os.path.join(rc.ROOT, timeline.PUBLIC_DIR), rc.CFG, tl, perf=P["perf"]):
                    log("[!] " + m)
                if not (tl.get("rigCharacters") or {}).get("defs"):
                    log("[i] The edit has character items, but no character is drawn (switch rig characters on in Settings and import one in the Characters tab).")
            except Exception as e:
                log("[i] Characters were skipped: %s" % e)
        tl["finish"], msgs = finish.prepare(rc.ROOT, os.path.join(rc.ROOT, timeline.PUBLIC_DIR), sfx.load_theme_json(rc.ROOT))
        for m in msgs:
            log("[!] " + m)
        timeline.write_timeline(tl)
        problems = timeline.validate_timeline(rc, tl)
        secs = tl["totalFrames"] / float(tl["fps"])
        log("\n[+] %s: %d segments, %d frames (%.1fs at %dfps, %dx%d)" % (timeline.TIMELINE_FILE, len(tl["segments"]), tl["totalFrames"], secs, tl["fps"], W, H))
        if problems:
            log("[!] The timeline has problems (paste this to Claude):")
            for p in problems[:25]:
                log("    - " + p)
            rc.die("Fix the problems above, then build again.")
        log("[+] Timeline check passed: every file exists and every clip matches its frame count.")
    return tl


def step_edit(rc, args):
    portrait = bool(getattr(args, "portrait", False))
    compile_edit(rc, portrait=portrait)
    print("Next: 'Render with Remotion' (or the live preview).")
