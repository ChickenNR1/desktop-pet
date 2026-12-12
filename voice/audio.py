"""Small audio helpers: level, resample, silence, wav files.

Kept dependency free (numpy only) so every other part can use it.
"""

from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000  # what the mic, the wake word and the speaker ID use


def rms(samples: np.ndarray) -> float:
    if samples.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(np.square(samples, dtype=np.float64))))


def peak(samples: np.ndarray) -> float:
    return float(np.max(np.abs(samples))) if samples.size else 0.0


def resample(samples: np.ndarray, from_rate: int, to_rate: int) -> np.ndarray:
    """Linear resample. Good enough for speech at 16 kHz."""
    if from_rate == to_rate or samples.size == 0:
        return samples.astype(np.float32, copy=False)
    count = int(round(samples.size * to_rate / from_rate))
    if count <= 1:
        return np.zeros(0, dtype=np.float32)
    x_old = np.linspace(0.0, 1.0, samples.size, endpoint=False)
    x_new = np.linspace(0.0, 1.0, count, endpoint=False)
    out = np.interp(x_new, x_old, samples).astype(np.float32)
    return out


def silence(seconds: float, rate: int = SAMPLE_RATE) -> np.ndarray:
    return np.zeros(int(seconds * rate), dtype=np.float32)


def fade(samples: np.ndarray, rate: int, ms: float = 8.0) -> np.ndarray:
    """Short fade in and out, so playback does not click."""
    n = min(int(rate * ms / 1000), samples.size // 2)
    if n <= 0:
        return samples
    out = samples.astype(np.float32, copy=True)
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    out[:n] *= ramp
    out[-n:] *= ramp[::-1]
    return out


def normalize(samples: np.ndarray, target: float = 0.92) -> np.ndarray:
    top = peak(samples)
    if top < 1e-6:
        return samples
    return (samples * (target / top)).astype(np.float32)


def input_devices() -> list[tuple[int, str]]:
    """Every device that can record, as (index, name). Empty if none.

    One name can show up once for each sound system on Windows. The first
    index of a name wins, because the ears also find the device by its name.
    """
    try:
        import sounddevice as sd

        found = sd.query_devices()
    except Exception:  # no sounddevice, or no sound system
        return []
    devices: list[tuple[int, str]] = []
    seen: set[str] = set()
    for index, info in enumerate(found):
        try:
            if int(info["max_input_channels"]) <= 0:
                continue
            name = " ".join(str(info["name"]).split())
        except (KeyError, TypeError, ValueError):
            continue
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        devices.append((index, name))
    return devices


def write_wav(path: Path, samples: np.ndarray, rate: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data = np.clip(samples, -1.0, 1.0)
    pcm = (data * 32767.0).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm.tobytes())


def read_wav(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        frames = wav.readframes(wav.getnframes())
        channels = wav.getnchannels()
        width = wav.getsampwidth()
    if width != 2:
        raise RuntimeError(f"{path} is not 16 bit audio")
    data = np.frombuffer(frames, dtype="<i2").astype(np.float32) / 32768.0
    if channels > 1:
        data = data.reshape(-1, channels).mean(axis=1)
    return data, rate
