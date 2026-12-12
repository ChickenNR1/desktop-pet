"""Settings and paths for the pet's voice."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
# A folder that can be written. The app build is frozen, so outside it.
# The PET_HOME variable points at another folder when needed.
def _base() -> Path:
    import os

    wanted = os.environ.get("PET_HOME", "").strip()
    if wanted:
        return Path(wanted)
    if getattr(sys, "frozen", False):
        return Path.home() / "DesktopPet"
    return HERE


BASE = _base()
MODELS = BASE / "models"
CACHE = BASE / "cache"
PROFILES = BASE / "profiles"
CONFIG_PATH = BASE / "config.json"


def is_first_run() -> bool:
    """True when no config file was written yet."""
    return not CONFIG_PATH.exists()

DEFAULTS: dict[str, Any] = {
    "language": "auto",       # "auto" follows the language you speak
    "asr_engine": "auto",     # "parakeet", "whisper", or "auto"
    "wake_word": (
        "hey pixel, hey pixie, hey pixal, hey pixels, hey pickle, hey pexel, hey pixl, hey pet"
    ),
    "wake_score": 1.0,
    "wake_threshold": 0.25,
    "voice": "af_heart",
    "speed": 1.0,
    "synth_threads": 2,
    "microphone": None,       # part of the device name, or null for the default
    "input_device_index": None,
    "speaker_threshold": 0.55,
    "listen_seconds": 6.0,    # longest command after the wake word
    "silence_seconds": 0.6,   # this much quiet ends the command
    "follow_up": True,        # listen again after the answer, no wake word
    "follow_up_seconds": 2.0, # how long to wait for that follow-up to start
    "follow_up_turns": 3,     # most follow-ups in one exchange
    "chime": True,
    "allow_guests": True,
}


def load() -> dict[str, Any]:
    """Read config.json and fill in missing keys with the defaults."""
    data = dict(DEFAULTS)
    if CONFIG_PATH.exists():
        try:
            data.update(json.loads(CONFIG_PATH.read_text(encoding="utf-8")))
        except json.JSONDecodeError as exc:
            print(f"[voice] config.json is broken ({exc}), using the defaults", file=sys.stderr)
    return data


def save(values: dict[str, Any]) -> bool:
    """Write these keys into config.json and keep the other keys."""
    data = load()
    data.update(values)
    try:
        CONFIG_PATH.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    except OSError as exc:
        print(f"[voice] cannot write {CONFIG_PATH}: {exc}", file=sys.stderr)
        return False
    return True


def ensure_folders() -> None:
    for folder in (MODELS, CACHE, PROFILES):
        folder.mkdir(parents=True, exist_ok=True)


def model_dir(prefix: str) -> Path | None:
    """Find a model folder by its name prefix, e.g. 'kokoro'."""
    if not MODELS.exists():
        return None
    matches = sorted(p for p in MODELS.iterdir() if p.is_dir() and p.name.startswith(prefix))
    return matches[0] if matches else None


def require(value: Any, what: str) -> Any:
    if value is None:
        raise RuntimeError(
            f"{what} is missing. Run: python -m voice.setup_models"
        )
    return value
