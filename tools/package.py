"""Make the public download of the pet: one zip with no personal files.

Run it from the project folder:

    python tools/package.py            # write dist/desktop-pet-<version>-source.zip
    python tools/package.py --check    # only look for personal data

The zip holds the code, the art, the example settings and the docs. It leaves
out `config.json` (the real one has your API key), `voice/config.json` (it may
name your microphone), the logs, the speech notes, the saved voices, the voice
models (they are large; each user runs `python -m voice.setup_models`) and the
concept pictures.

The script reads the files it is about to pack and stops if it finds an API
key, a Windows user path or an email address.
"""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

# Files at the top of the project.
TOP_FILES = [
    "run_pet.py",
    "README.md",
    "version.json",
    "config.example.json",
    "update.example.json",
    "launcher_app.py",
    "APP-README.txt",
]
# Small files from other folders.
EXTRA_FILES = [
    "voice/requirements.txt",
    "voice/README.md",
    "voice/config.example.json",
    "tools/package.py",
    "tools/build_app.py",
]
# Every .py file of these folders goes in.
CODE_FOLDERS = ["pet", "voice"]
ART_FOLDER = "assets/pet"
ART_SKIP = {"concepts"}  # a design sheet, not part of the app

# Never pack these, even if a rule above matches them.
DENY_FILES = {"config.json", "voice/config.json"}
DENY_PARTS = {
    "__pycache__",
    ".cloud-attachments",
    ".git",
    "models",
    "cache",
    "profiles",
    "logs",
    "data",
    "dist",
}

TEXT_SUFFIXES = {".py", ".md", ".json", ".txt", ".cmd", ".bat", ".ps1", ".css", ".html"}
PATTERNS = [
    (re.compile(r"AIza[0-9A-Za-z_\-]{30,}"), "Google API key"),
    (re.compile(r"gsk_[0-9A-Za-z]{20,}"), "Groq API key"),
    (re.compile(r"sk-[0-9A-Za-z]{20,}"), "API key"),
    (re.compile(r"[A-Za-z]:\\Users\\[A-Za-z0-9._-]+", re.IGNORECASE), "Windows user path"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]{2,}"), "email address"),
]


def _own_secrets() -> list[str]:
    """The owner key of the suggestion inbox, so the scan can look for it."""
    found = []
    for base in (ROOT, ROOT / ".secrets"):
        for name in ("suggest_key.txt",):
            try:
                text = (base / name).read_text(encoding="utf-8").strip()
            except OSError:
                continue
            if len(text) > 8:
                found.append(text)
    try:
        data = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
        key = str(data.get("suggest_key") or "").strip()
        if len(key) > 8:
            found.append(key)
    except (OSError, json.JSONDecodeError):
        pass
    return found


def denied(rel: str) -> bool:
    if rel in DENY_FILES:
        return True
    parts = rel.split("/")
    if any(part in DENY_PARTS for part in parts):
        return True
    return rel.endswith((".learning.jsonl", ".pyc", ".log"))


def collect() -> list[str]:
    """Every relative path that goes in the zip."""
    found: list[str] = []
    for name in TOP_FILES + EXTRA_FILES:
        if (ROOT / name).is_file():
            found.append(name)
    for folder in CODE_FOLDERS:
        base = ROOT / folder
        if base.is_dir():
            for path in sorted(base.glob("*.py")):
                found.append(path.relative_to(ROOT).as_posix())
    art = ROOT / ART_FOLDER
    if art.is_dir():
        for path in sorted(art.rglob("*")):
            if path.is_file():
                found.append(path.relative_to(ROOT).as_posix())

    wanted = []
    for rel in found:
        if denied(rel):
            continue
        parts = rel.split("/")
        if rel.startswith(ART_FOLDER + "/") and parts[2] in ART_SKIP:
            continue
        wanted.append(rel)
    return sorted(set(wanted))


def _own_key() -> str:
    """The API key in this copy, so the scan can look for it."""
    real = ROOT / "config.json"
    try:
        data = json.loads(real.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    value = data.get("ai_api_key") if isinstance(data, dict) else ""
    return str(value or "").strip()


def personal_data(files: list[str]) -> list[str]:
    """Problems found in the files that would go in the zip."""
    problems = []
    key = _own_key()
    secrets = _own_secrets()
    for rel in files:
        path = ROOT / rel
        if path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            problems.append(f"{rel}: cannot read ({exc})")
            continue
        if key and len(key) > 8 and key in text:
            problems.append(f"{rel}: holds your API key")
        if any(item in text for item in secrets):
            problems.append(f"{rel}: holds your suggestion inbox key")
        for pattern, what in PATTERNS:
            if pattern.search(text):
                problems.append(f"{rel}: looks like a {what}")
    return problems


def version() -> str:
    try:
        data = json.loads((ROOT / "version.json").read_text(encoding="utf-8"))
        return str(data["version"]).strip()
    except (OSError, json.JSONDecodeError, KeyError):
        return "0.0"


def build(files: list[str]) -> Path:
    number = version()
    top = f"desktop-pet-{number}"
    DIST.mkdir(exist_ok=True)
    out = DIST / f"{top}-source.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for rel in files:
            archive.write(ROOT / rel, f"{top}/{rel}")
    return out


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    check_only = "--check" in args

    files = collect()
    print(f"{len(files)} files:")
    for rel in files:
        print("  " + rel)

    problems = personal_data(files)
    if problems:
        print("\nSTOP. These files hold personal data:")
        for item in problems:
            print("  " + item)
        return 1
    print("\nNo API key, user path or email address in these files.")

    if check_only:
        return 0

    out = build(files)
    size = out.stat().st_size / 1_000_000
    print(f"Made {out.relative_to(ROOT).as_posix()} ({size:.2f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
