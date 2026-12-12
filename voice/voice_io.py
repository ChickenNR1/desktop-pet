"""The pet's voice and ears in one object.

Other parts of the pet only need this file:

    from voice import Voice

    pet = Voice(on_command=my_handler)
    pet.start()
    pet.say("Hey, you're back!")
    pet.say_line("happy")
    if pet.is_speaking():
        ...  # move the mouth
"""

from __future__ import annotations

import threading
import time
from typing import Callable

from . import lines, settings
from .tts import NaturalVoice


class Voice:
    def __init__(
        self,
        on_command: Callable[[dict], None] | None = None,
        on_wake: Callable[[str], None] | None = None,
        config: dict | None = None,
        listen: bool = True,
    ) -> None:
        self.cfg = config or settings.load()
        setting = str(self.cfg.get("language", "en")).lower()
        self.auto_language = setting.startswith("auto")
        self.language = "en" if self.auto_language else setting
        lines.set_language(self.language)
        self.voice = NaturalVoice(self.cfg)
        self.on_command = on_command or self._print_command
        self.on_wake = on_wake

        self.speaker = None
        self.transcriber = None
        self.ear = None
        self.error: str | None = None
        self.downloading: str = ""  # the voice files are still coming

        self._listen = listen
        self._started = False
        self._muted = False
        self._resume_timer: threading.Timer | None = None
        self.owner_name: str | None = None

    # ------------------------------------------------------------------ setup

    def start(self, wait: bool = False) -> None:
        """Load the models in the background and open the ears."""
        if self._started:
            return
        self._started = True
        if wait:
            self._boot()
        else:
            threading.Thread(target=self._boot, name="pet-voice-boot", daemon=True).start()

    def _boot(self) -> None:
        from . import download_models, settings

        if not settings.model_dir("kokoro") and download_models.needed():
            # A new app has no voice files yet. Get them in the background.
            self.downloading = "Downloading the voice."
            print("[voice] the voice files are missing: downloading them now")
            try:
                download_models.start()
            except Exception as exc:  # noqa: BLE001
                print(f"[voice] cannot start the download: {exc}")
            for _ in range(240):
                if settings.model_dir("kokoro"):
                    break
                if not download_models.running():
                    break
                time.sleep(1.0)
            self.downloading = "Downloaded." if settings.model_dir("kokoro") else "Unfinished."
        try:
            self.voice.load()
        except Exception as exc:
            self.error = str(exc)
            print(f"[voice] {exc}")
            return
        self.voice.on_start = self._speech_started
        self.voice.on_end = self._speech_ended
        if self.auto_language:
            # Keep both voices in memory, so the switch never makes it wait.
            self.voice.preload(("en", "de"))
        self.voice.warmup()
        print(f"[voice] voice ready: {self.voice.voice_name} ({self.voice.engine}, {self.language})")

        if not self._listen:
            return

        try:
            from .asr import Transcriber
            from .speaker import SpeakerID

            self.speaker = SpeakerID(self.cfg)
            print(f"[voice] saved voices: {self.speaker.describe()}")
            self.transcriber = Transcriber(self.language, auto=self.auto_language)
        except Exception as exc:
            self.error = str(exc)
            print(f"[voice] {exc}")

        self._open_ears()

    def _open_ears(self) -> bool:
        """Build the ears with the current settings and start them."""
        try:
            from .listener import Ear

            self.ear = Ear(
                self.voice,
                speaker_id=self.speaker,
                transcriber=self.transcriber,
                config=self.cfg,
                on_command=self.on_command,
                on_wake=self._wake,
                on_language=self._heard_language,
            )
            self.ear.start()
        except Exception as exc:
            self.error = str(exc)
            print(f"[voice] ears are off: {exc}")
            return False
        return True

    # -------------------------------------------------------------- microphone

    def set_microphone(self, index: int | None, name: str | None) -> tuple[bool, str]:
        """Open the ears on another microphone.

        `index` None means the system default. Returns (ok, message). A
        microphone that does not open is put back, so the pet still hears you.
        """
        if self.ear is None:
            return False, "The ears are not ready yet."
        before = (self.cfg.get("input_device_index"), self.cfg.get("microphone"))
        ok, note = self._open_on(index, name)
        if ok:
            return True, note
        print(f"[voice] {note}")
        back_ok, _ = self._open_on(*before)
        if not back_ok:
            return False, note
        return False, note + " I kept the old microphone."

    def _open_on(self, index: int | None, name: str | None) -> tuple[bool, str]:
        """Restart the ears on one device and wait for it to open."""
        self.cfg["input_device_index"] = index
        self.cfg["microphone"] = name or None
        old = self.ear
        if old is not None:
            try:
                old.shutdown()
            except Exception:
                pass
        self.ear = None
        if not self._open_ears():
            return False, self.error or "I cannot open that microphone."
        deadline = time.time() + 4.0
        while time.time() < deadline:
            ear = self.ear
            if ear is None:
                return False, "I cannot open that microphone."
            if ear.error:
                return False, ear.error
            if ear.opened:
                break
            time.sleep(0.05)
        ear = self.ear
        if ear is None or not ear.opened:
            return False, ear.error if ear and ear.error else "That microphone did not start."
        return True, f"Listening on {name or 'the system default microphone'}."

    def _speech_started(self) -> None:
        if self.ear is not None:
            self.ear.pause()

    def _speech_ended(self) -> None:
        if self.ear is None:
            return
        if self._resume_timer is not None:
            self._resume_timer.cancel()
        self._resume_timer = threading.Timer(0.35, self.ear.resume)
        self._resume_timer.daemon = True
        self._resume_timer.start()

    def _wake(self, hit: str) -> None:
        if self.on_wake:
            self.on_wake(hit)

    def _heard_language(self, code: str) -> None:
        """The ears heard this language: speak it from now on."""
        code = (code or "").lower().split("-")[0].split("_")[0]
        if code not in ("en", "de") or code == self.language:
            return
        try:
            changed = self.voice.set_language(code)
        except Exception as exc:
            print(f"[voice] cannot switch to {code}: {exc}")
            return
        self.language = code
        lines.set_language(code)
        if changed:
            print(f"[voice] now speaking {code}")

    def _print_command(self, result: dict) -> None:
        who = result.get("speaker", "unknown")
        text = result.get("text") or "(nothing understood)"
        print(f"[voice] {who} said: {text}  (score {result.get('score')})")

    # ------------------------------------------------------------------ speech

    def say(self, text: str, mood: str = "neutral", blocking: bool = False) -> None:
        if self._muted:
            return
        self.voice.say(text, mood, blocking)

    def say_line(self, mood: str, blocking: bool = False) -> str:
        line = lines.pick(mood)
        self.say(line, mood, blocking)
        return line

    def greet(self, name: str | None = None) -> None:
        self.say(lines.for_hello(name or self.owner_name), "happy")

    def is_speaking(self) -> bool:
        return self.voice.is_speaking()

    @property
    def is_listening(self) -> bool:
        return bool(self.ear is not None and self.ear.is_listening)

    @property
    def mic_ready(self) -> bool:
        return bool(self.ear is not None and self.ear.is_running)

    def voice_state(self) -> str:
        """One short line about the voice, for the pet window."""
        try:
            from . import download_models

            if download_models.needed() and download_models.running():
                return download_models.describe()
        except Exception:  # noqa: BLE001
            pass
        if self.error:
            return f"The voice is off: {self.error}"
        if self.mic_ready:
            return "The voice is ready."
        if self.downloading and self.downloading not in ("Downloaded.",):
            return self.downloading
        return "The voice is starting."

    # ------------------------------------------------------------------ control

    def set_muted(self, muted: bool) -> None:
        self._muted = muted
        if muted:
            self.voice.stop()

    def stop(self) -> None:
        self.voice.stop()

    def say_who(self, label: str) -> None:
        """A line that fits the person who just talked."""
        if label in ("owner",):
            self.say_line("owner")
        elif label in ("guest", "unknown"):
            self.say_line(label)
        else:
            self.say_line("wake")

    def shutdown(self) -> None:
        if self._resume_timer is not None:
            self._resume_timer.cancel()
        if self.ear is not None:
            self.ear.shutdown()
        self.voice.shutdown()

    def __enter__(self) -> "Voice":
        self.start()
        return self

    def __exit__(self, *args) -> None:
        self.shutdown()

    # ------------------------------------------------------------------ testing

    @staticmethod
    def microphones() -> list[tuple[int, str]]:
        try:
            import sounddevice as sd
        except Exception:
            return []
        return [
            (i, str(d["name"]))
            for i, d in enumerate(sd.query_devices())
            if d["max_input_channels"] > 0
        ]


def demo() -> None:
    """Talk, then listen. Ctrl+C to stop."""
    voice = Voice()
    voice.start()
    time.sleep(2.5)
    voice.greet()
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    finally:
        voice.shutdown()


if __name__ == "__main__":
    demo()
