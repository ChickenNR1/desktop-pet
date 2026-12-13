"""The launcher: one window that installs the pet and starts it.

The launcher is the first program a person opens. It does four jobs:

- copy the pet to a folder of its own,
- get the voice files (about 1.4 GB) with a progress bar,
- make a shortcut on the desktop and in the Start menu,
- and, if the person ticks the box, start the pet with Windows.

It does not start the pet by itself when the install is done. The window says
where the pet is, and the person opens it from the desktop.

    python launcher_app.py

Paths can be pointed at another place for a test:

    PET_INSTALL_DIR   where the program files go
    PET_HOME          where the settings, voice files and logs go
    USERPROFILE       the desktop and the Start menu are read from here
"""

from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
import traceback
import urllib.request
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk
import tkinter as tk

WORD = "DesktopPet"
LAUNCHER = "Launcher.exe"
TITLE = "Desktop Pet"
DOWNLOAD_URL = "https://github.com/ChickenNR1/desktop-pet/releases/latest"
ACCENT = "#2b7a78"
INK = "#1c1b19"
MUTED = "#5f5a52"
LINE = "#d9d3c7"
CARD = "#ffffff"
BACK = "#f4f1ea"


# ----- where things go -----


def code_root() -> Path:
    """The folder the launcher itself sits in."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def install_dir() -> Path:
    wanted = os.environ.get("PET_INSTALL_DIR", "").strip()
    if wanted:
        return Path(wanted)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "Programs" / "DesktopPet"


def data_dir() -> Path:
    wanted = os.environ.get("PET_HOME", "").strip()
    if wanted:
        return Path(wanted)
    return Path.home() / "DesktopPet"


def home() -> Path:
    return Path(os.environ.get("USERPROFILE") or str(Path.home()))


def desktop() -> Path:
    return home() / "Desktop"


def start_menu() -> Path:
    return (
        home()
        / "AppData"
        / "Roaming"
        / "Microsoft"
        / "Windows"
        / "Start Menu"
        / "Programs"
    )


def startup_folder() -> Path:
    return start_menu() / "Startup"


def pet_exe() -> Path:
    return install_dir() / (WORD + ".exe")


def installed() -> bool:
    return pet_exe().is_file()


def source_exe() -> Path | None:
    """DesktopPet.exe next to the launcher."""
    for name in (WORD + ".exe", WORD + "_console.exe"):
        path = code_root() / name
        if path.is_file():
            return path
    return None


def version() -> str:
    import json

    places = [code_root() / "version.json"]
    if getattr(sys, "frozen", False):
        places.append(Path(getattr(sys, "_MEIPASS", code_root())) / "version.json")
    for place in places:
        try:
            return str(json.loads(place.read_text(encoding="utf-8"))["version"])
        except (OSError, ValueError, KeyError):
            continue
    return ""


# ----- shortcuts -----


def make_shortcut(path: Path, target: Path, icon: Path | None = None) -> bool:
    """Write a .lnk with the Windows shell. No extra package is used."""
    path.parent.mkdir(parents=True, exist_ok=True)
    icon_line = ""
    if icon is not None:
        icon_line = f"$s.IconLocation = '{icon}';"
    script = f"""$ErrorActionPreference = 'Stop'
$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{path}')
$s.TargetPath = '{target}'
$s.WorkingDirectory = '{target.parent}'
$s.Description = 'Desktop Pet'
{icon_line}
$s.Save()
"""
    temp = Path(os.environ.get("TEMP") or ".") / "pet-shortcut.ps1"
    try:
        temp.write_text(script, encoding="utf-8")
        done = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(temp),
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    finally:
        temp.unlink(missing_ok=True)
    return done.returncode == 0 and path.is_file()


def remove_shortcut(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


# ----- the window -----


class Launcher(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title(TITLE)
        self.configure(bg=BACK)
        self.resizable(False, False)
        self.geometry("+%d+%d" % (self._near_center()))
        self._set_icon()
        self.messages: queue.Queue = queue.Queue()
        self.worker: threading.Thread | None = None
        self.autostart = tk.BooleanVar(value=self._autostart_on())
        self._build()
        self._show_state()
        self.after(200, self._poll)

    # ----- small helpers -----

    def _near_center(self) -> tuple[int, int]:
        width, height = 560, 470
        screen_w, screen_h = self.winfo_screenwidth(), self.winfo_screenheight()
        return (screen_w - width) // 2, (screen_h - height) // 3

    def _art(self) -> Path | None:
        for base in (data_dir() / "assets" / "pet", code_root() / "assets" / "pet"):
            if (base / "pet.ico").is_file():
                return base
        return None

    def _set_icon(self) -> None:
        """The pet's face on the window and in the task bar."""
        base = self._art()
        if base is not None:
            ico = str(base / "pet.ico")
            for call in (lambda: self.iconbitmap(ico), lambda: self.iconbitmap(default=ico)):
                try:
                    call()
                    return
                except tk.TclError as exc:
                    print("window icon skipped:", exc, flush=True)
            try:
                self._icon_image = tk.PhotoImage(file=str(base / "snowy" / "icon.png"))
                self.iconphoto(True, self._icon_image)
            except tk.TclError:
                pass

    def _autostart_on(self) -> bool:
        return (startup_folder() / "Desktop Pet.lnk").is_file()

    # ----- look -----

    def _build(self) -> None:
        outer = tk.Frame(self, bg=BACK, padx=18, pady=16)
        outer.pack(fill="both", expand=True)

        head = tk.Frame(outer, bg=BACK)
        head.pack(fill="x")
        badge = tk.Label(head, bg=ACCENT, fg="#ffffff", text=" DP ", font=("Segoe UI", 14, "bold"))
        badge.pack(side="left", padx=(0, 10))
        titles = tk.Frame(head, bg=BACK)
        titles.pack(side="left", fill="x", expand=True)
        tk.Label(
            titles, text="Desktop Pet", bg=BACK, fg=INK, font=("Segoe UI", 15, "bold"), anchor="w"
        ).pack(fill="x")
        number = version()
        tk.Label(
            titles,
            text=f"A small pet for your desktop. Version {number}." if number else "A small pet for your desktop.",
            bg=BACK,
            fg=MUTED,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill="x")

        self.card = tk.Frame(
            outer, bg=CARD, highlightthickness=1, highlightbackground=LINE, padx=16, pady=14
        )
        self.card.pack(fill="both", expand=True, pady=(14, 0))

        self.headline = tk.Label(
            self.card, bg=CARD, fg=INK, font=("Segoe UI", 12, "bold"), anchor="w"
        )
        self.headline.pack(fill="x")

        self.body = tk.Label(
            self.card,
            bg=CARD,
            fg=MUTED,
            font=("Segoe UI", 9),
            anchor="w",
            justify="left",
            wraplength=480,
        )
        self.body.pack(fill="x", pady=(4, 10))

        self.bar = ttk.Progressbar(self.card, mode="determinate", maximum=100, length=480)
        self.bar.pack(fill="x", pady=(0, 6))

        self.step = tk.Label(
            self.card, bg=CARD, fg=MUTED, font=("Segoe UI", 9), anchor="w", wraplength=480
        )
        self.step.pack(fill="x")

        self.tick = tk.Checkbutton(
            self.card,
            text="Open the pet when Windows starts",
            variable=self.autostart,
            bg=CARD,
            fg=INK,
            activebackground=CARD,
            font=("Segoe UI", 9),
            anchor="w",
            command=self._save_autostart,
        )
        self.tick.pack(fill="x", pady=(10, 0))

        buttons = tk.Frame(self.card, bg=CARD)
        buttons.pack(fill="x", pady=(12, 0))

        self.install_button = tk.Button(
            buttons,
            text="Install",
            command=self.install,
            bg=ACCENT,
            fg="#ffffff",
            activebackground="#246663",
            activeforeground="#ffffff",
            font=("Segoe UI", 11, "bold"),
            relief="flat",
            padx=22,
            pady=8,
            cursor="hand2",
            disabledforeground="#d3e6e4",
        )

        self.start_button = self._small(buttons, "Start the pet", self.start_pet)
        self.folder_button = self._small(buttons, "Open folder", self.open_folder)
        self.update_button = self._small(buttons, "Check for updates", self.check_updates)
        self.uninstall_button = self._small(buttons, "Remove", self.uninstall)
        self.close_button = self._small(buttons, "Close", self.destroy)

        self.install_button.pack(side="left", padx=(0, 8))

        self.where = tk.Label(
            outer,
            bg=BACK,
            fg=MUTED,
            font=("Segoe UI", 8),
            anchor="w",
            justify="left",
            wraplength=520,
        )
        self.where.pack(fill="x", pady=(10, 0))

    def _small(self, parent: tk.Misc, text: str, command) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=CARD,
            fg=INK,
            activebackground=BACK,
            font=("Segoe UI", 9),
            relief="solid",
            bd=1,
            padx=12,
            pady=7,
            cursor="hand2",
        )

    def _buttons(self, wanted: list[tk.Button]) -> None:
        for button in (
            self.install_button,
            self.start_button,
            self.folder_button,
            self.update_button,
            self.uninstall_button,
            self.close_button,
        ):
            button.pack_forget()
        for button in wanted:
            button.pack(side="left", padx=(0, 8))

    def _show_state(self) -> None:
        self.where.configure(text=f"Your settings, the voice files and the logs go to {data_dir()}.")
        if installed():
            self.headline.configure(text="The pet is ready")
            self.body.configure(
                text=(
                    "Open it from the desktop, or press Start the pet.\n"
                    "Right click the pet for Settings."
                )
            )
            self.bar.configure(value=0)
            self.step.configure(text="")
            self._buttons(
                [
                    self.start_button,
                    self.folder_button,
                    self.update_button,
                    self.uninstall_button,
                    self.close_button,
                ]
            )
            return

        self.headline.configure(text="Install the pet")
        self.body.configure(
            text=(
                "The launcher puts the pet in a folder of its own and gets the voice "
                "files one time. The download is about 1.4 GB.\n"
                "The pet opens apps and closes windows without the voice files too."
            )
        )
        self.bar.configure(value=0)
        self.step.configure(text="")
        self._buttons([self.install_button, self.close_button])

    # ----- install -----

    def install(self) -> None:
        if self.worker and self.worker.is_alive():
            return
        self.install_button.configure(state="disabled")
        self.bar.configure(value=3)
        self.step.configure(text="Copying the pet files.")
        self.headline.configure(text="Installing the pet")
        self.body.configure(text="Keep this window open. You can use your PC.")
        self.worker = threading.Thread(target=self._install_work, daemon=True)
        self.worker.start()

    def _install_work(self) -> None:
        try:
            self._copy_files()
            self.messages.put(("step", "Writing your settings.", 8))
            self._write_config()
            self.messages.put(("step", "Getting the voice files.", 12))
            total, failed = self._get_voice()
            self.messages.put(("step", "Making the shortcut.", 92))
            target = pet_exe()
            icon = target
            made = make_shortcut(desktop() / "Desktop Pet.lnk", target, icon)
            make_shortcut(start_menu() / "Desktop Pet.lnk", target, icon)
            self.messages.put(("step", "Saving the start setting.", 97))
            self._save_autostart()
            if failed:
                self.messages.put(
                    (
                        "done",
                        f"The pet is ready. {failed} of {total} voice files did not come. "
                        "Press Install again when the internet works.",
                        100,
                    )
                )
            elif not made:
                self.messages.put(
                    (
                        "done",
                        "The pet is ready, but the desktop shortcut did not work. "
                        "Press Open folder.",
                        100,
                    )
                )
            else:
                self.messages.put(
                    ("done", "The pet is ready. Open Desktop Pet from your desktop.", 100)
                )
        except Exception as exc:  # noqa: BLE001
            self.messages.put(("error", f"The install stopped: {exc}", 0))
            traceback.print_exc()

    def _copy_files(self) -> None:
        folder = install_dir()
        folder.mkdir(parents=True, exist_ok=True)
        source = source_exe()
        if source is not None:
            shutil.copy2(source, folder / (WORD + ".exe"))
        elif not (folder / (WORD + ".exe")).is_file():
            raise RuntimeError(
                "DesktopPet.exe is not next to the launcher. You opened the source "
                "code, not the app. Download DesktopPet-<version>-Windows.zip from "
                f"{DOWNLOAD_URL} and unpack that file."
            )
        for name in ("START HERE.txt",):
            beside = code_root() / name
            if beside.is_file():
                shutil.copy2(beside, folder / name)

    def _write_config(self) -> None:
        os.environ.setdefault("PET_HOME", str(data_dir()))
        from pet.config import load_config

        data_dir().mkdir(parents=True, exist_ok=True)
        load_config()

    def _get_voice(self) -> tuple[int, int]:
        """Download the voice files. Returns (how many, how many failed)."""
        if os.environ.get("PET_SKIP_VOICE") == "1":
            # A test switch: the install runs without the 1.4 GB download.
            self.messages.put(("step", "Skipping the voice files (test).", 90))
            return 0, 0
        try:
            from voice import download_models, setup_models, settings
        except Exception:  # noqa: BLE001
            self.messages.put(("step", "The voice part is not in this build. The pet still works.", 90))
            return 1, 1

        order = list(setup_models.FILES)
        order.sort(key=lambda key: 0 if setup_models.FILES[key][1] is None else 1)
        total = len(order)
        failed = 0
        for index, key in enumerate(order):
            self.messages.put(("step", f"Voice files: {index + 1} of {total}.", 12 + int(78 * index / max(1, total))))
            try:
                download_models._get(key)  # noqa: SLF001 - one file at a time
            except Exception as exc:  # noqa: BLE001
                failed += 1
                download_models.write_progress(step=key, error=str(exc)[:300])
                continue
            download_models.write_progress(step=key, done=index + 1, total=total)
        download_models.write_progress(
            step="done" if not failed else "stopped", done=total - failed, total=total, error=""
        )
        return total, failed

    def _save_autostart(self) -> None:
        link = startup_folder() / "Desktop Pet.lnk"
        if self.autostart.get():
            if not installed():
                return
            make_shortcut(link, pet_exe(), pet_exe())
        else:
            remove_shortcut(link)

    # ----- the other buttons -----

    def start_pet(self) -> None:
        target = pet_exe()
        if not target.is_file():
            messagebox.showwarning(TITLE, "The pet is not installed. Press Install first.")
            return
        try:
            subprocess.Popen([str(target)], cwd=str(target.parent), close_fds=True)
        except OSError as exc:
            messagebox.showerror(TITLE, f"The pet did not start: {exc}")

    def open_folder(self) -> None:
        folder = install_dir() if installed() else code_root()
        try:
            os.startfile(str(folder))  # type: ignore[attr-defined]
        except OSError as exc:
            messagebox.showerror(TITLE, f"The folder did not open: {exc}")

    def check_updates(self) -> None:
        self.update_button.configure(state="disabled")
        self.step.configure(text="Looking for a newer version...")

        def work() -> None:
            try:
                from pet import update
                from pet.config import load_config

                found = update.check(load_config().update_url)
            except Exception as exc:  # noqa: BLE001
                self.messages.put(("step", f"The update check failed: {exc}", None))
                return
            if found is None:
                self.messages.put(("step", "You have the newest version.", None))
            else:
                self.messages.put(("update", f"Version {found.version} is ready.", None, found.link()))

        threading.Thread(target=work, daemon=True).start()

    def uninstall(self) -> None:
        if not messagebox.askyesno(
            TITLE,
            "Remove the pet?\n\n"
            "This deletes the shortcut, the program and the voice files, and your "
            "settings. Your own files stay.",
            icon="warning",
        ):
            return
        for path in (
            desktop() / "Desktop Pet.lnk",
            start_menu() / "Desktop Pet.lnk",
            startup_folder() / "Desktop Pet.lnk",
        ):
            remove_shortcut(path)
        # A running pet holds its files. Ask it to close first.
        try:
            urllib.request.urlopen("http://127.0.0.1:8765/quit", timeout=2).read()
        except (OSError, ValueError):
            pass
        for folder in (install_dir(), data_dir()):
            shutil.rmtree(folder, ignore_errors=True)
        self.autostart.set(False)
        messagebox.showinfo(TITLE, "The pet is gone. Thank you for trying it.")
        self._show_state()

    # ----- messages from the worker -----

    def _poll(self) -> None:
        try:
            while True:
                message = self.messages.get_nowait()
                self._take(message)
        except queue.Empty:
            pass
        self.after(150, self._poll)

    def _take(self, message: tuple) -> None:
        kind = message[0]
        if kind == "step":
            text, value = message[1], message[2]
            self.step.configure(text=text)
            if value is not None:
                self.bar.configure(value=value)
            return
        if kind == "done":
            text, value = message[1], message[2]
            self._show_state()
            self.headline.configure(text="The pet is ready")
            self.body.configure(
                text=(
                    "Open Desktop Pet from your desktop.\n"
                    "The pet does not start by itself. That is the safe way."
                )
            )
            self.step.configure(text="", fg=MUTED)
            self.bar.configure(value=value)
            return
        if kind == "error":
            self.step.configure(text=message[1], fg="#b03a2e")
            self.install_button.configure(state="normal")
            return
        if kind == "update":
            text, link = message[1], message[3]
            self.update_button.configure(state="normal")
            self.step.configure(text=text)
            if messagebox.askyesno(TITLE, f"{text}\n\nOpen the download page?"):
                webbrowser.open(link)


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    os.environ.setdefault("PET_HOME", str(data_dir()))
    if not getattr(sys, "frozen", False) and source_exe() is None:
        # Started from the source download, which holds no DesktopPet.exe.
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(
            TITLE,
            "This folder is the source code. It is not the app.\n\n"
            "Download DesktopPet-<version>-Windows.zip from the GitHub release, "
            "unpack it, then double click Launcher.exe.\n\n"
            + DOWNLOAD_URL,
            parent=root,
        )
        root.destroy()
        return 0
    app = Launcher()
    if "--install-now" in args:
        app.after(400, app.install)
    app.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
