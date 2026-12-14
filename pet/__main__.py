"""Entry point: python -m pet"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from dataclasses import asdict
from pathlib import Path
from queue import Queue

from .config import load_config
from .dispatcher import Dispatcher, Reply


def _make_dpi_aware() -> None:
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass


def _set_up_first_run(config) -> None:
    """Give a new user a pet and a mind on the first start.

    The public app starts with every AI service turned off and no key. The
    pet still opens apps and hears you. This also fills the update address
    when the build ships one.
    """
    from .config import ROOT, save_config
    from .setup import defaults

    changed = defaults(config, first_run=not (ROOT / "config.json").exists())
    if changed and save_config(config):
        print("Pet: first start. Settings are in " + str(ROOT))


def _keep_output() -> None:
    """pythonw.exe has no console: send prints to a log file instead."""
    frozen = bool(getattr(sys, "frozen", False))
    if not frozen and sys.stdout is not None and sys.stderr is not None:
        return
    stream = None
    try:
        from .config import ROOT

        log_dir = ROOT / "logs"
        log_dir.mkdir(parents=True, exist_ok=True)
        stream = open(log_dir / "pet.log", "a", encoding="utf-8", buffering=1)
    except OSError:
        pass
    if stream is None:
        try:
            stream = open(os.devnull, "w", encoding="utf-8")
        except OSError:
            return
    if sys.stdout is None:
        sys.stdout = stream
    if sys.stderr is None:
        sys.stderr = stream


def main(argv: list[str] | None = None) -> int:
    _keep_output()
    parser = argparse.ArgumentParser(prog="pet", description="Desktop pet with voice app control.")
    parser.add_argument("--config", help="path to config.json")
    parser.add_argument("--text", help="send one sentence and exit, no window")
    parser.add_argument("--force", action="store_true", help="ignore the wake word")
    parser.add_argument("--dry-run", action="store_true", help="find the app, do not open it")
    parser.add_argument("--smoke-test", action="store_true", help="show the window briefly and self-check")
    parser.add_argument("--no-server", action="store_true", help="do not start the bridge server")
    parser.add_argument("--no-voice", action="store_true", help="do not start the microphone parts")
    parser.add_argument("--list-commands", action="store_true", help="print every command and exit")
    parser.add_argument(
        "--fix-python",
        action="store_true",
        help="write a note about the voice part and Python, and open it",
    )
    args = parser.parse_args(argv)

    if args.fix_python:
        from . import config as pet_config
        from .python_check import fix

        path = fix(bool(getattr(sys, "frozen", False)), pet_config.CODE_ROOT)
        print(f"Wrote {path}" if path else "Cannot write the note.")
        return 0 if path else 1

    if args.list_commands:
        from .extras import help_full

        print(help_full())
        return 0

    config = load_config(args.config)
    _set_up_first_run(config)
    dispatcher = Dispatcher(config, dry_run=args.dry_run)

    if args.text is not None:
        reply = dispatcher.handle(args.text, force=args.force)
        print(json.dumps(asdict(reply), indent=2))
        return 0 if reply.ok else 1

    _make_dpi_aware()
    from .window import PetWindow

    inbox: Queue[Reply] = Queue()

    def on_text(text: str, force: bool) -> Reply:
        reply = dispatcher.handle(text, force=force)
        inbox.put(reply)
        return reply

    bridge = None
    if not args.no_server:
        from .bridge import Bridge

        try:
            bridge = Bridge(config.port, on_text, config.pet_name)
            bridge.start()
        except OSError as exc:
            bridge = None
            print(f"Bridge: cannot listen on port {config.port}: {exc}", file=sys.stderr)

    voice = None
    if not args.no_voice and not args.smoke_test:
        voice = _start_voice(dispatcher, inbox, config)

    def notify(text: str) -> None:
        """Timers use this: show a bubble and speak the line."""
        inbox.put(Reply(True, True, text, None))
        if voice is not None:
            try:
                voice.say(text, "happy")  # type: ignore[attr-defined]
            except Exception:
                pass

    dispatcher.on_notify = notify
    if voice is not None:
        dispatcher.on_stop = voice.stop  # type: ignore[attr-defined]

    window = PetWindow(config, dispatcher, inbox, voice=voice)
    if args.smoke_test:
        window.run_smoke_test()
    try:
        window.run()
    finally:
        if voice is not None:
            try:
                voice.shutdown()
            except Exception:
                pass
        if bridge is not None:
            bridge.stop()
    return 0


def _start_voice(
    dispatcher: Dispatcher, inbox: Queue, config
) -> object | None:
    """Connect the voice agent's ears to the command dispatcher.

    The wake word is already checked by the voice code, so the transcript
    arrives without "Hey pet". That is why the wake word is not required here.
    """
    try:
        from voice import Voice
        from voice import learn as voice_learn
        from voice import settings as voice_settings
    except Exception as exc:
        print(f"Voice: off ({exc})", file=sys.stderr)
        if "No module named" in str(exc):
            python = sys.executable
            print(f"Voice: this run uses {python}", file=sys.stderr)
            print("Voice: that Python has no voice packages. Install them:", file=sys.stderr)
            print(f'  "{python}" -m pip install -r voice/requirements.txt', file=sys.stderr)
            print("Voice: or start the pet with: py -3.15 run_pet.py", file=sys.stderr)
        return None

    # The app build carries a copy of the example settings. A new user starts
    # with that copy in their own folder.
    from .setup import defaults

    defaults(config, first_run=not config.ai_api_key and not config.update_url)

    holder: dict[str, object | None] = {"voice": None}

    def on_command(result: dict) -> bool:
        text = str(result.get("text") or "").strip()
        print(f"Pet: heard {text!r}")
        if text:
            reply = dispatcher.handle(text, force=True)
        else:
            reply = Reply(True, False, "I did not catch that.", None)
        inbox.put(reply)
        print(f"Pet: {reply.message or 'no action'}")
        if getattr(config, "learning_log", True):
            try:
                voice_learn.log(
                    str(result.get("speaker") or "unknown"),
                    text,
                    handled=reply.handled,
                    ok=reply.ok,
                    message=reply.message,
                    language=str(result.get("language") or ""),
                    speaker_score=float(result.get("score") or 0.0),
                    seconds=float(result.get("seconds") or 0.0),
                )
            except Exception as exc:
                print(f"Voice: cannot write the speech log ({exc})", file=sys.stderr)
        speaker = holder["voice"]
        if reply.message and speaker is not None:
            try:
                speaker.say(reply.message, "happy" if reply.ok else "neutral")  # type: ignore[attr-defined]
            except Exception:
                pass
        return reply.handled

    def on_wake(hit: str) -> None:
        print("Pet: wake word heard")
        inbox.put(Reply(True, True, "Yes?", None))

    try:
        # The app build brings the example file. A new user gets their own copy.
        if voice_settings.is_first_run():
            from pathlib import Path

            from .config import CODE_ROOT

            example = Path(CODE_ROOT) / "voice" / "config.example.json"
            if example.is_file():
                voice_settings.CONFIG_PATH.write_text(
                    example.read_text(encoding="utf-8"), encoding="utf-8"
                )
    except OSError as exc:
        print(f"Voice: cannot write the voice settings ({exc})", file=sys.stderr)

    voice_cfg = voice_settings.load()
    voice_cfg["follow_up"] = bool(getattr(config, "answer_follow_up", True))
    voice_cfg["follow_up_seconds"] = float(
        getattr(config, "answer_follow_up_seconds", 2.0)
    )

    try:
        voice = Voice(on_command=on_command, on_wake=on_wake, config=voice_cfg)
        voice.start()
    except Exception as exc:
            print(f"Voice: off ({exc})", file=sys.stderr)
            _voice_problem(str(exc))
            return None

    holder["voice"] = voice
    threading.Thread(target=_greet_when_ready, args=(voice, inbox), daemon=True).start()
    return voice


def _voice_problem(text: str) -> None:
    """Point the person to the fix when the voice part cannot start."""
    words = text.lower()
    if "interpreter" not in words and "python" not in words:
        return
    try:
        from .config import CODE_ROOT
        from .python_check import note

        print("Voice: the Python install is broken. How to fix it:", file=sys.stderr)
        print(note(bool(getattr(sys, "frozen", False)), CODE_ROOT), file=sys.stderr)
        print(
            "Voice: read the same text later with: DesktopPet.exe --fix-python",
            file=sys.stderr,
        )
    except Exception:
        pass


def _greet_when_ready(voice: object, inbox: Queue) -> None:
    """Say hello once the voice and the ears are ready."""
    for _ in range(120):
        if getattr(voice, "mic_ready", False):
            try:
                voice.greet()  # type: ignore[attr-defined]
                for _ in range(150):
                    if not voice.is_speaking():  # type: ignore[attr-defined]
                        break
                    time.sleep(0.2)
            except Exception:
                pass
            inbox.put(Reply(True, True, "Say 'Hey pixel'.", None))
            print("Pet: the ears are ready. Say 'Hey pixel'.")
            return
        time.sleep(0.5)


if __name__ == "__main__":
    raise SystemExit(main())
