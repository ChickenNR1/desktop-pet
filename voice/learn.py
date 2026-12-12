"""Notes on how well the pet heard you.

One file per saved voice profile:

    voice/profiles/<name>.learning.jsonl

Each line says what the speech to text heard, who spoke, and how the pet
answered. The notes are local. Nothing is sent anywhere.

Look at the notes with:

    python -m voice.learn
    python -m voice.learn --profile Luis
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from . import settings


def _safe(name: str) -> str:
    clean = re.sub(r"[^a-z0-9_-]+", "_", (name or "unknown").strip().lower())
    return clean.strip("_") or "unknown"


def path_for(profile: str) -> Path:
    return settings.PROFILES / f"{_safe(profile)}.learning.jsonl"


def grade(text: str, handled: bool, ok: bool) -> tuple[str, float]:
    """How clear was the sentence, from the pet's point of view."""
    if not (text or "").strip():
        return "nothing heard", 0.0
    if not handled:
        return "not understood", 0.3
    if not ok:
        return "partly understood", 0.6
    return "understood", 1.0


def log(
    profile: str,
    text: str,
    *,
    handled: bool,
    ok: bool,
    message: str = "",
    language: str = "",
    speaker_score: float = 0.0,
    seconds: float = 0.0,
) -> dict | None:
    """Add one line to this profile's notes."""
    quality, score = grade(text, handled, ok)
    entry = {
        "time": time.strftime("%Y-%m-%d %H:%M:%S"),
        "profile": profile or "unknown",
        "text": (text or "").strip(),
        "language": language or "",
        "speaker_score": round(float(speaker_score or 0.0), 3),
        "seconds": round(float(seconds or 0.0), 2),
        "handled": bool(handled),
        "ok": bool(ok),
        "message": (message or "")[:200],
        "quality": quality,
        "score": score,
    }
    try:
        settings.PROFILES.mkdir(parents=True, exist_ok=True)
        with path_for(profile).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError:
        return None
    return entry


def rows(profile: str | None = None, limit: int | None = None) -> list[dict]:
    """Read the notes, oldest first."""
    if profile:
        files = [path_for(profile)]
    elif settings.PROFILES.exists():
        files = sorted(settings.PROFILES.glob("*.learning.jsonl"))
    else:
        files = []
    found: list[dict] = []
    for path in files:
        if not path.exists():
            continue
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                item = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                item.setdefault("profile", path.name.split(".")[0])
                found.append(item)
    found.sort(key=lambda item: str(item.get("time", "")))
    return found[-limit:] if limit else found


def summary(profile: str | None = None, limit: int | None = None) -> str:
    """A short report of the rough lines, per profile."""
    notes = rows(profile, limit)
    if not notes:
        return "No speech notes yet. Talk to the pet first."
    groups: dict[str, list[dict]] = {}
    for item in notes:
        groups.setdefault(str(item.get("profile") or "unknown"), []).append(item)
    lines: list[str] = []
    for name in sorted(groups):
        items = groups[name]
        clear = sum(1 for item in items if item.get("quality") == "understood")
        rough = [item for item in items if float(item.get("score", 1.0)) < 0.6]
        lines.append(
            f"{name}: {len(items)} heard, {clear} understood, {len(rough)} rough"
        )
        for item in rough[-3:]:
            words = item.get("text") or "(nothing)"
            lines.append(f"  {words} - {item.get('quality')}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Speech notes for the pet")
    parser.add_argument("--profile", help="only this saved voice")
    parser.add_argument("--limit", type=int, default=None, help="last N lines")
    parser.add_argument("--last", action="store_true", help="print single lines")
    args = parser.parse_args(argv)

    if not args.last:
        print(summary(args.profile, args.limit))
        return 0

    for item in rows(args.profile, args.limit):
        print(
            f"{item.get('time')}  {item.get('profile')}: "
            f"{item.get('text') or '(nothing)'}  "
            f"[{item.get('quality')}]"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
