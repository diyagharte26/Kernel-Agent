"""Original soundtracks for the KernelAgent films, synthesized from scratch (no samples, no third-party music).

    uv run --no-project --with numpy --with scipy python audio/make_audio.py [motion|film] ...

Writes public/audio/kernelagent-<name>-music.wav (48 kHz stereo); audio/make_voice.py then adds the narration and
writes the final kernelagent-<name>.wav. Each track is a music bed (pad, bass, plucked arpeggio,
light drums) plus sound design placed on the picture: a whoosh on every transition, key ticks under typed
headlines, clicks, a chime on the checkmark. Cue times are frames of the 30 fps edit; if scene lengths change in
src/motion/timeline.ts or src/Film.tsx, update the cue lists below.
"""
import os
import sys
import wave

import numpy as np
from scipy import signal

SR = 48000
FPS = 30
TAU = 2 * np.pi
HERE = os.path.dirname(os.path.abspath(__file__))


def mtof(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def sos(kind, freq, order=2):
    return signal.butter(order, freq, kind, fs=SR, output="sos")


def filt(x, kind, freq, order=2):
    return signal.sosfilt(sos(kind, freq, order), x, axis=0)


def pan(mono, p):
    """Equal-power pan, p from -1 (left) to 1 (right)."""
    a = (p + 1) * np.pi / 4
    return np.stack([mono * np.cos(a), mono * np.sin(a)], axis=1)


class Mix:
    """Stereo buses: pad, bass and arp (the music, ducked a little by the kick), drums, sfx, and a shared reverb send."""

    def __init__(self, seconds):
        self.n = int(seconds * SR)
        self.bus = {k: np.zeros((self.n + 4 * SR, 2)) for k in ("pad", "bass", "arp", "drums", "sfx", "wet")}
        self.kicks = []

    def add(self, buf, t, gain=1.0, p=0.0, bus="sfx", send=0.0):
        st = pan(buf, p) if buf.ndim == 1 else buf
        i = int(round(t * SR))
        if i < 0:
            st, i = st[-i:], 0
        n = min(len(st), len(self.bus[bus]) - i)
        if n <= 0:
            return
        self.bus[bus][i:i + n] += st[:n] * gain
        if send:
            self.bus["wet"][i:i + n] += st[:n] * gain * send


# ---------------------------------------------------------------- instruments

def pad(notes, seconds, bright, rng):
    """Three slightly detuned saw-like voices per note, low-passed, slow attack and a long release."""
    n = int((seconds + 1.0) * SR)
    t = np.arange(n) / SR
    out = np.zeros((n, 2))
    for m in notes:
        f = mtof(m)
        for cents, p in ((-7, -0.75), (0, 0.0), (7, 0.75)):
            ff = f * 2 ** (cents / 1200)
            v = np.zeros(n)
            for k in range(1, 13):
                if ff * k > bright * 2.2:
                    break
                v += np.sin(TAU * ff * k * t + rng.uniform(0, TAU)) / k
            out += pan(v, p)
    out = filt(out, "low", bright)
    env = np.ones(n)
    a = int(0.45 * SR)
    env[:a] = np.sin(np.linspace(0, np.pi / 2, a)) ** 2
    r0 = int(seconds * SR)
    env[r0:] = np.cos(np.linspace(0, np.pi / 2, n - r0)) ** 2
    lfo = 1 + 0.08 * np.sin(TAU * 0.23 * t + rng.uniform(0, TAU))
    return out * (env * lfo)[:, None] / (len(notes) * 3)


def bass(m, seconds):
    n = int(seconds * SR)
    t = np.arange(n) / SR
    f = mtof(m)
    s = np.sin(TAU * f * t) + 0.5 * np.sin(TAU * 2 * f * t) + 0.2 * np.sin(TAU * 3 * f * t)
    env = np.minimum(t / 0.008, 1) * np.exp(-t / (seconds * 1.4))
    env[-int(0.02 * SR):] *= np.linspace(1, 0, int(0.02 * SR))
    return s * env


def pluck(m, bright=1.0):
    n = int(0.7 * SR)
    t = np.arange(n) / SR
    f = mtof(m)
    s = np.sin(TAU * f * t) + 0.45 * bright * np.sin(TAU * 2 * f * t) * np.exp(-t / 0.06) + 0.18 * bright * np.sin(TAU * 3 * f * t) * np.exp(-t / 0.03)
    return s * (1 - np.exp(-t / 0.002)) * np.exp(-t / 0.14)


def kick():
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = 46 + 95 * np.exp(-t / 0.032)
    s = np.sin(TAU * np.cumsum(f) / SR) * np.exp(-t / 0.17)
    s[:int(0.004 * SR)] += 0.25 * np.linspace(1, 0, int(0.004 * SR))
    return s


def hat(rng, open_=False):
    n = int((0.22 if open_ else 0.07) * SR)
    t = np.arange(n) / SR
    return filt(rng.standard_normal(n), "high", 7500, 4) * np.exp(-t / (0.06 if open_ else 0.018))


def clap(rng):
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    env = sum(np.where(t >= d, np.exp(-(t - d) / 0.004), 0) for d in (0, 0.011, 0.022)) + np.where(t >= 0.022, np.exp(-(t - 0.022) / 0.075), 0)
    return filt(rng.standard_normal(n), "bandpass", [900, 3600]) * env


def sweep(rng, seconds, rising=True, lo=350, hi=7000, shape=1.0):
    """Noise whose band moves across the spectrum: the whoosh under a transition (or a riser when long)."""
    n = int(seconds * SR)
    t = np.linspace(0, 1, n)
    noise = rng.standard_normal(n)
    centres = np.geomspace(lo, hi, 9)
    out = np.zeros(n)
    for i, c in enumerate(centres):
        pos = i / (len(centres) - 1)
        pos = pos if rising else 1 - pos
        out += filt(noise, "bandpass", [c / 1.35, min(c * 1.35, SR / 2 - 100)]) * np.exp(-((t - (0.12 + 0.76 * pos)) / 0.17) ** 2)
    return out * np.sin(np.pi * t ** shape) ** 2


def impact(rng):
    n = int(2.2 * SR)
    t = np.arange(n) / SR
    low = np.sin(TAU * np.cumsum(34 + 40 * np.exp(-t / 0.08)) / SR) * np.exp(-t / 0.55)
    air = filt(rng.standard_normal(n), "low", 2400) * np.exp(-t / 0.28) * 0.35
    return low + air


def tick(rng):
    n = int(0.03 * SR)
    t = np.arange(n) / SR
    f = rng.uniform(1700, 2500)
    return filt(rng.standard_normal(n), "high", 2500) * np.exp(-t / 0.0013) + 0.35 * np.sin(TAU * f * t) * np.exp(-t / 0.0045)


def ui_click(rng):
    n = int(0.16 * SR)
    t = np.arange(n) / SR
    down = np.sin(TAU * 1150 * t) * np.exp(-t / 0.012) + 0.5 * filt(rng.standard_normal(n), "high", 3000) * np.exp(-t / 0.003)
    t2 = np.clip(t - 0.075, 0, None)
    up = np.where(t >= 0.075, 0.55 * np.sin(TAU * 1650 * t2) * np.exp(-t2 / 0.009), 0)
    return down + up


def bell(m, seconds=1.4):
    n = int(seconds * SR)
    t = np.arange(n) / SR
    f = mtof(m)
    s = np.sin(TAU * f * t) + 0.35 * np.sin(TAU * 2 * f * t) * np.exp(-t / 0.25) + 0.12 * np.sin(TAU * 3.01 * f * t) * np.exp(-t / 0.12)
    return s * (1 - np.exp(-t / 0.003)) * np.exp(-t / (seconds / 4))


def blip(m):
    n = int(0.12 * SR)
    t = np.arange(n) / SR
    return np.sin(TAU * mtof(m) * t) * (1 - np.exp(-t / 0.002)) * np.exp(-t / 0.028)


def thud(m):
    n = int(0.28 * SR)
    t = np.arange(n) / SR
    f = mtof(m)
    return (np.sin(TAU * f * t) + 0.3 * np.sin(TAU * 2 * f * t)) * (1 - np.exp(-t / 0.004)) * np.exp(-t / 0.07)


# ---------------------------------------------------------------- music

# Chords as MIDI notes (low to high) with the bass root.
CHORDS = {
    "Dm": ([50, 57, 62, 65, 69], 38),
    "Bb": ([46, 53, 58, 62, 65], 34),
    "F": ([53, 57, 60, 65, 69], 41),
    "C": ([48, 55, 60, 64, 67], 36),
    "Fadd9": ([41, 48, 53, 57, 60, 67, 69], 29),
}
DARK = ["Dm", "Bb", "F", "C"]      # i VI III VII: the problem
BRIGHT = ["F", "C", "Dm", "Bb"]    # I V vi IV: the answer
TURN = ["Bb", "F", "C", "Dm"]

PAD_GAIN = (0.85, 0.7, 0.62, 0.6)   # per level
BASS_GAIN = 0.27
ARP_GAIN = 0.3

BASS_HITS = [0, 1.5, 2, 3.5, 4, 5.5, 6, 7]          # in eighths: a pulsing, lightly syncopated root
ARP = [0, 2, 1, 2, 3, 2, 1, 2]


def score(mix, rng, bar, t0, sections, end_bar, end_seconds):
    """sections: (first_bar, last_bar_exclusive, progression, level) with level
    0 pad only (dark) · 1 pad, bass, arp · 2 adds kick and hats · 3 full kit, brighter."""
    beat = bar / 4
    eighth = beat / 2
    arp_buf = np.zeros_like(mix.bus["arp"])
    k, h, c = kick(), None, None
    cache = {}
    for first, last, prog, level in sections:
        for b in range(first, last):
            t = t0 + b * bar
            name = prog[(b - first) % len(prog)]
            notes, root = CHORDS[name]
            bright = (700, 1500, 1900, 2600)[level]
            key = (name, level)
            if key not in cache:
                cache[key] = pad(notes if level else [n - 12 for n in notes[:3]] + notes[:2], bar, bright, rng)
            mix.add(cache[key], t, gain=PAD_GAIN[level], bus="pad", send=0.35)
            if level >= 1:
                for e in BASS_HITS:
                    mix.add(bass(root, eighth * 1.3), t + e * eighth, gain=BASS_GAIN * (1 if e % 2 == 0 else 0.72), bus="bass")
                upper = notes[2:5] + [notes[2] + 12]
                for i, idx in enumerate(ARP):
                    m = upper[idx] + (12 if level == 3 else 0)
                    g = ARP_GAIN * (1 if i % 2 == 0 else 0.65) * (1.15 if level == 3 else 1)
                    j = int(round((t + i * eighth) * SR))
                    p = pluck(m, 1.0 if level < 3 else 1.4)
                    arp_buf[j:j + len(p)] += pan(p, -0.25 if i % 2 == 0 else 0.25) * g
                if level == 3 and (b - first) % 4 == 0:
                    mix.add(bell(notes[4] + 12, 2.2), t, gain=0.1, p=0.2, bus="arp", send=0.7)
            if level == 0:
                # A slow, soft pulse under the dark passages.
                for q in (0, 2.5):
                    mix.add(k, t + q * beat, gain=0.3, bus="drums")
            if level >= 2:
                for q in ((0, 2) if level == 2 else (0, 1, 2, 3)):
                    mix.add(k, t + q * beat, gain=0.8 if q in (0, 2) else 0.7, bus="drums")
                    mix.kicks.append(t + q * beat)
                for e in range(8):
                    if e % 2 == 1:
                        mix.add(hat(rng), t + e * eighth, gain=0.085, p=0.2, bus="drums")
                    elif level == 3:
                        mix.add(hat(rng), t + e * eighth, gain=0.035, p=-0.2, bus="drums")
                if level == 3:
                    for s16 in (3, 7, 11, 15):
                        mix.add(hat(rng), t + s16 * eighth / 2, gain=0.03, p=0.3, bus="drums")
                for q in ((3,) if level == 2 else (1, 3)):
                    mix.add(clap(rng), t + q * beat, gain=0.2, bus="drums", send=0.3)
    # Dotted-eighth ping-pong echo on the arpeggio.
    d = int(round(eighth * 1.5 * SR))
    wet = np.zeros_like(arp_buf)
    for i, g in enumerate((0.42, 0.2, 0.09), start=1):
        tap = arp_buf[:-i * d] * g
        wet[i * d:] += tap[:, ::-1] if i % 2 else tap
    mix.bus["arp"] += arp_buf + wet
    mix.bus["wet"] += (arp_buf + wet) * 0.3
    # The last chord: one hit, then let it ring out under the end card.
    t = t0 + end_bar * bar
    notes, root = CHORDS["Fadd9"]
    hold = max(1.5, end_seconds - t - 1.2)
    mix.add(pad(notes, hold, 2400, rng), t, gain=PAD_GAIN[3] * 1.5, bus="pad", send=0.45)
    mix.add(bass(root + 12, hold), t, gain=BASS_GAIN, bus="bass")
    mix.add(k, t, gain=0.85, bus="drums")
    mix.kicks.append(t)
    mix.add(impact(rng), t, gain=0.45, bus="sfx", send=0.4)
    for i, m in enumerate((65, 69, 72, 77, 81)):
        mix.add(bell(m + 12, 2.6), t + i * 0.09, gain=0.11, p=-0.5 + i * 0.25, bus="arp", send=0.8)


def master(mix, seconds, fade_out=2.6):
    n = mix.n
    t = np.arange(len(mix.bus["pad"])) / SR
    duck = np.ones(len(t))
    for kt in mix.kicks:
        i = int(kt * SR)
        seg = np.arange(min(int(0.5 * SR), len(t) - i)) / SR
        duck[i:i + len(seg)] = np.minimum(duck[i:i + len(seg)], 1 - 0.38 * np.exp(-seg / 0.13))
    # Reverb: decaying filtered noise as the room.
    rng = np.random.default_rng(99)
    ir_n = int(2.4 * SR)
    ir_t = np.arange(ir_n) / SR
    ir = rng.standard_normal((ir_n, 2)) * np.exp(-ir_t / 0.55)[:, None]
    ir = filt(filt(ir, "low", 6500), "high", 280)
    ir[:int(0.02 * SR)] = 0
    ir /= np.sqrt((ir ** 2).sum(axis=0))
    wet = np.stack([signal.fftconvolve(mix.bus["wet"][:, ch], ir[:, ch])[:len(t)] for ch in (0, 1)], axis=1)
    music = mix.bus["pad"] + mix.bus["bass"] + mix.bus["arp"]
    if os.environ.get("METER"):
        a, b = (int(float(v) * SR) for v in os.environ["METER"].split("-"))
        for name, buf in list(mix.bus.items()) + [("reverb", wet * 0.5)]:
            print(f"  {name:7s} rms {20 * np.log10(np.sqrt((buf[a:b] ** 2).mean()) + 1e-9):6.1f} dB   peak {20 * np.log10(np.abs(buf[a:b]).max() + 1e-9):6.1f} dB")
    x = music * duck[:, None] + mix.bus["drums"] + mix.bus["sfx"] + wet * 0.5
    x = filt(x[:n], "high", 28)
    x[:int(0.03 * SR)] *= np.linspace(0, 1, int(0.03 * SR))[:, None]
    f = int(fade_out * SR)
    x[-f:] *= (np.cos(np.linspace(0, np.pi / 2, f)) ** 2)[:, None]
    # Level: bring the body of the track up, round off the peaks, leave 1 dB of headroom.
    x /= np.percentile(np.abs(x), 99.7) / 0.52
    x = np.tanh(x)
    x *= 0.89 / np.abs(x).max()
    return x


def write(name, x):
    path = os.path.join(HERE, "..", "public", "audio", f"kernelagent-{name}-music.wav")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())
    rms = 20 * np.log10(np.sqrt((x ** 2).mean()))
    print(f"{name}: {len(x) / SR:.2f}s  peak {20 * np.log10(np.abs(x).max()):.1f} dBFS  rms {rms:.1f} dBFS -> {os.path.normpath(path)}")


def typed(mix, rng, start_frame, text, cps, gain=0.13):
    """One soft key tick per typed character (none for spaces)."""
    for i, ch in enumerate(text):
        if ch != " ":
            mix.add(tick(rng), start_frame / FPS + i / cps, gain=gain * rng.uniform(0.6, 1.0), p=rng.uniform(-0.25, 0.25))


def whoosh(mix, rng, frame, i, length=0.62, gain=0.34):
    """Centred on a transition; direction and pan alternate so repeated cuts do not sound identical."""
    rising = i % 2 == 0
    w = sweep(rng, length, rising=rising, lo=380 if rising else 300, hi=6500)
    st = np.stack([w * np.linspace(1, 0.35, len(w)), w * np.linspace(0.35, 1, len(w))], axis=1)
    mix.add(st if rising else st[:, ::-1], frame / FPS - length / 2, gain=gain, send=0.25)


# ---------------------------------------------------------------- the two films

def motion():
    """KernelAgentMotion, 1922 frames. 100 BPM; the grid starts 0.45 s in so that bar 2 lands on the logo,
    bar 12 on the flash from dark to light, and bar 25 on the end card."""
    frames = 1922
    seconds = frames / FPS
    rng = np.random.default_rng(7)
    mix = Mix(seconds)
    bar, t0 = 2.4, 0.45
    score(mix, rng, bar, t0, [
        (-1, 2, ["Dm", "Dm", "Bb"], 0),     # the problem: low and sparse
        (2, 4, DARK, 1),                    # logo: bass and arpeggio come in
        (4, 11, DARK[2:] + DARK[:2], 2),    # the product at work
        (11, 12, ["C"], 0),                 # "35 seconds later": hold your breath
        (12, 25, BRIGHT, 3),                # light: the decision, the proof
    ], end_bar=25, end_seconds=seconds)

    # Scene starts, from src/motion/timeline.ts.
    S = dict(M1=0, M2=140, M3=250, M4=320, M5=380, M6=520, M7=660, M8=820, M9=874, M10=974, M11=1084, M12=1214, M13=1344, M14=1444, M15=1662, M16=1802)
    # A whoosh on every whip (10 frames from the start of the incoming scene).
    for i, key in enumerate(["M2", "M3", "M4", "M5", "M6", "M7", "M8", "M10", "M11", "M12", "M13", "M14", "M15", "M16"]):
        whoosh(mix, rng, S[key] + 5, i)
    # Logo lands.
    mix.add(impact(rng), t0 + 2 * bar, gain=0.4, send=0.4)
    # The flash from dark to light: a riser into it, an impact and a sparkle out of it.
    flash = t0 + 12 * bar
    r = sweep(rng, 2.0, rising=True, lo=250, hi=9000, shape=2.2)
    mix.add(r, flash - 2.0, gain=0.3, send=0.3)
    mix.add(impact(rng), flash, gain=0.6, send=0.5)
    for i, m in enumerate((84, 89, 93, 96)):
        mix.add(bell(m, 1.8), flash + 0.25 + i * 0.07, gain=0.1, p=-0.6 + i * 0.4, send=0.9)

    # Typed headlines.
    for scene, at, cps, text in [
        ("M1", 6, 20, "Still SSH-ing into"), ("M1", 70, 22, "every node, one by one?"),
        ("M5", 10, 20, "Ask in plain English."),
        ("M6", 4, 18, "It checks"), ("M6", 30, 18, "every node."), ("M6", 100, 30, "Read-only. Every command on screen."),
        ("M7", 4, 22, "Then it writes the plan."), ("M8", 4, 22, "And 35 seconds later"),
        ("M9", 36, 22, "Your turn to"), ("M9", 66, 18, "decide."),
        ("M10", 6, 22, "Read every command."), ("M11", 6, 24, "Nothing runs until you approve."),
        ("M13", 4, 24, "Asked to destroy? It says no."),
        ("M15", 4, 28, "Faster answers. Safer changes."), ("M15", 78, 18, "Stay in control."),
    ]:
        typed(mix, rng, S[scene] + at, text, cps)

    # Pointer clicks: New chat, then the acknowledgement box.
    mix.add(ui_click(rng), (S["M4"] + 42) / FPS, gain=0.42, send=0.15)
    mix.add(ui_click(rng), (S["M11"] + 46) / FPS, gain=0.42, send=0.15)
    # Pills growing beside the logo and in the run scene.
    for f in (S["M2"] + 56, S["M12"] + 26, S["M16"] + 44):
        mix.add(blip(81), f / FPS, gain=0.1, p=-0.1, send=0.5)
        mix.add(blip(88), f / FPS + 0.07, gain=0.1, p=0.1, send=0.5)
    # Plan scan: brackets lock on, then three marks.
    mix.add(sweep(rng, 0.35, rising=True, lo=1200, hi=7000), (S["M7"] + 18) / FPS - 0.1, gain=0.1, send=0.3)
    for f, m in ((44, 86), (74, 86), (104, 91)):
        mix.add(blip(m), (S["M7"] + f) / FPS, gain=0.13, send=0.4)
    # Checkmark: verified.
    for i, m in enumerate((84, 89)):
        mix.add(bell(m, 1.6), (S["M12"] + 88) / FPS + i * 0.11, gain=0.2, p=-0.2 + i * 0.4, send=0.7)
    # The refusal: two falling low notes as the answer drops in.
    mix.add(thud(50), (S["M13"] + 50) / FPS, gain=0.34, send=0.2)
    mix.add(thud(45), (S["M13"] + 50) / FPS + 0.16, gain=0.34, send=0.2)
    # Feature flashes: a short swish as each one swaps (every 38 frames).
    for i in range(1, 6):
        whoosh(mix, rng, S["M14"] + 38 * i, i, length=0.3, gain=0.17)

    write("motion", master(mix, seconds))


def film():
    """KernelAgentFilm, 4119 frames. 86.3 BPM (bar = 2.78 s): bar 5 lands on the logo reveal, bar 27 on the
    approval scene, bar 46 on the end card."""
    frames = 4119
    seconds = frames / FPS
    rng = np.random.default_rng(11)
    mix = Mix(seconds)
    bar, t0 = 2.78, 0.0
    score(mix, rng, bar, t0, [
        (0, 5, ["Dm", "Dm", "Bb", "Bb", "C"], 0),   # hook and scatter: the problem
        (5, 7, ["F", "C"], 1),                      # reveal
        (7, 16, DARK, 2),                           # mission control, investigation
        (16, 20, TURN, 1),                          # architecture: thin out, let it breathe
        (20, 27, DARK, 2),                          # metrics, guardrails
        (27, 32, TURN, 2),                          # plan and approve
        (32, 44, BRIGHT, 3),                        # root cause, learning, governance
        (44, 46, ["Bb", "C"], 3),                   # for the business: lift into the end
    ], end_bar=46, end_seconds=seconds)

    # Scene starts, from src/Film.tsx (18-frame transitions; a hard cut with a flash into the reveal).
    starts = [192, 579, 901, 1303, 1615, 1847, 2249, 2711, 3023, 3335, 3647, 3849]
    for i, f in enumerate(starts):
        whoosh(mix, rng, f + 9, i, length=0.8, gain=0.3)
    reveal = 417 / FPS
    mix.add(sweep(rng, 2.6, rising=True, lo=250, hi=9000, shape=2.2), reveal - 2.6, gain=0.3, send=0.3)
    mix.add(impact(rng), reveal, gain=0.65, send=0.5)
    for i, m in enumerate((84, 89, 93, 96)):
        mix.add(bell(m, 1.8), reveal + 0.2 + i * 0.07, gain=0.1, p=-0.6 + i * 0.4, send=0.9)

    write("film", master(mix, seconds, fade_out=3.5))


if __name__ == "__main__":
    todo = sys.argv[1:] or ["motion", "film"]
    for name in todo:
        {"motion": motion, "film": film}[name]()
