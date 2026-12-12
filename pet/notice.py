"""The small window that says a newer version of the pet is ready.

It shows the old and the new version, for example `V1.4 -> V1.5`. The notes
are folded away at first; the button "What changed" opens them. "Download"
opens the link, "Later" closes the window and hides that same version.
"""

from __future__ import annotations

import tkinter as tk
import webbrowser
from collections.abc import Callable

WIDTH = 440
WRAP = WIDTH - 50

FOLDED = "What changed  v"
OPENED = "What changed  ^"


class UpdatePopup:
    """One popup per new version. The caller keeps it and closes it later."""

    def __init__(
        self,
        master: tk.Misc,
        release,
        current: str,
        on_later: Callable[[str], None] | None = None,
        on_close: Callable[[], None] | None = None,
    ) -> None:
        self.release = release
        self.on_later = on_later
        self.on_close = on_close
        self._open = False
        self._closed = False

        self.win = tk.Toplevel(master)
        self.win.title("Update")
        self.win.resizable(False, False)
        try:
            self.win.transient(master)
        except tk.TclError:
            pass
        try:
            self.win.attributes("-topmost", True)
        except tk.TclError:
            pass
        self.win.protocol("WM_DELETE_WINDOW", self.close)

        body = tk.Frame(self.win, padx=16, pady=14)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text=f"V{current}  ->  V{release.version}",
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            body, text="A new version of the pet is ready.", anchor="w", fg="#444444"
        ).pack(anchor="w", pady=(2, 10))

        self.toggle = tk.Button(
            body,
            text=FOLDED,
            command=self.toggle_notes,
            relief="flat",
            anchor="w",
            fg="#0b5cad",
            cursor="hand2",
        )
        self.toggle.pack(anchor="w")

        self.notes = tk.Frame(body)
        items = release.notes or ["No notes for this version."]
        for note in items:
            tk.Label(
                self.notes,
                text="- " + note,
                anchor="w",
                justify="left",
                wraplength=WRAP,
            ).pack(anchor="w", fill="x", pady=1)

        self.buttons = tk.Frame(body)
        self.buttons.pack(anchor="e", pady=(12, 0))
        self.download_button = tk.Button(self.buttons, text="Download", command=self.download)
        self.download_button.pack(side="left")
        if not release.link():
            self.download_button.configure(state="disabled")
        tk.Button(self.buttons, text="Later", command=self.later).pack(side="left", padx=(8, 0))

        self._place()
        try:
            self.win.lift()
        except tk.TclError:
            pass

    # ----- parts -----

    def _place(self) -> None:
        """Put the window in the middle of the screen, a little above it."""
        self.win.update_idletasks()
        width = max(WIDTH, self.win.winfo_reqwidth())
        height = self.win.winfo_reqheight()
        x = max(0, (self.win.winfo_screenwidth() - width) // 2)
        y = max(0, (self.win.winfo_screenheight() - height) // 3)
        self.win.geometry(f"+{x}+{y}")

    def toggle_notes(self) -> None:
        """Open or fold away the list of changes."""
        if self._open:
            self.notes.pack_forget()
            self.toggle.configure(text=FOLDED)
        else:
            # Keep the buttons below the notes by packing the notes above them.
            self.notes.pack(anchor="w", fill="x", pady=(6, 0), before=self.buttons)
            self.toggle.configure(text=OPENED)
        self._open = not self._open
        self.win.geometry("")

    def alive(self) -> bool:
        if self._closed:
            return False
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    # ----- buttons -----

    def download(self) -> None:
        link = self.release.link()
        if link:
            try:
                webbrowser.open(link)
            except Exception:  # noqa: BLE001
                pass
        self.close()

    def later(self) -> None:
        if self.on_later is not None:
            try:
                self.on_later(self.release.version)
            except Exception:  # noqa: BLE001
                pass
        self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self.on_close is not None:
            try:
                self.on_close()
            except Exception:  # noqa: BLE001
                pass
