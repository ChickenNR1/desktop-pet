"""Turn a wake phrase into the token list the wake word model wants.

The model reads tokens, not words: "hey pet" becomes "▁HE Y ▁P ET".
This module does that for any phrase you put in config.json.
"""

from __future__ import annotations

from pathlib import Path

from . import settings

MARK = "\u2581"  # the word start mark used by the model


def _vocab(tokens_file: Path) -> dict[str, int]:
    vocab: dict[str, int] = {}
    for line in tokens_file.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.rsplit(" ", 1)
        if len(parts) == 2:
            vocab[parts[0]] = int(parts[1])
    return vocab


def encode_word(word: str, vocab: dict[str, str]) -> list[str] | None:
    """Greedy longest match, the way the tokenizer reads a word."""
    piece = MARK + word.upper()
    out: list[str] = []
    while piece:
        for size in range(min(len(piece), 12), 0, -1):
            chunk = piece[:size]
            if chunk in vocab:
                out.append(chunk)
                piece = piece[size:]
                break
        else:
            return None
    return out


def encode_phrase(phrase: str, tokens_file: Path) -> list[str] | None:
    vocab = _vocab(tokens_file)
    tokens: list[str] = []
    for word in phrase.replace("-", " ").split():
        part = encode_word(word, vocab)
        if part is None:
            return None
        tokens.extend(part)
    return tokens


def write_keywords_file(
    phrases: list[str], tokens_file: Path, target: Path
) -> list[str]:
    """Write the keywords file and say which phrases worked."""
    lines: list[str] = []
    ok: list[str] = []
    for phrase in phrases:
        name = "_".join(phrase.upper().replace("-", " ").split())
        tokens = encode_phrase(phrase, tokens_file)
        if not tokens:
            print(f"[voice] the wake word model cannot say '{phrase}', skipping")
            continue
        lines.append(" ".join(tokens) + " @" + name)
        ok.append(phrase)
    if not lines:
        raise RuntimeError("No usable wake word. Pick simpler words, like 'hey pet'.")
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ok


def strip_wake(text: str, phrases: list[str], cut: float = 0.75) -> str:
    """Drop the wake word at the start: 'Hey Pixel, open X' -> 'open X'.

    The text is often heard a little differently ('Hey Pixal'), so words are
    compared by similarity, not equality.
    """
    from difflib import SequenceMatcher

    words = (text or "").split()
    if not words:
        return text
    low = [_clean(w) for w in words]
    skip = 0
    for phrase in phrases:
        want = [_clean(w) for w in phrase.split()]
        if not want or len(want) > len(low):
            continue
        score = sum(
            SequenceMatcher(None, low[i], want[i]).ratio() for i in range(len(want))
        ) / len(want)
        if score >= cut:
            skip = max(skip, len(want))
    if not skip or skip >= len(words):
        return text
    return " ".join(words[skip:]).lstrip(" ,.!?-—")


def _clean(word: str) -> str:
    return word.strip(".,!?;:'\"()[]{}…-—").lower()


def wake_phrases(config: dict) -> list[str]:
    raw = str(config.get("wake_word", "hey pet"))
    phrases = [p.strip() for p in raw.replace("|", ",").split(",") if p.strip()]
    return phrases or ["hey pet"]


def build(config: dict | None = None) -> tuple[Path, list[str]]:
    """Build voice/keywords.txt from the config and return it."""
    cfg = config or settings.load()
    folder = settings.require(settings.model_dir(FOLDER_PREFIX), "The wake word model")
    tokens = folder / "tokens.txt"
    target = settings.HERE / "keywords.txt"
    phrases = write_keywords_file(wake_phrases(cfg), tokens, target)
    return target, phrases


FOLDER_PREFIX = "sherpa-onnx-kws"
