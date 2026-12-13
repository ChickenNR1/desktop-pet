"""Connect a spoken sentence to one or more actions."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass

from . import apps, brain, control, extras, guesses, sites
from .commands import Action, normalize, parse
from .config import Config, save_config


@dataclass
class Reply:
    """What the pet answers to one sentence."""

    handled: bool = False
    ok: bool = False
    message: str = ""
    app: str | None = None


class Dispatcher:
    def __init__(self, config: Config, dry_run: bool = False):
        self.config = config
        self.dry_run = dry_run
        self._wake_until = 0.0
        self.chat_mode = bool(getattr(config, "chat_mode", False))
        self.brainy_mode = bool(getattr(config, "brainy_mode", False))
        self._in_brain = False
        self.memory: list[dict] = []
        self._silent = False
        self.last_message = ""
        self.on_notify = None  # set by the app: speak and show a bubble
        self.on_stop = None  # set by the app: stop speaking
        self.timers = extras.Timers()
        self.timers.on_fire = self._timer_fired

    def _plain(self, text: str) -> str:
        """Remove the wake words from the front of a sentence."""
        names = [
            normalize(part)
            for part in re.split(r"[,|/]", self.config.pet_name or "")
            if normalize(part)
        ]
        if not names:
            return text
        joined = "|".join(name.replace(" ", r"\s+") for name in names)
        pattern = r"^\s*(?:hey|hi|ok|okay|yo)[\s,]+(?:" + joined + r")\b[\s,]*"
        return re.sub(pattern, "", text, flags=re.IGNORECASE).strip()

    @staticmethod
    def _guess(name: str):
        """The name that sounds like this one, or None."""
        if not name:
            return None
        try:
            return guesses.closest(name)
        except Exception:  # noqa: BLE001
            return None

    def _near(self, name: str) -> tuple[str, str]:
        """Fix a name the microphone heard wrong.

        Returns (name, note). The name is unchanged when the normal lookup
        already works. The note is one short line for the user, or "".
        """
        if not name or apps.resolve(name) or sites.url(name):
            return name, ""
        found = self._guess(name)
        if found is None:
            return name, ""
        print(
            f"[pet] heard {name!r}, using {found.label!r} "
            f"({found.score:.2f}, {found.source})"
        )
        return found.name, guesses.explain(found, name)

    def _is_unknown_open(self, parsed) -> bool:
        """True when the sentence parsed as apps that do not exist."""
        if not parsed.actions or any(action.kind != "open" for action in parsed.actions):
            return False
        return not any(
            apps.resolve(action.target) or sites.url(action.target) or self._guess(action.target)
            for action in parsed.actions
            if action.target
        )

    def _needs_brain(self, parsed) -> bool:
        """True when the pet cannot run this sentence on its own."""
        if parsed.kind == "none":
            return True
        for action in parsed.actions:
            if action.kind == "open" and action.target:
                if (
                    not apps.resolve(action.target)
                    and not sites.url(action.target)
                    and not self._guess(action.target)
                ):
                    return True
        return False

    def _run_command(self, command: str) -> tuple[bool, str]:
        """Run one step for Brainy mode, without asking the brain again."""
        self._in_brain = True
        try:
            reply = self.handle(command, force=True)
        finally:
            self._in_brain = False
        return reply.ok, reply.message or "done"

    def _brainy(self, text: str) -> Reply:
        """Let the AI plan, run its steps, and speak its line."""
        if not brain.ready(self.config):
            return Reply(
                True,
                False,
                "Brainy mode needs an API key. Right click me, then Settings, then Brainy.",
                None,
            )
        if self.dry_run:
            return Reply(True, True, "Would ask the AI.", None)
        self._wake_until = 0.0
        try:
            message, memory = brain.run(self.config, text, self.memory, self._run_command)
        except brain.BrainError as exc:
            return Reply(True, False, str(exc), None)
        except Exception as exc:  # noqa: BLE001
            return Reply(True, False, f"My brain hit a problem: {exc}", None)
        self.memory = memory
        return Reply(True, True, message, None)

    def _timer_fired(self, text: str) -> None:
        self.last_message = text
        if self.on_notify is not None:
            try:
                self.on_notify(text)
            except Exception:
                pass

    _READ_ONLY = {
        "help",
        "chat_say",
        "repeat",
        "say",
        "silence",
        "timer_list",
        "stat_cpu",
        "stat_ram",
        "stat_uptime",
        "stat_wifi",
        "stat_system",
        "volume_get",
        "brightness_get",
        "clipboard_get",
        "note_read",
        "dice",
        "coin",
        "random",
        "joke",
        "compliment",
        "rps",
        "calc",
    }

    def _special(self, action: Action) -> tuple[bool, str]:
        """Run one of the extra commands."""
        name, arg = action.target, action.arg
        if self.dry_run and name not in self._READ_ONLY:
            return True, "Would do it."

        if name == "help":
            return True, extras.help_text(arg)
        if name == "chat_on":
            self.chat_mode = True
            self.config.chat_mode = True
            save_config(self.config)
            return True, "Chat mode on. Talk to me."
        if name == "chat_off":
            self.chat_mode = False
            self.config.chat_mode = False
            save_config(self.config)
            return True, "Chat mode off."
        if name == "chat_say":
            return True, extras.chat(arg)
        if name == "brainy_on":
            self.brainy_mode = True
            self.config.brainy_mode = True
            save_config(self.config)
            if not brain.ready(self.config):
                return True, "Brainy mode on. Add an API key in Settings, Brainy tab."
            return True, "Brainy mode on. Ask me anything."
        if name == "brainy_off":
            self.brainy_mode = False
            self.config.brainy_mode = False
            save_config(self.config)
            return True, "Brainy mode off."
        if name == "silence":
            self._silent = True
            if self.on_stop is not None:
                try:
                    self.on_stop()
                except Exception:
                    pass
            return True, ""

        if name == "wait":
            try:
                seconds = max(0.0, min(10.0, float(arg)))
            except ValueError:
                return True, "Waited."
            time.sleep(seconds)
            return True, f"Waited {seconds:g} seconds."

        if name == "timer_set":
            seconds_text, _, label = arg.partition("|")
            try:
                seconds = float(seconds_text)
            except ValueError:
                return False, "I did not hear how long."
            self.timers.add(seconds, label)
            when = extras.human_time(seconds)
            if label:
                return True, f"Okay. {label} in {when}."
            return True, f"Timer set for {when}."
        if name == "timer_list":
            return True, self.timers.listing()
        if name == "timer_clear":
            count = self.timers.clear()
            return True, ("All timers cancelled." if count else "No timers were running.")

        if name == "volume_get":
            value = extras.volume_get()
            if value is None:
                return False, "I cannot read the volume."
            return True, f"Volume is {value} percent."
        if name == "volume_set":
            return extras.volume_set(int(arg))
        if name == "volume_step":
            direction, _, step_text = arg.partition("|")
            current = extras.volume_get()
            try:
                step = int(step_text)
            except ValueError:
                step = 5
            if current is None:
                return control.run("volume_up" if direction == "up" else "volume_down")
            target = current + step * (1 if direction == "up" else -1)
            return extras.volume_set(target)

        if name == "brightness_get":
            value = extras.brightness_get()
            if value is None:
                return False, "I cannot read the brightness."
            return True, f"Brightness is {value} percent."
        if name == "brightness_set":
            return extras.brightness_set(int(arg))
        if name == "brightness_step":
            current = extras.brightness_get()
            if current is None:
                return False, "I cannot change the brightness on this screen."
            return extras.brightness_set(current + int(arg))
        if name == "dark_mode":
            return extras.dark_mode(arg == "on")

        if name == "clipboard_get":
            text = " ".join(extras.clipboard_get().split())
            if not text:
                return True, "Your clipboard is empty."
            if len(text) > 240:
                text = text[:240] + "..."
            return True, f"The clipboard says: {text}"
        if name == "clipboard_set":
            if extras.clipboard_set(arg):
                return True, "Copied to the clipboard."
            return False, "I cannot write to the clipboard."
        if name == "clipboard_clear":
            extras.clipboard_set("")
            return True, "Clipboard cleared."

        if name == "note_add":
            return True, extras.note_add(arg)
        if name == "note_read":
            return True, extras.notes_text()
        if name == "note_clear":
            return True, extras.notes_clear()

        if name == "stat_cpu":
            value = extras.cpu_percent()
            if value is None:
                return False, "I cannot read the CPU."
            return True, f"CPU at {value} percent."
        if name == "stat_ram":
            memory = extras.memory_status()
            if memory is None:
                return False, "I cannot read the memory."
            percent, used, total = memory
            return True, f"Memory at {percent} percent. {used:.1f} of {total:.0f} gigabytes in use."
        if name == "stat_uptime":
            return True, extras.uptime_text()
        if name == "stat_wifi":
            return True, extras.wifi_name()
        if name == "stat_system":
            return True, extras.system_info()

        if name == "empty_bin":
            return extras.empty_recycle_bin()
        if name == "make_folder":
            return extras.make_folder(arg)

        if name == "type_text":
            return control.type_text(arg)
        if name == "mouse_click":
            return control.mouse_click()
        if name == "mouse_double":
            return control.mouse_click(double=True)
        if name == "mouse_center":
            return control.mouse_center()
        if name == "tile_windows":
            return control.tile_windows()

        if name == "dice":
            return True, extras.roll_dice()
        if name == "coin":
            return True, extras.flip_coin()
        if name == "random":
            low, _, high = arg.partition("|")
            try:
                return True, extras.random_number(int(low), int(high))
            except ValueError:
                return True, extras.random_number()
        if name == "joke":
            return True, extras.joke()
        if name == "compliment":
            return True, extras.compliment()
        if name == "rps":
            return True, extras.rock_paper_scissors()
        if name == "calc":
            return True, extras.calculate(arg)
        if name == "routine":
            return extras.routine(arg)
        if name == "repeat":
            return True, self.last_message or "I have not said anything yet."
        if name == "say":
            text = arg.strip()
            return True, (text[:1].upper() + text[1:]) if text else text
        return False, "I do not know that command."

    def handle(self, text: str, force: bool = False) -> Reply:
        """Read one sentence. `force` ignores the wake word."""
        self._silent = False
        parsed = parse(text, self.config.pet_name)
        now = time.monotonic()

        if parsed.kind == "wake":
            self._wake_until = now + self.config.follow_up_seconds
            return Reply(True, True, "Yes?", None)

        allowed = (
            force
            or not self.config.require_wake_word
            or parsed.woke
            or now < self._wake_until
        )
        if not allowed:
            return Reply()

        plain = self._plain(text)
        if self.brainy_mode and not self._in_brain and self._needs_brain(parsed):
            return self._brainy(plain)
        if self.chat_mode and not self._in_brain and parsed.kind == "none":
            self._wake_until = 0.0
            return Reply(True, True, extras.chat(plain), None)
        if (
            self.chat_mode
            and extras.looks_like_chat(plain)
            and self._is_unknown_open(parsed)
        ):
            self._wake_until = 0.0
            return Reply(True, True, extras.chat(plain), None)

        if parsed.kind != "open":
            return Reply()

        self._wake_until = 0.0
        actions = parsed.actions or (Action("open", parsed.app),)
        browser = ""
        parts: list[str] = []
        ok = True
        last: str | None = None

        for action in actions:
            use = apps.browser_key(action.browser) or browser

            if action.kind == "system":
                if self.dry_run:
                    parts.append("Would do it.")
                    continue
                ok_now, message = control.run(action.target)
                parts.append(message or "Done.")
                ok = ok and ok_now
                continue

            if action.kind == "special":
                ok_now, message = self._special(action)
                if message:
                    parts.append(message)
                    self.last_message = message
                ok = ok and ok_now
                continue

            if action.kind == "close_all":
                keep = []
                for name in action.target.split(","):
                    if not name:
                        continue
                    found_keep = apps.resolve(name)
                    keep.append(found_keep[1] if found_keep else name)
                if self.dry_run:
                    kept = ", ".join(keep)
                    if action.provider == "browsers":
                        parts.append(
                            f"Would close all browsers except {kept}."
                            if kept
                            else "Would close all browsers."
                        )
                    elif kept:
                        parts.append(f"Would close everything except {kept}.")
                    else:
                        parts.append("Would close everything.")
                    continue
                ok_now, message = control.close_everything(
                    keep, browsers_only=action.provider == "browsers"
                )
                parts.append(message)
                ok = ok and ok_now
                continue

            if action.kind == "close":
                target, note = self._near(action.target)
                found = apps.resolve(target) if target else None
                display = found[1] if found else target
                if target and found is None and sites.url(target):
                    display = sites.display(target)
                target_name = display if action.target else (last or "")
                if self.dry_run:
                    parts.append(note + f"Would close {target_name or 'the window'}.")
                    continue
                ok_now, message = False, ""
                if target and found is None and sites.url(target):
                    ok_now, message = control.close_site(sites.display(target))
                if not ok_now:
                    ok_now, message = control.close_app(target_name)
                parts.append(note + message)
                ok = ok and ok_now
                if display:
                    last = display
                continue

            if action.kind == "window":
                target, note = self._near(action.target)
                found = apps.resolve(target) if target else None
                display = found[1] if found else target
                if target and found is None:
                    display = sites.display(target)
                target_name = display if action.target else (last or "")
                site = target if target and found is None and sites.url(target) else ""
                if self.dry_run:
                    parts.append(note + f"Would {action.verb} {target_name or 'the window'}.")
                    continue
                ok_now, message = control.window_action(target_name, action.verb)
                if not ok_now and found is not None:
                    try:
                        apps.launch(found[0])
                    except OSError:
                        pass
                    else:
                        time.sleep(2.2)
                        ok_now, message = control.window_action(display, action.verb)
                elif not ok_now and site:
                    try:
                        apps.open_url(sites.url(site), use, self.dry_run)
                    except OSError:
                        pass
                    else:
                        time.sleep(3.0)
                        ok_now, message = control.window_action(display, action.verb)
                parts.append(message)
                ok = ok and ok_now
                if display:
                    last = display
                continue

            if action.kind == "restart":
                wanted, note = self._near(action.target)
                found = apps.resolve(wanted)
                if found is None:
                    parts.append(note + f"I cannot find {action.target}.")
                    ok = False
                    continue
                target, display = found
                if self.dry_run:
                    parts.append(note + f"Would restart {display}.")
                    continue
                control.close_app(display)
                time.sleep(1.5)
                try:
                    apps.launch(target)
                except OSError:
                    parts.append(f"I cannot restart {display}.")
                    ok = False
                    continue
                parts.append(f"Restarting {display}.")
                last = display
                continue

            if action.kind == "message":
                app_name = action.target
                person, _, text = action.arg.partition("|")
                display = app_name.title()
                if not self.dry_run and not control.is_open(app_name):
                    found = apps.resolve(app_name)
                    if found is None:
                        parts.append(f"I cannot find {display}.")
                        ok = False
                        continue
                    target, display = found
                    try:
                        apps.launch(target)
                    except OSError:
                        parts.append(f"I cannot open {display}.")
                        ok = False
                        continue
                    if not control.wait_for_window(app_name, 15.0):
                        parts.append(f"{display} did not open.")
                        ok = False
                        continue
                if self.dry_run:
                    parts.append(f"Would tell {person} on {display}.")
                    continue
                ok_now, note = control.send_message(app_name, person, text)
                parts.append(note)
                ok = ok and ok_now
                continue

            if action.kind == "search":
                found = sites.search_url(action.provider or "google", action.target)
                try:
                    apps.open_url(found, use, self.dry_run)
                except OSError:
                    parts.append(f"I cannot search for {action.target}.")
                    ok = False
                    continue
                if use:
                    browser = use
                word = "Would search" if self.dry_run else "Searching"
                where = f" in {use.title()}" if use else ""
                parts.append(f"{word} for {action.target}{where}.")
                continue

            wanted, note = self._near(action.target)
            found_app = apps.resolve(wanted)
            if found_app is not None:
                target, display = found_app
                try:
                    apps.launch(target, dry_run=self.dry_run)
                except OSError:
                    parts.append(f"I cannot open {display}.")
                    ok = False
                    continue
                key = apps.browser_key(display)
                if key:
                    browser = key
                    if not self.dry_run:
                        time.sleep(0.4)
                word = "Found" if self.dry_run else "Opening"
                parts.append(f"{note}{word} {display}.")
                last = display
                continue

            found_site = sites.url(wanted)
            if found_site:
                try:
                    apps.open_url(found_site, use, self.dry_run)
                except OSError:
                    parts.append(f"I cannot open {sites.display(wanted)}.")
                    ok = False
                    continue
                if use:
                    browser = use
                name = sites.display(wanted)
                word = "Found" if self.dry_run else "Opening"
                where = f" in {use.title()}" if use else ""
                parts.append(f"{note}{word} {name}{where}.")
                last = name
                continue

            parts.append(f"{note}I cannot find {action.target}.")
            ok = False

        if self._silent:
            return Reply(True, True, "", None)
        if not parts:
            return Reply()
        return Reply(True, ok, " ".join(parts), last)
