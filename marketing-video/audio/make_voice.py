"""Narration for the KernelAgent films, spoken by a local neural voice (Kokoro, runs on this machine; nothing is sent
anywhere), then mixed over the music from make_audio.py.

    uv run --no-project --with kokoro-onnx --with soundfile --with numpy --with scipy python audio/make_voice.py [motion|film] ...

Needs audio/models/kokoro-v1.0.onnx and audio/models/voices-v1.0.bin (model-files-v1.0 release of
github.com/thewh1teagle/kokoro-onnx). For each film it writes

    public/audio/kernelagent-<name>-voice.wav   the narration alone
    public/audio/kernelagent-<name>.wav         narration over the music, music lowered while the voice speaks
    src/motion/captions.json (motion)        subtitle lines timed to the spoken words
    out/kernelagent-film.srt (film)             the same as a subtitle file

Each line is placed at its scene; a line that would run into the next one is spoken a little faster.
"""
import json
import os
import sys

import numpy as np
import soundfile as sf
from kokoro_onnx import Kokoro
from scipy import ndimage, signal

SR = 48000
FPS = 30
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))

VOICE = os.environ.get("VOICE", "af_heart")   # e.g. am_michael, bm_george, bf_emma
BASE_SPEED = 1.04
MAX_SPEED = 1.24

# The voice reads these the wrong way on its own; swapped in the phonemes before speaking.
SAY = {
    "sˈæp": "ˌɛsˌeɪpˈiː",              # SAP as letters
}

# (scene, frames after the scene starts or None to follow the previous line, text)
MOTION_SCENES = dict(M1=0, M2=140, M3=250, M4=320, M5=380, M6=520, M7=660, M8=820, M9=874, M10=974, M11=1084, M12=1214, M13=1344, M14=1444, M15=1662, M16=1802)
MOTION = [
    ("M1", 10, "Running SAP on Linux still means checking every node by hand."),
    ("M2", 14, "Meet KernelAgent, your AI operations agent."),
    ("M3", 10, "Ask about one host, or the whole fleet."),
    ("M5", 14, "Describe the job in plain English."),
    ("M6", 6, "It loads the right runbook and runs read-only checks on both nodes."),
    ("M7", 10, "Then it writes the plan, and KernelAgent rates the risk."),
    ("M8", 4, "All in 35 seconds."),
    ("M9", 22, "Now the decision is yours."),
    ("M10", 10, "Each step shows its command, its verification and its undo."),
    ("M11", 10, "It waits until a person accepts the risk and approves."),
    ("M12", 8, "Approved plans run one host at a time, and roll back on failure."),
    ("M13", 8, "Ask for something destructive, and it refuses."),
    ("M14", 6, "Live metrics, root-cause reports, connected tools."),
    ("M14", 112, "Runbooks it learns, an audit log, your own LLM."),
    ("M15", 8, "Faster answers for engineers. Safer changes for the business."),
    ("M16", 14, "KernelAgent. See it on your own fleet."),
]

FILM_SCENES = dict(Hook=0, Scatter=192, Reveal=417, MissionControl=579, Investigate=901, Architecture=1303, Metrics=1615, Guardrails=1847,
                   Approve=2249, Rca=2711, Learning=3023, Enterprise=3335, Value=3647, EndCard=3849)
FILM = [
    ("Hook", 14, "Your SAP landscape runs on Linux."),
    ("Hook", None, "When something breaks, the answers are everywhere."),
    ("Scatter", 24, "Cluster tools, patch consoles, dashboards, logs, and a terminal on every node."),
    ("Reveal", 16, "KernelAgent. Talk to your fleet in plain English."),
    ("MissionControl", 26, "One screen shows your hosts, your connected tools and the runbooks it knows."),
    ("MissionControl", None, "Common checks are one click away."),
    ("Investigate", 26, "Ask a question, and it gets to work."),
    ("Investigate", None, "It loads the right runbook, then runs read-only checks across the cluster,"),
    ("Investigate", None, "showing every command as it goes."),
    ("Architecture", 26, "Bring your own language model."),
    ("Architecture", None, "KernelAgent connects to Trento, Multi-Linux Manager, Prometheus and Loki, and to your hosts over SSH."),
    ("Metrics", 26, "Ask for a metric, and Prometheus data is drawn right in the chat."),
    ("Guardrails", 26, "Every command falls into one of three lanes: read, change, or never."),
    ("Guardrails", None, "Destructive commands are refused, even when you ask for them."),
    ("Approve", 26, "Changes come as a plan. KernelAgent sets the risk level,"),
    ("Approve", None, "and every step has its command, its verification and its undo."),
    ("Approve", None, "Nothing in the plan runs until a person approves it."),
    ("Rca", 26, "When something has gone wrong, it traces the root cause"),
    ("Rca", None, "and writes the report, as Markdown or PDF."),
    ("Learning", 26, "It learns as you work: new runbooks, a memory of past incidents,"),
    ("Learning", None, "and an index of the documentation."),
    ("Enterprise", 26, "Activity is recorded in an audit log,"),
    ("Enterprise", None, "with role profiles, encryption and scheduling built in."),
    ("Value", 22, "Faster answers. Safer changes. Knowledge that stays with the team."),
    ("EndCard", 30, "KernelAgent. See it on your own fleet."),
]

FOLLOW_GAP = 0.32    # pause before a line that follows the previous one
MIN_GAP = 0.16       # smallest pause between any two lines


def speak(kokoro, text, speed):
    ph = kokoro.tokenizer.phonemize(text, "en-us")
    for wrong, right in SAY.items():
        ph = ph.replace(wrong, right)
    audio, sr = kokoro.create(ph, voice=VOICE, speed=speed, lang="en-us", is_phonemes=True)
    audio = signal.resample_poly(np.asarray(audio, dtype=np.float64), SR, sr)
    loud = np.flatnonzero(np.abs(audio) > 0.012)
    audio = audio[max(0, loud[0] - int(0.02 * SR)):loud[-1] + int(0.08 * SR)]
    edge = int(0.012 * SR)
    audio[:edge] *= np.linspace(0, 1, edge)
    audio[-edge:] *= np.linspace(1, 0, edge)
    return audio, ph


def narrate(kokoro, lines, scenes, total):
    """Place every line; returns [(start, end, text, speed)] and the voice stem."""
    wanted = [None if off is None else (scenes[scene] + off) / FPS for scene, off, _ in lines]
    out, stem, prev_end = [], np.zeros(int(total * SR)), -1.0
    for i, (scene, off, text) in enumerate(lines):
        start = prev_end + FOLLOW_GAP if wanted[i] is None else max(wanted[i], prev_end + MIN_GAP)
        # The line has to be over before the next fixed cue (or the end of the film).
        later = [w for w in wanted[i + 1:] if w is not None]
        followers = 0
        for w in wanted[i + 1:]:
            if w is not None:
                break
            followers += 1
        limit = (later[0] if later else total - 0.6) - MIN_GAP
        speed = BASE_SPEED
        while True:
            audio, ph = speak(kokoro, text, speed)
            # Lines that follow this one share the room up to the limit; leave them a proportional part.
            room = (limit - start) if not followers else (limit - start) * len(text) / sum(len(l[2]) for l in lines[i:i + followers + 1]) - FOLLOW_GAP
            if len(audio) / SR <= room or speed >= MAX_SPEED:
                break
            speed = min(MAX_SPEED, speed + 0.04)
        end = start + len(audio) / SR
        j = int(start * SR)
        n = min(len(audio), len(stem) - j)
        stem[j:j + n] += audio[:n]
        flag = "" if end <= limit + 1e-6 else f"   OVERRUNS by {end - limit:.2f}s"
        print(f"  {start:6.2f}-{end:6.2f}  x{speed:.2f}  {scene:14s} {text}{flag}")
        if i == 0:
            print(f"           phonemes: {ph}")
        out.append((start, end, text, speed))
        prev_end = end
    return out, stem


def polish(stem):
    """Clean the voice up a little and set its level."""
    v = signal.sosfilt(signal.butter(2, 85, "high", fs=SR, output="sos"), stem)
    air = signal.sosfilt(signal.butter(1, 5500, "high", fs=SR, output="sos"), v)
    v = v + 0.25 * air                                     # a touch of presence
    # Gentle levelling: follow the loudness slowly and even it out by half.
    env = np.sqrt(signal.sosfiltfilt(signal.butter(1, 4, "low", fs=SR, output="sos"), v ** 2).clip(1e-9))
    active = env > 0.01
    ref = np.median(env[active])
    gain = np.where(active, (ref / env) ** 0.5, 1.0).clip(0.5, 2.0)
    v = v * gain
    v *= 10 ** (-17.5 / 20) / np.sqrt((v[active] ** 2).mean())   # speech at about -17.5 dBFS RMS
    return v


def duck_curve(voice, depth_db=-10.5):
    """Music gain over time: down while the voice speaks, back up in the pauses between scenes."""
    env = np.sqrt(signal.sosfiltfilt(signal.butter(1, 6, "low", fs=SR, output="sos"), voice ** 2).clip(0))
    speaking = (env > 0.006).astype(float)
    # Hold through the short gaps inside a sentence, then ease in and out.
    hold = int(0.28 * SR)
    speaking = signal.fftconvolve(speaking, np.ones(hold), mode="same") > 0.5
    smooth = signal.sosfiltfilt(signal.butter(1, 2.2, "low", fs=SR, output="sos"), speaking.astype(float)).clip(0, 1)
    return 10 ** (depth_db * smooth / 20)


def limit(x, ceiling=0.89):
    """Look-ahead peak limiter: turns the level down just around a peak instead of clipping it."""
    peak = ndimage.maximum_filter1d(np.abs(x).max(axis=1), int(0.004 * SR))
    gain = np.minimum(1.0, ceiling / np.maximum(peak, 1e-9))
    gain = ndimage.minimum_filter1d(gain, int(0.006 * SR))      # reach the reduction before the peak arrives
    gain = ndimage.uniform_filter1d(gain, int(0.006 * SR))      # and get there smoothly
    gain = np.minimum(gain, ndimage.uniform_filter1d(gain, int(0.08 * SR)) + 0.0)  # slower recovery
    return x * gain[:, None]


def build(name, kokoro):
    lines, scenes, frames = {"motion": (MOTION, MOTION_SCENES, 1922), "film": (FILM, FILM_SCENES, 4119)}[name]
    total = frames / FPS
    print(f"{name}: voice {VOICE}")
    placed, stem = narrate(kokoro, lines, scenes, total)
    voice = polish(stem)
    audio_dir = os.path.join(ROOT, "public", "audio")
    sf.write(os.path.join(audio_dir, f"kernelagent-{name}-voice.wav"), voice, SR, subtype="PCM_16")

    music, sr = sf.read(os.path.join(audio_dir, f"kernelagent-{name}-music.wav"), dtype="float64")
    assert sr == SR and len(music) == len(voice), (sr, len(music), len(voice))
    mix = music * (0.9 * duck_curve(voice))[:, None] + voice[:, None]
    mix = limit(mix * 1.08)
    sf.write(os.path.join(audio_dir, f"kernelagent-{name}.wav"), mix, SR, subtype="PCM_16")

    # Subtitles follow the voice: on with the first word, off shortly after the last.
    caps = []
    for i, (start, end, text, _) in enumerate(placed):
        nxt = placed[i + 1][0] if i + 1 < len(placed) else total
        caps.append({"text": text, "startMs": round(start * 1000), "endMs": round(min(end + 0.35, nxt - 0.04) * 1000), "timestampMs": round(start * 1000), "confidence": None})
    if name == "motion":
        with open(os.path.join(ROOT, "src", "motion", "captions.json"), "w") as f:
            json.dump(caps, f, indent=2, ensure_ascii=False)
            f.write("\n")
    else:
        def stamp(ms):
            return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
        os.makedirs(os.path.join(ROOT, "out"), exist_ok=True)
        with open(os.path.join(ROOT, "out", "kernelagent-film.srt"), "w") as f:
            for i, c in enumerate(caps, 1):
                f.write(f"{i}\n{stamp(c['startMs'])} --> {stamp(c['endMs'])}\n{c['text']}\n\n")
    spoken = sum(e - s for s, e, _, _ in placed)
    print(f"  {len(placed)} lines, {spoken:.1f}s of speech in {total:.1f}s; mix peak {20 * np.log10(np.abs(mix).max()):.1f} dBFS")


if __name__ == "__main__":
    models = os.path.join(HERE, "models")
    k = Kokoro(os.path.join(models, "kokoro-v1.0.onnx"), os.path.join(models, "voices-v1.0.bin"))
    for film in sys.argv[1:] or ["motion", "film"]:
        build(film, k)
