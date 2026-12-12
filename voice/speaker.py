"""Who is talking: the pet's owner, or someone else.

Uses a speaker embedding model: every voice becomes a point in space.
Your saved voice is the reference. Closer than the threshold means "it's you".
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import sherpa_onnx

from . import audio, settings

MODEL_NAME = "nemo_en_titanet_small.onnx"


class SpeakerID:
    def __init__(self, config: dict | None = None) -> None:
        self.cfg = config or settings.load()
        self.threshold = float(self.cfg.get("speaker_threshold", 0.6))
        model = settings.MODELS / MODEL_NAME
        if not model.exists():
            raise RuntimeError(
                f"Speaker model is missing ({MODEL_NAME}). Run: python -m voice.setup_models"
            )
        self._extractor = self._build(model)
        self.dim = int(self._extractor.dim)

    @staticmethod
    def _build(model: Path):
        try:
            cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=str(model), num_threads=1, debug=False, provider="cpu"
            )
        except TypeError:
            cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                model=str(model), num_threads=1
            )
        return sherpa_onnx.SpeakerEmbeddingExtractor(cfg)

    # ------------------------------------------------------------------ core

    def embed(self, samples: np.ndarray, rate: int = 16000) -> np.ndarray | None:
        """A unit vector that describes the voice in these samples."""
        if rate != 16000:
            samples = audio.resample(samples, rate, 16000)
        samples = np.ascontiguousarray(samples, dtype=np.float32)
        if samples.size < 16000 * 0.4:
            return None
        stream = self._extractor.create_stream()
        stream.accept_waveform(16000, samples)
        stream.input_finished()
        if not self._extractor.is_ready(stream):
            return None
        vector = np.asarray(self._extractor.compute(stream), dtype=np.float32)
        norm = float(np.linalg.norm(vector))
        if norm < 1e-9:
            return None
        return vector / norm

    @staticmethod
    def similarity(a: np.ndarray, b: np.ndarray) -> float:
        return float(np.dot(a, b))

    # ------------------------------------------------------------- profiles

    def profiles(self) -> dict[str, np.ndarray]:
        out: dict[str, np.ndarray] = {}
        if not settings.PROFILES.exists():
            return out
        for path in settings.PROFILES.glob("*.json"):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                vector = np.asarray(data["embedding"], dtype=np.float32)
                norm = float(np.linalg.norm(vector))
                if norm > 1e-9:
                    out[str(data.get("name", path.stem))] = vector / norm
            except Exception:
                continue
        return out

    def enroll(self, name: str, clips: list[np.ndarray], rate: int = 16000) -> float:
        """Save a voice. Returns how alike the clips were (1.0 = same voice)."""
        vectors = [v for v in (self.embed(c, rate) for c in clips) if v is not None]
        if not vectors:
            raise ValueError("No usable audio. Speak longer and louder.")
        mean = np.mean(vectors, axis=0)
        norm = float(np.linalg.norm(mean))
        if norm < 1e-9:
            raise ValueError("The clips were too quiet to read.")
        mean = mean / norm
        spread = float(np.mean([self.similarity(mean, v) for v in vectors]))
        settings.PROFILES.mkdir(parents=True, exist_ok=True)
        path = settings.PROFILES / f"{name.lower().replace(' ', '_')}.json"
        path.write_text(
            json.dumps(
                {
                    "name": name,
                    "clips": len(vectors),
                    "dim": int(mean.size),
                    "self_score": round(spread, 3),
                    "embedding": [round(float(x), 6) for x in mean],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return spread

    def identify(
        self, samples: np.ndarray, rate: int = 16000
    ) -> tuple[str, float, str | None]:
        """Return (label, score, best_name).

        label is the saved name when the voice matches, else 'unknown'.
        """
        vector = self.embed(samples, rate)
        if vector is None:
            return "unknown", 0.0, None
        best_name: str | None = None
        best = 0.0
        for name, ref in self.profiles().items():
            score = self.similarity(vector, ref)
            if score > best:
                best, best_name = score, name
        if best_name is not None and best >= self.threshold:
            return best_name, best, best_name
        return "unknown", best, best_name

    def describe(self) -> str:
        profiles = self.profiles()
        if not profiles:
            return "no saved voices yet"
        return ", ".join(sorted(profiles))
