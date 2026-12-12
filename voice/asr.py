"""Speech to text for commands, after the wake word.

Two engines, both on the CPU:

* Parakeet (int8) for everyday use: 25 European languages, quick, accurate.
* Whisper as the fallback when Parakeet is not installed.

With auto=True the transcriber finds the language of the sentence and says
which one it heard, so the voice can answer in the same language.
"""

from __future__ import annotations

import numpy as np
import sherpa_onnx

from . import audio, settings

SPOKEN = ("en", "de")   # languages the pet can also speak

# Small word lists, only to guess the language of a short command.
GERMAN = {
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "einem", "eines",
    "und", "ich", "du", "bitte", "danke", "nicht", "ist", "sind", "mach", "mache", "kann",
    "kannst", "hast", "gerne", "mal", "noch", "schon", "öffne", "oeffne", "schließe",
    "starte", "zeige", "aus", "mit", "für", "auf", "wie", "wo", "wer", "warum",
    "hallo", "nein", "ja", "bisschen", "etwas", "mehr", "weniger", "jetzt", "später",
    "dann", "auch", "aber", "spreche", "sprechen", "sprich", "deutsch", "englisch",
    "licht", "rechner", "musik", "uhr", "zeit", "morgen", "heute", "fenster", "laut",
    "leise", "anfangen", "beenden", "schließen", "öffnen", "sag", "sagt", "möchte",
}
ENGLISH = {
    "the", "open", "close", "turn", "on", "off", "light", "lights", "please", "hello",
    "hi", "hey", "what", "time", "is", "it", "my", "me", "you", "and", "can", "could",
    "would", "a", "an", "to", "of", "up", "down", "play", "music", "sorry", "yes", "no",
    "thanks", "thank", "show", "start", "stop", "now", "more", "less", "please",
}
UMLAUTS = "äöüß"


class Transcriber:
    def __init__(self, language: str = "en", auto: bool = False, engine: str | None = None,
                 threads: int = 2) -> None:
        self.auto = auto or str(language).lower().startswith("auto")
        self.language = "en" if self.auto else _code(language) or "en"
        self.engine = self._pick_engine(engine)
        if self.engine == "parakeet":
            self._recognizer = self._parakeet(threads)
        else:
            self._recognizer = self._whisper(threads)
        self.last_language = "" if self.auto else self.language

    # ------------------------------------------------------------- engines
    @staticmethod
    def _pick_engine(engine: str | None) -> str:
        wanted = str(engine or "").lower()
        if wanted in ("parakeet", "whisper"):
            return wanted
        return "parakeet" if (settings.MODELS / PARAKEET_NAME).exists() else "whisper"

    def _parakeet(self, threads: int):
        folder = settings.MODELS / PARAKEET_NAME
        return sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=str(_pick(folder, "encoder*.onnx")),
            decoder=str(_pick(folder, "decoder*.onnx")),
            joiner=str(_pick(folder, "joiner*.onnx")),
            tokens=str(folder / "tokens.txt"),
            model_type="nemo_transducer",
            decoding_method="greedy_search",
            num_threads=threads,
        )

    def _whisper(self, threads: int):
        folder = self._folder()
        return sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=str(_pick(folder, "*encoder*.onnx")),
            decoder=str(_pick(folder, "*decoder*.onnx")),
            tokens=str(_pick(folder, "*tokens.txt")),
            language="" if self.auto else self.language,
            task="transcribe",
            num_threads=threads,
        )

    def _folder(self):
        # whisper-small is the one that reads English and German well.
        if self.auto or not self.language.startswith("en"):
            order = ("sherpa-onnx-whisper-small", "sherpa-onnx-whisper-tiny")
        else:
            order = ("sherpa-onnx-whisper-small", "sherpa-onnx-whisper-tiny.en")
        for name in order:
            path = settings.MODELS / name
            if path.exists():
                return path
        raise RuntimeError(
            "The speech to text model is missing. Run: python -m voice.setup_models"
        )

    # -------------------------------------------------------------- words
    def transcribe(self, samples: np.ndarray, rate: int = 16000) -> str:
        if rate != 16000:
            samples = audio.resample(samples, rate, 16000)
        if samples.size < 1600:
            return ""
        stream = self._recognizer.create_stream()
        stream.accept_waveform(16000, np.ascontiguousarray(samples, dtype=np.float32))
        self._recognizer.decode_stream(stream)
        text = str(stream.result.text).strip()
        if self.auto:
            heard = _code(str(getattr(stream.result, "lang", "") or ""))
            if heard and heard in SPOKEN:
                self.last_language = heard
            else:
                self.last_language = guess_language(text, self.last_language or self.language)
        return text


def guess_language(text: str, fallback: str = "en") -> str:
    """Which language is this sentence in? Small word lists, good enough here."""
    low = (text or "").lower()
    if not low:
        return fallback
    if any(ch in low for ch in UMLAUTS):
        return "de"
    words = [w.strip(".,!?;:'\"()") for w in low.split()]
    german = sum(1 for w in words if w in GERMAN)
    english = sum(1 for w in words if w in ENGLISH)
    if german >= 2 and german > english:
        return "de"
    if german > english and not english:
        return "de"
    if english > german:
        return "en"
    return fallback


def _code(language: str) -> str:
    return (language or "").split("-")[0].split("_")[0].lower()


def _pick(folder, pattern: str):
    """Prefer the int8 file: it is smaller and just as clear for commands."""
    matches = sorted(folder.glob(pattern))
    if not matches:
        raise RuntimeError(f"Missing {pattern} in {folder}")
    int8 = [m for m in matches if "int8" in m.name]
    return (int8 or matches)[0]


PARAKEET_NAME = "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"
