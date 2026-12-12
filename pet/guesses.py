"""Pick the name the user meant when the microphone heard it wrong.

"close steam" can arrive as "close seam" or "close seem". The pet cannot find
that name, so this module looks at what is running, what has a window, what is
installed and what the pet already knows. It scores every name against the
heard word and returns the closest one, or None.

The score has two parts: the plain letter match, and a match of the consonant
skeleton. The skeleton catches the usual speech to text slips, because the
vowels and a soft consonant often go wrong while the frame of the word stays
the same ("seem" and "steam" share the shape s-t-m).

`closest()` is only asked when the normal lookup found nothing, so a real name
is never replaced by a guess.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from . import apps, sites
from .commands import normalize

# A word shorter than this must match very well before the pet believes it.
SHORT_WORD = 5
SHORT_CUTOFF = 0.72
CUTOFF = 0.62
PLAIN_MIN = 0.55  # the letters must match this well before any guess is made
MARGIN = 0.04  # the best name must be this far ahead of the second one
SAME_START = 0.03  # a small bonus when both start with the same letter

# Sources, best first. A window on screen is the likely one for "close X".
BONUS = {
    "window": 0.18,
    "running": 0.06,
    "installed": 0.05,
    "steam": 0.05,
    "known": 0.03,
    "site": 0.0,
}
CACHE_SECONDS = 8.0  # one sentence can ask twice; do not scan twice


@dataclass(frozen=True)
class Guess:
    """A name that sounds like the heard word."""

    name: str  # the name to use, for example "steam"
    label: str  # what to show the user, for example "Steam"
    score: float
    source: str


def skeleton(word: str) -> str:
    """The frame of a word: drop vowels and double letters.

    `steam` and `seem` both give `stm`. `discord` gives `dscrd`.
    """
    text = normalize(word)
    if not text:
        return ""
    out = [text[0]]
    for char in text[1:]:
        if char in "aeiouy" or char == " ":
            continue
        if char == out[-1]:
            continue
        out.append(char)
    return "".join(out)


def _ratio(left: str, right: str) -> float:
    if not left or not right:
        return 0.0
    return SequenceMatcher(None, left, right).ratio()


def _now() -> float:
    return time.monotonic()


def score(heard: str, name: str) -> float:
    """How close the heard word is to this name. 1.0 is the same word."""
    word = normalize(heard)
    other = normalize(name)
    if not word or not other:
        return 0.0
    plain = _ratio(word, other)
    if plain < PLAIN_MIN:
        # Too far apart. A shared frame is not enough to act on.
        return 0.0
    # The skeleton part only helps words of a few letters. On longer names the
    # plain match already says enough, and the skeleton would add noise.
    frame = 0.0
    if len(word) >= 4 and len(other) >= 4:
        left, right = skeleton(word), skeleton(other)
        if len(left) >= 3 and len(right) >= 3 and abs(len(left) - len(right)) <= 1:
            frame = _ratio(left, right) * 0.92
    found = max(plain, frame)
    if word[0] == other[0]:
        found += SAME_START
    return min(found, 1.0)


def _steam_titles() -> dict[str, str]:
    try:
        return {key: value[1] for key, value in apps._steam_games().items()}
    except Exception:  # noqa: BLE001
        return {}


def _window_names() -> dict[str, str]:
    """Process names of the windows on screen."""
    try:
        from . import control

        windows = control._list_windows()
    except Exception:  # noqa: BLE001
        return {}
    found = {}
    for window in windows:
        if not window.exe:
            continue
        stem = Path(window.exe).stem
        key = normalize(stem)
        if key:
            found.setdefault(key, stem)
    return found


def _running_names() -> dict[str, str]:
    """Process names of the apps that are open, without the Windows parts."""
    try:
        from . import control

        processes = control._processes()
    except Exception:  # noqa: BLE001
        return {}
    skip = {name.lower() for name in control._NEVER_CLOSE}
    found = {}
    for exe in processes:
        if exe.lower() in skip:
            continue
        stem = Path(exe).stem
        key = normalize(stem)
        if len(key) < 4 or key.startswith("unins"):
            continue
        found.setdefault(key, stem)
    return found


def _installed_names() -> dict[str, str]:
    try:
        return {
            stem: stem
            for stem, _ in apps._shortcut_index()
            if stem and not stem.startswith("uninstall")
        }
    except Exception:  # noqa: BLE001
        return {}


_cache: tuple[float, list[tuple[str, str, str]]] | None = None


def candidates(fresh: bool = False) -> list[tuple[str, str, str]]:
    """(name, label, source) for everything the pet knows about."""
    global _cache
    now = _now()
    if not fresh and _cache is not None and now - _cache[0] < CACHE_SECONDS:
        return _cache[1]
    found: list[tuple[str, str, str]] = []
    known = {
        "running": _running_names(),
        "window": _window_names(),
        "installed": _installed_names(),
        "steam": _steam_titles(),
        "known": {key: key.title() for key in apps.ALIASES},
        "site": {key: key.title() for key in sites.SITES},
    }
    seen: set[str] = set()
    for source, names in known.items():
        for name, label in names.items():
            key = normalize(name)
            if not key or key in seen:
                continue
            seen.add(key)
            found.append((key, label or name, source))
    _cache = (now, found)
    return found


def closest(heard: str, limit: int = 6) -> Guess | None:
    """The name that sounds most like the heard word, or None."""
    word = normalize(heard)
    if len(word) < 3:
        return None
    scored: list[Guess] = []
    for name, label, source in candidates():
        if name == word:
            # The exact name is the best guess, when the lookup still missed it.
            scored.append(Guess(name, label, 1.0, source))
            continue
        base = score(word, name)
        if base <= 0:
            continue
        scored.append(Guess(name, label, base + BONUS.get(source, 0.0), source))
    if not scored:
        return None
    scored.sort(key=lambda item: (-item.score, len(item.name)))
    best = scored[0]
    cutoff = SHORT_CUTOFF if len(word) < SHORT_WORD else CUTOFF
    if best.score < cutoff:
        return None
    if len(scored) > 1 and best.score - scored[1].score < MARGIN:
        return None
    return best


def explain(guess: Guess, heard: str) -> str:
    """One short line about a guess, or "" when nothing was guessed."""
    if not guess:
        return ""
    return f"I heard {normalize(heard)}. "
