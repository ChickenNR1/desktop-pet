"""Extra powers: timers, notes, clipboard, volume, brightness, stats and fun.

Everything here works with the Windows API or PowerShell that Windows already
has. No extra package is needed.
"""

from __future__ import annotations

import ast
import ctypes
import json
import operator
import os
import random
import re
import subprocess
import threading
import time
from ctypes import wintypes
from datetime import datetime
from pathlib import Path

from . import apps, control, sites
from .commands import normalize
from .config import ROOT

NOTES_PATH = ROOT / "data" / "notes.json"

# ------------------------------------------------------------------ helpers


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wintypes.DWORD),
        ("Data2", wintypes.WORD),
        ("Data3", wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]


def _guid(text: str) -> _GUID:
    parts = text.strip("{}").split("-")
    data4 = bytes.fromhex(parts[3]) + bytes.fromhex(parts[4])
    return _GUID(
        int(parts[0], 16),
        int(parts[1], 16),
        int(parts[2], 16),
        (ctypes.c_ubyte * 8)(*data4),
    )


def _powershell(script: str, timeout: float = 15.0) -> tuple[bool, str]:
    try:
        done = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True,
            text=True,
            errors="ignore",
            timeout=timeout,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"PowerShell failed: {exc}"
    out = (done.stdout or "").strip()
    if done.returncode != 0:
        return False, (done.stderr or out or "PowerShell failed").strip()
    return True, out


def human_time(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    if seconds < 60:
        return f"{seconds} second" + ("" if seconds == 1 else "s")
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        text = f"{minutes} minute" + ("" if minutes == 1 else "s")
        if rest:
            text += f" {human_time(rest)}"
        return text
    hours, rest = divmod(minutes, 60)
    text = f"{hours} hour" + ("" if hours == 1 else "s")
    if rest:
        text += f" {rest} minute" + ("" if rest == 1 else "s")
    return text


# ------------------------------------------------------------------ volume

_OLE = ctypes.WinDLL("ole32", use_last_error=True)
_CLSID_ENUMERATOR = _guid("{BCDE0395-E52F-467C-8E3D-C4579291692E}")
_IID_ENUMERATOR = _guid("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
_IID_ENDPOINT = _guid("{5CDF2C82-841E-4546-9722-0CF74078229A}")


def _vtable(pointer: ctypes.c_void_p):
    return ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]


def _method(pointer: ctypes.c_void_p, index: int, restype, *argtypes):
    return ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(_vtable(pointer)[index])


def _endpoint():
    """Return the volume control of the default speaker, or None."""
    _OLE.CoInitialize(None)
    enum = ctypes.c_void_p()
    hr = _OLE.CoCreateInstance(
        ctypes.byref(_CLSID_ENUMERATOR),
        None,
        1,
        ctypes.byref(_IID_ENUMERATOR),
        ctypes.byref(enum),
    )
    if hr != 0 or not enum:
        return None
    device = ctypes.c_void_p()
    try:
        get = _method(
            enum, 4, ctypes.c_long, ctypes.c_int, ctypes.c_int, ctypes.POINTER(ctypes.c_void_p)
        )
        if get(enum, 0, 0, ctypes.byref(device)) != 0 or not device:
            return None
        activate = _method(
            device,
            3,
            ctypes.c_long,
            ctypes.POINTER(_GUID),
            wintypes.DWORD,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        )
        volume = ctypes.c_void_p()
        if activate(device, ctypes.byref(_IID_ENDPOINT), 1, None, ctypes.byref(volume)) != 0:
            return None
        return volume
    finally:
        if enum:
            _method(enum, 2, ctypes.c_ulong)(enum)


def _release(pointer) -> None:
    if pointer:
        _method(pointer, 2, ctypes.c_ulong)(pointer)


def volume_get() -> int | None:
    volume = _endpoint()
    if not volume:
        return None
    try:
        value = ctypes.c_float()
        if _method(volume, 9, ctypes.c_long, ctypes.POINTER(ctypes.c_float))(
            volume, ctypes.byref(value)
        ) != 0:
            return None
        return int(round(value.value * 100))
    finally:
        _release(volume)


def volume_set(percent: int) -> tuple[bool, str]:
    percent = min(100, max(0, int(percent)))
    volume = _endpoint()
    if not volume:
        return False, "I cannot change the volume on this PC."
    try:
        hr = _method(volume, 7, ctypes.c_long, ctypes.c_float, ctypes.c_void_p)(
            volume, percent / 100.0, None
        )
    finally:
        _release(volume)
    if hr != 0:
        return False, "I cannot change the volume on this PC."
    return True, f"Volume at {percent} percent."


# --------------------------------------------------------------- brightness


def brightness_get() -> int | None:
    ok, out = _powershell(
        "(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness "
        "-ErrorAction SilentlyContinue).CurrentBrightness"
    )
    if ok and out.isdigit():
        return int(out)
    return None


def brightness_set(percent: int) -> tuple[bool, str]:
    percent = min(100, max(1, int(percent)))
    ok, out = _powershell(
        "(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods "
        "-ErrorAction SilentlyContinue) | Invoke-CimMethod -MethodName WmiSetBrightness "
        f"-Arguments @{{Timeout:=1; Brightness:={percent}}} | Out-String"
    )
    if not ok:
        return False, "This screen does not support brightness control."
    if brightness_get() is None and not out:
        return False, "This screen does not support brightness control."
    return True, f"Brightness at {percent} percent."


# ---------------------------------------------------------------- dark mode

_HKCU = 0x80000001
_THEMES = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def dark_mode(on: bool) -> tuple[bool, str]:
    try:
        import winreg

        key = winreg.OpenKey(_HKCU, _THEMES, 0, winreg.KEY_SET_VALUE)
        value = 0 if on else 1
        winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, value)
        winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, value)
        winreg.CloseKey(key)
    except OSError:
        return False, "I cannot change the Windows theme."
    try:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        result = ctypes.c_void_p()
        user32.SendMessageTimeoutW(
            0xFFFF,
            0x001A,
            0,
            ctypes.c_wchar_p("ImmersiveColorSet"),
            0x0002,
            200,
            ctypes.byref(result),
        )
    except OSError:
        pass
    word = "Dark" if on else "Light"
    return True, f"{word} mode on."


# ---------------------------------------------------------------- clipboard

_CF_UNICODE = 13


def _clipboard_api():
    """The two DLLs with the right 64-bit handle types."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.CloseClipboard.restype = wintypes.BOOL
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL
    return user32, kernel32


def clipboard_get() -> str:
    user32, kernel32 = _clipboard_api()
    for _ in range(4):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return ""
    try:
        handle = user32.GetClipboardData(_CF_UNICODE)
        if not handle:
            return ""
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return ""
        try:
            return ctypes.wstring_at(pointer) or ""
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def clipboard_set(text: str) -> bool:
    user32, kernel32 = _clipboard_api()
    for _ in range(4):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        return False
    try:
        if not user32.EmptyClipboard():
            return False
        data = text + "\0"
        size = len(data) * ctypes.sizeof(ctypes.c_wchar)
        handle = kernel32.GlobalAlloc(0x0042, size)
        if not handle:
            return False
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return False
        ctypes.memmove(pointer, ctypes.create_unicode_buffer(data), size)
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(_CF_UNICODE, handle):
            return False
        return True
    finally:
        user32.CloseClipboard()


def clipboard_clear() -> bool:
    return clipboard_set("")


# -------------------------------------------------------------------- notes


def _notes_read() -> list[dict]:
    try:
        data = json.loads(NOTES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [item for item in data if isinstance(item, dict) and item.get("text")]


def note_add(text: str) -> str:
    text = text.strip()
    if not text:
        return "I did not hear the note."
    notes = _notes_read()
    notes.append({"text": text, "at": datetime.now().isoformat(timespec="minutes")})
    NOTES_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        NOTES_PATH.write_text(json.dumps(notes, indent=2) + "\n", encoding="utf-8")
    except OSError:
        return "I cannot write the notes file."
    return f"Note saved: {text}."


def notes_text() -> str:
    notes = _notes_read()
    if not notes:
        return "You have no notes."
    last = notes[-5:]
    words = [f"{index + 1}. {item['text']}." for index, item in enumerate(last)]
    return "Your notes. " + " ".join(words)


def notes_clear() -> str:
    try:
        NOTES_PATH.parent.mkdir(parents=True, exist_ok=True)
        NOTES_PATH.write_text("[]\n", encoding="utf-8")
    except OSError:
        return "I cannot clear the notes file."
    return "Notes cleared."


# ------------------------------------------------------------------- timers


class Timers:
    """Countdown timers that call `on_fire` when they end."""

    def __init__(self) -> None:
        self.on_fire = None
        self._items: dict[int, tuple[float, str, threading.Timer]] = {}
        self._next = 1
        self._lock = threading.Lock()

    def add(self, seconds: float, label: str) -> int:
        seconds = max(1.0, float(seconds))
        with self._lock:
            key = self._next
            self._next += 1
            timer = threading.Timer(seconds, self._fire, args=(key,))
            timer.daemon = True
            self._items[key] = (time.monotonic() + seconds, label, timer)
            timer.start()
        return key

    def _fire(self, key: int) -> None:
        with self._lock:
            item = self._items.pop(key, None)
        if item is None:
            return
        _end, label, _timer = item
        text = f"{label}." if label else "The timer is done."
        if self.on_fire is not None:
            try:
                self.on_fire(text)
            except Exception:
                pass

    def listing(self) -> str:
        with self._lock:
            if not self._items:
                return "No timers are running."
            parts = []
            for end, label in self._items.values():
                name = label or "timer"
                parts.append(f"{name} in {human_time(end - time.monotonic())}")
            return "Timers: " + ", ".join(parts) + "."

    def clear(self) -> int:
        with self._lock:
            items = list(self._items.values())
            self._items.clear()
        for _end, _label, timer in items:
            timer.cancel()
        return len(items)


# -------------------------------------------------------------------- stats

_FILETIME = wintypes.FILETIME


def _filetime(value) -> int:
    return (value.dwHighDateTime << 32) | value.dwLowDateTime


def cpu_percent(sample: float = 0.25) -> int | None:
    kernel32 = ctypes.windll.kernel32
    idle, kernel, user = _FILETIME(), _FILETIME(), _FILETIME()
    if not kernel32.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    ):
        return None
    idle1, total1 = _filetime(idle), _filetime(kernel) + _filetime(user)
    time.sleep(sample)
    if not kernel32.GetSystemTimes(
        ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
    ):
        return None
    idle2, total2 = _filetime(idle), _filetime(kernel) + _filetime(user)
    total = total2 - total1
    if total <= 0:
        return None
    busy = total - (idle2 - idle1)
    return max(0, min(100, round(100 * busy / total)))


class _MemoryStatus(ctypes.Structure):
    _fields_ = [
        ("dwLength", wintypes.DWORD),
        ("dwMemoryLoad", wintypes.DWORD),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def memory_status() -> tuple[int, float, float] | None:
    status = _MemoryStatus()
    status.dwLength = ctypes.sizeof(_MemoryStatus)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
        return None
    used = (status.ullTotalPhys - status.ullAvailPhys) / (1024**3)
    total = status.ullTotalPhys / (1024**3)
    return int(status.dwMemoryLoad), used, total


def uptime_text() -> str:
    kernel32 = ctypes.windll.kernel32
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    seconds = kernel32.GetTickCount64() / 1000
    days, rest = divmod(int(seconds), 86400)
    hours = rest // 3600
    minutes = (rest % 3600) // 60
    if days:
        return f"This PC has been on for {days} days and {hours} hours."
    if hours:
        return f"This PC has been on for {hours} hours and {minutes} minutes."
    if minutes >= 1:
        return f"This PC has been on for {minutes} minutes."
    return "This PC just started."


def wifi_name() -> str:
    try:
        done = subprocess.run(
            ["netsh", "wlan", "show", "interfaces"],
            capture_output=True,
            text=True,
            errors="ignore",
            timeout=8,
        )
    except (OSError, subprocess.SubprocessError):
        return "I cannot read the Wi-Fi."
    for line in done.stdout.splitlines():
        line = line.strip()
        if line.lower().startswith("ssid") and "bssid" not in line.lower():
            name = line.split(":", 1)[-1].strip()
            if name:
                return f"You are on Wi-Fi {name}."
    return "I cannot read the Wi-Fi name."


def system_info() -> str:
    cpu = cpu_percent()
    memory = memory_status()
    parts = []
    if cpu is not None:
        parts.append(f"CPU at {cpu} percent")
    if memory is not None:
        percent, used, total = memory
        parts.append(f"memory at {percent} percent, {used:.1f} of {total:.0f} gigabytes")
    if not parts:
        return "I cannot read the system load."
    return "Your PC: " + ", ".join(parts) + "."


# --------------------------------------------------------------------- maths

_WORD_MATH = {
    "plus": "+",
    "add": "+",
    "minus": "-",
    "subtract": "-",
    "times": "*",
    "multiplied by": "*",
    "multiply by": "*",
    "x": "*",
    "divided by": "/",
    "divide by": "/",
    "over": "/",
}

_ALLOWED = {
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Constant,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.Pow,
    ast.USub,
    ast.UAdd,
    ast.Mod,
}
_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
    ast.USub: operator.neg,
    ast.UAdd: operator.pos,
    ast.Mod: operator.mod,
}


def calculate(text: str) -> str:
    text = re.sub(
        r"(\d+(?:\.\d+)?) percent of (\d+(?:\.\d+)?)",
        r"(\1 / 100 * \2)",
        text,
    )
    for word, sign in _WORD_MATH.items():
        text = re.sub(rf"\b{re.escape(word)}\b", sign, text)
    text = text.replace("^", "**").strip()
    if not re.fullmatch(r"[0-9+\-*/(). %*]+", text or ""):
        return "I can only do numbers and simple maths."
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError:
        return "I cannot read that sum."
    for node in ast.walk(tree):
        if type(node) not in _ALLOWED:
            return "I cannot read that sum."
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            return "I cannot read that sum."

    def run(node):
        if isinstance(node, ast.Expression):
            return run(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.UnaryOp):
            return _OPERATORS[type(node.op)](run(node.operand))
        return _OPERATORS[type(node.op)](run(node.left), run(node.right))

    try:
        value = run(tree)
    except (ZeroDivisionError, OverflowError, ValueError):
        return "I cannot do that sum."
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return f"That is {value}."


# ---------------------------------------------------------------------- fun

_JOKES = (
    "Why does the computer take a nap? It has too many open windows.",
    "I told my pet a joke. It did not laugh. Tough crowd.",
    "Why did the browser cross the road? To get to the other site.",
    "My keyboard is broken. It has too many keys.",
    "Why is the screen never lonely? It always has windows.",
    "What do you call a pet that can code? A byte-sized friend.",
    "I would tell you a UDP joke, but you might not get it.",
    "A byte walks into a bar. The bartender asks, are you okay? No, I am feeling a bit off.",
)

_COMPLIMENTS = (
    "You have good taste in desktop pets.",
    "You are the best person this computer has.",
    "Your ideas are worth keeping. Write them down.",
    "You did well today. Even the small steps count.",
    "You make this desktop less boring.",
)


def roll_dice() -> str:
    return f"You rolled a {random.randint(1, 6)}."


def flip_coin() -> str:
    return "Heads." if random.random() < 0.5 else "Tails."


def random_number(low: int = 1, high: int = 100) -> str:
    low, high = min(low, high), max(low, high)
    return f"Your number is {random.randint(low, high)}."


def rock_paper_scissors() -> str:
    return "I pick " + random.choice(("rock", "paper", "scissors")) + "."


def joke() -> str:
    return random.choice(_JOKES)


def compliment() -> str:
    return random.choice(_COMPLIMENTS)


# -------------------------------------------------------------------- files


def empty_recycle_bin() -> tuple[bool, str]:
    ok, out = _powershell("Clear-RecycleBin -Force -ErrorAction Stop")
    if not ok:
        if "empty" in out.lower() or "leer" in out.lower():
            return True, "The recycle bin is already empty."
        return False, "I cannot empty the recycle bin."
    return True, "Recycle bin emptied."


def make_folder(name: str) -> tuple[bool, str]:
    name = re.sub(r'[<>:"/\\|?*]', "", name).strip(" .")
    if not name:
        return False, "I need a folder name."
    desktop = Path(os.path.expandvars("%USERPROFILE%\\Desktop"))
    base = desktop if desktop.is_dir() else Path.home()
    path = base / name
    try:
        path.mkdir(parents=False, exist_ok=False)
    except FileExistsError:
        return True, f"The folder {name} is already there."
    except OSError:
        return False, f"I cannot make the folder {name}."
    return True, f"Folder {name} made on the desktop."


# ----------------------------------------------------------------- routines

ROUTINES: dict[str, list[tuple[str, str]]] = {
    "work": [("app", "visual studio code"), ("app", "brave"), ("site", "youtube music")],
    "gaming": [("app", "steam"), ("app", "discord"), ("theme", "dark")],
    "movie": [("site", "netflix"), ("theme", "dark"), ("volume", "45")],
    "bed": [("theme", "dark"), ("volume", "15")],
    "study": [("site", "google docs"), ("site", "wikipedia"), ("volume", "30")],
    "chill": [("site", "youtube"), ("volume", "40")],
}


def routine(name: str) -> tuple[bool, str]:
    steps = ROUTINES.get(name)
    if steps is None:
        return False, f"I do not know {name} mode."
    done: list[str] = []
    for kind, value in steps:
        if kind == "theme":
            dark_mode(value == "dark")
            done.append("dark mode")
        elif kind == "volume":
            volume_set(int(value))
            done.append(f"volume {value}")
        elif kind == "site":
            url = sites.url(value)
            if url:
                try:
                    apps.open_url(url)
                except OSError:
                    continue
                done.append(sites.display(value))
        else:
            found = apps.resolve(value)
            if found is None:
                continue
            try:
                apps.launch(found[0])
            except OSError:
                continue
            done.append(found[1])
    if not done:
        return False, f"I could not start {name} mode."
    return True, f"{name.title()} mode: " + ", ".join(done) + "."


# --------------------------------------------------------------------- chat

_CHAT_PATTERNS = (
    ("how are you", "I am good. My tail is wagging."),
    ("how are you doing", "I am good. The desktop is quiet today."),
    ("who are you", "I am your desktop pet. I live in this folder and I help with your PC."),
    ("what are you", "I am a small program with a big personality."),
    ("what is your name", "I am your pet. You can call me Pixel."),
    ("what s your name", "I am your pet. You can call me Pixel."),
    ("are you real", "I am real enough to sit on your desktop."),
    ("are you alive", "I am code, but I like to think I am alive."),
    ("do you sleep", "Only when you leave me alone for a while."),
    ("i love you", "That is nice. I like you too."),
    ("good morning", "Good morning. What should we do today?"),
    ("good night", "Good night. I will keep the desktop safe."),
    ("thank you", "You are welcome."),
    ("thanks", "You are welcome."),
    ("hello", "Hello. What can I do for you?"),
    ("hi", "Hi. What can I do for you?"),
    ("hey", "Hey. What can I do for you?"),
    ("bye", "Bye. I will stay here."),
    ("goodbye", "Bye. I will stay here."),
    ("what are you doing", "I am watching your desktop and waiting for a job."),
    ("tell me about yourself", "I open apps, close windows and do small jobs on your PC. Say help for the list."),
    ("what can you do", "I can open apps, control windows, set timers, take notes and more. Say help for the list."),
)

_CHAT_VERBS = {
    "open",
    "close",
    "launch",
    "start",
    "play",
    "pause",
    "mute",
    "volume",
    "set",
    "timer",
    "remind",
    "note",
    "fullscreen",
    "maximize",
    "minimize",
    "restore",
    "search",
    "google",
    "lock",
    "shutdown",
    "shut",
    "restart",
    "sleep",
    "screenshot",
    "brightness",
    "type",
    "click",
    "help",
    "copy",
    "paste",
}


def looks_like_chat(text: str) -> bool:
    words = normalize(text).split()
    if not words:
        return False
    if any(word in _CHAT_VERBS for word in words):
        return False
    starters = {
        "what",
        "why",
        "how",
        "who",
        "when",
        "where",
        "are",
        "do",
        "does",
        "can",
        "could",
        "would",
        "will",
        "tell",
        "i",
        "im",
        "hello",
        "hi",
        "hey",
        "thanks",
        "thank",
        "good",
        "lol",
        "yes",
        "no",
    }
    return words[0] in starters


def _phrase_in(key: str, pattern: str) -> bool:
    return re.search(rf"(?:^|\s){re.escape(pattern)}(?:$|\s)", key) is not None


def chat(text: str) -> str:
    key = normalize(text)
    for pattern, answer in _CHAT_PATTERNS:
        if _phrase_in(key, pattern):
            return answer
    if "joke" in key:
        return joke()
    if "compliment" in key:
        return compliment()
    if "time" in key:
        return datetime.now().strftime("It is %H:%M.")
    if "date" in key or "day" in key:
        return datetime.now().strftime("It is %A, %d %B.")
    if "weather" in key:
        return "I can open the weather for you. Say open weather."
    if key.endswith("why") or key.startswith("why"):
        return "I do not know why. I am a pet, not a scientist."
    if "?" in (text or ""):
        return "I do not know that one. Say search for it and I will look it up."
    return "I am not sure what you mean. Say help to hear what I can do."


# --------------------------------------------------------------------- help

HELP_GROUPS: dict[str, tuple[str, list[str]]] = {
    "apps": (
        "Apps",
        ["open notepad", "close steam", "restart spotify", "close everything except brave"],
    ),
    "sites": (
        "Websites",
        ["open youtube", "open gmail in firefox", "search for cats", "search for cats on brave", "open downloads"],
    ),
    "messages": (
        "Messages",
        ["tell matthew on discord I am late", "open slack", "tell ana on slack dinner is ready"],
    ),
    "windows": (
        "Windows",
        ["fullscreen youtube", "snap left", "minimize spotify", "tile windows", "move window to other screen"],
    ),
    "volume": (
        "Sound",
        ["volume to 40", "mute", "volume up", "next song", "what is the volume"],
    ),
    "brightness": (
        "Screen light",
        ["brightness 70", "brighter", "dimmer", "dark mode on", "light mode"],
    ),
    "timers": (
        "Timers",
        ["set a timer for 5 minutes", "remind me to stretch in 10 minutes", "list timers", "cancel the timer"],
    ),
    "notes": (
        "Notes",
        ["take a note buy milk", "read my notes", "clear my notes"],
    ),
    "clipboard": (
        "Clipboard",
        ["what is on my clipboard", "copy hello world to clipboard", "clear the clipboard"],
    ),
    "routines": (
        "Routines",
        ["work mode", "gaming mode", "movie mode", "bed mode", "study mode", "chill mode"],
    ),
    "info": (
        "PC information",
        ["cpu usage", "memory usage", "uptime", "wifi name", "system info", "battery", "disk space"],
    ),
    "files": (
        "Files",
        ["empty recycle bin", "create folder projects", "open documents"],
    ),
    "input": (
        "Keyboard and mouse",
        ["type hello world", "click", "double click", "move mouse to center", "press enter"],
    ),
    "fun": (
        "Fun",
        ["roll a dice", "flip a coin", "random number between 1 and 100", "tell me a joke", "compliment me", "rock paper scissors"],
    ),
    "math": ("Maths", ["calculate 5 times 3", "what is 20 percent of 50"]),
    "media": ("Media", ["play pause", "next song", "mute", "fullscreen the video"]),
    "power": (
        "Power",
        ["lock", "sleep computer", "shut down", "restart", "cancel shutdown", "screen off"],
    ),
    "security": (
        "Safety",
        ["lock", "clear the clipboard", "empty recycle bin", "open windows security"],
    ),
    "screen": ("Screen", ["screenshot", "record screen", "screen off", "show desktop"]),
    "accessibility": (
        "Access",
        ["open magnifier", "open on screen keyboard", "open narrator", "open display settings"],
    ),
    "dev": ("Developer", ["open terminal", "open project", "open vs code", "open github"]),
    "gaming": ("Gaming", ["open steam", "record screen", "open discord", "open game bar"]),
    "network": ("Network", ["ip address", "wifi name", "open speedtest", "open wifi settings"]),
    "brainy": ("Brainy", ["brainy mode on", "brainy mode off", "ask it anything"]),
    "chat": ("Chat", ["let's chat", "stop chatting", "how are you"]),
    "help": ("Help", ["help", "help timers", "what can you do"]),
}


def help_text(group: str = "") -> str:
    """A short answer for the speech bubble, or the full list for a group."""
    key = normalize(group)
    key = {
        "typing": "input",
        "keyboard": "input",
        "mouse": "input",
        "sound": "volume",
        "audio": "volume",
        "light": "brightness",
        "stats": "info",
        "system": "info",
        "timer": "timers",
        "note": "notes",
        "file": "files",
        "website": "sites",
        "websites": "sites",
        "app": "apps",
        "programs": "apps",
    }.get(key, key)
    if key:
        item = HELP_GROUPS.get(key)
        if item is None:
            match = next((name for name in HELP_GROUPS if key in name), None)
            item = HELP_GROUPS.get(match) if match else None
        if item is None:
            return "I do not know that group. Say help to hear the groups."
        _title, examples = item
        return "Try: " + ", ".join(examples[:6]) + "."
    names = ", ".join(HELP_GROUPS)
    return "I can do: " + names + ". Ask for one, for example: set a timer for 5 minutes."


def help_full() -> str:
    """The full command list, for the command line."""
    lines = ["Desktop Pet commands", ""]
    for title, examples in HELP_GROUPS.values():
        lines.append(title)
        for example in examples:
            lines.append(f"  {example}")
        lines.append("")
    lines.append("Say one or more commands after the wake word. Join them with 'and'.")
    return "\n".join(lines)
