"""Tell a person why the voice part fails with "Failed to start embedded python
interpreter".

That message comes from the Python installer, not from this pet. It shows when
the voice part starts a Python whose files are missing. The usual causes:

- the person installed the "embeddable package", an unpacked folder that is
  not an install and has no pip,
- the person unpacked the "Windows installer" (.exe) as if it were a zip,
- a normal install was removed or broken.

The pet does not need Python. Only the voice part does. This module writes one
short note with the download link and starts Notepad on it.

    DesktopPet.exe --fix-python
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

PAGE = "https://www.python.org/downloads/"


def program_folder(frozen: bool, root: Path) -> Path:
    """The folder the voice part starts Python from."""
    if not frozen:
        return root
    # PyInstaller one-file builds put the voice packages in _internal.
    inner = root / "_internal"
    if inner.is_dir():
        return inner
    return root


def present(folder: Path) -> list[str]:
    """The files the voice part needs, marked with yes or no."""
    wanted = ["python.exe", "pythonw.exe", "voice", "tcl86t.dll"]
    out = []
    for name in wanted:
        found = (folder / name).exists()
        out.append(f"{'yes' if found else 'NO '}  {name}")
    return out


def split_path(path: Path, width: int = 70) -> list[str]:
    """Fold a long path over two or three lines, so Notepad shows it all."""
    parts = str(path).split("\\")
    lines: list[str] = []
    line = ""
    for index, part in enumerate(parts):
        piece = part + ("\\" if index < len(parts) - 1 else "")
        if line and len(line) + len(piece) > width:
            lines.append(line)
            line = "        " + piece
        else:
            line += piece
    if line:
        lines.append(line)
    return lines


def note(frozen: bool, root: Path) -> str:
    folder = program_folder(frozen, root)
    lines = [
        "DESKTOP PET: THE VOICE PART CANNOT START PYTHON",
        "",
        "The message \"Failed to start embedded python interpreter\" comes from",
        "the Python installer, not from the pet. The pet and its commands work",
        "without it. Only the ears (the microphone part) need a Python install.",
        "",
        "HOW TO FIX IT",
        "",
        "1. Open this page in your browser:",
        f"   {PAGE}",
        "2. Press the big yellow \"Download Python\" button.",
        "   Do not take the \"Windows embeddable package\". It is not an install.",
        "3. Double click the file you downloaded. It ends with .exe.",
        "4. At the bottom of the first window, tick \"Add python.exe to PATH\".",
        "5. Press \"Install Now\" and wait.",
        "6. Close the pet and start it again from the desktop.",
        "",
        "WHAT THE PET LOOKS FOR",
        "",
        "Folder on this PC:",
        *split_path(folder),
        *present(folder),
        "",
        "Send this text to the person who gave you the pet if it still fails.",
    ]
    return "\n".join(lines) + "\n"


def fix(frozen: bool, root: Path) -> Path | None:
    """Write the note and open it in Notepad. Returns the path."""
    home = Path(os.environ.get("PET_HOME") or Path.home() / "DesktopPet")
    path = home / "fix the voice.txt"
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(note(frozen, root), encoding="utf-8")
    except OSError:
        return None
    try:
        subprocess.Popen(["notepad.exe", str(path)], close_fds=True)
    except OSError:
        pass
    return path
