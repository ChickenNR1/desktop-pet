"""Deutsche Sätze für das Haustier.

Kurz und locker, wie man wirklich redet. Einfach ändern oder ergänzen.
"""

from __future__ import annotations

LINES: dict[str, list[str]] = {
    "hello": [
        "Hey, du bist ja wieder da!",
        "Oh! Hallo.",
        "Da bist du ja. Ich war schon ganz gelangweilt.",
        "Hi. Ich hab dich ein bisschen vermisst.",
    ],
    "idle": [
        "Und, was machen wir?",
        "Ich bleib einfach hier sitzen, ja?",
        "Du weißt schon, dass ich zuhören kann?",
        "Mmh. Gemütlich hier.",
        "Ich mag diesen Platz.",
        "Lass mich einfach hier.",
        "Ziemlich ruhiger Tag, hm?",
    ],
    "happy": [
        "Ha! Nicht schlecht.",
        "Okay, das ist echt gut.",
        "Oh, das gefällt mir.",
        "Ja! Los, machen wir das.",
    ],
    "sleepy": [
        "Ich mach die Augen kurz zu.",
        "Nur noch fünf Minuten ...",
        "So müde. Weck mich, wenn was ist.",
        "Mmh ... schläfrig.",
    ],
    "drag": [
        "Woa! Immer langsam.",
        "Hey, stell mich ab!",
        "Oh, wir fliegen. Okay.",
        "Vorsichtig, vorsichtig!",
    ],
    "wake": [
        "Ja?",
        "Ich bin da.",
        "Mm? Was gibt's?",
        "Ich höre.",
    ],
    "owner": [
        "Hey, du bist es.",
        "Oh gut, du bist es.",
    ],
    "guest": [
        "Hm? Du bist nicht mein Mensch.",
        "Oh, hallo. Dich kenne ich nicht.",
        "Hi ... wo ist mein Mensch?",
    ],
    "unknown": [
        "Warte, wer war das?",
        "Hm? Jemand Neues.",
    ],
    "confused": [
        "Hä? Das hab ich nicht verstanden.",
        "Wie bitte? Noch mal.",
        "Das ging komplett an mir vorbei.",
        "Ich glaub, ich hab dich nicht verstanden.",
    ],
    "bye": [
        "Okay, bis gleich.",
        "Tschüss. Ich bin hier.",
        "Nacht! Schlaf gut.",
    ],
}
