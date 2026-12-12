"""The ears.

One thread reads the mic. It listens for the wake word, then records the
command until you stop talking. It also says who was talking.
"""

from __future__ import annotations

import queue
import re
import threading
import time
from collections import deque
from typing import Callable

import numpy as np

from . import audio, keywords, settings

BLOCK = 0.1          # seconds per audio block
RATE = 16000

# A single small sound is not a follow-up. "Uh" or "okay" alone is noise.
FILLER = {
    "uh", "uhh", "um", "umm", "hmm", "hm", "mm", "mhm", "ah", "oh", "eh",
    "er", "erm", "you", "yeah", "yes", "no", "ok", "okay", "so", "and",
    "the", "a", "an", "i", "it", "is",
}


def _concrete(text: str) -> bool:
    """True when the words are more than a filler sound."""
    words = re.findall(r"[a-z\u00e4\u00f6\u00fc\u00df']+", (text or "").lower())
    if not words:
        return False
    if len(words) == 1 and words[0] in FILLER:
        return False
    return True


class Ear:
    def __init__(
        self,
        voice,
        speaker_id=None,
        transcriber=None,
        config: dict | None = None,
        on_command: Callable[[dict], None] | None = None,
        on_wake: Callable[[str], None] | None = None,
        on_language: Callable[[str], None] | None = None,
    ) -> None:
        self.cfg = config or settings.load()
        self.voice = voice
        self.speaker = speaker_id
        self.asr = transcriber
        self.on_command = on_command
        self.on_wake = on_wake
        self.on_language = on_language

        self._queue: queue.Queue[np.ndarray] = queue.Queue(maxsize=60)
        self._thread: threading.Thread | None = None
        self._stream = None
        self._device: int | None = None
        self._rate = RATE
        self._closed = threading.Event()
        self._paused = threading.Event()
        self._listening = False
        self.noise = 0.004
        self.peak_level = 0.0
        self._pre_roll: deque[np.ndarray] = deque(maxlen=20)
        self.wake = None
        self.error: str | None = None

    # ------------------------------------------------------------------ setup

    def _pick_device(self) -> int | None:
        import sounddevice as sd

        index = self.cfg.get("input_device_index")
        if index is not None:
            return int(index)
        wanted = self.cfg.get("microphone")
        if not wanted:
            return None
        for i, info in enumerate(sd.query_devices()):
            if info["max_input_channels"] > 0 and str(wanted).lower() in info["name"].lower():
                return i
        print(f"[voice] mic '{wanted}' not found, using the default one")
        return None

    def _open(self):
        import sounddevice as sd

        device = self._pick_device()
        self._device = device
        channels_kwargs = dict(channels=1, dtype="float32", blocksize=int(BLOCK * RATE), callback=self._callback)
        try:
            sd.check_input_settings(device=device, samplerate=RATE, channels=1, dtype="float32")
            self._rate = RATE
            return sd.InputStream(device=device, samplerate=RATE, **channels_kwargs)
        except Exception:
            pass
        # Some mics refuse 16 kHz. Take the device rate and resample.
        native = int(sd.query_devices(device, "input")["default_samplerate"])
        self._rate = native
        channels_kwargs["blocksize"] = int(BLOCK * native)
        return sd.InputStream(device=device, samplerate=native, **channels_kwargs)

    def _callback(self, indata, frames, time_info, status) -> None:
        if self._paused.is_set() or self._closed.is_set():
            return
        try:
            self._queue.put_nowait(indata[:, 0].copy())
        except queue.Full:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(indata[:, 0].copy())
            except queue.Full:
                pass

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="pet-ears", daemon=True)
        self._thread.start()

    # ------------------------------------------------------------------- loop

    def _run(self) -> None:
        try:
            self._stream = self._open()
            self._stream.start()
        except Exception as exc:
            self.error = f"No microphone: {exc}"
            print(f"[voice] {self.error}")
            return

        try:
            from .wake import WakeWord

            self.wake = WakeWord(self.cfg)
            print(f"[voice] listening for: {', '.join(self.wake.phrases)}")
        except Exception as exc:
            self.error = f"Wake word is off: {exc}"
            print(f"[voice] {self.error}")

        checked = 0
        warned = False
        while not self._closed.is_set():
            try:
                block = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            checked += 1
            level = audio.rms(block)
            self.peak_level = max(self.peak_level, level)
            if checked == 150 and not warned and self.peak_level < 0.0005:
                warned = True
                print(
                    "[voice] the mic is very quiet. If the wake word never works, "
                    "check the device: set 'microphone' in voice/config.json to part "
                    "of the right name. Run: python -m voice.enroll --list"
                )
            if self.wake is None:
                self._track_noise(level)
                continue
            if self._paused.is_set() or self.voice.is_speaking():
                self._drain()
                continue
            self._track_noise(level)
            self._pre_roll.append(block)
            hit = self.wake.accept(block, self._rate)
            if hit:
                self._handle_wake(hit)

        self._stop_stream()

    def _handle_wake(self, hit: str) -> None:
        self._listening = True
        try:
            if self.on_wake:
                self.on_wake(hit)
            if self.wake is not None:
                self.wake.reset()
            if self.cfg.get("chime", True):
                self.voice.play_chime()
            command = self._record(list(self._pre_roll))
            self._pre_roll.clear()
            if command is None:
                return
            result = self._understand(command)
            if self.on_command:
                self.on_command(result)
            self._follow_up()
        finally:
            self._listening = False
            if self.wake is not None:
                self.wake.reset()

    def _understand(self, command: np.ndarray) -> dict:
        """Who spoke, and what did they say."""
        label, score, best = "unknown", 0.0, None
        if self.speaker is not None:
            try:
                label, score, best = self.speaker.identify(command, self._rate)
            except Exception as exc:
                print(f"[voice] speaker check failed: {exc}")
        text = ""
        if self.asr is not None:
            try:
                text = self.asr.transcribe(command, self._rate)
            except Exception as exc:
                print(f"[voice] speech to text failed: {exc}")
        if text and self.wake is not None:
            # The wake word is still in the audio. The app wants the command only.
            text = keywords.strip_wake(text, self.wake.phrases)

        # Answer in the language that was spoken.
        heard_lang = str(getattr(self.asr, "last_language", "") or "").lower()
        if heard_lang and self.on_language:
            try:
                self.on_language(heard_lang)
            except Exception as exc:
                print(f"[voice] language switch failed: {exc}")

        result = {
            "text": text,
            "speaker": label,
            "score": round(score, 3),
            "best_match": best,
            "language": heard_lang,
            "seconds": round(command.size / self._rate, 2),
        }
        if not self.cfg.get("allow_guests", True) and label != "owner":
            result["text"] = ""
        return result

    # ------------------------------------------------------ follow-up turn

    def _follow_up(self) -> None:
        """Listen once more, without the wake word.

        The wait is short. If no clear words come in that time, the ears
        go back to the wake word and wait for the next call.
        """
        if not self.cfg.get("follow_up", True) or self.on_command is None:
            return
        try:
            window = max(0.5, float(self.cfg.get("follow_up_seconds", 2.0)))
            turns = max(0, int(self.cfg.get("follow_up_turns", 3)))
        except (TypeError, ValueError):
            window, turns = 2.0, 3

        for _ in range(turns):
            if self._closed.is_set() or not self._wait_until_quiet():
                return
            heard = self._wait_for_speech(window)
            if heard is None:
                return
            command = self._record(heard)
            if command is None:
                return
            result = self._understand(command)
            if not _concrete(str(result.get("text") or "")):
                return
            handled = True
            try:
                handled = self.on_command(result) is not False
            except Exception as exc:
                print(f"[voice] follow-up failed: {exc}")
                return
            if not handled:
                return

    def _wait_until_quiet(self, settle: float = 0.9, limit: float = 90.0) -> bool:
        """Wait for the pet's own answer to start and stop."""
        started = time.time()
        speaking_seen = False
        paused_since = None
        while time.time() - started < limit and not self._closed.is_set():
            try:
                speaking = bool(self.voice.is_speaking())
            except Exception:
                speaking = False
            if speaking:
                speaking_seen = True
                paused_since = None
            elif not speaking_seen and time.time() - started < settle:
                pass  # the answer may still be starting
            elif self._paused.is_set():
                if paused_since is None:
                    paused_since = time.time()
                elif time.time() - paused_since > 1.5:
                    self.resume()
                    return True
            else:
                return True
            time.sleep(0.06)
        return False

    def _wait_for_speech(self, window: float) -> list[np.ndarray] | None:
        """Return the first loud block within the window, or None."""
        frames: deque[np.ndarray] = deque(maxlen=6)
        started = time.time()
        while time.time() - started < window and not self._closed.is_set():
            try:
                block = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            frames.append(block)
            if audio.rms(block) > max(0.008, self.noise * 2.5):
                return list(frames)
        return None

    def _record(self, initial: list[np.ndarray] | None = None) -> np.ndarray | None:
        """Record until the speaker stops talking. `initial` is the pre-roll."""
        frames: list[np.ndarray] = list(initial or [])
        started = time.time()
        limit = float(self.cfg.get("listen_seconds", 6.0))
        silence_needed = float(self.cfg.get("silence_seconds", 0.6))
        quiet = 0.0
        spoke = False
        while time.time() - started < limit and not self._closed.is_set():
            try:
                block = self._queue.get(timeout=0.2)
            except queue.Empty:
                break
            level = audio.rms(block)
            frames.append(block)
            if level > max(0.008, self.noise * 2.5):
                spoke = True
                quiet = 0.0
            elif spoke:
                quiet += block.size / self._rate
                if quiet >= silence_needed:
                    break
        if not frames or not spoke:
            return None
        samples = np.concatenate(frames)
        if samples.size < self._rate * 0.35:
            return None
        return samples

    def _track_noise(self, level: float) -> None:
        if level < self.noise:
            self.noise = 0.9 * self.noise + 0.1 * level
        else:
            self.noise = 0.995 * self.noise + 0.005 * level

    def _drain(self) -> None:
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                return

    # ---------------------------------------------------------------- control

    def pause(self) -> None:
        self._paused.set()
        self._drain()

    def resume(self) -> None:
        self._drain()
        self._paused.clear()
        if self.wake is not None:
            self.wake.reset()

    @property
    def is_listening(self) -> bool:
        return self._listening

    @property
    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    @property
    def opened(self) -> bool:
        """True when the microphone stream is open."""
        return self._stream is not None

    @property
    def device(self) -> int | None:
        """The device index in use. None is the system default."""
        return self._device

    def shutdown(self) -> None:
        self._closed.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
        self._stop_stream()

    def _stop_stream(self) -> None:
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None
