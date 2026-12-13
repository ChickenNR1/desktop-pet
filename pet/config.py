"""Settings for the desktop pet.

The settings live in ``config.json`` at the project root.
If the file is missing, this module writes it with the default values.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

# Where the program files are. In the app build this is a read only folder.
CODE_ROOT = Path(__file__).resolve().parent.parent


def _root() -> Path:
    """Where the settings and the art live. This folder can be written."""
    wanted = os.environ.get("PET_HOME", "").strip()
    if wanted:
        return Path(wanted)
    if getattr(sys, "frozen", False):
        return Path.home() / "DesktopPet"
    return CODE_ROOT


ROOT = _root()
CONFIG_PATH = ROOT / "config.json"
ASSETS_PATH = ROOT / "assets" / "pet"
# The app build carries its own copy of the art next to the program.
BUNDLED_ASSETS = CODE_ROOT / "assets" / "pet"


def assets_root() -> Path:
    """The art folder to use: the user folder first, then the bundled one."""
    if ASSETS_PATH.is_dir() and any(ASSETS_PATH.iterdir()):
        return ASSETS_PATH
    return BUNDLED_ASSETS


@dataclass
class Config:
    """User settings. Edit config.json, not this class."""

    pet_name: str = "pet, pixel"
    port: int = 8765
    require_wake_word: bool = True
    follow_up_seconds: float = 10.0
    answer_follow_up: bool = True  # listen once more after the pet answers
    answer_follow_up_seconds: float = 2.0  # how long to wait for that sentence
    learning_log: bool = True  # save speech notes per voice profile
    sleep_after_seconds: float = 90.0
    wander: bool = True
    always_on_top: bool = True
    sprite: str = ""  # folder under assets/pet; empty means the first one found
    scale: float = 1.0  # pet size: 1.0 is the normal size, 0.5 is half
    chat_mode: bool = False  # answer plain talk, not only commands
    brainy_mode: bool = False  # let an AI plan the jobs and run them
    ai_provider: str = "freebuff"  # a name from pet/brain.py PROVIDERS
    ai_base_url: str = ""  # empty means the provider default
    ai_model: str = ""  # empty means the provider default
    ai_api_key: str = ""  # saved as plain text, like the rest of this file
    update_check: bool = True  # look for a newer version when the pet starts
    update_url: str = ""  # address of the update file (update.json)
    update_skipped: str = ""  # the version the user answered "Later" to
    suggest_url: str = "https://desktop-pet-download-3iz4pk.freebuff.site"
    suggest_key: str = ""  # the owner key: only this copy can read the inbox


def save_config(config: Config, path: str | Path | None = None) -> bool:
    """Write the settings file. Returns False if it cannot be written."""
    config_path = Path(path) if path else CONFIG_PATH
    try:
        config_path.write_text(
            json.dumps(asdict(config), indent=2) + "\n", encoding="utf-8"
        )
    except OSError as exc:
        print(f"config: cannot write {config_path}: {exc}", file=sys.stderr)
        return False
    return True


def load_config(path: str | Path | None = None) -> Config:
    """Read the settings file. Never fails: bad files fall back to defaults."""
    config_path = Path(path) if path else CONFIG_PATH
    if not config_path.exists():
        try:
            config_path.parent.mkdir(parents=True, exist_ok=True)
            config_path.write_text(
                json.dumps(asdict(Config()), indent=2) + "\n", encoding="utf-8"
            )
        except OSError as exc:
            print(f"config: cannot write {config_path}: {exc}", file=sys.stderr)
        return Config()

    try:
        data = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"config: cannot read {config_path}: {exc}. Using defaults.", file=sys.stderr)
        return Config()

    if not isinstance(data, dict):
        return Config()

    known = {field.name for field in fields(Config)}
    values = {key: value for key, value in data.items() if key in known}
    config = Config()
    for key, value in values.items():
        default = getattr(config, key)
        if type(default) is float and isinstance(value, (int, float)) and not isinstance(value, bool):
            setattr(config, key, float(value))
        elif type(default) is int and isinstance(value, int) and not isinstance(value, bool):
            setattr(config, key, value)
        elif type(default) is bool and isinstance(value, bool):
            setattr(config, key, value)
        elif type(default) is str and isinstance(value, str):
            setattr(config, key, value)
        else:
            print(f"config: wrong type for {key!r}, using the default", file=sys.stderr)
    return config
