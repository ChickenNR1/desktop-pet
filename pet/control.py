"""Windows actions: close apps, move windows, press keys, change the system."""

from __future__ import annotations

import ctypes
import os
import re
import shutil
import socket
import subprocess
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .commands import normalize

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
try:
    powrprof = ctypes.WinDLL("powrprof", use_last_error=True)
except OSError:  # pragma: no cover
    powrprof = None

WM_CLOSE = 0x0010
WM_SYSCOMMAND = 0x0112
SC_MONITORPOWER = 0xF170
HWND_BROADCAST = 0xFFFF
SW_MAXIMIZE = 3
SW_MINIMIZE = 6
SW_RESTORE = 9
KEYEVENTF_KEYUP = 0x0002

VK = {
    "enter": 0x0D,
    "escape": 0x1B,
    "esc": 0x1B,
    "tab": 0x09,
    "space": 0x20,
    "backspace": 0x08,
    "delete": 0x2E,
    "home": 0x24,
    "end": 0x23,
    "page up": 0x21,
    "page down": 0x22,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
}
for _n in range(1, 13):
    VK[f"f{_n}"] = 0x6F + _n

MOD = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "windows": 0x5B}
CHAT_APPS = ("discord", "slack")

VK_F11 = 0x7A
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT = 0xB0
VK_MEDIA_PREV = 0xB1
VK_MEDIA_PLAY = 0xB3

_PROCESS_NAMES = {
    "word": ("winword",),
    "excel": ("excel",),
    "powerpoint": ("powerpnt",),
    "outlook": ("outlook",),
    "onenote": ("onenote",),
    "visual studio code": ("code",),
    "vs code": ("code",),
    "visual studio": ("devenv",),
    "cmd": ("cmd",),
    "command prompt": ("cmd",),
    "powershell": ("powershell", "pwsh"),
    "terminal": ("windowsterminal", "wt"),
    "task manager": ("taskmgr",),
    "control panel": ("control",),
    "calculator": ("calculatorapp", "calc"),
    "paint": ("mspaint",),
    "explorer": ("explorer",),
    "file explorer": ("explorer",),
    "steam": ("steam",),
    "brave": ("brave",),
    "chrome": ("chrome",),
    "firefox": ("firefox",),
    "edge": ("msedge",),
    "discord": ("discord",),
    "spotify": ("spotify",),
    "obs": ("obs64", "obs32"),
    "obs studio": ("obs64", "obs32"),
    "teamspeak": ("ts3client_win64", "ts3client_win32"),
    "counter strike 2": ("cs2",),
    "grand theft auto iv": ("gtaiv",),
    "garry s mod": ("hl2",),
    "garrys mod": ("hl2",),
}

_ASK_TO_SAVE = {
    "word",
    "excel",
    "powerpoint",
    "onenote",
    "notepad",
    "wordpad",
    "visual studio code",
    "visual studio",
    "blender",
    "fl studio",
    "paint",
    "mcreator",
    "blockbench",
}

# Processes that Windows or the pet need. "Close everything" never touches them.
_NEVER_CLOSE = {
    "python.exe",
    "pythonw.exe",
    "explorer.exe",
    "dwm.exe",
    "winlogon.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "sihost.exe",
    "taskhostw.exe",
    "ctfmon.exe",
    "fontdrvhost.exe",
    "textinputhost.exe",
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "searchhost.exe",
    "searchapp.exe",
    "runtimebroker.exe",
    "applicationframehost.exe",
    "lockapp.exe",
    "smartscreen.exe",
    "widgets.exe",
    "widgetservice.exe",
    "systemsettingsbroker.exe",
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "windowsterminal.exe",
    "conhost.exe",
    "wt.exe",
}

_BROWSER_STEMS = {"brave", "chrome", "firefox", "msedge", "opera", "vivaldi", "opera_gx"}


@dataclass
class Window:
    hwnd: int
    title: str
    pid: int
    exe: str


def _setup() -> None:
    user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM), wintypes.LPARAM]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.IsIconic.argtypes = [wintypes.HWND]
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]


_setup()


def _process_exe(pid: int) -> str:
    handle = kernel32.OpenProcess(0x1000, False, pid)
    if not handle:
        return ""
    try:
        buffer = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
            return Path(buffer.value).name
    finally:
        kernel32.CloseHandle(handle)
    return ""


def _list_windows() -> list[Window]:
    windows: list[Window] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        windows.append(Window(hwnd, buffer.value, pid.value, _process_exe(pid.value)))
        return True

    user32.EnumWindows(callback, 0)
    return windows


def _processes() -> set[str]:
    try:
        done = subprocess.run(
            ["tasklist", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            errors="ignore",
            timeout=8,
        )
    except (OSError, subprocess.SubprocessError):
        return set()
    names: set[str] = set()
    for line in done.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        first = line.split('","', 1)[0].strip('"')
        if first:
            names.add(first)
    return names


def _task_names(name: str) -> set[str]:
    key = normalize(name)
    compact = key.replace(" ", "")
    aliases = _PROCESS_NAMES.get(key, ())
    found: set[str] = set()
    for exe in _processes():
        stem = normalize(Path(exe).stem)
        cstem = stem.replace(" ", "")
        if stem == key or (compact and cstem == compact) or stem in aliases or cstem in aliases:
            found.add(exe)
    if found:
        return found
    for exe in _processes():
        cstem = normalize(Path(exe).stem).replace(" ", "")
        if len(compact) < 4 or not cstem.startswith(compact):
            continue
        if cstem.startswith(compact + "helper") or "crash" in cstem or "service" in cstem:
            continue
        found.add(exe)
    return found


def _matching_windows(name: str) -> list[Window]:
    key = normalize(name)
    if not key:
        return []
    aliases = _PROCESS_NAMES.get(key, ())
    compact_key = key.replace(" ", "")
    scored: list[tuple[int, Window]] = []
    for window in _list_windows():
        title = normalize(window.title)
        exe = normalize(Path(window.exe).stem) if window.exe else ""
        compact_exe = exe.replace(" ", "")
        score = 0
        if exe and (exe == key or (compact_key and compact_exe == compact_key)):
            score = 5
        elif title == key:
            score = 4
        elif exe and (exe in aliases or compact_exe in aliases):
            score = 4
        elif key and key in title:
            score = 3
        elif exe and compact_key and compact_key in compact_exe:
            score = 2
        if score:
            scored.append((score, window))
    scored.sort(key=lambda item: -item[0])
    return [window for _, window in scored]


def _focus(hwnd: int) -> None:
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    user32.SetForegroundWindow(hwnd)


def _press(vk: int, mods: tuple[int, ...] = (), hold: float = 0.04) -> None:
    for mod in mods:
        user32.keybd_event(mod, 0, 0, 0)
    user32.keybd_event(vk, 0, 0, 0)
    time.sleep(hold)
    user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
    for mod in reversed(mods):
        user32.keybd_event(mod, 0, KEYEVENTF_KEYUP, 0)
    time.sleep(0.05)


def _tap(vk: int, times: int = 1) -> None:
    for _ in range(times):
        _press(vk, hold=0.02)


class _KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", _KEYBDINPUT), ("mi", _MOUSEINPUT)]


class _INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _INPUTUNION)]


def type_text(text: str) -> tuple[bool, str]:
    """Type text into the front window, as if the user typed it."""
    if not text:
        return False, "I have nothing to type."
    iconst = 1  # INPUT_KEYBOARD
    unicode_flag = 0x0004
    keyup = 0x0002
    for char in text:
        if char == "\n":
            _press(VK["enter"])
            continue
        if char == "\t":
            _press(VK["tab"])
            continue
        code = ord(char)
        if code > 0xFFFF:
            continue
        for flags in (unicode_flag, unicode_flag | keyup):
            item = _INPUT()
            item.type = iconst
            item.u.ki = _KEYBDINPUT(0, code, flags, 0, None)
            user32.SendInput(1, ctypes.byref(item), ctypes.sizeof(_INPUT))
        time.sleep(0.004)
    return True, "Typing."


def is_open(name: str) -> bool:
    """True when a window of this app is on the screen."""
    return bool(_matching_windows(name))


def wait_for_window(name: str, timeout: float = 12.0) -> bool:
    """Wait until the app shows a window."""
    end = time.time() + timeout
    while time.time() < end:
        if _matching_windows(name):
            return True
        time.sleep(0.5)
    return False


def _same_key(title: str, person: str) -> bool:
    """True when the person is in the window title, letter by letter.

    The title "@Matthew" must match "matthew". The title "@Tim" must not match
    "matthew" only because of the shared letters.
    """
    want = re.sub(r"[^a-z0-9]+", "", (person or "").lower())
    if not want:
        return False
    return want in re.sub(r"[^a-z0-9]+", "", (title or "").lower())


def window_title(hwnd: int) -> str:
    """The title of one window."""
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    return buffer.value


def send_message(name: str, person: str, text: str) -> tuple[bool, str]:
    """Send one message to one person in a chat app.

    Discord and Slack open their quick switcher with Ctrl and K. The pet types
    the name, presses Enter on the first result, types the line and sends it.
    Before the send it reads the window title, which holds the name of the talk
    it landed in. If the name is not there, it stops and sends nothing.
    """
    if name not in CHAT_APPS:
        return False, "I can only send messages in Discord and Slack."
    person, text = (person or "").strip(), (text or "").strip()
    if not person or not text:
        return False, "I did not hear who and what."
    windows = _matching_windows(name)
    if not windows:
        return False, f"{name.title()} is not open."
    _focus(windows[0].hwnd)
    time.sleep(0.6)
    _press(ord("K"), (MOD["ctrl"],))
    time.sleep(0.9)
    type_text(person)
    time.sleep(1.2)
    _press(VK["enter"])
    time.sleep(1.3)
    title = window_title(user32.GetForegroundWindow())
    if not _same_key(title, person):
        _press(VK["escape"])
        return False, f"I cannot find {person}. Nothing was sent."
    type_text(text)
    time.sleep(0.3)
    _press(VK["enter"])
    return True, f"Message sent to {person.title()}."


def mouse_click(double: bool = False) -> tuple[bool, str]:
    """Click the left mouse button where the pointer is."""
    for index in range(2 if double else 1):
        user32.mouse_event(0x0002, 0, 0, 0, 0)
        user32.mouse_event(0x0004, 0, 0, 0, 0)
        if index == 0 and double:
            time.sleep(0.08)
    return True, "Double click." if double else "Click."


def mouse_center() -> tuple[bool, str]:
    """Move the pointer to the middle of the main screen."""
    width = user32.GetSystemMetrics(0)
    height = user32.GetSystemMetrics(1)
    user32.SetCursorPos(width // 2, height // 2)
    return True, "Mouse moved to the center."


def tile_windows() -> tuple[bool, str]:
    """Put the two first normal windows side by side."""
    windows = [
        window
        for window in _list_windows()
        if normalize(window.title) != "desktop pet"
        and window.exe
        and window.exe.lower() not in _NEVER_CLOSE
    ]
    if len(windows) < 2:
        return False, "I need two open windows."
    first, second = windows[0], windows[1]
    _focus(first.hwnd)
    time.sleep(0.35)
    _press(0x25, (MOD["win"],))
    time.sleep(0.35)
    _focus(second.hwnd)
    time.sleep(0.35)
    _press(0x27, (MOD["win"],))
    return True, "Windows side by side."


def close_app(name: str) -> tuple[bool, str]:
    """Close a running app. Without a name, close the front window."""
    if not name:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return False, "No window is open."
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = _process_exe(pid.value).lower()
        if exe in ("python.exe", "pythonw.exe"):
            return False, "I will not close myself."
        user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        return True, "Closing the window."

    label = name
    windows = _matching_windows(name)
    for window in windows:
        user32.PostMessageW(window.hwnd, WM_CLOSE, 0, 0)
    exes = {window.exe for window in windows if window.exe}
    exes |= _task_names(name)
    if not windows and not exes:
        return False, f"{label} is not running."

    time.sleep(0.8)
    running = {exe.lower() for exe in _processes()}
    remaining = {exe for exe in exes if exe.lower() in running}
    key = normalize(name)
    if remaining and key not in _ASK_TO_SAVE:
        for exe in remaining:
            subprocess.run(
                ["taskkill", "/IM", exe, "/F"],
                capture_output=True,
                text=True,
                errors="ignore",
                timeout=8,
            )
    return True, f"Closing {label}."


def _exe_key(exe: str) -> str:
    return normalize(Path(exe).stem).replace(" ", "")


def _ask_exes() -> set[str]:
    """Exe stems that must not be force closed, because they ask to save."""
    names: set[str] = set()
    for name in _ASK_TO_SAVE:
        names.add(name.replace(" ", ""))
        names.update(_PROCESS_NAMES.get(name, ()))
    return names


def _app_label(exe: str) -> str:
    stem = Path(exe).stem
    for name, aliases in _PROCESS_NAMES.items():
        if stem.lower() in aliases:
            return name.title()
    return stem.replace("_", " ").replace("-", " ").title()


def _keep_window(window: Window, keep: list[str]) -> bool:
    """True when this window belongs to a name the user wants to keep."""
    exe = _exe_key(window.exe)
    title = normalize(window.title)
    for name in keep:
        key = name.replace(" ", "")
        if key == "browser" and exe in _BROWSER_STEMS:
            return True
        if exe and (exe == key or exe in _PROCESS_NAMES.get(name, ())):
            return True
        if name and f" {name} " in f" {title} ":
            return True
    return False


def close_site(name: str) -> tuple[bool, str]:
    """Close the browser tab that shows a site, not the whole browser."""
    windows = _matching_windows(name)
    if not windows:
        return False, f"{name} is not open."
    _focus(windows[0].hwnd)
    time.sleep(0.25)
    _press(0x57, (MOD["ctrl"],))
    return True, f"Closing the {name} tab."


def close_everything(keep: list[str] | None = None, browsers_only: bool = False) -> tuple[bool, str]:
    """Close every app window, except the names in `keep`."""
    keep = [normalize(name) for name in (keep or []) if normalize(name)]
    me = os.getpid()
    groups: dict[str, list[Window]] = {}
    labels: dict[str, str] = {}

    for window in _list_windows():
        if window.pid == me:
            continue
        exe = (window.exe or "").lower()
        if not exe or exe in _NEVER_CLOSE:
            continue
        stem = _exe_key(exe)
        if browsers_only and stem not in _BROWSER_STEMS:
            continue
        if _keep_window(window, keep):
            continue
        groups.setdefault(exe, []).append(window)
        labels.setdefault(exe, _app_label(exe))

    if not groups:
        return True, "Nothing to close."

    for windows in groups.values():
        for window in windows:
            user32.PostMessageW(window.hwnd, WM_CLOSE, 0, 0)

    time.sleep(0.8)
    running = {exe.lower() for exe in _processes()}
    ask = _ask_exes()
    for exe in groups:
        if exe not in running or _exe_key(exe) in ask:
            continue
        subprocess.run(
            ["taskkill", "/IM", exe, "/F"],
            capture_output=True,
            text=True,
            errors="ignore",
            timeout=8,
        )

    closed = sorted(labels.values())
    if keep:
        kept = ", ".join(name.title() for name in keep)
        return True, f"Closed everything except {kept}."
    if len(closed) <= 3:
        return True, "Closed " + _join(closed) + "."
    return True, f"Closed {len(closed)} apps."


def _join(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def window_action(name: str, action: str) -> tuple[bool, str]:
    """Focus, maximize, minimize, restore or fullscreen a window."""
    if name:
        windows = _matching_windows(name)
        if not windows:
            return False, f"{name} is not open."
        hwnd = windows[0].hwnd
        label = name
    else:
        hwnd = user32.GetForegroundWindow()
        label = "the window"
    if not hwnd:
        return False, "No window is open."

    if action == "focus":
        _focus(hwnd)
        return True, f"Switching to {label}."
    if action == "maximize":
        user32.ShowWindow(hwnd, SW_MAXIMIZE)
        _focus(hwnd)
        return True, f"Maximizing {label}."
    if action == "minimize":
        user32.ShowWindow(hwnd, SW_MINIMIZE)
        return True, f"Minimizing {label}."
    if action == "restore":
        user32.ShowWindow(hwnd, SW_RESTORE)
        _focus(hwnd)
        return True, f"Restoring {label}."
    if action in ("fullscreen", "unfullscreen"):
        _focus(hwnd)
        time.sleep(0.35)
        _press(VK_F11)
        word = "Fullscreen" if action == "fullscreen" else "Leaving fullscreen for"
        return True, f"{word} {label}."
    return False, "I do not know that window action."


def _battery() -> str:
    class Power(ctypes.Structure):
        _fields_ = [
            ("ACLineStatus", wintypes.BYTE),
            ("BatteryFlag", wintypes.BYTE),
            ("BatteryLifePercent", wintypes.BYTE),
            ("SystemStatusFlag", wintypes.BYTE),
            ("BatteryLifeTime", wintypes.DWORD),
            ("BatteryFullLifeTime", wintypes.DWORD),
        ]

    status = Power()
    if not kernel32.GetSystemPowerStatus(ctypes.byref(status)):
        return "I cannot read the battery."
    if status.BatteryLifePercent == 255:
        return "No battery. This is a desktop."
    state = "charging" if status.ACLineStatus == 1 else "on battery"
    return f"Battery at {status.BatteryLifePercent} percent, {state}."


def _local_ip() -> str:
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
        finally:
            sock.close()
    except OSError:
        return "I cannot read the network address."


def _disk() -> str:
    root = os.environ.get("SystemDrive", "C:") + "\\"
    try:
        usage = shutil.disk_usage(root)
    except OSError:
        return "I cannot read the disk."
    free = usage.free / (1024**3)
    total = usage.total / (1024**3)
    return f"{free:.0f} gigabytes free of {total:.0f}."


def _sleep_pc() -> None:
    time.sleep(1.5)
    if powrprof is not None:
        powrprof.SetSuspendState(False, False, False)


def run(action: str) -> tuple[bool, str]:
    """Run a system action by its short name."""
    try:
        if action == "volume_up":
            _tap(VK_VOLUME_UP, 5)
            return True, "Volume up."
        if action == "volume_down":
            _tap(VK_VOLUME_DOWN, 5)
            return True, "Volume down."
        if action == "mute":
            _tap(VK_VOLUME_MUTE)
            return True, "Mute."
        if action == "play_pause":
            _tap(VK_MEDIA_PLAY)
            return True, "Done."
        if action == "next_track":
            _tap(VK_MEDIA_NEXT)
            return True, "Next song."
        if action == "previous_track":
            _tap(VK_MEDIA_PREV)
            return True, "Previous song."
        if action == "screenshot":
            _press(0x53, (MOD["win"], MOD["shift"]))
            return True, "Screenshot tool open."
        if action == "lock":
            user32.LockWorkStation()
            return True, "Locking."
        if action == "sleep":
            threading.Timer(1.5, _sleep_pc).start()
            return True, "Going to sleep."
        if action == "shutdown":
            subprocess.Popen(["shutdown", "/s", "/t", "30"])
            return True, "Shutting down in 30 seconds. Say cancel shutdown to stop."
        if action == "restart":
            subprocess.Popen(["shutdown", "/r", "/t", "30"])
            return True, "Restarting in 30 seconds. Say cancel shutdown to stop."
        if action == "cancel_shutdown":
            subprocess.run(["shutdown", "/a"], capture_output=True)
            return True, "Shutdown cancelled."
        if action == "sign_out":
            subprocess.Popen(["shutdown", "/l"])
            return True, "Signing out."
        if action == "show_desktop":
            _press(0x44, (MOD["win"],))
            return True, "Show desktop."
        if action == "task_view":
            _press(0x09, (MOD["win"],))
            return True, "Task view."
        if action == "new_desktop":
            _press(0x44, (MOD["ctrl"], MOD["win"]))
            return True, "New desktop."
        if action == "close_desktop":
            _press(0x73, (MOD["ctrl"], MOD["win"]))
            return True, "Desktop closed."
        if action == "next_desktop":
            _press(0x27, (MOD["ctrl"], MOD["win"]))
            return True, "Next desktop."
        if action == "previous_desktop":
            _press(0x25, (MOD["ctrl"], MOD["win"]))
            return True, "Previous desktop."
        if action == "screen_off":
            user32.SendMessageW(HWND_BROADCAST, WM_SYSCOMMAND, SC_MONITORPOWER, 2)
            return True, "Screen off."
        if action == "record":
            _press(0x52, (MOD["win"], MOD["alt"]))
            return True, "Screen recording on or off."
        if action == "game_bar":
            _press(0x47, (MOD["win"],))
            return True, "Game bar."
        if action == "dictate":
            _press(0x48, (MOD["win"],))
            return True, "Voice typing."
        if action == "move_screen":
            _press(0x27, (MOD["win"], MOD["shift"]))
            return True, "Window moved to the next screen."
        if action == "move_screen_left":
            _press(0x25, (MOD["win"], MOD["shift"]))
            return True, "Window moved to the left screen."
        if action == "mic_mute":
            _press(0x4B, (MOD["win"], MOD["alt"]))
            return True, "Microphone toggled."
        if action == "paste_plain":
            _press(0x56, (MOD["ctrl"], MOD["shift"]))
            return True, "Pasted without formatting."
        if action == "quick_settings":
            _press(0x41, (MOD["win"],))
            return True, "Quick settings."
        if action == "notifications":
            _press(0x4E, (MOD["win"],))
            return True, "Notifications."
        if action == "widgets":
            _press(0x57, (MOD["win"],))
            return True, "Widgets."
        if action == "emoji":
            _press(0xBE, (MOD["win"],))
            return True, "Emoji."
        if action == "clipboard":
            _press(0x56, (MOD["win"],))
            return True, "Clipboard."
        if action == "switch_window":
            _press(0x09, (MOD["alt"],))
            return True, "Switching."
        if action == "next_tab":
            _press(0x09, (MOD["ctrl"],))
            return True, "Next tab."
        if action == "previous_tab":
            _press(0x09, (MOD["ctrl"], MOD["shift"]))
            return True, "Previous tab."
        if action == "new_window":
            _press(0x4E, (MOD["ctrl"],))
            return True, "New window."
        if action == "private_window":
            _press(0x4E, (MOD["ctrl"], MOD["shift"]))
            return True, "Private window."
        if action == "scroll_up":
            _tap(VK["page up"], 2)
            return True, "Scrolling up."
        if action == "scroll_down":
            _tap(VK["page down"], 2)
            return True, "Scrolling down."
        if action == "snap_left":
            _press(0x25, (MOD["win"],))
            return True, "Snapped left."
        if action == "snap_right":
            _press(0x27, (MOD["win"],))
            return True, "Snapped right."
        if action == "hibernate":
            subprocess.Popen(["shutdown", "/h"])
            return True, "Hibernating."
        if action == "time":
            return True, datetime.now().strftime("It is %H:%M.")
        if action == "date":
            return True, datetime.now().strftime("It is %A, %d %B %Y.")
        if action == "battery":
            return True, _battery()
        if action == "ip":
            return True, f"Your local address is {_local_ip()}."
        if action == "disk":
            return True, _disk()
        if action.startswith("press:"):
            key = action.split(":", 1)[1]
            vk = VK.get(key)
            if vk is None:
                return False, f"I do not know the key {key}."
            _press(vk)
            return True, "Done."

        combos = {
            "save": ((MOD["ctrl"],), 0x53),
            "copy": ((MOD["ctrl"],), 0x43),
            "paste": ((MOD["ctrl"],), 0x56),
            "undo": ((MOD["ctrl"],), 0x5A),
            "redo": ((MOD["ctrl"],), 0x59),
            "select_all": ((MOD["ctrl"],), 0x41),
            "find": ((MOD["ctrl"],), 0x46),
            "print": ((MOD["ctrl"],), 0x50),
            "new_tab": ((MOD["ctrl"],), 0x54),
            "close_tab": ((MOD["ctrl"],), 0x57),
            "reopen_tab": ((MOD["ctrl"], MOD["shift"]), 0x54),
            "reload": ((), 0x74),
            "back": ((MOD["alt"],), 0x25),
            "forward": ((MOD["alt"],), 0x27),
            "zoom_in": ((MOD["ctrl"],), 0xBB),
            "zoom_out": ((MOD["ctrl"],), 0xBD),
            "zoom_reset": ((MOD["ctrl"],), 0x30),
        }
        combo = combos.get(action)
        if combo is not None:
            mods, vk = combo
            _press(vk, mods)
            return True, "Done."
        return False, "I do not know that command."
    except Exception as exc:  # noqa: BLE001
        return False, f"I cannot do that: {exc}"
