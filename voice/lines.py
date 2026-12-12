"""The pet's spoken lines.

Short, casual, written the way people talk. Contractions, no robot wording.
English lives here, German in lines_de.py. The language comes from
config.json ("language": "en" or "de").
"""

from __future__ import annotations

import random

from . import lines_de

LINES: dict[str, list[str]] = {
    "hello": [
        "Hey, you're back!",
        "Oh! Hi there.",
        "There you are. I was starting to get bored.",
        "Hi. I missed you, a little.",
    ],
    "idle": [
        "So... what are we doing?",
        "I'm just gonna sit here, if that's okay.",
        "You know I can hear you, right?",
        "Mm. Cosy.",
        "I like this spot.",
        "Don't mind me.",
        "Kind of a quiet day, huh?",
    ],
    "happy": [
        "Ha! Nice one.",
        "Okay, that's actually great.",
        "Oh, I like that.",
        "Yes! Let's do it.",
    ],
    "sleepy": [
        "I'm gonna close my eyes for a bit.",
        "Five more minutes...",
        "So tired. Wake me if something happens.",
        "Mmh... sleepy.",
    ],
    "drag": [
        "Whoa! Easy there.",
        "Hey, put me down!",
        "Oh, we're flying. Okay.",
        "Careful, careful!",
    ],
    "wake": [
        "Yeah?",
        "I'm here.",
        "Mm? What's up?",
        "Listening.",
    ],
    "owner": [
        "Hey, it's you.",
        "Oh good, it's you.",
    ],
    "guest": [
        "Hm? You're not my human.",
        "Oh, hello. I don't know you.",
        "Hi... where's my human?",
    ],
    "unknown": [
        "Wait, who said that?",
        "Hm? Someone new.",
    ],
    "confused": [
        "Huh? I didn't catch that.",
        "Sorry, say that again?",
        "That one went right past me.",
        "I'm not sure what you mean.",
    ],
    "bye": [
        "Okay, see you in a bit.",
        "Bye. I'll be here.",
        "Night! Sleep well.",
    ],
}

BANKS = {"en": LINES, "de": lines_de.LINES}
_current = "en"
_last: dict[str, str] = {}


def set_language(language: str | None) -> None:
    """Pick the line language. Unknown languages fall back to English."""
    global _current
    code = (language or "en").lower().split("-")[0]
    _current = code if code in BANKS else "en"
    _last.clear()


def language() -> str:
    return _current


def pick(mood: str, avoid: str | None = None) -> str:
    """One line for a mood. It does not repeat the last one it used."""
    bank = BANKS[_current]
    options = bank.get(mood) or bank["idle"]
    last = avoid or _last.get(mood)
    fresh = [line for line in options if line != last] or list(options)
    line = random.choice(fresh)
    _last[mood] = line
    return line


def for_hello(name: str | None = None) -> str:
    base = pick("hello")
    if not name:
        return base
    if _current == "de":
        return f"{base} {name.capitalize()}!"
    if name.lower() in base.lower():
        return base
    return f"{base} {name.capitalize()}!"
