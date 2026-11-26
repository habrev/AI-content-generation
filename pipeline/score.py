"""Fallback score, synthesized in code: used while no ACE-Step candidate is chosen.

This is NOT model output. It runs at 60 BPM, so every cut on a whole second lands on a beat.
"""

import numpy as np

# A pentatonic scale (A B C E F) in Hz.
SCALE = (220.0, 246.94, 261.63, 329.63, 349.23, 440.0)
PHRASE = (0, 2, 3, 2, 4, 3, 2, 1, 0, 3, 5, 4, 3, 2, 1, 0)


def pluck(freq, seconds, rate, rng):
    """Karplus-Strong plucked string."""
    period = round(rate / freq)
    buffer = rng.uniform(-1, 1, period)
    buffer = (buffer + np.roll(buffer, 1) + np.roll(buffer, 2)) / 3
    blocks = []
    for _ in range(int(seconds * rate / period) + 1):
        blocks.append(buffer)
        buffer = 0.996 * 0.5 * (buffer + np.roll(buffer, -1))
    return np.concatenate(blocks)[: int(seconds * rate)]


def bowed(freq, seconds, rate):
    t = np.arange(int(seconds * rate)) / rate
    phase = 2 * np.pi * freq * t + 0.012 * freq / 5 * np.sin(2 * np.pi * 5 * t)
    tone = sum(np.sin(n * phase) / n ** 1.6 for n in range(1, 6))
    envelope = np.minimum(1, np.minimum(t / 0.8, (seconds - t) / 0.8))
    return tone * envelope


def render(board, total_s, rate):
    """One float array in -1..1, following the three music cues."""
    rng = np.random.default_rng(7)
    out = np.zeros(int(total_s * rate))

    def add(start_s, sound, level):
        first = int(start_s * rate)
        sound = sound[: len(out) - first]
        out[first:first + len(sound)] += level * sound

    for number, cue in enumerate(board["music_cues"]):
        level = 10 ** (cue["gain_db"] / 20)
        step = (2.0, 1.0, 1.0)[min(number, 2)]  # sparse first, then a steady pulse
        beat, n = float(cue["start_s"]), 0
        while beat < min(cue["end_s"], total_s - 3):
            add(beat, pluck(SCALE[PHRASE[n % len(PHRASE)]], 2.5, rate, rng), level)
            if number >= 1 and n % 4 == 0:
                add(beat, pluck(SCALE[0] / 2, 3.5, rate, rng), 0.6 * level)
            beat, n = beat + step, n + 1
        if number == 2:  # a bowed string joins for the last cue
            for k, start in enumerate(range(int(cue["start_s"]), int(total_s) - 5, 4)):
                add(start, bowed(SCALE[(0, 3, 4, 0)[k % 4]], 4.5, rate), 0.12 * level)
    add(total_s - 4, pluck(SCALE[0], 4, rate, rng), 10 ** (-10 / 20))
    add(total_s - 4, bowed(SCALE[0] / 2, 4, rate), 0.04)
    return out / max(1e-9, np.abs(out).max()) * 0.7
