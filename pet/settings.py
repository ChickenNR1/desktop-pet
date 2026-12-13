"""The settings window, opened with a right click on the pet.

Tabs:

- Sprite: pick the art folder under `assets/pet/`.
- Behavior: chat mode, wandering, always on top and the sleep time.
- Brainy: connect an AI with an API key and let it plan the jobs.
- Update: look for a newer version and read what changed.

The values live in `config.json`.
"""

from __future__ import annotations

import queue
import threading
import tkinter as tk
import webbrowser
from collections.abc import Callable
from pathlib import Path
from tkinter import ttk

from . import brain, placeholder, suggest, update
from .assets import BUILTIN, STATES, load_frames, sprite_names
from .config import Config, save_config

PREVIEW = 128  # the 256 px art frame shown at half size


def pretty(name: str) -> str:
    """`ghost_cat` becomes `Ghost Cat`."""
    return name.replace("_", " ").replace("-", " ").title()


def label(name: str) -> str:
    """The name shown in the list."""
    if name == BUILTIN:
        return "Original (drawn)"
    return pretty(name)


class SettingsWindow:
    def __init__(
        self,
        master: tk.Misc,
        assets_root: Path,
        config: Config,
        current: str,
        on_use: Callable[[str], bool],
        on_close: Callable[[], None],
        on_apply: Callable[[], None] | None = None,
        on_mic: Callable[[int | None, str], tuple[bool, str]] | None = None,
        voice_state: Callable[[], str] | None = None,
    ) -> None:
        self.assets_root = assets_root
        self.config = config
        self.on_use = on_use
        self.on_close = on_close
        self.on_apply = on_apply
        self.on_mic = on_mic
        self.voice_state = voice_state
        self.names = sprite_names(assets_root)
        self.current = current
        self.standard = config.sprite or current
        self._preview: tk.PhotoImage | None = None
        self._cache: dict[str, dict[str, list[tk.PhotoImage]]] = {}

        self.win = tk.Toplevel(master)
        self.win.title("Pet settings")
        self.win.resizable(False, False)
        # The pet is always on top of other apps. As its transient window, this
        # dialog stays above the pet itself.
        try:
            self.win.transient(master)
        except tk.TclError:
            pass
        try:
            self.win.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        body = tk.Frame(self.win, padx=10, pady=10)
        body.pack()

        self.tabs = ttk.Notebook(body)
        self.tabs.pack(fill="both", expand=True)

        self._build_sprite_tab()
        self._build_behavior_tab()
        self._build_brainy_tab()
        self._build_update_tab()
        self._build_voice_tab()
        self._build_suggest_tab()

        self._fill()
        self._place_near(master)
        try:
            self.win.lift()
        except tk.TclError:
            pass

    # ----- tabs -----

    def _build_sprite_tab(self) -> None:
        tab = tk.Frame(self.tabs, padx=8, pady=8)
        self.tabs.add(tab, text="Sprite")

        tk.Label(tab, text="Sprite", anchor="w").grid(row=0, column=0, sticky="w", pady=(0, 4))
        self.listbox = tk.Listbox(
            tab,
            height=5,
            width=22,
            exportselection=False,
            activestyle="none",
        )
        self.listbox.grid(row=1, column=0, padx=(0, 12), sticky="ns")
        self.preview = tk.Canvas(
            tab,
            width=PREVIEW + 12,
            height=PREVIEW + 12,
            bg="#f2f2f2",
            highlightthickness=1,
            highlightbackground="#c8c8c8",
        )
        self.preview.grid(row=1, column=1, sticky="ns")

        buttons = tk.Frame(tab)
        buttons.grid(row=2, column=0, columnspan=2, sticky="we", pady=(10, 0))
        tk.Button(buttons, text="Use now", command=self.use).pack(side="left")
        tk.Button(buttons, text="Set as standard", command=self.save).pack(side="left", padx=8)
        tk.Button(buttons, text="Close", command=self.close).pack(side="right")

        self.status = tk.Label(tab, anchor="w", fg="#555555", wraplength=300)
        self.status.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.listbox.bind("<<ListboxSelect>>", self._on_select)
        self.listbox.bind("<Double-Button-1>", self._on_double)

        if not self.names:
            self.status.configure(text="No sprite folders in assets/pet/.")
        elif self.standard:
            self.status.configure(text=f"Standard: {label(self.standard)}.")

    def _build_behavior_tab(self) -> None:
        tab = tk.Frame(self.tabs, padx=8, pady=8)
        self.tabs.add(tab, text="Behavior")

        self.chat_var = tk.BooleanVar(value=bool(getattr(self.config, "chat_mode", False)))
        self.wander_var = tk.BooleanVar(value=bool(self.config.wander))
        self.top_var = tk.BooleanVar(value=bool(self.config.always_on_top))
        self.follow_var = tk.BooleanVar(
            value=bool(getattr(self.config, "answer_follow_up", True))
        )
        self.learn_var = tk.BooleanVar(
            value=bool(getattr(self.config, "learning_log", True))
        )

        tk.Label(tab, text="Pet behavior", anchor="w", font=("Segoe UI", 10, "bold")).pack(
            anchor="w", pady=(0, 6)
        )
        tk.Checkbutton(
            tab,
            text="Chat mode: answer plain talk, not only commands",
            variable=self.chat_var,
            anchor="w",
        ).pack(anchor="w", pady=2)
        tk.Checkbutton(
            tab, text="Wander around the desktop", variable=self.wander_var, anchor="w"
        ).pack(anchor="w", pady=2)
        tk.Checkbutton(
            tab, text="Always on top", variable=self.top_var, anchor="w"
        ).pack(anchor="w", pady=2)
        tk.Checkbutton(
            tab,
            text="Listen once more after an answer, without the wake word",
            variable=self.follow_var,
            anchor="w",
        ).pack(anchor="w", pady=2)
        tk.Checkbutton(
            tab,
            text="Keep a speech log for each voice profile",
            variable=self.learn_var,
            anchor="w",
        ).pack(anchor="w", pady=2)

        follow_row = tk.Frame(tab)
        follow_row.pack(anchor="w", pady=(8, 0))
        tk.Label(follow_row, text="Follow-up wait (seconds):").pack(side="left")
        self.follow_wait_var = tk.StringVar(
            value=str(getattr(self.config, "answer_follow_up_seconds", 2.0))
        )
        tk.Entry(follow_row, textvariable=self.follow_wait_var, width=6).pack(
            side="left", padx=6
        )

        self._build_mic_row(tab)

        row = tk.Frame(tab)
        row.pack(anchor="w", pady=(8, 0))
        tk.Label(row, text="Sleep after (seconds):").pack(side="left")
        self.sleep_var = tk.StringVar(value=str(int(self.config.sleep_after_seconds)))
        tk.Entry(row, textvariable=self.sleep_var, width=6).pack(side="left", padx=6)

        buttons = tk.Frame(tab)
        buttons.pack(anchor="w", pady=(10, 0))
        tk.Button(buttons, text="Save behavior", command=self.save_behavior).pack(side="left")
        tk.Button(buttons, text="Close", command=self.close).pack(side="left", padx=8)

        self.behavior_status = tk.Label(tab, anchor="w", fg="#555555", wraplength=300)
        self.behavior_status.pack(anchor="w", pady=(8, 0))

    def _build_mic_row(self, tab: tk.Frame) -> None:
        """Pick the microphone the pet listens on."""
        row = tk.Frame(tab)
        row.pack(anchor="w", fill="x", pady=(8, 0))

        self.mics = self._mic_list()
        self.mic_var = tk.StringVar()
        tk.Label(row, text="Microphone:").pack(anchor="w")
        self.mic_box = ttk.Combobox(
            row, textvariable=self.mic_var, state="readonly", width=34
        )
        self.mic_box["values"] = [item[0] for item in self.mics]
        self.mic_box.pack(anchor="w", pady=(2, 0))
        self.mic_button = tk.Button(
            row, text="Use this microphone", command=self.use_microphone
        )
        self.mic_button.pack(anchor="w", pady=(6, 0))

        self.mic_status = tk.Label(tab, anchor="w", fg="#555555", wraplength=300)
        self.mic_status.pack(anchor="w", pady=(4, 0))
        if len(self.mics) < 2:
            self.mic_button.configure(state="disabled")
            self.mic_status.configure(text="No microphone found.")
        else:
            self._show_mic()

    @staticmethod
    def _mic_list() -> list[tuple[str, int | None, str]]:
        """(label, index, name). Index None is the system default."""
        found: list[tuple[str, int | None, str]] = [("System default", None, "")]
        try:
            from voice.audio import input_devices

            for index, name in input_devices():
                found.append((f"{name}  (#{index})", index, name))
        except Exception:  # no voice packages on this Python
            return found
        return found

    @staticmethod
    def _voice_cfg() -> dict:
        try:
            from voice import settings as voice_settings

            return voice_settings.load()
        except Exception:
            return {}

    def _show_mic(self) -> None:
        """Select the microphone the ears use now."""
        data = self._voice_cfg()
        index = data.get("input_device_index")
        name = str(data.get("microphone") or "")
        pick = self.mics[0][0]
        for label, item_index, item_name in self.mics[1:]:
            if index is not None and item_index == index:
                pick = label
                break
            if name and name.lower() in item_name.lower():
                pick = label
                break
        self.mic_var.set(pick)
        if pick != self.mics[0][0]:
            self.mic_status.configure(text=f"Now listening on {pick.split('  (#')[0]}.")

    def use_microphone(self) -> None:
        """Send the picked microphone to the ears, and keep it."""
        label = self.mic_var.get()
        picked = None
        for item in self.mics:
            if item[0] == label:
                picked = item
                break
        if picked is None:
            return
        _, index, name = picked
        if self.on_mic is None:
            self.mic_status.configure(text="The ears are off in this run. Start the pet again.")
            return
        self.mic_button.configure(state="disabled")
        self.mic_status.configure(text="Opening that microphone...")
        try:
            ok, note = self.on_mic(index, name)
        except Exception as exc:  # noqa: BLE001
            ok, note = False, str(exc)
        self.mic_button.configure(state="normal")
        self.mic_status.configure(text=note)
        if ok:
            try:
                from voice import settings as voice_settings

                voice_settings.save(
                    {
                        "input_device_index": index,
                        "microphone": name or None,
                    }
                )
            except Exception:  # noqa: BLE001
                self.mic_status.configure(text=note + " I could not save the choice.")

    def _build_brainy_tab(self) -> None:
        tab = tk.Frame(self.tabs, padx=8, pady=8)
        self.tabs.add(tab, text="Brainy")

        tk.Label(
            tab, text="Brainy mode", anchor="w", font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(0, 4))
        self.brainy_var = tk.BooleanVar(value=bool(getattr(self.config, "brainy_mode", False)))
        tk.Checkbutton(
            tab,
            text="Let an AI plan and do what I ask",
            variable=self.brainy_var,
            anchor="w",
        ).pack(anchor="w", pady=(0, 6))

        form = tk.Frame(tab)
        form.pack(anchor="w", fill="x")
        tk.Label(form, text="Service:").grid(row=0, column=0, sticky="w", pady=2)
        self.provider_var = tk.StringVar()
        self.provider_box = ttk.Combobox(
            form, textvariable=self.provider_var, state="readonly", width=32
        )
        self.provider_box["values"] = [brain.preset(name)["label"] for name in brain.PROVIDERS]
        self.provider_box.grid(row=0, column=1, sticky="w", pady=2)
        self.provider_box.bind("<<ComboboxSelected>>", self._provider_changed)

        tk.Label(form, text="API key:").grid(row=1, column=0, sticky="w", pady=2)
        self.key_var = tk.StringVar(value=self.config.ai_api_key)
        tk.Entry(form, textvariable=self.key_var, width=34, show="*").grid(
            row=1, column=1, sticky="w", pady=2
        )

        tk.Label(form, text="Model:").grid(row=2, column=0, sticky="w", pady=2)
        self.model_var = tk.StringVar(value=self.config.ai_model)
        tk.Entry(form, textvariable=self.model_var, width=34).grid(
            row=2, column=1, sticky="w", pady=2
        )

        tk.Label(form, text="Base URL:").grid(row=3, column=0, sticky="w", pady=2)
        self.base_var = tk.StringVar(value=self.config.ai_base_url)
        tk.Entry(form, textvariable=self.base_var, width=34).grid(
            row=3, column=1, sticky="w", pady=2
        )

        row = tk.Frame(tab)
        row.pack(anchor="w", pady=(8, 0))
        self.key_button = tk.Button(row, text="Get a key", command=self._open_key_page)
        self.key_button.pack(side="left")
        self.test_button = tk.Button(row, text="Test", command=self._test_brain)
        self.test_button.pack(side="left", padx=8)
        tk.Button(row, text="Save brainy", command=self.save_brainy).pack(side="left")
        tk.Button(row, text="Close", command=self.close).pack(side="left", padx=8)

        self.brainy_status = tk.Label(
            tab, anchor="w", fg="#555555", wraplength=330, justify="left"
        )
        self.brainy_status.pack(anchor="w", pady=(8, 0))

        self._show_brain_values()

    def _provider_name(self) -> str:
        wanted = self.provider_var.get()
        for name in brain.PROVIDERS:
            if brain.preset(name)["label"] == wanted:
                return name
        return "freebuff2api"

    def _show_brain_values(self) -> None:
        name = self.config.ai_provider or "freebuff2api"
        self.provider_var.set(brain.preset(name)["label"])
        url = brain.clean_url(self.config.ai_base_url)
        known = {brain.preset(item)["base"].rstrip("/") for item in brain.PROVIDERS} - {""}
        # A pasted key page is not an API address. Show the default instead.
        if url and url not in known and ("/keys" in url or url.endswith("/apikey")):
            url = ""
        self.model_var.set(self.config.ai_model or brain.preset(name)["model"])
        self.base_var.set(url or brain.preset(name)["base"])
        self._brain_hint()

    def _brain_hint(self) -> None:
        if self._provider_name() == "freebuff2api":
            self.key_button.configure(text="Setup guide")
            self.brainy_status.configure(
                text="Start Freebuff2API on this PC. It needs no key. Port 8790."
            )
        elif self._provider_name() == "freebuff":
            self.key_button.configure(text="Connect account")
            self.brainy_status.configure(
                text="Create a key at freebuff.com/account/api, paste it here, then press Connect account."
            )
        else:
            self.key_button.configure(text="Get a key")
            self.brainy_status.configure(
                text="Add a key from the service, then press Test. The key is saved as plain text in config.json."
            )

    def _provider_changed(self, _event=None) -> None:
        name = self._provider_name()
        self.model_var.set(brain.preset(name)["model"])
        self.base_var.set(brain.preset(name)["base"])
        self._brain_hint()

    def _collect_brain(self) -> None:
        """Read the fields. A blank or known field means the service default."""
        name = self._provider_name()
        base = brain.clean_url(self.base_var.get())
        if base == brain.preset(name)["base"].rstrip("/"):
            base = ""
        self.config.brainy_mode = bool(self.brainy_var.get())
        self.config.ai_provider = name
        self.config.ai_api_key = self.key_var.get().strip()
        self.config.ai_model = "" if self.model_var.get().strip() == brain.preset(name)["model"] else self.model_var.get().strip()
        self.config.ai_base_url = base
        self.model_var.set(brain.model(self.config))
        self.base_var.set(brain.base_url(self.config))

    def _open_key_page(self) -> None:
        page = brain.preset(self._provider_name())["keys"]
        if not page:
            self.brainy_status.configure(text="Fill the fields by hand for this service.")
            return
        try:
            webbrowser.open(page)
        except Exception:  # noqa: BLE001
            self.brainy_status.configure(text=page)

    def save_brainy(self) -> None:
        self._collect_brain()
        if not save_config(self.config):
            self.brainy_status.configure(text="Cannot write config.json.")
            return
        if self.on_apply is not None:
            try:
                self.on_apply()
            except Exception:
                pass
        state = "on" if self.config.brainy_mode else "off"
        if self.config.brainy_mode and not brain.ready(self.config):
            self.brainy_status.configure(text=f"Saved. Brainy mode is {state}, but it needs an API key.")
            return
        self.brainy_status.configure(text=f"Saved. Brainy mode is {state}.")

    def _test_brain(self) -> None:
        self._collect_brain()
        if not brain.ready(self.config):
            self.brainy_status.configure(
                text="Add an API key first. Ollama and Freebuff2API need no key."
            )
            return
        self.test_button.configure(state="disabled")
        self.brainy_status.configure(text="Talking to the service...")
        box: queue.Queue = queue.Queue()

        def work() -> None:
            try:
                note, names = brain.check(self.config)
            except brain.BrainError as exc:
                box.put(("error", str(exc)))
            except Exception as exc:  # noqa: BLE001
                box.put(("error", str(exc)))
            else:
                box.put(("ok", (note, names)))

        threading.Thread(target=work, daemon=True).start()
        self._poll_brain(box)

    def _poll_brain(self, box: queue.Queue) -> None:
        try:
            kind, value = box.get_nowait()
        except queue.Empty:
            try:
                self.win.after(200, self._poll_brain, box)
            except tk.TclError:
                pass
            return
        try:
            self.test_button.configure(state="normal")
        except tk.TclError:
            return
        if kind == "ok":
            note, names = value
            text = note + (" Models: " + ", ".join(names[:6]) if names else "")
            self.brainy_status.configure(text=text)
        else:
            self.brainy_status.configure(text=str(value))

    def _build_update_tab(self) -> None:
        tab = tk.Frame(self.tabs, padx=8, pady=8)
        self.tabs.add(tab, text="Update")

        here = update.local()
        tk.Label(
            tab,
            text=f"This copy: {update.label(here.version)}",
            anchor="w",
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w", pady=(0, 6))

        self.update_check_var = tk.BooleanVar(
            value=bool(getattr(self.config, "update_check", True))
        )
        tk.Checkbutton(
            tab,
            text="Look for a newer version when the pet starts",
            variable=self.update_check_var,
            anchor="w",
        ).pack(anchor="w", pady=(0, 6))

        row = tk.Frame(tab)
        row.pack(anchor="w", fill="x")
        tk.Label(row, text="Update address:").pack(anchor="w")
        self.update_url_var = tk.StringVar(
            value=str(getattr(self.config, "update_url", ""))
        )
        tk.Entry(row, textvariable=self.update_url_var, width=48).pack(anchor="w", pady=(2, 0))
        tk.Label(
            tab,
            text="Address of the update file (update.json). It shows the new version and the changes.",
            anchor="w",
            fg="#555555",
            wraplength=330,
            justify="left",
        ).pack(anchor="w", pady=(4, 0))

        if here.notes:
            tk.Label(
                tab,
                text="In this version: " + " ".join(here.notes),
                anchor="w",
                fg="#555555",
                wraplength=330,
                justify="left",
            ).pack(anchor="w", pady=(6, 0))

        buttons = tk.Frame(tab)
        buttons.pack(anchor="w", pady=(10, 0))
        self.update_button = tk.Button(buttons, text="Check now", command=self._check_update_now)
        self.update_button.pack(side="left")
        tk.Button(buttons, text="Save update", command=self.save_update).pack(side="left", padx=8)
        tk.Button(buttons, text="Close", command=self.close).pack(side="left")

        self.update_status = tk.Label(
            tab, anchor="w", fg="#555555", wraplength=330, justify="left"
        )
        self.update_status.pack(anchor="w", pady=(8, 0))

    def _check_update_now(self) -> None:
        url = self.update_url_var.get().strip()
        if not url:
            self.update_status.configure(text="Add the update address first.")
            return
        self.update_button.configure(state="disabled")
        self.update_status.configure(text="Looking for a newer version...")
        box: queue.Queue = queue.Queue()

        def work() -> None:
            try:
                found = update.check(url)
            except update.UpdateError as exc:
                box.put(("error", str(exc)))
            except Exception as exc:  # noqa: BLE001
                box.put(("error", str(exc)))
            else:
                box.put(("ok", found))

        threading.Thread(target=work, daemon=True).start()
        self._poll_update(box)

    def _poll_update(self, box: queue.Queue) -> None:
        try:
            kind, value = box.get_nowait()
        except queue.Empty:
            try:
                self.win.after(200, self._poll_update, box)
            except tk.TclError:
                pass
            return
        try:
            self.update_button.configure(state="normal")
        except tk.TclError:
            return
        if kind == "error":
            self.update_status.configure(text=str(value))
            return
        found = value
        if found is None:
            here = update.label(update.current_version())
            self.update_status.configure(text=f"You have the newest version, {here}.")
            return
        text = f"{update.label(found.version)} is ready."
        if found.notes:
            text += " " + " ".join(found.notes)
        self.update_status.configure(text=text)

    def save_update(self) -> None:
        self.config.update_check = bool(self.update_check_var.get())
        self.config.update_url = update.clean_url(self.update_url_var.get())
        self.update_url_var.set(self.config.update_url)
        if not save_config(self.config):
            self.update_status.configure(text="Cannot write config.json.")
            return
        state = "on" if self.config.update_check else "off"
        if not self.config.update_url:
            self.update_status.configure(text=f"Saved. The update check is {state}, but it has no address.")
            return
        self.update_status.configure(text=f"Saved. The update check is {state}.")

    def _build_voice_tab(self) -> None:
        tab = tk.Frame(self.tabs, padx=8, pady=8)
        self.tabs.add(tab, text="Voice")

        tk.Label(
            tab, text="Voice and voice files", anchor="w", font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(0, 6))

        self.voice_status = tk.Label(
            tab, anchor="w", fg="#333333", wraplength=330, justify="left"
        )
        self.voice_status.pack(anchor="w")

        buttons = tk.Frame(tab)
        buttons.pack(anchor="w", pady=(10, 0))
        tk.Button(buttons, text="Close", command=self.close).pack(side="left")

        from .config import CONFIG_PATH

        tk.Label(
            tab,
            text=f"Settings file: {CONFIG_PATH}",
            anchor="w",
            fg="#777777",
            wraplength=330,
            justify="left",
        ).pack(anchor="w", pady=(10, 0))

        self._show_voice_state()

    def _show_voice_state(self) -> None:
        """Keep the voice line up to date while the window is open."""
        if self.voice_state is not None:
            try:
                self.voice_status.configure(text=self.voice_state())
            except Exception:  # noqa: BLE001
                pass
        try:
            self.win.after(1000, self._show_voice_state)
        except tk.TclError:
            pass

    def _build_suggest_tab(self) -> None:
        tab = tk.Frame(self.tabs, padx=8, pady=8)
        self.tabs.add(tab, text="Suggest")

        tk.Label(
            tab, text="Send a note", anchor="w", font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(0, 4))
        tk.Label(
            tab,
            text="A bug, an idea, or a word about the pet. It goes to the person who made the pet.",
            anchor="w",
            fg="#555555",
            wraplength=330,
            justify="left",
        ).pack(anchor="w")

        self.suggest_text = tk.Text(tab, width=40, height=5, wrap="word")
        self.suggest_text.pack(anchor="w", pady=(6, 0))
        row = tk.Frame(tab)
        row.pack(anchor="w", pady=(6, 0))
        self.suggest_button = tk.Button(row, text="Send", command=self.send_suggestion)
        self.suggest_button.pack(side="left")
        self.suggest_status = tk.Label(
            tab, anchor="w", fg="#555555", wraplength=330, justify="left"
        )
        self.suggest_status.pack(anchor="w", pady=(6, 0))

        tk.Frame(tab, height=1, bg="#d0d0d0").pack(fill="x", pady=(12, 8))

        tk.Label(
            tab, text="Inbox", anchor="w", font=("Segoe UI", 10, "bold")
        ).pack(anchor="w", pady=(0, 4))
        self.inbox_list = tk.Listbox(tab, height=6, width=48, activestyle="none")
        self.inbox_list.pack(anchor="w")
        inbox_row = tk.Frame(tab)
        inbox_row.pack(anchor="w", pady=(6, 0))
        self.inbox_button = tk.Button(inbox_row, text="Refresh", command=self.refresh_inbox)
        self.inbox_button.pack(side="left")
        self.inbox_done_button = tk.Button(
            inbox_row, text="Mark as read", command=self.mark_inbox_done
        )
        self.inbox_done_button.pack(side="left", padx=8)
        self.inbox_status = tk.Label(
            tab, anchor="w", fg="#555555", wraplength=330, justify="left"
        )
        self.inbox_status.pack(anchor="w", pady=(6, 0))
        self._inbox_items: list = []

        if suggest.can_read(self.config):
            self.inbox_status.configure(text="Press Refresh to read the notes.")
        else:
            self.inbox_button.configure(state="disabled")
            self.inbox_done_button.configure(state="disabled")
            self.inbox_status.configure(
                text="The inbox is for the owner only. Add the owner key in config.json (suggest_key)."
            )

    def send_suggestion(self) -> None:
        text = self.suggest_text.get("1.0", "end").strip()
        self.suggest_button.configure(state="disabled")
        self.suggest_status.configure(text="Sending...")
        box: queue.Queue = queue.Queue()

        def work() -> None:
            box.put(suggest.send(self.config, text))

        threading.Thread(target=work, daemon=True).start()
        self._poll_suggest(box)

    def _poll_suggest(self, box: queue.Queue) -> None:
        try:
            ok, note = box.get_nowait()
        except queue.Empty:
            try:
                self.win.after(200, self._poll_suggest, box)
            except tk.TclError:
                pass
            return
        try:
            self.suggest_button.configure(state="normal")
            self.suggest_status.configure(text=note)
            if ok:
                self.suggest_text.delete("1.0", "end")
        except tk.TclError:
            pass

    def refresh_inbox(self) -> None:
        self.inbox_button.configure(state="disabled")
        self.inbox_status.configure(text="Reading the notes...")
        box: queue.Queue = queue.Queue()

        def work() -> None:
            box.put(suggest.inbox(self.config))

        threading.Thread(target=work, daemon=True).start()
        self._poll_inbox(box)

    def _poll_inbox(self, box: queue.Queue) -> None:
        try:
            ok, items, note = box.get_nowait()
        except queue.Empty:
            try:
                self.win.after(200, self._poll_inbox, box)
            except tk.TclError:
                pass
            return
        try:
            self.inbox_button.configure(state="normal")
        except tk.TclError:
            return
        if not ok:
            self.inbox_status.configure(text=note)
            return
        self._inbox_items = items
        self.inbox_list.delete(0, "end")
        for item in items:
            mark = "  " if item.done else "* "
            line = f"{mark}{item.when}  v{item.version or '?'}  {item.text}"
            self.inbox_list.insert("end", line[:120])
        if not items:
            self.inbox_status.configure(text="No notes yet.")
            return
        new = sum(1 for item in items if not item.done)
        self.inbox_status.configure(text=f"{len(items)} notes, {new} not read.")

    def mark_inbox_done(self) -> None:
        picked = self.inbox_list.curselection()
        if not picked or picked[0] >= len(self._inbox_items):
            self.inbox_status.configure(text="Pick a note first.")
            return
        item = self._inbox_items[picked[0]]
        ok, note = suggest.mark_done(self.config, item.id)
        if not ok:
            self.inbox_status.configure(text=note)
            return
        self.refresh_inbox()

    # ----- layout -----

    def _place_near(self, master: tk.Misc) -> None:
        self.win.update_idletasks()
        width = self.win.winfo_reqwidth()
        height = self.win.winfo_reqheight()
        screen_w = self.win.winfo_screenwidth()
        screen_h = self.win.winfo_screenheight()
        x = min(max(0, master.winfo_rootx() + 24), max(0, screen_w - width))
        y = min(max(0, master.winfo_rooty() + 24), max(0, screen_h - height))
        self.win.geometry(f"+{x}+{y}")

    def _fill(self) -> None:
        self.listbox.delete(0, "end")
        for name in self.names:
            mark = "  *" if name == self.standard else ""
            self.listbox.insert("end", label(name) + mark)
        if self.current in self.names:
            index = self.names.index(self.current)
            self.listbox.selection_clear(0, "end")
            self.listbox.selection_set(index)
            self.listbox.see(index)
            self.show(self.current)
        elif self.names:
            self.listbox.selection_set(0)
            self.show(self.names[0])

    # ----- chooser -----

    def _picked(self) -> str | None:
        picked = self.listbox.curselection()
        if not picked:
            return None
        return self.names[picked[0]]

    def _on_select(self, _event: tk.Event | None = None) -> None:
        name = self._picked()
        if name:
            self.show(name)

    def _on_double(self, _event: tk.Event | None = None) -> None:
        self.use()

    def show(self, name: str) -> None:
        """Draw the first frame of this sprite next to the list."""
        self.preview.delete("all")
        if name == BUILTIN:
            self._show_builtin()
            return
        frames = self._cache.get(name)
        if frames is None:
            frames = load_frames(self.win, self.assets_root / name)
            self._cache[name] = frames
        image = None
        for state in STATES:
            if frames.get(state):
                image = frames[state][0]
                break
        if image is None:
            self._preview = None
            self.preview.create_text(
                (PREVIEW + 12) // 2,
                (PREVIEW + 12) // 2,
                text="no art",
                fill="#888888",
            )
            return
        factor = max(1, image.width() // PREVIEW)
        self._preview = image.subsample(factor, factor)
        self.preview.create_image(
            (PREVIEW + 12) // 2,
            PREVIEW + 8,
            anchor="s",
            image=self._preview,
        )

    def _show_builtin(self) -> None:
        """Draw the built-in pet from its 16 x 16 colour grid."""
        self._preview = None
        grid = placeholder.picture("idle")
        rows = len(grid)
        side = PREVIEW // rows
        left = (PREVIEW + 12 - side * rows) // 2
        top = PREVIEW + 8 - side * rows
        for row, line in enumerate(grid):
            for col, color in enumerate(line):
                if color == placeholder.TRANSPARENT:
                    continue
                x = left + col * side
                y = top + row * side
                self.preview.create_rectangle(
                    x, y, x + side, y + side, fill=color, outline=color
                )

    # ----- buttons -----

    def use(self) -> None:
        name = self._picked()
        if not name:
            return
        if self.on_use(name):
            self.current = name
            self.status.configure(text=f"Using {label(name)}.")
        else:
            self.status.configure(text=f"Cannot read the art of {label(name)}.")

    def save(self) -> None:
        name = self._picked() or self.current
        if not name:
            self.status.configure(text="Pick a sprite first.")
            return
        self.config.sprite = name
        if not save_config(self.config):
            self.status.configure(text="Cannot write config.json.")
            return
        self.standard = name
        self._fill()
        self.status.configure(text=f"{label(name)} starts next time.")

    def save_behavior(self) -> None:
        try:
            sleep = max(5.0, float(self.sleep_var.get().strip()))
            follow = min(10.0, max(1.0, float(self.follow_wait_var.get().strip())))
        except ValueError:
            self.behavior_status.configure(text="Use a number of seconds.")
            return
        self.config.chat_mode = bool(self.chat_var.get())
        self.config.wander = bool(self.wander_var.get())
        self.config.always_on_top = bool(self.top_var.get())
        self.config.answer_follow_up = bool(self.follow_var.get())
        self.config.answer_follow_up_seconds = follow
        self.config.learning_log = bool(self.learn_var.get())
        self.config.sleep_after_seconds = sleep
        if not save_config(self.config):
            self.behavior_status.configure(text="Cannot write config.json.")
            return
        if self.on_apply is not None:
            try:
                self.on_apply()
            except Exception:
                pass
        state = "on" if self.config.chat_mode else "off"
        self.behavior_status.configure(text=f"Saved. Chat mode is {state}.")

    def close(self) -> None:
        self.on_close()
        try:
            self.win.destroy()
        except tk.TclError:
            pass
