"""Small helpers for the app build, which starts without these files.

`build_info.json` and `voice/config.example.json` are packed with the program.
"Missing" is judged from the paths in `pet.config` and `voice.settings`.
"""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict
from pathlib import Path

from .config import ASSETS_PATH, CODE_ROOT, CONFIG_PATH, ROOT, Config


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _example_path() -> Path:
    """The example in the program folder, or the one this PC has."""
    bundled = CODE_ROOT / "voice" / "config.example.json"
    if bundled.is_file():
        return bundled
    return ROOT / "voice" / "config.example.json"


def _voice_example() -> dict:
    return _read(_example_path())


def generate_examples() -> list[str]:
    """Write the example settings into the code folder. Used by tools/build_app.py."""
    voice = dict(_voice_example())
    voice["microphone"] = None
    voice["input_device_index"] = None
    wanted = [
        (CODE_ROOT / "config.example.json", asdict(Config())),
        (CODE_ROOT / "voice" / "config.example.json", voice),
    ]
    written = []
    for path, data in wanted:
        path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        written.append(path.as_posix())
    return written


def copy_assets() -> bool:
    """Put the art next to the program when the user folder has none."""
    source = CODE_ROOT / "assets" / "pet"
    if not source.is_dir() or ASSETS_PATH == source:
        return False
    try:
        if ASSETS_PATH.is_dir() and any(ASSETS_PATH.iterdir()):
            return False
        ASSETS_PATH.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, ASSETS_PATH)
    except OSError:
        return False
    return True


def defaults(config, first_run: bool) -> bool:
    """Fill what a new build needs. Returns True when config changed."""
    before = (config.ai_api_key, config.brainy_mode, config.update_url, config.suggest_key)

    if first_run:
        # A key of the person who built the app must never ship. The owner key
        # of the suggestion inbox is for the owner only.
        config.ai_api_key = ""
        config.brainy_mode = False
        config.suggest_key = ""
    if not config.update_url.strip():
        info = _read(CODE_ROOT / "build_info.json")
        config.update_url = str(info.get("update_url") or "").strip()

    try:
        from voice import settings as voice_settings

        if voice_settings.is_first_run():
            example = _voice_example()
            if example:
                voice_settings.CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
                voice_settings.CONFIG_PATH.write_text(
                    json.dumps(example, indent=2) + "\n", encoding="utf-8"
                )
            # Never ship a microphone choice of another PC.
            voice_settings.save({"microphone": None, "input_device_index": None})
    except Exception as exc:  # noqa: BLE001
        print(f"Voice: cannot write the voice settings ({exc})")

    return before != (
        config.ai_api_key,
        config.brainy_mode,
        config.update_url,
        config.suggest_key,
    )


def ready_note() -> str:
    """One line for Settings: where the settings live."""
    return f"Settings: {CONFIG_PATH}"


__all__ = ["CONFIG_PATH", "copy_assets", "defaults", "generate_examples", "ready_note"]
