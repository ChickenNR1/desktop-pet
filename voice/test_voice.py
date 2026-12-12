"""Offline checks for the voice. No microphone needed.

    python -m voice.test_voice              # language from config.json
    python -m voice.test_voice --lang de    # try the German setup
    python -m voice.test_voice --mic        # open the microphone, too

It makes speech, then checks:
1. The voice renders audio.
2. Two different voices are told apart, and one voice matches itself.
3. Wake word and speech to text work on recorded audio.
4. Wake word to command callback works, with audio from the voice itself.
"""

from __future__ import annotations

import argparse
import tempfile
import threading
import time
from pathlib import Path

import numpy as np
import sherpa_onnx

from . import audio, keywords, settings
from .tts import NaturalVoice

TEXTS = {
    "en": {
        "line": "Hey, it's me. Did you miss me?",
        "same": "This is my voice, so remember it.",
        "asr": "Turn on the lights",
        "command": "Open Notepad, please.",
    },
    "de": {
        "line": "Hallo, ich bin es. Hast du mich vermisst?",
        "same": "Das ist meine Stimme, merk sie dir.",
        "asr": "Mach bitte das Licht an",
        "command": "Öffne den Rechner, bitte.",
    },
}


def check_tts(voice: NaturalVoice, text: str) -> np.ndarray:
    print("\n1. Voice")
    samples, rate = voice.render(text, "happy")
    if samples.size == 0:
        raise RuntimeError("The voice made no audio.")
    seconds = samples.size / rate
    print(f"   ok: {seconds:.2f} s at {rate} Hz, peak {audio.peak(samples):.2f}")
    if seconds < 0.5:
        raise RuntimeError("The audio is too short. Something is wrong.")
    return samples


def check_speaker(voice: NaturalVoice, same: np.ndarray, cfg: dict, text: str) -> None:
    print("\n2. Speaker ID")
    from .speaker import SpeakerID

    speaker = SpeakerID(cfg)
    first = voice.voice_name
    same_voice, _ = voice.render(text, "neutral")
    if voice.engine == "kokoro":
        other = "bf_emma" if first != "bf_emma" else "am_michael"
    else:
        other = "3" if first != "supertonic-3" else "5"
    voice.set_voice(other)
    other_voice, _ = voice.render(text, "neutral")
    voice.set_voice(first)

    a = speaker.embed(same)
    b = speaker.embed(same_voice)
    c = speaker.embed(other_voice)
    if a is None or b is None or c is None:
        raise RuntimeError("No embedding. The clip was too short.")
    same_score = speaker.similarity(a, b)
    other_score = speaker.similarity(a, c)
    print(f"   same voice, new sentence: {same_score:.2f}")
    print(f"   other voice ({other}):   {other_score:.2f}")
    print(f"   threshold in config:      {speaker.threshold:.2f}")
    if same_score <= other_score:
        print("   WARNING: the two scores are too close. Tune speaker_threshold.")
    else:
        print("   ok: your voice is closer than another voice")


def check_kws() -> None:
    print("\n3. Wake word")
    folder = settings.model_dir("sherpa-onnx-kws")
    if folder is None:
        print("   skipped, model missing")
        return
    wav = folder / "test_wavs" / "0.wav"
    built = folder / "test_wavs" / "test_keywords.txt"
    if not wav.exists() or not built.exists():
        print("   skipped, no test audio in the model folder")
        return
    samples, rate = audio.read_wav(wav)
    if rate != 16000:
        samples = audio.resample(samples, rate, 16000)
    hit = _feed(_spotter(folder, built), samples)
    print(f"   recorded test clip: {hit or 'no hit'}")
    if hit:
        print("   ok: the wake word engine works")


def check_wake_phrase(voice: NaturalVoice, phrase: str = "Hey pet.") -> None:
    folder = settings.model_dir("sherpa-onnx-kws")
    if folder is None:
        return
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "keywords.txt"
        try:
            made = keywords.write_keywords_file(["hey pet"], folder / "tokens.txt", target)
        except Exception as exc:
            print(f"   wake phrase: {exc}")
            return
        samples, rate = voice.render(phrase, "neutral")
        samples = audio.resample(samples, rate, 16000)
        hit = _feed(_spotter(folder, target), samples)
        print(f"   synthesized '{made[0]}': {hit or 'no hit (model is tuned to human speech)'}")


def _transcriber(cfg: dict):
    from .asr import Transcriber

    language = str(cfg.get("language", "en"))
    return Transcriber(language, auto=language.startswith("auto"))


def check_asr(voice: NaturalVoice, cfg: dict, text: str) -> None:
    print("\n4. Speech to text")
    samples, rate = voice.render(text, "neutral")
    try:
        ears = _transcriber(cfg)
        print(f"   engine: {ears.engine}")
        heard = ears.transcribe(samples, rate)
    except Exception as exc:
        print(f"   skipped: {exc}")
        return
    print(f"   said:  {text}")
    print(f"   heard: {heard or '(nothing)'}")
    if heard:
        overlap = len(set(text.lower().split()) & set(heard.lower().split()))
        print(f"   {overlap} of {len(text.split())} words matched")


def check_flow(
    voice: NaturalVoice, cfg: dict, text: str, speak_language: str | None = None, label: str = ""
) -> None:
    """Wake word to command callback, with audio from the voice itself."""
    print(f"\n5. Listening flow (no mic){label}")
    from .listener import Ear
    from .speaker import SpeakerID

    got: list[dict] = []
    langs: list[str] = []
    ear = Ear(
        voice,
        speaker_id=SpeakerID(cfg),
        transcriber=_transcriber(cfg),
        config=cfg,
        on_command=got.append,
        on_language=langs.append,
    )
    ear._rate = 16000
    voice.play_chime = lambda: None  # no sound during the test

    before = voice.language
    if speak_language and speak_language != before:
        voice.set_language(speak_language)
    said, rate = voice.render(text, "neutral")
    if speak_language and speak_language != before:
        voice.set_language(before)
    said = audio.resample(said, rate, 16000)
    blocks = [said[i : i + 1600] for i in range(0, said.size, 1600)]

    def feed() -> None:
        # Arrive like mic blocks do: one every 100 ms.
        for block in blocks:
            ear._queue.put(block)
            time.sleep(0.1)
        for _ in range(8):  # quiet after the command ends it
            ear._queue.put(np.zeros(1600, dtype=np.float32))
            time.sleep(0.1)

    threading.Thread(target=feed, daemon=True).start()
    time.sleep(0.15)
    ear._handle_wake("HEY_PET")
    if not got:
        print("   no command came out. Check the queue handling in listener.py")
        return
    result = got[0]
    print(f"   heard: {result['text'] or '(nothing)'}")
    print(f"   speaker: {result['speaker']} (score {result['score']})")
    if langs:
        print(f"   language seen by the ears: {langs[0]}")
    if result["text"]:
        print("   ok: wake word to transcript works")


def check_wake_strip(cfg: dict) -> None:
    """The app must see the command, not the wake word."""
    print("\n7. Wake word removed from the command")
    from .keywords import strip_wake, wake_phrases

    phrases = wake_phrases(cfg)
    for line in (
        "Hey Pixel! Open your wall from there.",
        "Hey Pixel. Open Wolf Under.",
        "Hey Pixel, open war thunder.",
        "Hey Pickle, open Spotify",
        "Open Notepad please.",
    ):
        print(f"   {line!r} -> {strip_wake(line, phrases)!r}")


def check_switch(voice: NaturalVoice, cfg: dict) -> None:
    """German audio arrives: the voice must change language by itself."""
    print("\n6. Language switch")
    from .asr import Transcriber

    voice.preload(("en", "de"))
    voice.set_language("de")
    german, rate = voice.render("Hallo, ich spreche jetzt Deutsch.", "happy")
    voice.set_language("en")

    ears = Transcriber("en", auto=True)
    heard = ears.transcribe(german, rate)
    print(f"   heard: {heard or '(nothing)'}")
    print(f"   detected: {ears.last_language or '(nothing)'}")
    changed = voice.set_language(ears.last_language)
    print(f"   voice now: {voice.language} ({voice.voice_name}), changed: {changed}")
    if ears.last_language == "de" and changed:
        print("   ok: German was detected and the voice switched")
    else:
        print("   WARNING: the switch did not happen")


def check_mic(cfg: dict) -> None:
    """Open the ears for a few seconds and say what the mic is doing."""
    from .voice_io import Voice

    print("Microphone check (no speaking)")
    voice = Voice(listen=True, config=cfg)
    voice.start(wait=True)
    time.sleep(2.0)
    if voice.ear is None:
        print("   ears are off:", voice.error)
    else:
        print(f"   mic ready: {voice.mic_ready}, listening: {voice.is_listening}")
        try:
            import sounddevice as sd

            name = sd.query_devices(voice.ear._device, "input")["name"]
        except Exception:
            name = "unknown"
        print(f"   device: {voice.ear._device} ({name}), rate: {voice.ear._rate}")
        print(f"   noise floor: {voice.ear.noise:.4f}")
        if voice.ear.error:
            print("   error:", voice.ear.error)
        if voice.speaker is not None:
            print(f"   saved voices: {voice.speaker.describe()}")
    voice.shutdown()


def _spotter(folder: Path, keyword_file: Path):
    return sherpa_onnx.KeywordSpotter(
        tokens=str(folder / "tokens.txt"),
        encoder=str(_pick(folder, "*encoder*.onnx")),
        decoder=str(_pick(folder, "*decoder*.onnx")),
        joiner=str(_pick(folder, "*joiner*.onnx")),
        keywords_file=str(keyword_file),
        num_threads=1,
    )


def _feed(kws, samples: np.ndarray) -> str:
    stream = kws.create_stream()
    stream.accept_waveform(16000, np.ascontiguousarray(samples, dtype=np.float32))
    stream.accept_waveform(16000, np.zeros(int(0.66 * 16000), dtype=np.float32))
    stream.input_finished()
    while kws.is_ready(stream):
        kws.decode_stream(stream)
        result = (
            kws.get_stream_result(stream)
            if hasattr(kws, "get_stream_result")
            else kws.get_result(stream)
        )
        if result:
            return str(result)
    return ""


def _pick(folder: Path, pattern: str) -> Path:
    matches = sorted(folder.glob(pattern))
    if not matches:
        raise RuntimeError(f"Missing {pattern} in {folder}")
    int8 = [m for m in matches if "int8" in m.name]
    return (int8 or matches)[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check the pet's voice")
    parser.add_argument("--lang", help="en or de (default: config.json)")
    parser.add_argument("--mic", action="store_true", help="also open the microphone")
    args = parser.parse_args(argv)

    cfg = settings.load()
    if args.lang:
        cfg["language"] = args.lang
        if not args.lang.startswith("auto"):
            cfg["voice"] = "0" if args.lang.startswith("de") else "af_heart"
    setting = str(cfg.get("language", "en")).lower()
    auto = setting.startswith("auto")
    language = "en" if auto else setting
    texts = TEXTS["de"] if language.startswith("de") else TEXTS["en"]

    if args.mic:
        check_mic(cfg)
        return 0

    print(f"Voice checks ({'auto' if auto else language})")
    voice = NaturalVoice(cfg)
    voice.load()
    if auto:
        voice.preload(("en", "de"))
    print(f"   engine: {voice.engine}, voice: {voice.voice_name}")
    names = voice.voice_names()
    print(f"   {len(names)} voices, first: {', '.join(names[:6])}")
    first = check_tts(voice, texts["line"])
    check_speaker(voice, first, cfg, texts["same"])
    check_kws()
    check_wake_phrase(voice)
    check_asr(voice, cfg, texts["asr"])
    check_flow(voice, cfg, texts["command"])
    check_wake_strip(cfg)
    if auto:
        check_switch(voice, cfg)
        check_flow(voice, cfg, TEXTS["de"]["command"], "de", " in German")
    print("\nDone.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
