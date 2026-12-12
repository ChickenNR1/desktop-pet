"""Save your own voice, so the pet knows it is you.

Close the pet first, then run:

    python -m voice.enroll --name Luis

It records four short clips and one test clip.
"""

from __future__ import annotations

import argparse
import time

import numpy as np

from . import audio, settings
from .speaker import SpeakerID

CLIPS = 4
SECONDS = 4.0
SENTENCES = [
    "Hey, it's me. Can you hear me okay?",
    "This is my voice, so remember it.",
    "I like this little pet, it's cute.",
    "Okay, that's enough talking for now.",
]


def record(seconds: float = SECONDS, device: int | None = None) -> np.ndarray:
    import sounddevice as sd

    try:
        sd.check_input_settings(device=device, samplerate=16000, channels=1, dtype="float32")
        rate = 16000
    except Exception:
        rate = int(sd.query_devices(device, "input")["default_samplerate"])

    print("  recording", end="", flush=True)
    frames = []
    with sd.InputStream(device=device, samplerate=rate, channels=1, dtype="float32") as stream:
        end = time.time() + seconds
        while time.time() < end:
            block, _ = stream.read(int(rate * 0.1))
            frames.append(block[:, 0].copy())
            print(".", end="", flush=True)
    print()
    samples = np.concatenate(frames) if frames else np.zeros(0, dtype=np.float32)
    if rate != 16000:
        samples = audio.resample(samples, rate, 16000)
    return samples


def main() -> None:
    parser = argparse.ArgumentParser(description="Teach the pet your voice")
    parser.add_argument("--name", default="owner", help="your name (default: owner)")
    parser.add_argument("--mic", default=None, help="part of the mic name")
    parser.add_argument("--list", action="store_true", help="list microphones and stop")
    args = parser.parse_args()

    import sounddevice as sd

    device = None
    if args.mic:
        for index, info in enumerate(sd.query_devices()):
            if info["max_input_channels"] > 0 and args.mic.lower() in info["name"].lower():
                device = index
                print(f"Mic: {info['name']}")
                break
    if args.list:
        for index, info in enumerate(sd.query_devices()):
            if info["max_input_channels"] > 0:
                print(f"{index:2d}  {info['name']}")
        return

    settings.ensure_folders()
    print(f"Saving your voice as '{args.name}'. {CLIPS} clips, {SECONDS:.0f} seconds each.")
    clips = []
    for i, sentence in enumerate(SENTENCES[:CLIPS], start=1):
        print(f"\nClip {i}/{CLIPS}. Say: \"{sentence}\"")
        input("  Press Enter, then talk: ")
        clips.append(record(SECONDS, device))

    speaker = SpeakerID()
    spread = speaker.enroll(args.name, clips)
    print(f"\nSaved. The clips match each other at {spread:.2f} (1.00 is perfect).")
    if spread < 0.5:
        print("That is low. Record again in a quieter room, closer to the mic.")

    print("\nNow a test. Say anything for three seconds.")
    input("  Press Enter, then talk: ")
    test_clip = record(3.0, device)
    label, score, best = speaker.identify(test_clip)
    print(f"Result: {label} (score {score:.2f}, closest saved voice: {best})")
    if label == "unknown":
        print("Not matched. Try a lower speaker_threshold in voice/config.json (0.45).")


if __name__ == "__main__":
    main()
