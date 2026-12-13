"""Load the sprite sheets from assets/pet.

The art contract is in assets/pet/README.md: 256x256 frames in one
horizontal strip per animation.
"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path

FRAME = 256
STATES = ("idle", "walk", "sleep", "drag")
EXPECTED_FRAMES = {"idle": 4, "walk": 6, "sleep": 6, "drag": 1}
BUILTIN = "built-in"  # the pet that is drawn in code, with no PNG sheets


def _crop(master: tk.Misc, sheet: tk.PhotoImage, index: int) -> tk.PhotoImage:
    image = tk.PhotoImage(master=master, width=FRAME, height=FRAME)
    left = index * FRAME
    master.tk.call(
        str(image), "copy", str(sheet),
        "-from", left, 0, left + FRAME, FRAME,
        "-to", 0, 0,
    )
    return image


def _split(master: tk.Misc, path: Path) -> list[tk.PhotoImage]:
    sheet = tk.PhotoImage(master=master, file=str(path))
    count = sheet.width() // FRAME
    if count <= 0:
        return []
    return [_crop(master, sheet, index) for index in range(count)]


def pet_folders(root: Path) -> list[str]:
    """Names of the folders under `root` that hold sheets, sorted by name."""
    try:
        entries = sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name)
    except OSError:
        return []
    return [
        folder.name
        for folder in entries
        if any((folder / f"{name}-sheet.png").is_file() for name in STATES)
    ]


def sprite_names(root: Path) -> list[str]:
    """Every sprite the settings window offers: the built-in pet, then the folders."""
    return [BUILTIN, *pet_folders(root)]


def resolve_sprite(root: Path, wanted: str) -> tuple[str, Path | None]:
    """Find the art for `wanted`.

    The folder is None for the built-in drawn pet. An empty or unknown name
gives the built-in pet, so a bad name in the config never stops the pet.
    """
    if not wanted or wanted == BUILTIN:
        return BUILTIN, None
    if wanted in pet_folders(root):
        return wanted, root / wanted
    return BUILTIN, None


def load_frames(master: tk.Misc, folder: Path) -> dict[str, list[tk.PhotoImage]]:
    """Load every sheet that exists. Missing or broken sheets are skipped."""
    found: dict[str, list[tk.PhotoImage]] = {}
    for name in STATES:
        sheet_path = folder / f"{name}-sheet.png"
        single_path = folder / f"{name}.png"
        try:
            if sheet_path.is_file():
                frames = _split(master, sheet_path)
                if frames:
                    found[name] = frames
            elif single_path.is_file():
                found[name] = [tk.PhotoImage(master=master, file=str(single_path))]
        except tk.TclError:
            continue
    return found
