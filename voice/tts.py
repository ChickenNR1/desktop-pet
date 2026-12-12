"""Natural voice for the pet.

Three engines, picked by the language in config.json:
- English: Kokoro, 54 voices.
- German:  Supertonic 3, 10 voices (Kokoro has no German).
- Any:     a Piper voice, if that is the model you downloaded.

All run on the CPU through sherpa-onnx. No API key, no GPU.

The output is warmed up a little so it does not sound like a phone menu:
small speed changes between sentences, short pauses, and a soft fade.
"""

from __future__ import annotations

import hashlib
import queue
import random
import re
import threading
import time
from pathlib import Path
from typing import Callable

import numpy as np
import sherpa_onnx

from . import audio, settings

# Speed change per mood. 1.0 is the plain voice.
MOOD_SPEED = {
    "neutral": 1.0,
    "happy": 1.06,
    "excited": 1.09,
    "sleepy": 0.9,
    "sad": 0.94,
    "annoyed": 1.03,
    "curious": 1.02,
}

VOICE_IDS: dict[str, int] = {
    "af_alloy": 0, "af_aoede": 1, "af_bella": 2, "af_heart": 3,
    "af_jessica": 4, "af_kore": 5, "af_nicole": 6, "af_nova": 7,
    "af_river": 8, "af_sarah": 9, "af_sky": 10,
    "am_adam": 11, "am_echo": 12, "am_eric": 13, "am_fenrir": 14,
    "am_liam": 15, "am_michael": 16, "am_onyx": 17, "am_puck": 18,
    "am_santa": 19,
    "bf_alice": 20, "bf_emma": 21, "bf_isabella": 22, "bf_lily": 23,
    "bm_daniel": 24, "bm_fable": 25, "bm_george": 26, "bm_lewis": 27,
    "ef_dora": 28, "em_alex": 29, "em_santa": 53, "ff_siwis": 30,
    "hf_alpha": 31, "hf_beta": 32, "hm_omega": 33, "hm_psi": 34,
    "if_sara": 35, "im_nicola": 36,
    "jf_alpha": 37, "jf_gongitsune": 38, "jf_nezumi": 39,
    "jf_tebukuro": 40, "jm_kumo": 41,
    "pf_dora": 42, "pm_alex": 43, "pm_santa": 44,
    "zf_xiaobei": 45, "zf_xiaoni": 46, "zf_xiaoxiao": 47, "zf_xiaoyi": 48,
    "zm_yunjian": 49, "zm_yunxi": 50, "zm_yunxia": 51, "zm_yunyang": 52,
}

# Bump this when the voice mapping or the render settings change, so old
# cached audio is not played with the wrong voice.
CACHE_VERSION = 3

_SENTENCE = re.compile(r"[^.!?;]+[.!?;]*")


def _folder(*names: str) -> Path | None:
    for name in names:
        path = settings.MODELS / name
        if path.exists():
            return path
    return None


def _first(folder: Path, pattern: str) -> Path | None:
    matches = sorted(folder.glob(pattern))
    return matches[0] if matches else None


class NaturalVoice:
    def __init__(self, config: dict | None = None) -> None:
        self.cfg = config or settings.load()
        language = str(self.cfg.get("language", "en")).lower()
        self.language = "en" if language.startswith("auto") else language
        self.speed = float(self.cfg.get("speed", 1.0))
        self.voice_name = str(self.cfg.get("voice", "af_heart"))
        self.engine = ""
        self.sample_rate = 24000
        self.path: Path | None = None
        # One loaded engine per language. Both stay in memory, so a switch
        # between English and German is instant.
        self._packs: dict[str, dict] = {}

        self._tts: sherpa_onnx.OfflineTts | None = None
        self._sid = 0
        self._queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._worker: threading.Thread | None = None
        self._stop = threading.Event()
        self._speaking = threading.Event()
        self._channel = None
        self._closed = False

        # Set by the owner (the pet app) if it wants to know.
        self.on_start: Callable[[], None] | None = None
        self.on_end: Callable[[], None] | None = None

        settings.ensure_folders()

    # ------------------------------------------------------------------ setup

    def load(self) -> None:
        """Load the model for the current language."""
        self._activate(self.language)

    def preload(self, languages: tuple[str, ...] = ("en", "de")) -> None:
        """Load more than one language, so switching never waits."""
        for language in languages:
            try:
                self._ensure(language)
            except Exception as exc:
                print(f"[voice] no {language} voice: {exc}")
        self._activate(self.language)

    def set_language(self, language: str) -> bool:
        """Switch the speaking language. Returns True when it changed."""
        code = (language or "en").lower().split("-")[0].split("_")[0]
        if code not in ("en", "de"):
            code = "en"
        if code == self.language and self._tts is not None:
            return False
        self._activate(code)
        return True

    def _ensure(self, language: str) -> dict:
        """Build (once) and return the engine pack for a language."""
        pack = self._packs.get(language)
        if pack is not None:
            return pack

        engines = ["supertonic", "vits"] if language.startswith("de") else ["kokoro", "supertonic"]
        wanted = str(self.cfg.get("engine") or "").lower()
        if wanted in ("kokoro", "supertonic", "vits"):
            engines = [wanted]

        errors: list[str] = []
        for engine in engines:
            try:
                folder = self._model_folder(engine)
                if folder is None:
                    errors.append(f"no {engine} model in voice/models")
                    continue
                tts = self._build(engine, folder)
                sid, name = self._resolve_voice(engine, tts, str(self.cfg.get("voice", "")))
                try:  # warm up, so the first real line is not slow
                    tts.generate("Mm.", sid=sid, speed=1.0)
                except Exception:
                    pass
                pack = {
                    "tts": tts,
                    "sid": sid,
                    "name": name,
                    "engine": engine,
                    "folder": folder,
                    "rate": int(tts.sample_rate),
                }
                self._packs[language] = pack
                return pack
            except Exception as exc:
                errors.append(f"{engine}: {exc}")
        raise RuntimeError(
            "No voice model found. Run: python -m voice.setup_models\n  "
            + "\n  ".join(errors)
        )

    def _activate(self, language: str) -> None:
        pack = self._ensure(language)
        self.language = language
        self._tts = pack["tts"]
        self._sid = pack["sid"]
        self.voice_name = pack["name"]
        self.engine = pack["engine"]
        self.path = pack["folder"]
        self.sample_rate = pack["rate"]

    def _model_folder(self, engine: str) -> Path | None:
        if engine == "kokoro":
            return _folder("kokoro-multi-lang-v1_0")
        if engine == "supertonic":
            return _folder("sherpa-onnx-supertonic-3-tts-int8-2026-05-11")
        return _folder("vits-piper-de_DE-thorsten-high")

    def _build(self, engine: str, folder: Path):
        threads = int(self.cfg.get("synth_threads", 2))
        if engine == "kokoro":
            kokoro = sherpa_onnx.OfflineTtsKokoroModelConfig(
                model=str(folder / "model.onnx"),
                voices=str(folder / "voices.bin"),
                tokens=str(folder / "tokens.txt"),
                data_dir=str(folder / "espeak-ng-data"),
                lexicon=str(folder / "lexicon-us-en.txt")
                if (folder / "lexicon-us-en.txt").exists()
                else "",
            )
            model = sherpa_onnx.OfflineTtsModelConfig(
                kokoro=kokoro, num_threads=threads, provider="cpu", debug=False
            )

        elif engine == "supertonic":
            supertonic = sherpa_onnx.OfflineTtsSupertonicModelConfig(
                duration_predictor=str(_first(folder, "*duration_predictor*.onnx")),
                text_encoder=str(_first(folder, "*text_encoder*.onnx")),
                vector_estimator=str(_first(folder, "*vector_estimator*.onnx")),
                vocoder=str(_first(folder, "*vocoder*.onnx")),
                tts_json=str(folder / "tts.json"),
                unicode_indexer=str(folder / "unicode_indexer.bin"),
                voice_style=str(folder / "voice.bin"),
            )
            model = sherpa_onnx.OfflineTtsModelConfig(
                supertonic=supertonic, num_threads=threads, provider="cpu", debug=False
            )

        else:  # vits / piper
            onnx = _first(folder, "*.onnx")
            if onnx is None:
                raise RuntimeError(f"no .onnx file in {folder}")
            data = folder / "espeak-ng-data"
            if not data.exists():
                # Piper voices expect espeak. Reuse the copy Kokoro brings.
                shared = settings.MODELS / "kokoro-multi-lang-v1_0" / "espeak-ng-data"
                data = shared if shared.exists() else data
            vits = sherpa_onnx.OfflineTtsVitsModelConfig(
                model=str(onnx),
                tokens=str(folder / "tokens.txt"),
                data_dir=str(data) if data.exists() else "",
            )
            model = sherpa_onnx.OfflineTtsModelConfig(
                vits=vits, num_threads=threads, provider="cpu", debug=False
            )

        return sherpa_onnx.OfflineTts(
            sherpa_onnx.OfflineTtsConfig(model=model, max_num_sentences=1)
        )

    def _resolve_voice(self, engine: str, tts, wanted: str) -> tuple[int, str]:
        if engine == "kokoro":
            if wanted in VOICE_IDS:
                return VOICE_IDS[wanted], wanted
            if wanted.isdigit() and int(wanted) < 54:
                return int(wanted), f"kokoro-{wanted}"
            if wanted:
                print(f"[voice] no voice called '{wanted}', using af_heart")
            return VOICE_IDS["af_heart"], "af_heart"

        if engine == "supertonic":
            count = max(1, int(tts.num_speakers))
            sid = int(wanted) if wanted.isdigit() else 0
            if sid >= count:
                print(f"[voice] voice {sid} does not exist, using 0")
                sid = 0
            return sid, f"supertonic-{sid}"

        return 0, "piper"

    def set_voice(self, name: str) -> None:
        """Switch voice. Kokoro names, or a number for Supertonic."""
        if self._tts is None:
            self.load()
        self._sid, self.voice_name = self._resolve_voice(self.engine, self._tts, name)

    def voice_names(self) -> list[str]:
        if self.engine == "kokoro":
            return sorted(VOICE_IDS, key=VOICE_IDS.get)
        if self.engine == "supertonic":
            return [f"supertonic-{i}" for i in range(int(self._tts.num_speakers))]
        return ["piper"]

    # ------------------------------------------------------------------ writing

    @staticmethod
    def _sentences(text: str) -> list[str]:
        text = text.replace("...", ",").replace("  ", " ").strip()
        parts = [p.strip() for p in _SENTENCE.findall(text) if p.strip()]
        if not parts:
            return [text] if text else []
        # Long sentences get split at commas so the voice takes a breath.
        out: list[str] = []
        for part in parts:
            if len(part) > 70 and "," in part:
                pieces = [p.strip() for p in part.split(",") if p.strip()]
                for i, piece in enumerate(pieces):
                    if i < len(pieces) - 1:
                        out.append(piece + ",")
                    else:
                        out.append(piece)
            else:
                out.append(part)
        return out

    def _cache_path(self, text: str, mood: str) -> Path:
        key = f"v{CACHE_VERSION}|{self.engine}|{self.voice_name}|{self.speed}|{mood}|{text}"
        name = hashlib.sha1(key.encode("utf-8")).hexdigest()[:20]
        return settings.CACHE / f"{name}.wav"

    def render(self, text: str, mood: str = "neutral") -> tuple[np.ndarray, int]:
        """Make the audio for a line. Cached, so a repeated line is instant."""
        if self._tts is None:
            self.load()
        cached = self._cache_path(text, mood)
        if cached.exists():
            try:
                return audio.read_wav(cached)
            except Exception:
                cached.unlink(missing_ok=True)

        base = self.speed * MOOD_SPEED.get(mood, 1.0)
        chunks: list[np.ndarray] = [audio.silence(random.uniform(0.03, 0.07), self.sample_rate)]
        rate = self.sample_rate

        for sentence in self._sentences(text):
            # A small, different speed for each sentence: less machine-like.
            speed = max(0.6, min(1.6, base * random.uniform(0.985, 1.02)))
            piece = self._tts.generate(sentence, sid=self._sid, speed=speed)
            samples = np.asarray(piece.samples, dtype=np.float32)
            rate = int(piece.sample_rate)
            if samples.size == 0:
                continue
            chunks.append(samples)
            if sentence.endswith((",", ";")):
                chunks.append(audio.silence(random.uniform(0.07, 0.12), rate))
            else:
                chunks.append(audio.silence(random.uniform(0.1, 0.2), rate))

        if len(chunks) == 1:
            return np.zeros(0, dtype=np.float32), rate

        merged = np.concatenate(chunks)
        # Slight pitch/duration drift between renders of the same line.
        drift = random.uniform(0.988, 1.012)
        if abs(drift - 1.0) > 0.002:
            merged = audio.resample(merged, rate, int(round(rate * drift)))
        merged = audio.fade(audio.normalize(merged, 0.9), rate, 10)
        try:
            audio.write_wav(cached, merged, rate)
        except OSError:
            pass
        return merged, rate

    # ------------------------------------------------------------------ playing

    def _play(self, samples: np.ndarray, rate: int, path: Path | None = None, notify: bool = True) -> None:
        self._stop.clear()
        if notify:
            self._speaking.set()
            if self.on_start:
                try:
                    self.on_start()
                except Exception:
                    pass
        try:
            if not self._play_pygame(samples, rate, path):
                self._play_sounddevice(samples, rate)
        finally:
            if notify:
                self._speaking.clear()
                if self.on_end:
                    try:
                        self.on_end()
                    except Exception:
                        pass

    def _play_pygame(self, samples: np.ndarray, rate: int, path: Path | None) -> bool:
        try:
            import pygame
        except Exception:
            return False
        try:
            if pygame.mixer.get_init() is None:
                pygame.mixer.init(frequency=rate, size=-16, channels=1, buffer=512)
            if path is not None and path.exists():
                sound = pygame.mixer.Sound(str(path))
            else:
                sound = pygame.mixer.Sound(
                    buffer=(np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
                )
            self._channel = sound.play()
            while self._channel is not None and self._channel.get_busy():
                if self._stop.is_set():
                    self._channel.stop()
                    break
                time.sleep(0.02)
            return True
        except Exception:
            return False

    def _play_sounddevice(self, samples: np.ndarray, rate: int) -> None:
        try:
            import sounddevice as sd

            sd.play(samples, rate)
            while True:
                if self._stop.is_set():
                    sd.stop()
                    break
                if sd.get_stream() is None or not sd.get_stream().active:
                    break
                time.sleep(0.02)
        except Exception as exc:
            print(f"[voice] cannot play audio: {exc}")

    # ------------------------------------------------------------------ public

    def say(self, text: str, mood: str = "neutral", blocking: bool = False) -> None:
        """Queue a line. Returns at once unless blocking=True."""
        text = (text or "").strip()
        if not text:
            return
        self._ensure_worker()
        self._queue.put((text, mood))
        if blocking:
            self._queue.join()

    def play_chime(self) -> None:
        """Two soft notes that say 'I am listening'."""
        rate = 22050
        notes = []
        for freq, length in ((880.0, 0.09), (1174.7, 0.11)):
            t = np.linspace(0.0, length, int(rate * length), endpoint=False)
            wave_data = np.sin(2 * np.pi * freq * t) * np.exp(-t * 18) * 0.25
            notes.append(wave_data.astype(np.float32))
        # The chime must not pause the ears: the command comes right after it.
        self._play(np.concatenate(notes), rate, notify=False)

    def stop(self) -> None:
        self._stop.set()
        while True:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                break
        if self._channel is not None:
            try:
                self._channel.stop()
            except Exception:
                pass
        try:
            import sounddevice as sd

            if sd.get_stream() is not None and sd.get_stream().active:
                sd.stop()
        except Exception:
            pass
        self._speaking.clear()

    def is_speaking(self) -> bool:
        return self._speaking.is_set() or not self._queue.empty()

    def warmup(self) -> None:
        try:
            self.render("Mm.", "neutral")
        except Exception:
            pass

    def shutdown(self) -> None:
        self._closed = True
        self.stop()
        if self._worker is not None:
            self._queue.put(("", "neutral"))
            self._worker.join(timeout=2)

    def _ensure_worker(self) -> None:
        if self._worker is not None and self._worker.is_alive():
            return
        self._worker = threading.Thread(target=self._work, name="pet-voice", daemon=True)
        self._worker.start()

    def _work(self) -> None:
        while not self._closed:
            text, mood = self._queue.get()
            try:
                if not text:
                    continue
                samples, rate = self.render(text, mood)
                if samples.size and not self._closed:
                    self._play(samples, rate, self._cache_path(text, mood))
            except Exception as exc:
                print(f"[voice] could not speak: {exc}")
            finally:
                self._queue.task_done()
