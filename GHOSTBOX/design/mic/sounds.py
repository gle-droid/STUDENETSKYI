# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy"]
# ///
"""uv run sounds.py <folder>: what is heard next to the voice in `.mic`. The loops last five seconds. The files go to app/assets/mic."""

import subprocess
import sys
from pathlib import Path

import numpy as np

RATE = 48000
FOLDER = Path(sys.argv[1])
FOLDER.mkdir(parents=True, exist_ok=True)
noise = np.random.default_rng(7)


def seconds(length: float) -> np.ndarray:
    return np.arange(round(RATE * length)) / RATE


def band(sound: np.ndarray, low: float, high: float) -> np.ndarray:
    """Only these frequencies. Around a circle, so a loop stays without a click."""
    spectrum, at = np.fft.rfft(sound), np.fft.rfftfreq(len(sound), 1 / RATE)
    spectrum[(at < low) | (at > high)] = 0
    return np.fft.irfft(spectrum, len(sound))


def hiss(length: float, low: float, high: float) -> np.ndarray:
    sound = band(noise.normal(size=round(RATE * length)), low, high)
    return sound / np.abs(sound).max()


def save(name: str, sound: np.ndarray) -> None:
    data = (np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes()
    target = ["-c:a", "flac", str(FOLDER / f"{name}.flac")]
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "s16le", "-ar", str(RATE), "-ac", "1", "-i", "-", *target], input=data, check=True)


t = seconds(5)
# Broken microphone: the voice goes away at these moments, and there it crackles.
CUTS = [(0.62, 0.88), (1.55, 1.68), (1.76, 1.9), (2.7, 3.1), (3.95, 4.06), (4.14, 4.42)]
gate, crackle = np.ones(len(t)), 0.012 * hiss(5, 200, 9000)
for start, end in CUTS:
    inside = (t >= start) & (t < end)
    gate[inside] = 0
    crackle[inside] += 0.3 * hiss(5, 300, 11000)[inside] * (noise.random(len(t))[inside] > 0.55)
    for edge in (start, end):
        after = np.clip(t - edge, 0, None)
        crackle += (t >= edge) * 0.75 * np.exp(-after * 260) * np.sin(2 * np.pi * 95 * after + 1)
save("broken_gate", np.convolve(gate, np.ones(48) / 48, "same"))
save("broken", crackle)

save("radio", 0.05 * hiss(5, 500, 3000) * (1 + 0.5 * np.sin(2 * np.pi * t * 0.6)) + 0.02 * np.sin(2 * np.pi * 600 * t) * 0.3)
s = seconds(0.16)
save("radio_on", 0.5 * hiss(0.16, 400, 3200) * np.exp(-s * 26) + 0.5 * np.sin(2 * np.pi * 180 * s) * np.exp(-s * 90))
s = seconds(0.42)
beep = np.sin(2 * np.pi * np.where(s < 0.13, 1250, 940) * s) * (s < 0.26) * 0.34
save("radio_off", beep + 0.32 * hiss(0.42, 500, 3200) * (s >= 0.26) * np.exp(-(s - 0.26).clip(0) * 18))

# Life support: a beep 72 times a minute, and a breath through a mask.
life = np.zeros(len(t))
for n in range(6):
    s = t - n * 5 / 6
    life += 0.2 * ((s >= 0) & (s < 0.11)) * np.sin(2 * np.pi * 980 * s) * np.minimum(1, np.minimum(s.clip(0), (0.11 - s).clip(0)) * 250)
breath = np.sin(np.pi * (t / 2.1).clip(0, 1)).clip(0) ** 1.3 * hiss(5, 700, 2600) * 0.17
s = ((t - 2.45) / 2.3).clip(0, 1)
breath += np.sin(np.pi * s).clip(0) ** 0.8 * (1 - 0.6 * s) * hiss(5, 220, 1300) * 0.22
save("life", life + breath)

# Microwave: 50 Hz with its overtones and the fan; the ring is a small bell.
hum = sum(a * np.sin(2 * np.pi * f * t + p) for f, a, p in [(50, 0.5, 0), (100, 1, 1), (150, 0.25, 2), (200, 0.4, 0.5), (300, 0.2, 3), (400, 0.1, 1)])
save("oven", 0.075 * hum * (1 + 0.12 * np.sin(2 * np.pi * t * 0.8)) + 0.05 * hiss(5, 150, 1800))
s = seconds(1.1)
save("oven_ding", sum(a * np.sin(2 * np.pi * f * s) * np.exp(-s * d) for f, a, d in [(2093, 0.5, 4), (4186, 0.2, 7), (5650, 0.12, 9), (8900, 0.06, 14)]))
