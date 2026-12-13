"""The pet window: transparent, always on top, draggable and throwable."""

from __future__ import annotations

import random
import threading
import time
import tkinter as tk
from collections import deque
from queue import Empty, Queue

from . import placeholder, update
from .notice import UpdatePopup
from .assets import STATES, load_frames, resolve_sprite
from .config import Config, assets_root, save_config
from .dispatcher import Dispatcher
from .physics import Body, throw_velocity
from .settings import SettingsWindow

TRANSPARENT = placeholder.TRANSPARENT
FRAME = 256
# Empty pixels around the pet inside the 256 px art frame. The window may sit
# this far off the screen, so the pet itself touches the screen edge when you
# throw it. These are in art pixels; the window size follows the pet scale.
PET_PAD_X = 48
PET_PAD_TOP = 100
# Room above the art frame for the speech bubble.
BUBBLE_ROOM = 74
MIN_SCALE = 0.4
MAX_SCALE = 2.5
SCALE_STEP = 1.1  # one mouse wheel notch
FPS = {"idle": 6, "walk": 10, "sleep": 4, "drag": 6}
TICK_MS = 40


# Look for a newer version a little after the start, then every few hours.
UPDATE_FIRST_MS = 8000
UPDATE_EVERY_MS = 6 * 60 * 60 * 1000


class PetWindow:
    def __init__(
        self, config: Config, dispatcher: Dispatcher, inbox: Queue, voice=None
    ):
        self.config = config
        self.dispatcher = dispatcher
        self.inbox = inbox
        self.voice = voice

        self.root = tk.Tk()
        self.root.title("Desktop Pet")
        self.root.overrideredirect(True)
        if config.always_on_top:
            self.root.attributes("-topmost", True)
        self.root.configure(bg=TRANSPARENT)
        try:
            self.root.attributes("-transparentcolor", TRANSPARENT)
        except tk.TclError:
            pass

        self.scale = self._clean_scale(config.scale)
        self.width, self.height, self.pad_x, self.pad_top = self._sizes()

        self.canvas = tk.Canvas(
            self.root,
            width=self.width,
            height=self.height,
            bg=TRANSPARENT,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack()

        self.assets_root = assets_root()
        self.sprite, self.assets_dir = resolve_sprite(self.assets_root, config.sprite)
        self.frames: dict[str, list[tk.PhotoImage]] = {}
        self._shown: dict[str, list[tk.PhotoImage]] = {}
        self._load_frames()

        self.canvas_img = self.canvas.create_image(self.width // 2, self.height, anchor="s")

        self.state = "idle"
        self.frame_i = 0
        self.anim_acc = 0.0
        self._last = time.monotonic()
        self.last_touch = time.monotonic()
        self.next_wander = time.monotonic() + random.uniform(20, 45)
        self.walk_target: float | None = None
        self.walk_dir = 1
        self.drag_origin: tuple[float, float, float, float] | None = None
        self._bubble_job: str | None = None
        self.settings: SettingsWindow | None = None
        self.update_box: Queue = Queue()
        self.update_popup: UpdatePopup | None = None
        self._update_busy = False

        self.screen_w = self.root.winfo_screenwidth()
        self.screen_h = self.root.winfo_screenheight()
        self.bounds = self._bounds()
        self.x = float(min(max(0, self.screen_w - self.width - 60), self.bounds[1]))
        # Start on the floor, so the pet does not fall from the air at startup.
        self.y = float(self.bounds[3])
        self.body = Body(self.x, self.y)
        self.grab: deque[tuple[float, float, float]] = deque(maxlen=24)
        self._place()

        self._bind_events()
        self._set_state("idle")

    # ----- size -----

    @staticmethod
    def _clean_scale(value: float) -> float:
        try:
            scale = float(value)
        except (TypeError, ValueError):
            return 1.0
        return min(max(scale, MIN_SCALE), MAX_SCALE)

    def _sizes(self) -> tuple[int, int, int, int]:
        """Window width, height and the empty art pixels around the pet."""
        pad_x = round(PET_PAD_X * self.scale)
        pad_top = round(PET_PAD_TOP * self.scale)
        width = round(FRAME * self.scale) + 2 * pad_x
        height = round(FRAME * self.scale) + pad_top + round(BUBBLE_ROOM * self.scale)
        return width, height, pad_x, pad_top

    def _bounds(self) -> tuple[float, float, float, float]:
        """Where the window may sit: left, right, top, bottom.

        The pet's own edges line up with the screen edges at these limits.
        """
        return (
            float(-self.pad_x),
            float(self.screen_w - self.width + self.pad_x),
            float(-(self.height - round(FRAME * self.scale) + self.pad_top)),
            float(self.screen_h - self.height),
        )

    def set_scale(self, scale: float, save: bool = True) -> None:
        """Make the pet bigger or smaller, keeping its feet where they are."""
        scale = self._clean_scale(scale)
        if abs(scale - self.scale) < 0.001:
            return
        feet_x = self.x + self.width / 2
        feet_y = self.y + self.height
        self.scale = scale
        self.width, self.height, self.pad_x, self.pad_top = self._sizes()
        self.canvas.configure(width=self.width, height=self.height)
        self.canvas.coords(self.canvas_img, self.width // 2, self.height)
        self.bounds = self._bounds()
        self._shown = {}
        self._clear_bubble()
        self.x = feet_x - self.width / 2
        self.y = feet_y - self.height
        self._clamp()
        # Keep a thrown pet in the air across a resize. Only the window changes.
        self.body.x, self.body.y = self.x, self.y
        self._place()
        self._set_state(self.state)
        if save:
            self.config.scale = round(scale, 3)
            save_config(self.config)

    def _on_wheel(self, event: tk.Event) -> str:
        """Ctrl and the mouse wheel change the size."""
        if not (event.state & 0x0004):
            return ""
        up = getattr(event, "delta", 0) > 0 or getattr(event, "num", 0) == 4
        self.set_scale(self.scale * (SCALE_STEP if up else 1 / SCALE_STEP))
        return "break"

    # ----- placement -----

    def _place(self) -> None:
        self.root.geometry(f"{self.width}x{self.height}+{int(self.x)}+{int(self.y)}")

    def _clamp(self) -> None:
        left, right, top, bottom = self.bounds
        self.x = min(max(self.x, left), right)
        self.y = min(max(self.y, top), bottom)

    # ----- input -----

    def _bind_events(self) -> None:
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>", self._on_menu)
        self.canvas.bind("<Control-MouseWheel>", self._on_wheel)
        self.canvas.bind("<Control-Button-4>", self._on_wheel)
        self.canvas.bind("<Control-Button-5>", self._on_wheel)

        self.menu = tk.Menu(self.root, tearoff=0)
        self.menu.add_command(label="Settings...", command=self.open_settings)
        self.menu.add_command(label="Bigger (Ctrl + wheel)", command=lambda: self.set_scale(self.scale * SCALE_STEP))
        self.menu.add_command(label="Smaller (Ctrl + wheel)", command=lambda: self.set_scale(self.scale / SCALE_STEP))
        self.menu.add_command(label="Normal size", command=lambda: self.set_scale(1.0))
        self.menu.add_separator()
        self.menu.add_command(label="Wake up", command=self.wake)
        self.menu.add_command(label="Sleep", command=self._sleep)
        self.menu.add_separator()
        self.menu.add_command(label="Check for updates", command=lambda: self.check_updates(manual=True))
        self.menu.add_command(label="Quit", command=self.quit)

    def _on_press(self, event: tk.Event) -> None:
        self.body.stop()
        self.grab.clear()
        self.grab.append((time.monotonic(), float(event.x_root), float(event.y_root)))
        self.drag_origin = (event.x_root, event.y_root, self.x, self.y)
        self.walk_target = None
        self._set_state("drag")
        self.wake()

    def _on_motion(self, event: tk.Event) -> None:
        if self.drag_origin is None:
            return
        self.grab.append((time.monotonic(), float(event.x_root), float(event.y_root)))
        root_x, root_y, win_x, win_y = self.drag_origin
        self.x = win_x + (event.x_root - root_x)
        self.y = win_y + (event.y_root - root_y)
        self._clamp()
        self._place()

    def _on_release(self, event: tk.Event) -> None:
        if self.drag_origin is None:
            return
        moved = abs(event.x_root - self.drag_origin[0]) + abs(event.y_root - self.drag_origin[1])
        self.drag_origin = None
        now = time.monotonic()
        self.grab.append((now, float(event.x_root), float(event.y_root)))
        vx, vy = throw_velocity(self.grab, now)
        self.grab.clear()
        # A flick throws the pet. A plain drop lets it fall straight down.
        self.body.x, self.body.y = self.x, self.y
        self.body.launch(vx, vy)
        self._set_state("drag")
        self.last_touch = now
        if moved < 4:
            self.say("Hi!")

    def _on_menu(self, event: tk.Event) -> None:
        try:
            self.menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.menu.grab_release()

    # ----- states -----

    def _set_state(self, name: str) -> None:
        if name not in STATES:
            name = "idle"
        self.state = name
        self.frame_i = 0
        self.anim_acc = 0.0
        frames = self._scaled(name)
        self.canvas.itemconfigure(self.canvas_img, image=frames[0])

    def wake(self) -> None:
        self.last_touch = time.monotonic()
        if self.state == "sleep":
            self._set_state("idle")

    def _sleep(self) -> None:
        self.walk_target = None
        self._set_state("sleep")

    # ----- sprites and settings -----

    def _load_frames(self) -> None:
        """Load the sheets of the chosen sprite.

        A state with no sheet reuses the idle art of the same pet, so a pet
        without a drag sheet still looks like itself.
        """
        frames = load_frames(self.root, self.assets_dir) if self.assets_dir else {}
        if not frames:
            frames = placeholder.build(self.root)
        else:
            base = frames.get("idle") or next(iter(frames.values()))
            for name in STATES:
                frames.setdefault(name, base)
        self.frames = frames
        self._shown = {}

    def _scaled(self, name: str) -> list[tk.PhotoImage]:
        """The frames of one state at the current size, made once and kept."""
        frames = self._shown.get(name)
        if frames is not None:
            return frames
        source = self.frames.get(name) or self.frames["idle"]
        factor = max(1, round(1 / self.scale)) if self.scale < 1 else 1
        if self.scale > 1:
            frames = [image.zoom(round(self.scale)) for image in source]
        elif factor > 1:
            frames = [image.subsample(factor, factor) for image in source]
        else:
            frames = list(source)
        self._shown[name] = frames
        return frames

    def use_sprite(self, name: str) -> bool:
        """Switch to another sprite now. False if that sprite has no art."""
        label, folder = resolve_sprite(self.assets_root, name)
        if not label or label != name:
            return False
        self.sprite, self.assets_dir = label, folder
        self._load_frames()
        self._set_state(self.state)
        return True

    def open_settings(self) -> None:
        """Show the settings window, or bring it to the front."""
        if self.settings is not None:
            try:
                if self.settings.win.winfo_exists():
                    self.settings.win.lift()
                    return
            except tk.TclError:
                pass
        self.settings = SettingsWindow(
            self.root,
            self.assets_root,
            self.config,
            self.sprite,
            self.use_sprite,
            self._forget_settings,
            self._apply_settings,
            on_mic=self.apply_microphone,
            voice_state=self.voice_state,
        )

    def voice_state(self) -> str:
        """One short line about the voice for the settings window."""
        if self.voice is None:
            return "The voice is off in this run."
        try:
            return str(self.voice.voice_state())  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            return "The voice is starting."

    def apply_microphone(self, index: int | None, name: str) -> tuple[bool, str]:
        """Open the ears on another microphone from the settings window."""
        if self.voice is None:
            return False, "The voice is off in this run. Start the pet again."
        try:
            return self.voice.set_microphone(index, name)  # type: ignore[attr-defined]
        except Exception as exc:  # noqa: BLE001
            return False, f"I cannot open that microphone: {exc}"

    def _forget_settings(self) -> None:
        self.settings = None

    def _apply_settings(self) -> None:
        """Apply the behavior tab at once, without a restart."""
        try:
            self.root.attributes("-topmost", bool(self.config.always_on_top))
        except tk.TclError:
            pass
        self.dispatcher.chat_mode = bool(self.config.chat_mode)
        self.dispatcher.brainy_mode = bool(self.config.brainy_mode)
        if self.voice is not None:
            try:
                self.voice.cfg["follow_up"] = bool(self.config.answer_follow_up)
                self.voice.cfg["follow_up_seconds"] = float(
                    self.config.answer_follow_up_seconds
                )
            except Exception:
                pass

    def _start_walk(self) -> None:
        reach = 220
        left = max(0, int(self.x) - reach)
        right = min(self.screen_w - self.width, int(self.x) + reach)
        if right - left < 20:
            return
        self.walk_target = float(random.randint(left, right))
        if abs(self.walk_target - self.x) < 20:
            self.walk_target = None
            return
        self.walk_dir = 1 if self.walk_target > self.x else -1
        self.last_touch = time.monotonic()
        self._set_state("walk")

    # ----- animation loop -----

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(now - self._last, 0.25)
        self._last = now

        self._advance(dt)
        self._fly(dt)
        self._behave(now)

        self.root.after(TICK_MS, self._tick)

    def _advance(self, dt: float) -> None:
        frames = self._scaled(self.state)
        self.anim_acc += dt
        step = 1.0 / FPS.get(self.state, 6)
        if self.anim_acc >= step:
            self.anim_acc = 0.0
            self.frame_i = (self.frame_i + 1) % len(frames)
            self.canvas.itemconfigure(self.canvas_img, image=frames[self.frame_i])

    def _fly(self, dt: float) -> None:
        """Let a thrown pet fall and bounce, then go back to idle."""
        if self.drag_origin is not None or not self.body.airborne:
            return
        self.body.step(dt, *self.bounds)
        self.x, self.y = self.body.x, self.body.y
        self._place()
        if not self.body.airborne and self.state == "drag":
            self._set_state("idle")
            self.last_touch = time.monotonic()

    def _above_floor(self) -> bool:
        """True when the pet hangs above the bottom of the screen."""
        return self.y < self.bounds[3] - 1.0

    def _behave(self, now: float) -> None:
        if self.drag_origin is not None or self.body.airborne:
            return
        # Never leave the pet hanging in the air. If it is not held and not
        # falling, let gravity take it down.
        if self._above_floor():
            self.body.x, self.body.y = self.x, self.y
            self.body.launch(0.0, 0.0)
            self._set_state("drag")
            return
        if self.state == "drag":
            self._set_state("idle")
        if self.state == "sleep":
            return

        if self.state == "walk" and self.walk_target is not None:
            self.x += 90 * self.walk_dir * TICK_MS / 1000
            if (self.walk_dir > 0 and self.x >= self.walk_target) or (
                self.walk_dir < 0 and self.x <= self.walk_target
            ):
                self.x = self.walk_target
                self.walk_target = None
                self._set_state("idle")
            self._place()
            return

        if self.state == "walk":
            self._set_state("idle")

        sleep_after = max(5.0, self.config.sleep_after_seconds)
        if now - self.last_touch > sleep_after:
            self._sleep()
            return

        if self.config.wander and now >= self.next_wander:
            self.next_wander = now + random.uniform(20, 45)
            self._start_walk()

    # ----- speech bubble -----

    def say(self, text: str, seconds: float = 4.0) -> None:
        self.wake()
        self._clear_bubble()
        text = text[:140]
        item = self.canvas.create_text(
            self.width // 2,
            max(20, round(34 * self.scale)),
            text=text,
            width=200,
            justify="center",
            font=("Segoe UI", 10),
            fill="#1c1c1c",
            anchor="center",
            tags="bubble",
        )
        box = self.canvas.bbox(item)
        if box:
            pad = 10
            rect = self.canvas.create_rectangle(
                box[0] - pad,
                box[1] - pad,
                box[2] + pad,
                box[3] + pad,
                fill="#ffffff",
                outline="#3a3a3a",
                width=2,
                tags="bubble",
            )
            self.canvas.tag_lower(rect, item)
        self._bubble_job = self.root.after(int(seconds * 1000), self._clear_bubble)

    def _clear_bubble(self) -> None:
        if self._bubble_job is not None:
            try:
                self.root.after_cancel(self._bubble_job)
            except tk.TclError:
                pass
            self._bubble_job = None
        self.canvas.delete("bubble")

    # ----- messages from the bridge -----

    def _poll_inbox(self) -> None:
        while True:
            try:
                reply = self.inbox.get_nowait()
            except Empty:
                break
            if reply.handled:
                self.wake()
            if reply.message:
                self.say(reply.message)
        self.root.after(100, self._poll_inbox)

    # ----- updates -----

    def _auto_update(self) -> None:
        """Look for a newer version at the start and every few hours."""
        if bool(getattr(self.config, "update_check", True)):
            self.check_updates()
        self.root.after(UPDATE_EVERY_MS, self._auto_update)

    def check_updates(self, manual: bool = False) -> None:
        """Ask the update page for a newer version, without freezing the pet."""
        url = (getattr(self.config, "update_url", "") or "").strip()
        if not url:
            if manual:
                self.say("No update address is set. Open Settings, Update.")
            return
        if self._update_busy or (self.update_popup is not None and self.update_popup.alive()):
            return
        self._update_busy = True

        def work() -> None:
            try:
                found = update.check(url)
            except update.UpdateError as exc:
                self.update_box.put(("error", str(exc)))
            except Exception as exc:  # noqa: BLE001
                self.update_box.put(("error", str(exc)))
            else:
                self.update_box.put(("ok", found))

        threading.Thread(target=work, daemon=True).start()
        self.root.after(200, self._poll_update, manual)

    def _poll_update(self, manual: bool) -> None:
        """Wait for the answer of the update check."""
        try:
            kind, value = self.update_box.get_nowait()
        except Empty:
            self.root.after(200, self._poll_update, manual)
            return
        self._update_busy = False
        if kind == "error":
            if manual:
                self.say(str(value)[:140])
            return
        found = value
        if found is None:
            if manual:
                here = update.label(update.current_version())
                self.say(f"You have the newest version, {here}.")
            return
        if not manual and found.version == update.clean(self.config.update_skipped):
            return
        self.show_update(found)

    def show_update(self, release) -> None:
        """Open the popup with the new version and its notes."""
        if self.update_popup is not None and self.update_popup.alive():
            self.update_popup.close()
        self.update_popup = UpdatePopup(
            self.root,
            release,
            update.current_version(),
            on_later=self._skip_update,
            on_close=self._forget_popup,
        )
        self.say(f"Update {release.version} is ready.")

    def _skip_update(self, version: str) -> None:
        """Remember the version the user said "Later" to, so it stays quiet."""
        self.config.update_skipped = update.clean(version)
        save_config(self.config)

    def _forget_popup(self) -> None:
        self.update_popup = None

    # ----- lifecycle -----

    def quit(self) -> None:
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def run(self) -> None:
        self.root.after(TICK_MS, self._tick)
        self.root.after(100, self._poll_inbox)
        self.root.after(UPDATE_FIRST_MS, self._auto_update)
        self.root.mainloop()

    def run_smoke_test(self) -> None:
        """Show the window briefly and check that every state can draw."""
        self.say("Smoke test.")

        def check() -> None:
            problems = []
            for name in STATES:
                frames = self.frames.get(name) or []
                if not frames:
                    problems.append(f"{name}: no frames")
                    continue
                first = frames[0]
                if first.width() != 256 or first.height() != 256:
                    problems.append(f"{name}: frame is {first.width()}x{first.height()}")
            try:
                shown = self.canvas.itemcget(self.canvas_img, "image")
            except tk.TclError:
                shown = ""
            if not shown:
                problems.append("no frame on screen")
            if not self.canvas.find_withtag("bubble"):
                problems.append("speech bubble missing")
            try:
                key = str(self.root.attributes("-transparentcolor"))
            except tk.TclError:
                key = ""
            if key.lower() != TRANSPARENT.lower():
                problems.append(f"transparent color is {key!r}")

            probe = Body(float(self.width), -200.0)
            probe.launch(900.0, -600.0)
            for _ in range(600):
                probe.step(1 / 60, 0.0, float(self.width), 0.0, float(self.height))
            if probe.airborne:
                problems.append("a thrown pet never settles")
            if not (0.0 <= probe.x <= self.width and 0.0 <= probe.y <= self.height):
                problems.append("a thrown pet leaves the screen")

            before = (self.scale, self.width, self.height)
            self.set_scale(1.5, save=False)
            self.root.update_idletasks()
            if self.width <= before[1] or int(self.root.winfo_width()) != self.width:
                problems.append("a bigger pet did not resize the window")
            self.set_scale(0.5, save=False)
            if self.width >= before[1]:
                problems.append("a smaller pet did not resize the window")
            self.set_scale(before[0], save=False)

            print("SMOKE_OK" if not problems else "SMOKE_FAIL " + "; ".join(problems))
            self.root.after(200, self.quit)

        self.root.after(900, check)
