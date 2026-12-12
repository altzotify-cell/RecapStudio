"""Mix preview player (gameplan R9.7): a short mix of voice-over + music, built on demand, to hear the ducking and the loudness.

stdlib + ffmpeg only. It reads timeline.json (so the voice-over must exist), the ORIGINAL music bed (timeline music.source, never the
bed that was baked at the open level) and the same settings the final render uses (config.json "sfx": music_duck, music_duck_db,
music_open_gain, music_attack, music_release, master_lufs). Settings can be overridden for one preview (unsaved sliders).
Writes preview/mix_preview.wav and preview/mix_preview.json. Never touches timeline.json, remotion_public/ or the film.
E2b: the sound-effect cues (timeline.json "sfx", the very files the render and the exports use) are in this mix too, at their
exact times, when sfx.cues is on; an override `sfx_cues: false` leaves them out for one preview.
"""
import array
import json
import math
import os
import subprocess
import sys

import sfx

RATE = 32000
MAX_SECONDS = 20.0
MIN_SECONDS = 2.0
OUT_DIR = "preview"
OUT_WAV = "mix_preview.wav"
OUT_JSON = "mix_preview.json"


def _read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def envelope_gains(env, total_frames):
    """Per-frame gain from Remotion-style keyframes [[frame, gain], ...] (linear between keys, held outside)."""
    if not env:
        return [1.0] * total_frames
    out = []
    k = 0
    for f in range(total_frames):
        while k + 1 < len(env) and env[k + 1][0] <= f:
            k += 1
        if f <= env[0][0]:
            out.append(float(env[0][1]))
        elif k + 1 >= len(env):
            out.append(float(env[-1][1]))
        else:
            f0, g0 = env[k]
            f1, g1 = env[k + 1]
            out.append(g0 + (g1 - g0) * (f - f0) / float(max(1, f1 - f0)))
    return out


def build_gain_envelope(pub, tl, scfg):
    """-> (env keyframes or None, per-frame gains, open_gain applied to the bed). Same arithmetic as sfx.apply_music."""
    fps, total = tl["fps"], tl["totalFrames"]
    if not scfg["music_duck"] or scfg["music_open_gain"] <= 1.0001:
        return None, [1.0] * total, 1.0
    act = sfx.voice_activity(pub, tl)
    env = sfx.duck_envelope(act, fps, scfg["music_open_gain"], scfg["music_attack"], scfg["music_release"])
    return env, envelope_gains(env, total), scfg["music_open_gain"]


def _place(dst, pcm, start_sample):
    """Add `pcm` (array 'h') into `dst` (list of float) starting at start_sample (clipped to dst)."""
    n = len(dst)
    for i, v in enumerate(pcm):
        j = start_sample + i
        if 0 <= j < n:
            dst[j] += v
        elif j >= n:
            break


def build(root, cfg, start=0.0, length=15.0, overrides=None, log=print):
    """Builds the preview. Returns a dict (ok, file, start, seconds, lufs_before, lufs_after, target, duck_db, music_min, music_max ...)
    or {"error": plain message}."""
    root = os.path.abspath(root)
    tl = _read_json(os.path.join(root, "timeline.json"))
    if not tl or not tl.get("segments"):
        return {"error": "There is no timeline.json yet. Generate the voice-over and run 'Build timeline.json' first."}
    pub = os.path.join(root, sfx.PUBLIC_DIR)
    fps, total = tl["fps"], tl["totalFrames"]
    film_s = total / float(fps)
    if film_s <= 0:
        return {"error": "The film has no length."}
    sc_cfg = dict(cfg or {})
    sfx_cfg = dict(sc_cfg.get("sfx") or {})
    for k, v in (overrides or {}).items():
        if k in ("music_duck", "music_duck_db", "music_open_gain", "music_attack", "music_release", "master_lufs"):
            sfx_cfg[k] = v
    sc_cfg["sfx"] = sfx_cfg
    scfg = sfx.settings(sc_cfg, sfx.load_theme_json(root))

    try:
        length = float(length)
        start = float(start)
    except (TypeError, ValueError):
        length, start = 15.0, 0.0
    length = max(MIN_SECONDS, min(MAX_SECONDS, length, film_s))
    start = max(0.0, min(start, max(0.0, film_s - length)))
    n_samples = int(round(length * RATE))
    s0 = int(round(start * RATE))

    # --- voice: each segment's audio sits at its start frame ---
    voice = [0.0] * n_samples
    voiced = False
    for seg in tl["segments"]:
        seg_start_s = seg["startFrame"] / float(fps)
        seg_end_s = (seg["startFrame"] + seg["durationFrames"]) / float(fps)
        if seg_end_s <= start or seg_start_s >= start + length:
            continue
        p = os.path.join(pub, *str(seg["audio"]).split("/"))
        if not os.path.isfile(p):
            continue
        try:
            pcm = sfx.decode_pcm(p, RATE)
        except RuntimeError as e:
            return {"error": str(e)}
        _place(voice, pcm, int(round(seg_start_s * RATE)) - s0)
        voiced = True
    if not voiced:
        return {"error": "No voice-over audio in that range. Generate the voice-over first (or pick another start time)."}

    # --- music: the ORIGINAL bed (the staged one is baked at the open level) ---
    music = [0.0] * n_samples
    m = tl.get("music")
    has_music = False
    gmin = gmax = None
    duck_db = None
    if m:
        src = os.path.join(root, *str(m.get("source") or "").replace("\\", "/").split("/")) if m.get("source") else None
        if not (src and os.path.isfile(src)):
            src = os.path.join(pub, *str(m["file"]).split("/"))
        if os.path.isfile(src):
            try:
                bed = sfx.decode_pcm(src, RATE)
            except RuntimeError as e:
                return {"error": str(e)}
            env, gains, open_gain = build_gain_envelope(pub, tl, scfg)
            duck_db = 20 * math.log10(open_gain) if open_gain > 1.0 else 0.0
            nb = len(bed)
            if nb:
                for i in range(n_samples):
                    t = s0 + i
                    f = min(total - 1, int(t * fps // RATE))
                    g = gains[f] * open_gain
                    music[i] = bed[t % nb] * g          # a bed shorter than the film loops (as the final bed does)
                has_music = True
                fr0, fr1 = int(start * fps), min(total, int((start + length) * fps) + 1)
                seg_g = gains[fr0:fr1] or [1.0]
                gmin, gmax = min(seg_g) * open_gain, max(seg_g) * open_gain
    # --- sound-effect cues: the staged, already levelled files at their start frames (same as the render) ---
    fx = [0.0] * n_samples
    n_fx = 0
    if scfg.get("enabled", True) and (overrides or {}).get("sfx_cues", True) is not False:
        for c in tl.get("sfx") or []:
            c_start = c["startFrame"] / float(fps)
            c_end = (c["startFrame"] + c["durationFrames"]) / float(fps)
            if c_end <= start or c_start >= start + length:
                continue
            p = os.path.join(pub, *str(c.get("file") or "").split("/"))
            if not os.path.isfile(p):
                continue
            try:
                pcm = sfx.decode_pcm(p, RATE)
            except RuntimeError as e:
                return {"error": str(e)}
            vol = float(c.get("volume", 1.0) or 0.0)
            _place(fx, [v * vol for v in pcm], int(round(c_start * RATE)) - s0)
            n_fx += 1
    lim = 0.97 * 32767
    mix = array.array("h")
    for i in range(n_samples):
        v = voice[i] + music[i] + fx[i]
        mix.append(int(max(-lim, min(lim, v))))
    if sys.byteorder == "big":
        mix.byteswap()

    out_dir = os.path.join(root, OUT_DIR)
    os.makedirs(out_dir, exist_ok=True)
    raw = os.path.join(out_dir, "mix_raw.wav")
    final = os.path.join(out_dir, OUT_WAV)
    import wave
    with wave.open(raw, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(mix.tobytes())
    result = {"ok": True, "file": OUT_DIR + "/" + OUT_WAV, "start": round(start, 2), "seconds": round(length, 2),
              "film_seconds": round(film_s, 2), "has_music": has_music, "sfx_count": n_fx, "duck": bool(has_music and scfg["music_duck"]),
              "duck_db": None if duck_db is None else round(duck_db, 2), "attack": scfg["music_attack"], "release": scfg["music_release"],
              "target": scfg["master_lufs"], "music_min": None if gmin is None else round(gmin, 3),
              "music_max": None if gmax is None else round(gmax, 3), "lufs_before": None, "lufs_after": None}
    before = sfx.measure_lufs(raw)
    if before:
        result["lufs_before"] = round(before["input_i"], 1)
    if scfg["master_lufs"] is not None and before:
        t = scfg["master_lufs"]
        flt = (f"loudnorm=I={t:g}:TP=-1.5:LRA=11:measured_I={before['input_i']}:measured_TP={before['input_tp']}:"
               f"measured_LRA={before['input_lra']}:measured_thresh={before['input_thresh']}:offset={before['target_offset']}:linear=true")
        try:
            sfx._ff([sfx._ffmpeg(), "-y", "-v", "error", "-nostdin", "-i", raw, "-af", flt, "-ar", str(RATE), "-c:a", "pcm_s16le", final])
        except RuntimeError as e:
            log(f"[!] loudness step of the preview failed ({e}); the preview is not levelled.")
            os.replace(raw, final)
        else:
            os.remove(raw)
    else:
        os.replace(raw, final)
    after = sfx.measure_lufs(final)
    if after:
        result["lufs_after"] = round(after["input_i"], 1)
    try:
        with open(os.path.join(out_dir, OUT_JSON), "w", encoding="utf-8") as f:
            json.dump(result, f, indent=2)
    except OSError:
        pass
    return result


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Build a short voice + music mix preview.")
    ap.add_argument("root")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--length", type=float, default=15.0)
    a = ap.parse_args()
    cfg = _read_json(os.path.join(a.root, "config.json"), {})
    print(json.dumps(build(a.root, cfg, a.start, a.length), indent=2))
