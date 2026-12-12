"""Wake word: 'hey pet' wakes the ears, like an Echo.

Runs on small audio blocks as they arrive from the mic, all on the CPU.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import sherpa_onnx

from . import keywords, settings

FOLDER_PREFIX = "sherpa-onnx-kws"


class WakeWord:
    def __init__(self, config: dict | None = None) -> None:
        self.cfg = config or settings.load()
        folder = settings.require(settings.model_dir(FOLDER_PREFIX), "The wake word model")
        keyword_file, self.phrases = keywords.build(self.cfg)

        self._kws = sherpa_onnx.KeywordSpotter(
            tokens=str(folder / "tokens.txt"),
            encoder=str(_pick(folder, "*encoder*.onnx")),
            decoder=str(_pick(folder, "*decoder*.onnx")),
            joiner=str(_pick(folder, "*joiner*.onnx")),
            keywords_file=str(keyword_file),
            num_threads=1,
            keywords_score=float(self.cfg.get("wake_score", 1.0)),
            keywords_threshold=float(self.cfg.get("wake_threshold", 0.25)),
        )
        self._stream = self._kws.create_stream()

    def accept(self, samples: np.ndarray, rate: int = 16000) -> str | None:
        """Feed audio. Returns the wake word when it is heard, else None."""
        if rate != 16000:
            from . import audio

            samples = audio.resample(samples, rate, 16000)
        if samples.size == 0:
            return None
        self._stream.accept_waveform(16000, np.ascontiguousarray(samples, dtype=np.float32))
        heard: str | None = None
        while self._kws.is_ready(self._stream):
            self._kws.decode_stream(self._stream)
            result = self._kws.get_result(self._stream)
            if result:
                heard = str(result)
                self._kws.reset_stream(self._stream)
                break
        return heard

    def reset(self) -> None:
        try:
            self._kws.reset_stream(self._stream)
        except Exception:
            self._stream = self._kws.create_stream()


def _pick(folder: Path, pattern: str) -> Path:
    matches = sorted(folder.glob(pattern))
    if not matches:
        raise RuntimeError(f"Missing {pattern} in {folder}")
    int8 = [m for m in matches if "int8" in m.name]
    return (int8 or matches)[0]
