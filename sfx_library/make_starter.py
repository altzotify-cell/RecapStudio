"""Recap Studio starter SFX pack: synthesised, so every sound is CC0 (released by the project, no credit needed).

Pure standard library (no numpy). Run from the main folder to (re)build the pack:

    python sfx_library/make_starter.py

It writes sfx_library/starter/*.wav and sfx_library/index.json. Needs ffmpeg (the same loudness
normalisation as every imported sound goes through it). The shipped zip already contains the result,
so you never have to run this unless you want to change or add a sound: edit SOUNDS at the bottom.

These are functional, synthetic sounds (whooshes, hits, risers, UI ticks, glitches ...), not recordings.
For realistic sounds (a real door slam, a real crowd) use the Freesound provider (keys.env FREESOUND_API_KEY).
"""

import math
import os
import random
import sys
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "_template"))

SR = 48000
TAU = 2 * math.pi


# --------------------------------------------------------------------
# tiny DSP kit (lists of floats, mono)
# --------------------------------------------------------------------
def N(sec):
    return max(1, int(SR * sec))


def noise(rng, n):
    return [rng.uniform(-1.0, 1.0) for _ in range(n)]


def lp(x, fc):
    a = 1.0 - math.exp(-TAU * fc / SR)
    y, out = 0.0, []
    for v in x:
        y += a * (v - y)
        out.append(y)
    return out


def hp(x, fc):
    l = lp(x, fc)
    return [a - b for a, b in zip(x, l)]


def bp(x, lo, hi):
    return hp(lp(lp(x, hi), hi), lo)


def lp_var(x, fcs):
    """low-pass whose cut-off changes per sample (fcs: list, same length)."""
    y, out = 0.0, []
    for v, fc in zip(x, fcs):
        a = 1.0 - math.exp(-TAU * fc / SR)
        y += a * (v - y)
        out.append(y)
    return out


def ramp(n, a, b, curve=1.0):
    if n <= 1:
        return [b] * n
    return [a + (b - a) * (i / (n - 1)) ** curve for i in range(n)]


def logramp(n, a, b):
    la, lb = math.log(a), math.log(b)
    if n <= 1:
        return [b] * n
    return [math.exp(la + (lb - la) * i / (n - 1)) for i in range(n)]


def env_exp(n, tau):
    return [math.exp(-i / SR / tau) for i in range(n)]


def env_ar(n, attack, release_tau):
    out = []
    a = max(1, int(SR * attack))
    for i in range(n):
        up = min(1.0, i / a)
        out.append(up * math.exp(-max(0, i - a) / SR / release_tau))
    return out


def env_swell(n, peak_at=0.85):
    """slow build, short drop: riser envelope."""
    p = int(n * peak_at)
    return [(i / p) ** 1.6 if i < p else max(0.0, 1 - (i - p) / max(1, n - p)) for i in range(n)]


def hann(n):
    return [0.5 - 0.5 * math.cos(TAU * i / max(1, n - 1)) for i in range(n)]


def mul(a, b):
    return [x * y for x, y in zip(a, b)]


def scale(a, g):
    return [x * g for x in a]


def add(*xs):
    n = max(len(x) for x in xs)
    out = [0.0] * n
    for x in xs:
        for i, v in enumerate(x):
            out[i] += v
    return out


def at(base, x, t, gain=1.0):
    """mix x into base starting t seconds in (extends base if needed)."""
    s = int(SR * t)
    need = s + len(x)
    if need > len(base):
        base.extend([0.0] * (need - len(base)))
    for i, v in enumerate(x):
        base[s + i] += v * gain
    return base


def osc(freqs, shape="sine", detune=0.0):
    """freqs: float or per-sample list."""
    ph, out = 0.0, []
    n = len(freqs) if isinstance(freqs, list) else None
    return _osc(freqs, n, shape)


def _osc(freqs, n, shape):
    ph, out = 0.0, []
    for i in range(n):
        f = freqs[i]
        ph += TAU * f / SR
        if shape == "sine":
            out.append(math.sin(ph))
        elif shape == "saw":
            out.append(2.0 * ((ph / TAU) % 1.0) - 1.0)
        elif shape == "square":
            out.append(1.0 if (ph / TAU) % 1.0 < 0.5 else -1.0)
        elif shape == "tri":
            p = (ph / TAU) % 1.0
            out.append(4 * abs(p - 0.5) - 1.0)
    return out


def tone(f, sec, shape="sine"):
    n = N(sec)
    return _osc([f] * n, n, shape)


def sweep(f0, f1, sec, shape="sine", log=True):
    n = N(sec)
    fr = logramp(n, f0, f1) if log else ramp(n, f0, f1)
    return _osc(fr, n, shape)


def fade(x, fin=0.004, fout=0.01):
    n = len(x)
    a, b = int(SR * fin), int(SR * fout)
    out = list(x)
    for i in range(min(a, n)):
        out[i] *= i / a
    for i in range(min(b, n)):
        out[n - 1 - i] *= i / b
    return out


def bitcrush(x, bits, hold):
    levels = 2 ** bits
    out, cur = [], 0.0
    for i, v in enumerate(x):
        if i % hold == 0:
            cur = round(v * levels) / levels
        out.append(cur)
    return out


def softclip(x, drive=1.5):
    return [math.tanh(v * drive) for v in x]


def reverse(x):
    return list(reversed(x))


# --------------------------------------------------------------------
# sounds: each returns a list of floats (peak scaling happens later)
# --------------------------------------------------------------------
def s_whoosh(rng, sec, lo=300, hi=5000, fast=False, soft=False):
    n = N(sec)
    x = noise(rng, n)
    fc = logramp(n // 2, lo, hi) + logramp(n - n // 2, hi, lo * 0.8)
    y = lp_var(lp_var(x, fc), fc)
    y = hp(y, 120 if not soft else 200)
    e = hann(n)
    e = [v ** (0.7 if fast else 1.2) for v in e]
    return mul(y, e)


def s_whoosh_rev(rng, sec):
    return reverse(s_whoosh(rng, sec, 250, 6000))


def s_swish(rng, sec):
    n = N(sec)
    x = bp(noise(rng, n), 1500, 7000)
    return mul(x, hann(n))


def s_impact(rng, sec, f0=70, f1=32, crack=0.5, tail=0.35, noise_lp=1800):
    n = N(sec)
    body = mul(sweep(f0, f1, sec), env_exp(n, sec * tail))
    nz = mul(lp(noise(rng, n), noise_lp), env_exp(n, 0.07))
    click = mul(noise(rng, n), env_exp(n, 0.006))
    return add(scale(body, 1.0), scale(nz, 0.55), scale(click, crack))


def s_boom(rng, sec):
    n = N(sec)
    body = mul(sweep(60, 24, sec), env_exp(n, sec * 0.3))
    rumble = mul(lp(noise(rng, n), 220), env_exp(n, sec * 0.35))
    burst = mul(lp(noise(rng, n), 3000), env_exp(n, 0.12))
    return add(body, scale(rumble, 1.4), scale(burst, 0.6))


def s_explosion(rng, sec):
    n = N(sec)
    fc = logramp(n, 4000, 150)
    nz = lp_var(lp_var(noise(rng, n), fc), fc)
    body = mul(sweep(70, 25, sec), env_exp(n, sec * 0.3))
    return add(mul(nz, env_ar(n, 0.004, sec * 0.28)), scale(body, 0.9))


def s_stamp(rng):
    base = s_impact(rng, 0.45, 95, 50, crack=0.8, tail=0.22, noise_lp=2500)
    return base


def s_thud(rng, f=85, sec=0.35):
    n = N(sec)
    return mul(sweep(f * 1.4, f * 0.6, sec), env_exp(n, sec * 0.22))


def s_punch(rng):
    n = N(0.25)
    nz = mul(lp(noise(rng, n), 900), env_exp(n, 0.05))
    return add(nz, s_thud(rng, 110, 0.25))


def s_door_slam(rng):
    base = s_impact(rng, 0.8, 120, 55, crack=0.25, tail=0.25, noise_lp=900)
    rattle = mul(bp(noise(rng, N(0.5)), 600, 2200), env_exp(N(0.5), 0.12))
    return at(base, rattle, 0.05, 0.25)


def s_knock(rng, count=3):
    out = []
    for i in range(count):
        n = N(0.12)
        k = mul(sweep(210, 120, 0.12), env_exp(n, 0.03))
        k = add(k, scale(mul(lp(noise(rng, n), 1800), env_exp(n, 0.012)), 0.5))
        at(out, k, i * 0.2 + rng.uniform(-0.01, 0.01))
    return out


def s_gunshot(rng):
    n = N(1.2)
    crack = mul(noise(rng, n), env_exp(n, 0.012))
    boom = mul(lp(noise(rng, n), 700), env_exp(n, 0.16))
    thump = mul(sweep(140, 45, 1.2), env_exp(n, 0.1))
    tailn = mul(lp(noise(rng, n), 1200), env_exp(n, 0.45))
    return add(crack, scale(boom, 0.9), scale(thump, 0.8), scale(tailn, 0.25))


def s_glass(rng):
    out = []
    burst = mul(hp(noise(rng, N(0.25)), 2500), env_exp(N(0.25), 0.05))
    at(out, burst, 0)
    for i in range(14):
        f = rng.uniform(2800, 7500)
        t = rng.uniform(0.03, 0.9)
        n = N(0.12)
        ping = mul(tone(f, 0.12), env_exp(n, 0.03))
        at(out, ping, t, rng.uniform(0.15, 0.4))
    return out


def s_clang(rng, base=420, sec=1.2):
    n = N(sec)
    out = [0.0] * n
    for k, g in ((1.0, 1.0), (2.76, 0.7), (5.4, 0.55), (8.93, 0.35), (11.3, 0.2)):
        p = mul(tone(base * k, sec), env_exp(n, sec * 0.28 / (1 + 0.4 * k)))
        out = add(out, scale(p, g))
    click = mul(noise(rng, n), env_exp(n, 0.004))
    return add(out, scale(click, 0.5))


def s_blade(rng):
    sw = s_whoosh(rng, 0.35, 1500, 8000, fast=True)
    ring = mul(tone(2400, 0.7), env_exp(N(0.7), 0.18))
    return at(sw, ring, 0.18, 0.25)


def s_riser(rng, sec, lo=250, hi=7000, tonal=False):
    n = N(sec)
    fc = logramp(n, lo, hi)
    nz = lp_var(lp_var(noise(rng, n), fc), fc)
    sw = sweep(lo * 0.5, hi * 0.25, sec, "saw" if tonal else "sine")
    mix = add(nz, scale(sw, 0.25 if not tonal else 0.7))
    return mul(mix, env_swell(n, 0.93))


def s_rev_cymbal(rng, sec):
    n = N(sec)
    x = hp(noise(rng, n), 3000)
    return reverse(mul(x, env_exp(n, sec * 0.45)))


def s_drone(rng, sec):
    n = N(sec)
    out = [0.0] * n
    for f in (55, 55.4, 82.4, 110.7, 116):
        out = add(out, scale(lp(tone(f, sec, "saw"), 420), 0.35))
    trem = [0.75 + 0.25 * math.sin(TAU * 0.35 * i / SR) for i in range(n)]
    return mul(mul(out, trem), hann(n))


def s_tick(rng):
    n = N(0.06)
    return mul(add(tone(1900, 0.06), scale(noise(rng, n), 0.4)), env_exp(n, 0.006))


def s_click(rng):
    n = N(0.04)
    return mul(hp(noise(rng, n), 1200), env_exp(n, 0.004))


def s_pop(rng):
    n = N(0.14)
    return mul(sweep(900, 260, 0.14), env_exp(n, 0.035))


def s_blip(rng):
    n = N(0.16)
    return mul(tone(1046, 0.16), env_ar(n, 0.003, 0.045))


def s_bell(rng, f=1320, sec=1.6):
    n = N(sec)
    out = [0.0] * n
    for k, g, d in ((1, 1.0, 0.5), (2.0, 0.5, 0.3), (3.01, 0.3, 0.2), (4.2, 0.18, 0.12)):
        out = add(out, scale(mul(tone(f * k, sec), env_exp(n, sec * d)), g))
    return out


def s_chime(rng):
    out = []
    for i, f in enumerate((784, 988, 1318)):
        at(out, s_bell(rng, f, 1.1), i * 0.14, 0.7)
    return out


def s_notify(rng):
    out = []
    at(out, s_bell(rng, 1175, 0.4), 0.0, 0.8)
    at(out, s_bell(rng, 1568, 0.5), 0.13, 0.8)
    return out


def s_success(rng):
    out = []
    for i, f in enumerate((523, 659, 784, 1046)):
        n = N(0.3)
        at(out, mul(add(tone(f, 0.3), scale(tone(f * 2, 0.3), 0.3)), env_ar(n, 0.005, 0.12)), i * 0.09)
    return out


def s_fail(rng):
    out = []
    for i, f in enumerate((392, 349, 311, 233)):
        n = N(0.28)
        at(out, mul(lp(tone(f, 0.28, "saw"), 1400), env_ar(n, 0.01, 0.12)), i * 0.16)
    return out


def s_buzzer(rng, sec=1.0):
    n = N(sec)
    x = add(tone(120, sec, "square"), scale(tone(180, sec, "square"), 0.6))
    return mul(lp(x, 2500), [min(1, i / 600) * min(1, (n - i) / 2400) for i in range(n)])


def s_typing(rng):
    out = []
    t = 0.0
    for _ in range(11):
        n = N(0.05)
        k = mul(bp(noise(rng, n), 800, 4500), env_exp(n, 0.008))
        at(out, k, t, rng.uniform(0.6, 1.0))
        t += rng.uniform(0.06, 0.13)
    return out


def s_coin(rng):
    out = []
    at(out, mul(tone(1568, 0.5), env_ar(N(0.5), 0.002, 0.07)), 0.0)
    at(out, mul(tone(2093, 0.5), env_ar(N(0.5), 0.002, 0.18)), 0.09)
    return out


def s_sparkle(rng):
    out = []
    for _ in range(22):
        f = rng.uniform(2200, 7000)
        n = N(0.25)
        at(out, mul(tone(f, 0.25), env_exp(n, 0.045)), rng.uniform(0, 0.9), rng.uniform(0.1, 0.35))
    return out


def s_glitch(rng, sec, crush=4):
    n = N(sec)
    out = []
    t = 0.0
    while t < sec:
        seg = rng.uniform(0.02, 0.07)
        k = N(seg)
        kind = rng.random()
        if kind < 0.4:
            part = noise(rng, k)
        elif kind < 0.8:
            part = tone(rng.choice((300, 800, 1500, 3200)), seg, "square")
        else:
            part = [0.0] * k
        at(out, part, t)
        t += seg
    out = bitcrush(out[:n], crush, 6)
    return mul(out, [1.0 if (i // N(0.03)) % 3 != 2 else 0.2 for i in range(len(out))])


def s_static(rng, sec=0.5):
    n = N(sec)
    return mul(hp(noise(rng, n), 600), [min(1, i / 400) * min(1, (n - i) / 2400) for i in range(n)])


def s_laser(rng):
    n = N(0.5)
    return mul(sweep(3200, 240, 0.5, "saw"), env_exp(n, 0.2))


def s_power(rng, down=True):
    n = N(1.1)
    f = logramp(n, 900, 50) if down else logramp(n, 50, 900)
    x = lp(_osc(f, n, "saw"), 1800)
    return mul(x, env_exp(n, 0.5) if down else env_swell(n, 0.9))


def s_shutter(rng):
    out = []
    for t, g in ((0.0, 1.0), (0.07, 0.8)):
        n = N(0.04)
        at(out, mul(bp(noise(rng, n), 1500, 6000), env_exp(n, 0.008)), t, g)
    at(out, mul(lp(noise(rng, N(0.1)), 600), env_exp(N(0.1), 0.02)), 0.0, 0.4)
    return out


def s_flash(rng):
    n = N(0.5)
    burst = mul(hp(noise(rng, n), 2500), env_exp(n, 0.05))
    zap = mul(sweep(6000, 900, 0.5), env_exp(n, 0.12))
    return add(burst, scale(zap, 0.5))


def s_heartbeat(rng):
    out = []
    for t in (0.0, 0.26, 0.9, 1.16):
        beat = s_thud(rng, 62, 0.28)
        at(out, beat, t, 1.0 if t in (0.0, 0.9) else 0.7)
    return out


def s_scratch(rng):
    n = N(0.8)
    f = [1.0 + 0.8 * math.sin(TAU * 7 * i / SR) for i in range(n)]
    fc = [900 + 2200 * v for v in f]
    x = lp_var(noise(rng, n), fc)
    return mul(x, [min(1, i / 300) * (1 - i / n) ** 0.6 for i in range(n)])


def s_clock(rng):
    out = []
    for t in (0.0, 0.5):
        n = N(0.05)
        at(out, mul(add(tone(1500 if t == 0 else 1250, 0.05), scale(noise(rng, n), 0.3)), env_exp(n, 0.007)), t)
    return out


def s_crowd(rng, sec=4.0):
    n = N(sec)
    x = noise(rng, n)
    voice = add(bp(x, 300, 900), scale(bp(noise(rng, n), 1000, 2800), 0.6))
    mod = [0.6 + 0.4 * math.sin(TAU * 0.7 * i / SR + math.sin(TAU * 0.13 * i / SR) * 2) for i in range(n)]
    return mul(mul(voice, mod), hann(n))


def s_phone(rng):
    out = []
    for t in (0.0, 0.5, 1.2, 1.7):
        n = N(0.36)
        two = add(tone(440, 0.36), tone(480, 0.36))
        at(out, mul(two, [min(1, i / 400) * min(1, (n - i) / 400) for i in range(n)]), t, 0.6)
    return out


def s_alarm(rng):
    out = []
    for i in range(6):
        f = 880 if i % 2 == 0 else 660
        n = N(0.22)
        at(out, mul(lp(tone(f, 0.22, "square"), 3000), [min(1, i / 200) * min(1, (n - i) / 200) for i in range(n)]), i * 0.24, 0.5)
    return out


def s_footsteps(rng):
    out = []
    for i in range(5):
        at(out, s_thud(rng, rng.uniform(95, 120), 0.18), i * 0.3 + rng.uniform(-0.02, 0.02), 0.8)
        at(out, mul(lp(noise(rng, N(0.08)), 900), env_exp(N(0.08), 0.02)), i * 0.3, 0.3)
    return out


def s_wind(rng, sec=3.0):
    n = N(sec)
    fc = [350 + 250 * math.sin(TAU * 0.4 * i / SR) + 150 * math.sin(TAU * 0.9 * i / SR) for i in range(n)]
    return mul(lp_var(lp_var(noise(rng, n), fc), fc), hann(n))


def s_bell_toll(rng):
    out = []
    at(out, s_bell(rng, 330, 3.0), 0.0)
    at(out, scale(s_bell(rng, 330, 2.6), 0.8), 1.2)
    return out


def s_stinger_dark(rng):
    n = N(2.0)
    out = [0.0] * n
    for f in (110, 116.5, 164.8, 233):
        out = add(out, scale(lp(tone(f, 2.0, "saw"), 1200), 0.4))
    return mul(out, env_ar(n, 0.01, 0.55))


def s_stinger_bright(rng):
    n = N(1.5)
    out = [0.0] * n
    for f in (523, 659, 784, 1046):
        out = add(out, scale(lp(tone(f, 1.5, "saw"), 3500), 0.3))
    return mul(out, env_ar(n, 0.008, 0.4))


def s_sub_drop(rng):
    n = N(1.8)
    return mul(sweep(130, 28, 1.8), env_ar(n, 0.005, 0.7))


def s_cymbal(rng):
    n = N(2.5)
    return mul(hp(noise(rng, n), 4000), env_ar(n, 0.002, 0.6))


def s_page(rng):
    n = N(0.4)
    return mul(bp(noise(rng, n), 900, 5000), [math.sin(math.pi * i / n) ** 2 for i in range(n)])


def s_bubble(rng):
    n = N(0.2)
    f = logramp(n, 300, 1100)
    return mul(_osc(f, n, "sine"), env_ar(n, 0.005, 0.06))


# --------------------------------------------------------------------
# catalogue: id, name, category, tags, builder
# tags are what scripted cues like "door slam" are matched against: be generous with synonyms
# --------------------------------------------------------------------
def R(seed):
    return random.Random(seed)


SOUNDS = [
    # whooshes / transitions
    ("whoosh_short", "Whoosh, short", "whoosh", "whoosh swoosh swipe transition pass air fast cut",
     lambda: s_whoosh(R(1), 0.45)),
    ("whoosh_medium", "Whoosh, medium", "whoosh", "whoosh swoosh transition pass air whip pan slide",
     lambda: s_whoosh(R(2), 0.8)),
    ("whoosh_long", "Whoosh, long", "whoosh", "whoosh swoosh transition long air sweep pass",
     lambda: s_whoosh(R(3), 1.3, 250, 4500)),
    ("whoosh_fast", "Whoosh, fast zoom", "whoosh", "whoosh zoom fast punch snap quick swoosh whip",
     lambda: s_whoosh(R(4), 0.3, 500, 7000, fast=True)),
    ("whoosh_soft", "Whoosh, soft", "whoosh", "whoosh soft gentle fade air breath transition",
     lambda: s_whoosh(R(5), 0.7, 200, 2500, soft=True)),
    ("swish_light", "Swish, light", "whoosh", "swish light slide ui swipe lower third small tiny",
     lambda: s_swish(R(6), 0.25)),
    ("whoosh_reverse", "Whoosh, reverse", "whoosh", "whoosh reverse backwards suck in transition",
     lambda: s_whoosh_rev(R(7), 0.9)),
    ("blade_swish", "Blade swish", "whoosh", "sword blade slash swish cut knife swing",
     lambda: s_blade(R(8))),
    # impacts
    ("impact_low", "Impact, low boom", "impact", "impact hit boom thud cinematic title low deep trailer",
     lambda: s_impact(R(10), 1.2)),
    ("impact_deep", "Impact, deep", "impact", "impact hit boom deep long cinematic heavy sub",
     lambda: s_impact(R(11), 2.0, 60, 28, tail=0.4)),
    ("impact_hard", "Impact, hard", "impact", "impact hit punch slam bang strike hard crack",
     lambda: s_impact(R(12), 0.9, 90, 45, crack=1.0, tail=0.25, noise_lp=3500)),
    ("impact_soft", "Impact, soft", "impact", "impact hit soft thump chapter title gentle",
     lambda: s_impact(R(13), 0.7, 75, 40, crack=0.15, tail=0.3, noise_lp=900)),
    ("boom_trailer", "Boom, trailer", "impact", "boom trailer cinematic huge big explosion hit epic",
     lambda: s_boom(R(14), 2.5)),
    ("stamp", "Stamp", "impact", "stamp rank press thump seal number",
     lambda: s_stamp(R(15))),
    ("thud", "Thud", "impact", "thud thump low drop fall heavy body",
     lambda: s_thud(R(16))),
    ("punch", "Punch", "impact", "punch hit fist fight smack slap",
     lambda: s_punch(R(17))),
    ("door_slam", "Door slam", "impact", "door slam shut close bang wood",
     lambda: s_door_slam(R(18))),
    ("door_knock", "Door knock", "impact", "knock door knocking tap wood",
     lambda: s_knock(R(19))),
    ("explosion", "Explosion", "impact", "explosion blast bomb boom explode burst fire",
     lambda: s_explosion(R(20), 2.2)),
    ("gunshot", "Gunshot", "impact", "gunshot gun shot shoot pistol bang fire",
     lambda: s_gunshot(R(21))),
    ("glass_break", "Glass break", "impact", "glass break shatter smash crash window",
     lambda: s_glass(R(22))),
    ("metal_clang", "Metal clang", "impact", "clang metal hit anvil sword clash steel",
     lambda: s_clang(R(23))),
    ("sub_drop", "Sub drop", "impact", "sub bass drop 808 low boom fall",
     lambda: s_sub_drop(R(24))),
    ("cymbal_crash", "Cymbal crash", "impact", "cymbal crash hit gong splash",
     lambda: s_cymbal(R(25))),
    # risers / tension
    ("riser_short", "Riser, short", "riser", "riser rise build up tension swell short",
     lambda: s_riser(R(30), 1.5)),
    ("riser_medium", "Riser, medium", "riser", "riser rise build up tension swell chapter",
     lambda: s_riser(R(31), 3.0)),
    ("riser_long", "Riser, long", "riser", "riser rise build up tension swell long suspense",
     lambda: s_riser(R(32), 5.0, 200, 9000)),
    ("riser_tonal", "Riser, tonal", "riser", "riser tonal pitch rise synth build up",
     lambda: s_riser(R(33), 3.0, 200, 3000, tonal=True)),
    ("reverse_cymbal", "Reverse cymbal", "riser", "reverse cymbal swell build up crash lead",
     lambda: s_rev_cymbal(R(34), 2.0)),
    ("drone_dark", "Drone, dark", "ambience", "drone dark tension ominous suspense horror low rumble",
     lambda: s_drone(R(35), 4.0)),
    ("stinger_dark", "Stinger, dark", "stinger", "stinger dark horror reveal sting twist shock dissonant",
     lambda: s_stinger_dark(R(36))),
    ("stinger_bright", "Stinger, bright", "stinger", "stinger bright reveal sting positive win bright",
     lambda: s_stinger_bright(R(37))),
    ("heartbeat", "Heartbeat", "tension", "heartbeat heart pulse beat tension fear thump",
     lambda: s_heartbeat(R(38))),
    # UI
    ("tick", "Tick", "ui", "tick click caption text type badge small",
     lambda: s_tick(R(40))),
    ("click", "Click", "ui", "click tap button ui small",
     lambda: s_click(R(41))),
    ("pop", "Pop", "ui", "pop bubble badge appear ui boop",
     lambda: s_pop(R(42))),
    ("blip", "Blip", "ui", "blip beep ui tone select",
     lambda: s_blip(R(43))),
    ("ping", "Ping", "ui", "ping notification ding bell alert",
     lambda: s_bell(R(44), 1320, 0.9)),
    ("chime", "Chime", "ui", "chime success arpeggio magical bells good",
     lambda: s_chime(R(45))),
    ("notification", "Notification", "ui", "notification message alert text phone sms",
     lambda: s_notify(R(46))),
    ("ding", "Ding", "ui", "ding bell correct right hotel service",
     lambda: s_bell(R(47), 880, 1.4)),
    ("success", "Success", "ui", "success win correct level up victory achievement",
     lambda: s_success(R(48))),
    ("fail", "Fail", "ui", "fail wrong lose error sad trombone down",
     lambda: s_fail(R(49))),
    ("buzzer", "Buzzer", "ui", "buzzer wrong game show error incorrect",
     lambda: s_buzzer(R(50))),
    ("typing", "Typing", "ui", "typing keyboard type keys computer hacker",
     lambda: s_typing(R(51))),
    ("coin", "Coin", "ui", "coin money cash gold pickup reward",
     lambda: s_coin(R(52))),
    ("sparkle", "Sparkle", "ui", "sparkle shimmer magic twinkle glitter fairy",
     lambda: s_sparkle(R(53))),
    ("page_flip", "Page flip", "foley", "page flip paper turn book newspaper",
     lambda: s_page(R(54))),
    ("bubble", "Bubble", "ui", "bubble water blob bloop",
     lambda: s_bubble(R(55))),
    # glitch / tech
    ("glitch_short", "Glitch, short", "glitch", "glitch digital error stutter data corrupt cut",
     lambda: s_glitch(R(60), 0.3)),
    ("glitch_long", "Glitch, long", "glitch", "glitch digital error stutter data corrupt long hack",
     lambda: s_glitch(R(61), 0.8, 3)),
    ("static_burst", "Static burst", "glitch", "static tv noise interference signal burst radio",
     lambda: s_static(R(62))),
    ("laser", "Laser", "tech", "laser zap sci-fi shoot blaster pew",
     lambda: s_laser(R(63))),
    ("power_down", "Power down", "tech", "power down shutdown off slow dying machine",
     lambda: s_power(R(64), True)),
    ("power_up", "Power up", "tech", "power up start on boot charge machine",
     lambda: s_power(R(65), False)),
    ("camera_shutter", "Camera shutter", "foley", "camera shutter photo snapshot click picture",
     lambda: s_shutter(R(66))),
    ("flash_zap", "Flash", "tech", "flash flashbang bright zap photo burst lightning",
     lambda: s_flash(R(67))),
    # foley / ambience
    ("record_scratch", "Record scratch", "foley", "record scratch rewind stop wait vinyl freeze",
     lambda: s_scratch(R(70))),
    ("clock_tick", "Clock tick", "foley", "clock tick tock time watch countdown",
     lambda: s_clock(R(71))),
    ("crowd_murmur", "Crowd murmur (synthetic)", "ambience", "crowd murmur audience people voices room chatter",
     lambda: s_crowd(R(72))),
    ("phone_ring", "Phone ring", "foley", "phone ring call telephone ringing",
     lambda: s_phone(R(73))),
    ("alarm", "Alarm", "foley", "alarm siren warning alert emergency beep",
     lambda: s_alarm(R(74))),
    ("footsteps", "Footsteps", "foley", "footsteps steps walk walking feet",
     lambda: s_footsteps(R(75))),
    ("wind_gust", "Wind gust", "ambience", "wind gust air storm breeze howl",
     lambda: s_wind(R(76))),
    ("bell_toll", "Bell toll", "ambience", "bell toll church funeral gong death",
     lambda: s_bell_toll(R(77))),
]


def build(out_dir=None, verbose=True):
    import sfx
    base = HERE
    st = os.path.join(base, "starter")
    os.makedirs(st, exist_ok=True)
    tmp_dir = os.path.join(base, "_raw")
    os.makedirs(tmp_dir, exist_ok=True)
    lib = sfx.Library(base)
    lib.entries = []
    for sid, name, cat, tags, fn in SOUNDS:
        x = fn()
        peak = max(abs(v) for v in x) or 1.0
        x = [v / peak * 0.85 for v in x]
        x = fade(x, 0.002, 0.012)
        raw = os.path.join(tmp_dir, sid + ".wav")
        with wave.open(raw, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(b"".join(int(max(-1.0, min(1.0, v)) * 32767).to_bytes(2, "little", signed=True) for v in x))
        entry = lib.import_file(raw, id="st_" + sid, name=name, category=cat, tags=tags.split(),
                                license="cc0", source="starter", author="Recap Studio (synthesised)",
                                url="", dest_dir="starter", max_len=8.0, trim_start=False)
        if verbose:
            print(f"  {entry['id']:<24} {entry['duration']:5.2f}s  peak at {entry['peak_s']:.2f}s  {entry['active_db']:.1f} dB")
    lib.save()
    for f in os.listdir(tmp_dir):
        os.remove(os.path.join(tmp_dir, f))
    os.rmdir(tmp_dir)
    print(f"[+] {len(lib.entries)} sounds in {st}")


if __name__ == "__main__":
    build()
