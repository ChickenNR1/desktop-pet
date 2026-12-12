"""Find an app by name and start it on Windows.

Lookup order:
1. built-in names (notepad, calculator, paint, settings, ...)
2. Start Menu shortcuts, exact match first, then partial
3. known install paths (Chrome, Firefox, Edge, Steam, VS Code)
4. fuzzy match on Start Menu names
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from difflib import get_close_matches
from pathlib import Path

from .commands import normalize


@dataclass(frozen=True)
class Target:
    """Something Windows can start."""

    kind: str  # "exe", "path", "shortcut" or "uri"
    value: str


ALIASES: dict[str, Target] = {
    "notepad": Target("exe", "notepad.exe"),
    "calculator": Target("exe", "calc.exe"),
    "calc": Target("exe", "calc.exe"),
    "paint": Target("exe", "mspaint.exe"),
    "mspaint": Target("exe", "mspaint.exe"),
    "file explorer": Target("exe", "explorer.exe"),
    "explorer": Target("exe", "explorer.exe"),
    "files": Target("exe", "explorer.exe"),
    "command prompt": Target("exe", "cmd.exe"),
    "cmd": Target("exe", "cmd.exe"),
    "powershell": Target("exe", "powershell.exe"),
    "terminal": Target("exe", "wt.exe"),
    "windows terminal": Target("exe", "wt.exe"),
    "task manager": Target("exe", "taskmgr.exe"),
    "snipping tool": Target("exe", "snippingtool.exe"),
    "settings": Target("uri", "ms-settings:"),
    "windows settings": Target("uri", "ms-settings:"),
    "control panel": Target("exe", "control.exe"),
    "store": Target("uri", "ms-windows-store:"),
    "microsoft store": Target("uri", "ms-windows-store:"),
    "camera": Target("uri", "microsoft.windows.camera:"),
    "photos": Target("uri", "ms-photos:"),
    "clock": Target("uri", "ms-clock:"),
    "recycle bin": Target("uri", "shell:RecycleBinFolder"),
    "recent files": Target("uri", "shell:Recent"),
    "recent": Target("uri", "shell:Recent"),
    "this pc": Target("exe", "explorer.exe"),
    "my computer": Target("exe", "explorer.exe"),
    "computer": Target("exe", "explorer.exe"),
    "network places": Target("uri", "shell:NetworkPlacesFolder"),
    "downloads": Target("path", os.path.expandvars(r"%USERPROFILE%\Downloads")),
    "documents": Target("path", os.path.expandvars(r"%USERPROFILE%\Documents")),
    "pictures": Target("path", os.path.expandvars(r"%USERPROFILE%\Pictures")),
    "music": Target("path", os.path.expandvars(r"%USERPROFILE%\Music")),
    "videos": Target("path", os.path.expandvars(r"%USERPROFILE%\Videos")),
    "desktop": Target("path", os.path.expandvars(r"%USERPROFILE%\Desktop")),
    "home": Target("path", os.path.expandvars(r"%USERPROFILE%")),
    "device manager": Target("path", os.path.expandvars(r"%SystemRoot%\System32\devmgmt.msc")),
    "disk management": Target("path", os.path.expandvars(r"%SystemRoot%\System32\diskmgmt.msc")),
    "services": Target("path", os.path.expandvars(r"%SystemRoot%\System32\services.msc")),
    "event viewer": Target("path", os.path.expandvars(r"%SystemRoot%\System32\eventvwr.msc")),
    "system information": Target("exe", "msinfo32.exe"),
    "resource monitor": Target("exe", "resmon.exe"),
    "registry editor": Target("exe", "regedit.exe"),
    "network connections": Target("path", os.path.expandvars(r"%SystemRoot%\System32\ncpa.cpl")),
    "programs and features": Target("path", os.path.expandvars(r"%SystemRoot%\System32\appwiz.cpl")),
    "system properties": Target("path", os.path.expandvars(r"%SystemRoot%\System32\sysdm.cpl")),
    "firewall": Target("path", os.path.expandvars(r"%SystemRoot%\System32\firewall.cpl")),
    "sound control panel": Target("path", os.path.expandvars(r"%SystemRoot%\System32\mmsys.cpl")),
    "display control panel": Target("path", os.path.expandvars(r"%SystemRoot%\System32\desk.cpl")),
    "power options": Target("path", os.path.expandvars(r"%SystemRoot%\System32\powercfg.cpl")),
    "date and time control panel": Target("path", os.path.expandvars(r"%SystemRoot%\System32\timedate.cpl")),
    "wifi settings": Target("uri", "ms-settings:network-wifi"),
    "bluetooth settings": Target("uri", "ms-settings:bluetooth"),
    "display settings": Target("uri", "ms-settings:display"),
    "sound settings": Target("uri", "ms-settings:sound"),
    "windows update": Target("uri", "ms-settings:windowsupdate"),
    "installed apps": Target("uri", "ms-settings:appsfeatures"),
    "privacy settings": Target("uri", "ms-settings:privacy"),
    "power settings": Target("uri", "ms-settings:powersleep"),
    "date and time": Target("uri", "ms-settings:dateandtime"),
    "mouse settings": Target("uri", "ms-settings:mousetouchpad"),
    "keyboard settings": Target("uri", "ms-settings:keyboard"),
    "printer settings": Target("uri", "ms-settings:printers"),
    "startup apps": Target("uri", "ms-settings:startupapps"),
    "default apps": Target("uri", "ms-settings:defaultapps"),
    "airplane mode": Target("uri", "ms-settings:network-airplanemode"),
    "night light": Target("uri", "ms-settings:nightlight"),
    "do not disturb": Target("uri", "ms-settings:quiethours"),
    "focus assist": Target("uri", "ms-settings:quiethours"),
    "mobile hotspot": Target("uri", "ms-settings:network-mobilehotspot"),
    "vpn settings": Target("uri", "ms-settings:network-vpn"),
    "proxy settings": Target("uri", "ms-settings:network-proxy"),
    "storage settings": Target("uri", "ms-settings:storagesense"),
    "optional features": Target("uri", "ms-settings:optionalfeatures"),
    "fonts": Target("uri", "ms-settings:fonts"),
    "language settings": Target("uri", "ms-settings:regionlanguage"),
    "region settings": Target("uri", "ms-settings:regionlanguage"),
    "account settings": Target("uri", "ms-settings:yourinfo"),
    "sign in options": Target("uri", "ms-settings:signinoptions"),
    "game bar": Target("uri", "ms-settings:gaming-gamebar"),
    "capture settings": Target("uri", "ms-settings:gaming-gamedvr"),
    "personalization": Target("uri", "ms-settings:personalization"),
    "background settings": Target("uri", "ms-settings:personalization-background"),
    "color settings": Target("uri", "ms-settings:personalization-colors"),
    "themes": Target("uri", "ms-settings:themes"),
    "taskbar settings": Target("uri", "ms-settings:taskbar"),
    "multitasking": Target("uri", "ms-settings:multitasking"),
    "clipboard settings": Target("uri", "ms-settings:clipboard"),
    "search settings": Target("uri", "ms-settings:search"),
    "update history": Target("uri", "ms-settings:windowsupdate-history"),
    "recovery": Target("uri", "ms-settings:recovery"),
    "activation": Target("uri", "ms-settings:activation"),
    "windows security": Target("uri", "windowsdefender:"),
    "defender": Target("uri", "windowsdefender:"),
    "computer management": Target("path", os.path.expandvars(r"%SystemRoot%\System32\compmgmt.msc")),
    "performance monitor": Target("path", os.path.expandvars(r"%SystemRoot%\System32\perfmon.msc")),
    "user accounts": Target("exe", "netplwiz.exe"),
    "certificates": Target("path", os.path.expandvars(r"%SystemRoot%\System32\certmgr.msc")),
    "group policy": Target("path", os.path.expandvars(r"%SystemRoot%\System32\gpedit.msc")),
    "system restore": Target("exe", "rstrui.exe"),
    "windows features": Target("exe", "optionalfeatures.exe"),
    "disk cleanup": Target("exe", "cleanmgr.exe"),
    "character map": Target("exe", "charmap.exe"),
    "magnifier": Target("exe", "magnify.exe"),
    "narrator": Target("exe", "narrator.exe"),
    "on screen keyboard": Target("exe", "osk.exe"),
    "steps recorder": Target("exe", "psr.exe"),
    "remote desktop": Target("exe", "mstsc.exe"),
    "connect to projector": Target("exe", "displayswitch.exe"),
    "temp": Target("path", os.path.expandvars(r"%TEMP%")),
    "appdata": Target("path", os.path.expandvars(r"%APPDATA%")),
    "project": Target("path", str(Path(__file__).resolve().parent.parent)),
}

_DISPLAY_NAMES = {
    "this pc": "This PC",
    "my computer": "This PC",
    "computer": "This PC",
    "recent": "Recent Files",
    "recent files": "Recent Files",
    "network places": "Network",
}

_SEARCH_ALIASES = {
    "google chrome": "chrome",
    "chrome browser": "chrome",
    "microsoft edge": "edge",
    "edge browser": "edge",
    "vs code": "visual studio code",
    "vscode": "visual studio code",
    "code": "visual studio code",
    "steam client": "steam",
    "geforce now": "nvidia geforce now",
    "droidcam": "droidcamapp",
    "ns usb loader": "ns usbloader",
    "browser": "brave",
    "internet": "brave",
}

_KNOWN_PATHS = {
    "chrome": (
        r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
        r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
        r"%LocalAppData%\Google\Chrome\Application\chrome.exe",
    ),
    "firefox": (
        r"%ProgramFiles%\Mozilla Firefox\firefox.exe",
        r"%ProgramFiles(x86)%\Mozilla Firefox\firefox.exe",
    ),
    "edge": (
        r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
        r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
    ),
    "steam": (
        r"%ProgramFiles(x86)%\Steam\steam.exe",
        r"%ProgramFiles%\Steam\steam.exe",
    ),
    "visual studio code": (
        r"%LocalAppData%\Programs\Microsoft VS Code\Code.exe",
        r"%ProgramFiles%\Microsoft VS Code\Code.exe",
    ),
    "brave": (
        r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"%ProgramFiles(x86)%\BraveSoftware\Brave-Browser\Application\brave.exe",
        r"%LocalAppData%\BraveSoftware\Brave-Browser\Application\brave.exe",
    ),
}

_FALLBACKS = {"wt.exe": ("powershell.exe",)}

_shortcuts: list[tuple[str, Path]] | None = None


def _key(name: str) -> str:
    key = normalize(name)
    for word in ("app", "application"):
        if key.startswith(word + " "):
            key = key[len(word) + 1 :]
        if key.endswith(" " + word):
            key = key[: -len(word) - 1]
    return key.strip()


def _start_menu_dirs() -> list[Path]:
    dirs = []
    for env in ("ProgramData", "APPDATA"):
        base = os.environ.get(env)
        if base:
            dirs.append(Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs")
    home = Path.home()
    for extra in (home / "Desktop", home / "OneDrive" / "Desktop"):
        if extra.is_dir():
            dirs.append(extra)
    appdata = os.environ.get("APPDATA")
    if appdata:
        pinned = (
            Path(appdata)
            / "Microsoft"
            / "Internet Explorer"
            / "Quick Launch"
            / "User Pinned"
            / "TaskBar"
        )
        if pinned.is_dir():
            dirs.append(pinned)
    return [path for path in dirs if path.is_dir()]


def _shortcut_index() -> list[tuple[str, Path]]:
    global _shortcuts
    if _shortcuts is None:
        items: list[tuple[str, Path]] = []
        for folder in _start_menu_dirs():
            try:
                for path in folder.rglob("*.lnk"):
                    items.append((normalize(path.stem), path))
            except OSError:
                continue
        _shortcuts = items
    return _shortcuts


def _find_shortcut(name: str) -> Path | None:
    best: tuple[str, Path] | None = None
    for stem, path in _shortcut_index():
        if stem.startswith("uninstall") or not stem:
            continue
        if stem == name:
            return path
        if name and stem.startswith(name + " ") and (best is None or len(stem) < len(best[0])):
            best = (stem, path)
    return best[1] if best else None


def _fuzzy_shortcut(name: str) -> Path | None:
    stems = [stem for stem, _ in _shortcut_index() if not stem.startswith("uninstall")]
    matches = get_close_matches(name, stems, n=1, cutoff=0.8)
    if not matches:
        return None
    for stem, path in _shortcut_index():
        if stem == matches[0]:
            return path
    return None


def _known_path(name: str) -> Path | None:
    for raw in _KNOWN_PATHS.get(name, ()):
        path = Path(os.path.expandvars(raw))
        if path.is_file():
            return path
    return None


def resolve(name: str) -> tuple[Target, str] | None:
    """Find the target for an app name. Returns (target, display name)."""
    key = _key(name)
    if not key:
        return None

    alias = ALIASES.get(key)
    if alias:
        return alias, _DISPLAY_NAMES.get(key, key.title())

    search = _SEARCH_ALIASES.get(key, key)

    shortcut = _find_shortcut(search)
    if shortcut:
        return Target("shortcut", str(shortcut)), shortcut.stem

    known = _known_path(search)
    if known:
        return Target("path", str(known)), search.title()

    game = _steam_match(search)
    if game:
        return game

    fuzzy = _fuzzy_shortcut(search)
    if fuzzy:
        return Target("shortcut", str(fuzzy)), fuzzy.stem

    return None


def launch(target: Target, dry_run: bool = False) -> None:
    """Start the app. Raises OSError when Windows cannot do it."""
    if dry_run:
        return
    if target.kind in ("shortcut", "path", "uri"):
        if not hasattr(os, "startfile"):
            raise OSError("starting apps works only on Windows")
        os.startfile(target.value)  # type: ignore[attr-defined]
        return

    exe = target.value
    try:
        subprocess.Popen([exe], close_fds=True)
    except OSError:
        for fallback in _FALLBACKS.get(exe, ()):
            try:
                subprocess.Popen([fallback], close_fds=True)
                return
            except OSError:
                continue
        raise


# ------------------------------------------------------------------ Steam

_steam_cache: dict[str, tuple[str, str]] | None = None

_STEAM_ALIASES = {
    "csgo": "counter strike 2",
    "cs2": "counter strike 2",
    "gmod": "garrys mod",
    "gta 4": "grand theft auto iv",
    "gta iv": "grand theft auto iv",
    "l4d2": "left 4 dead 2",
    "hoi4": "hearts of iron iv",
    "pubg": "pubg battlegrounds",
}


def _steam_libraries() -> list[Path]:
    """Every Steam library folder, including the extra drives."""
    libraries: list[Path] = []
    for env in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(env)
        if not base:
            continue
        root = Path(base) / "Steam"
        if (root / "steamapps").is_dir() and root not in libraries:
            libraries.append(root)
        folder_file = root / "steamapps" / "libraryfolders.vdf"
        try:
            text = folder_file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in re.finditer(r'"path"\s+"([^"]+)"', text):
            path = Path(match.group(1).replace("\\\\", "\\"))
            if (path / "steamapps").is_dir() and path not in libraries:
                libraries.append(path)
    return libraries


def _steam_games() -> dict[str, tuple[str, str]]:
    """Game name -> (app id, display name)."""
    global _steam_cache
    if _steam_cache is not None:
        return _steam_cache
    games: dict[str, tuple[str, str]] = {}
    for library in _steam_libraries():
        try:
            manifests = list((library / "steamapps").glob("appmanifest_*.acf"))
        except OSError:
            continue
        for manifest in manifests:
            try:
                text = manifest.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            appid = re.search(r'"appid"\s+"(\d+)"', text)
            name = re.search(r'"name"\s+"([^"]+)"', text)
            if not appid or not name:
                continue
            title = name.group(1)
            if title.lower().startswith(("steamworks", "proton", "steam linux runtime")):
                continue
            games[normalize(title)] = (appid.group(1), title)
    _steam_cache = games
    return games


def _steam_match(name: str) -> tuple[Target, str] | None:
    """Find a game in the Steam library."""
    name = _STEAM_ALIASES.get(name, name)
    games = _steam_games()
    if not games:
        return None
    hit = games.get(name)
    if hit is None:
        partial = [key for key in games if name in key]
        if partial:
            hit = games[min(partial, key=len)]
    if hit is None:
        close = get_close_matches(name, list(games), n=1, cutoff=0.86)
        if close:
            hit = games[close[0]]
    if hit is None:
        return None
    return Target("uri", f"steam://rungameid/{hit[0]}"), hit[1]


# ------------------------------------------------------------------ browsers

_BROWSERS = ("brave", "firefox", "chrome", "edge", "opera")


def browser_key(name: str) -> str:
    """Return brave, firefox, chrome, edge or opera, or ""."""
    key = normalize(name)
    for browser in _BROWSERS:
        if browser in key:
            return browser
    return ""


def browser_path(name: str) -> Path | None:
    key = browser_key(name)
    return _known_path(key) if key else None


def open_url(url: str, browser: str = "", dry_run: bool = False) -> None:
    """Open a web address, in the chosen browser when it is installed."""
    if dry_run:
        return
    exe = browser_path(browser) if browser else None
    if exe is not None:
        if exe.name.lower() == "firefox.exe":
            args = [str(exe), "-new-tab", url]
        else:
            args = [str(exe), "--new-tab", url]
        try:
            subprocess.Popen(args, close_fds=True)
            return
        except OSError:
            pass
    if not hasattr(os, "startfile"):
        raise OSError("opening links works only on Windows")
    os.startfile(url)  # type: ignore[attr-defined]
