"""Turn a spoken sentence into one or more commands.

The expected phrase is "Hey <name>, can you open <app>?".
One sentence can hold several commands: "open Brave and open YouTube".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher

WAKE_WORDS = ("hey", "hi", "ok", "okay", "yo")

_OPEN_VERBS = ("open", "launch", "start", "run", "show", "go")
_CLOSE_VERBS = ("close", "quit", "exit", "kill")
_WINDOW_VERBS = {
    "fullscreen": "fullscreen",
    "maximize": "maximize",
    "maximise": "maximize",
    "expand": "maximize",
    "minimize": "minimize",
    "minimise": "minimize",
    "hide": "minimize",
    "restore": "restore",
    "unfullscreen": "unfullscreen",
    "windowed": "unfullscreen",
    "focus": "focus",
    "switch": "focus",
    "bring": "focus",
}
_LEADINS = (
    "can you please",
    "can you",
    "could you please",
    "could you",
    "would you",
    "will you",
    "please",
    "kindly",
    "just",
    "make",
    "put",
)
_TARGET_HEAD = ("up", "the", "my", "a", "an", "to", "on", "folder")
_TARGET_TAIL = (
    "please",
    "now",
    "thanks",
    "thank you",
    "for me",
    "app",
    "application",
    "the",
    "tab",
    "website",
    "web site",
    "page",
    "site",
    "browser",
    "folder",
    "in",
    "to",
    "front",
    "key",
    "button",
)
_BROWSERS = ("brave", "firefox", "chrome", "edge", "opera")
_SEARCH_SITES = ("youtube", "github", "amazon", "wikipedia", "reddit", "spotify", "steam", "brave")
_SEARCH_ENGINES = ("google", "brave")

# Apps with a quick switcher: Ctrl and K, type a name, Enter.
CHAT_APPS = ("discord", "slack")
_MESSAGE_VERBS = ("tell", "text", "dm", "message", "msg", "send")
_MESSAGE_FILLER = ("a", "an", "the", "to", "my", "message", "note", "text", "that", "saying")
_NOISE = {
    "thanks",
    "thank you",
    "please",
    "hello",
    "hi",
    "yes",
    "no",
    "ok",
    "okay",
    "never mind",
}
_PRONOUNS = {"it", "this", "that", "current", "active", "the window"}
_ALL_TARGETS = {
    "everything",
    "all",
    "every",
    "apps",
    "all apps",
    "every app",
    "every application",
    "all applications",
    "all programs",
    "every program",
    "all windows",
    "every window",
    "it all",
    "all of it",
    "all of them",
    "everything open",
    "all open apps",
    "everything running",
    "all running apps",
    "all browsers",
    "every browser",
    "browsers",
    "all browser windows",
    "all the apps",
    "all the programs",
    "all the windows",
    "all the browsers",
    "everything else",
    "everything on screen",
    "everything on the screen",
    "everything on my screen",
    "the rest",
}
_SPLIT = re.compile(r"\b(?:and|then|also|plus)\b|[,;]")
_NAME_SIMILARITY = 0.75


@dataclass(frozen=True)
class Action:
    """One thing to do."""

    kind: str  # "open", "search", "close", "window", "system", "restart", "special"
    target: str = ""
    browser: str = ""
    provider: str = ""
    verb: str = ""
    arg: str = ""


@dataclass(frozen=True)
class Parsed:
    """Result of reading one sentence."""

    kind: str  # "open", "wake" or "none"
    app: str = ""  # last target, kept for older code
    woke: bool = False
    actions: tuple[Action, ...] = ()


_SYSTEM = {
    "volume up": "volume_up",
    "turn up the volume": "volume_up",
    "louder": "volume_up",
    "volume down": "volume_down",
    "turn down the volume": "volume_down",
    "quieter": "volume_down",
    "mute": "mute",
    "unmute": "mute",
    "play": "play_pause",
    "pause": "play_pause",
    "pause music": "play_pause",
    "play pause": "play_pause",
    "resume music": "play_pause",
    "next song": "next_track",
    "next track": "next_track",
    "skip song": "next_track",
    "next tab": "next_tab",
    "previous song": "previous_track",
    "previous track": "previous_track",
    "last song": "previous_track",
    "previous tab": "previous_tab",
    "last tab": "previous_tab",
    "screenshot": "screenshot",
    "screen shot": "screenshot",
    "take a screenshot": "screenshot",
    "lock": "lock",
    "lock screen": "lock",
    "lock the screen": "lock",
    "lock the computer": "lock",
    "sleep computer": "sleep",
    "put the computer to sleep": "sleep",
    "put the pc to sleep": "sleep",
    "shut down": "shutdown",
    "shutdown": "shutdown",
    "power off": "shutdown",
    "turn off the computer": "shutdown",
    "restart": "restart",
    "restart computer": "restart",
    "restart the computer": "restart",
    "reboot": "restart",
    "cancel shutdown": "cancel_shutdown",
    "abort shutdown": "cancel_shutdown",
    "sign out": "sign_out",
    "log out": "sign_out",
    "show desktop": "show_desktop",
    "minimize all": "show_desktop",
    "task view": "task_view",
    "window view": "task_view",
    "new desktop": "new_desktop",
    "create desktop": "new_desktop",
    "close desktop": "close_desktop",
    "next desktop": "next_desktop",
    "previous desktop": "previous_desktop",
    "screen off": "screen_off",
    "turn off screen": "screen_off",
    "turn off the screen": "screen_off",
    "turn off the monitor": "screen_off",
    "quick settings": "quick_settings",
    "notifications": "notifications",
    "notification center": "notifications",
    "widgets": "widgets",
    "emoji": "emoji",
    "clipboard": "clipboard",
    "clipboard history": "clipboard",
    "switch window": "switch_window",
    "alt tab": "switch_window",
    "save": "save",
    "copy": "copy",
    "paste": "paste",
    "undo": "undo",
    "redo": "redo",
    "select all": "select_all",
    "find": "find",
    "print": "print",
    "new tab": "new_tab",
    "new window": "new_window",
    "private window": "private_window",
    "incognito": "private_window",
    "incognito window": "private_window",
    "private tab": "private_window",
    "scroll up": "scroll_up",
    "scroll down": "scroll_down",
    "page up": "page_up",
    "page down": "page_down",
    "select everything": "select_all",
    "snap left": "snap_left",
    "snap right": "snap_right",
    "snap the window left": "snap_left",
    "snap the window right": "snap_right",
    "snap it left": "snap_left",
    "snap it right": "snap_right",
    "hibernate": "hibernate",
    "standby": "sleep",
    "minimize everything": "show_desktop",
    "close tab": "close_tab",
    "reopen tab": "reopen_tab",
    "reload": "reload",
    "refresh": "reload",
    "back": "back",
    "go back": "back",
    "forward": "forward",
    "go forward": "forward",
    "zoom in": "zoom_in",
    "zoom out": "zoom_out",
    "zoom reset": "zoom_reset",
    "time": "time",
    "what time is it": "time",
    "what is the time": "time",
    "what s the time": "time",
    "tell me the time": "time",
    "date": "date",
    "what is the date": "date",
    "what s the date": "date",
    "what day is it": "date",
    "battery": "battery",
    "battery status": "battery",
    "how much battery": "battery",
    "ip address": "ip",
    "what is my ip": "ip",
    "disk space": "disk",
    "free space": "disk",
    "record": "record",
    "record screen": "record",
    "record the screen": "record",
    "start recording": "record",
    "start screen recording": "record",
    "stop recording": "record",
    "game bar": "game_bar",
    "open game bar": "game_bar",
    "dictate": "dictate",
    "voice typing": "dictate",
    "move window to other screen": "move_screen",
    "move window to the other screen": "move_screen",
    "move this window to the other screen": "move_screen",
    "move window to next screen": "move_screen",
    "move window to next monitor": "move_screen",
    "move window to left screen": "move_screen_left",
    "move window to left monitor": "move_screen_left",
    "mute the mic": "mic_mute",
    "mute mic": "mic_mute",
    "toggle microphone": "mic_mute",
    "toggle mic": "mic_mute",
    "paste without formatting": "paste_plain",
    "paste as plain text": "paste_plain",
}

# Number words for spoken amounts like "fifty percent" or "ten minutes".
_NUMBER_WORDS = {
    "zero": 0,
    "a": 1,
    "an": 1,
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
    "eleven": 11,
    "twelve": 12,
    "thirteen": 13,
    "fourteen": 14,
    "fifteen": 15,
    "sixteen": 16,
    "seventeen": 17,
    "eighteen": 18,
    "nineteen": 19,
    "twenty": 20,
    "thirty": 30,
    "forty": 40,
    "fifty": 50,
    "sixty": 60,
    "seventy": 70,
    "eighty": 80,
    "ninety": 90,
    "hundred": 100,
}
_UNIT_SECONDS = {
    "second": 1,
    "sec": 1,
    "minute": 60,
    "min": 60,
    "hour": 3600,
    "hr": 3600,
    "day": 86400,
}
_DURATION = re.compile(
    r"(?P<n>\d{1,4}|[a-z]+(?: [a-z]+)?) (?P<unit>seconds?|secs?|minutes?|mins?|hours?|hrs?|days?)\b"
)


def _leading_number(text: str) -> tuple[int | None, str]:
    """Read a number at the start. Returns (number, the words after it)."""
    words = text.replace("-", " ").split()
    value = 0
    used = 0
    for word in words:
        if word.isdigit() and used == 0:
            return int(word), " ".join(words[1:])
        if word not in _NUMBER_WORDS:
            break
        if word == "hundred":
            value = max(1, value) * 100
        else:
            value += _NUMBER_WORDS[word]
        used += 1
    if not used:
        return None, text
    return value, " ".join(words[used:])


def _duration(text: str) -> tuple[float | None, str]:
    """Read '5 minutes' or 'one hour'. Returns (seconds, the rest)."""
    match = _DURATION.search(text)
    if not match:
        return None, text
    number, _rest = _leading_number(match.group("n"))
    if number is None:
        return None, text
    unit = match.group("unit").rstrip("s")
    unit = {"sec": "sec", "min": "min", "hr": "hr"}.get(unit, unit)
    factor = _UNIT_SECONDS.get(unit)
    if factor is None:
        return None, text
    rest = (text[: match.start()] + " " + text[match.end() :]).strip()
    return float(number * factor), rest


def _timer_action(phrase: str) -> Action | None:
    """Read 'set a timer for 10 minutes' and 'remind me to stretch in 10 minutes'."""
    rest = ""
    task = ""
    matched = False

    match = re.fullmatch(r"remind me to (.+?) in (.+)", phrase)
    if match:
        task, rest = match.group(1), match.group(2)
        matched = True
    if not matched:
        match = re.fullmatch(r"remind me in (.+?)(?: to (.+))?", phrase)
        if match:
            rest, task = match.group(1), match.group(2) or ""
            matched = True
    if not matched:
        match = re.fullmatch(r"(?:set )?(?:a )?(?P<dur>.+?) timer(?: to (?P<task>.+))?", phrase)
        if match:
            rest, task = match.group("dur"), match.group("task") or ""
            matched = True
    if not matched:
        for prefix in (
            "set a timer for ",
            "set a timer ",
            "start a timer for ",
            "start a timer ",
            "set timer for ",
            "set timer ",
            "timer for ",
            "timer ",
        ):
            if phrase.startswith(prefix):
                rest = phrase[len(prefix) :]
                matched = True
                break
    if not matched:
        return None

    seconds, leftover = _duration(rest)
    if seconds is None:
        return None
    label = task.strip()
    if not label and leftover.startswith("to "):
        label = leftover[3:].strip()
    if label.lower() in ("", "me"):
        label = ""
    if label:
        label = "Time to " + label
    return Action("special", "timer_set", arg=f"{int(seconds)}|{label}")


def _special(phrase: str) -> Action | None:
    """Read the commands that are not open, close, window or a key press."""
    timer = _timer_action(phrase)
    if timer is not None:
        return timer
    match = re.fullmatch(r"wait (?:for )?(\d{1,2}) (?:seconds?|secs?)", phrase)
    if match:
        return Action("special", "wait", arg=match.group(1))
    if phrase in ("list timers", "show timers", "what timers", "my timers"):
        return Action("special", "timer_list")
    if phrase in ("cancel the timer", "cancel timers", "cancel all timers", "stop the timer", "stop timers", "stop all timers", "clear timers"):
        return Action("special", "timer_clear")

    if phrase in ("help", "commands", "list commands", "show commands", "what can i say", "what can you do", "show help", "help me"):
        return Action("special", "help")
    match = re.fullmatch(r"help (?:me with )?(?:the )?(.+)", phrase)
    if match:
        return Action("special", "help", arg=match.group(1))

    # Chat mode
    if phrase in (
        "chat",
        "chat mode on",
        "start chat",
        "start chatting",
        "let s chat",
        "lets chat",
        "let us chat",
        "i want to chat",
        "i wanna chat",
        "i would like to chat",
        "i want to talk",
        "i wanna talk",
        "talk to me",
    ):
        return Action("special", "chat_on")
    if phrase in ("chat mode off", "stop chat", "stop chatting", "stop talking", "no more chat"):
        return Action("special", "chat_off")

    # Brainy mode
    if phrase in (
        "brainy",
        "brainy mode",
        "brainy on",
        "brainy mode on",
        "turn on brainy mode",
        "start brainy mode",
        "use brainy mode",
    ):
        return Action("special", "brainy_on")
    if phrase in ("brainy off", "brainy mode off", "turn off brainy mode", "stop brainy mode"):
        return Action("special", "brainy_off")
    if phrase in ("be quiet", "shut up", "silence", "stop speaking"):
        return Action("special", "silence")

    # Small talk that always gets an answer.
    for small in (
        "how are you",
        "how are you doing",
        "who are you",
        "what are you",
        "what is your name",
        "what s your name",
        "are you real",
        "are you alive",
        "do you sleep",
        "i love you",
        "good morning",
        "good night",
        "thank you",
        "thanks",
        "hello",
        "hi",
        "hey",
        "bye",
        "goodbye",
        "what are you doing",
        "tell me about yourself",
    ):
        if phrase == small:
            return Action("special", "chat_say", arg=small)

    # Volume
    match = re.fullmatch(r"(?:turn )?(?:the )?volume (up|down)(?: by)? (\d{1,3})", phrase)
    if match:
        step = int(match.group(2))
        name, message = ("volume_up", "Volume up.") if match.group(1) == "up" else ("volume_down", "Volume down.")
        return Action("special", "volume_step", arg=f"{match.group(1)}|{step}")
    if re.fullmatch(r"(?:what is|what s|tell me) (?:the )?volume(?: level)?", phrase) or phrase == "volume level":
        return Action("special", "volume_get")
    match = re.fullmatch(r"(?:set |change |turn )?(?:the )?volume (?:to )?(.+)", phrase)
    if match:
        number, rest = _leading_number(match.group(1).replace("percent", "").strip())
        if number is not None and not rest.strip():
            return Action("special", "volume_set", arg=str(number))

    # Brightness and theme
    if phrase in ("brighter", "increase brightness", "more brightness", "turn up the brightness"):
        return Action("special", "brightness_step", arg="10")
    if phrase in ("dimmer", "darker", "decrease brightness", "less brightness", "turn down the brightness"):
        return Action("special", "brightness_step", arg="-10")
    if re.fullmatch(r"(?:what is|what s|tell me) (?:the )?brightness", phrase) or phrase == "brightness level":
        return Action("special", "brightness_get")
    match = re.fullmatch(r"(?:set |change )?(?:the )?(?:screen )?brightness (?:to )?(.+)", phrase)
    if match:
        number, rest = _leading_number(match.group(1).replace("percent", "").strip())
        if number is not None and not rest.strip():
            return Action("special", "brightness_set", arg=str(number))
    if phrase in ("dark mode", "dark mode on", "turn on dark mode", "enable dark mode", "switch to dark mode", "go dark"):
        return Action("special", "dark_mode", arg="on")
    if phrase in ("light mode", "dark mode off", "turn off dark mode", "disable dark mode", "switch to light mode"):
        return Action("special", "dark_mode", arg="off")

    # Clipboard
    if re.fullmatch(r"(?:what is|what s|read|show|tell me) (?:on |in )?(?:my |the )?clipboard", phrase) or phrase == "read clipboard":
        return Action("special", "clipboard_get")
    if phrase in ("clear the clipboard", "clear clipboard", "empty the clipboard", "empty clipboard"):
        return Action("special", "clipboard_clear")
    match = re.fullmatch(r"(?:copy|put|add) (.+?) (?:to|into|on) (?:the |my )?clipboard", phrase)
    if match:
        return Action("special", "clipboard_set", arg=match.group(1))
    match = re.fullmatch(r"(?:set )?(?:the )?clipboard (?:to )?(.+)", phrase)
    if match:
        return Action("special", "clipboard_set", arg=match.group(1))

    # Notes
    match = re.fullmatch(r"(?:take a note|make a note|note|remember that|remember) (.+)", phrase)
    if match:
        return Action("special", "note_add", arg=match.group(1))
    if phrase in ("read my notes", "read notes", "show my notes", "show notes", "what are my notes", "my notes", "notes"):
        return Action("special", "note_read")
    if phrase in ("clear my notes", "clear notes", "delete my notes", "delete notes"):
        return Action("special", "note_clear")

    # System information
    if phrase in ("cpu", "cpu usage", "processor usage", "how is the cpu", "how s the cpu"):
        return Action("special", "stat_cpu")
    if phrase in ("ram", "memory", "memory usage", "ram usage", "how much ram", "how much memory"):
        return Action("special", "stat_ram")
    if phrase in ("uptime", "how long has this pc been on", "how long has the pc been on", "how long has the computer been on"):
        return Action("special", "stat_uptime")
    if phrase in ("wifi", "wifi name", "what wifi am i on", "which wifi", "what wifi"):
        return Action("special", "stat_wifi")
    if phrase in ("system info", "system status", "pc status", "status"):
        return Action("special", "stat_system")

    # Files
    if phrase in ("empty the recycle bin", "empty recycle bin", "clear the recycle bin", "clear recycle bin"):
        return Action("special", "empty_bin")
    match = re.fullmatch(r"(?:create|make|new) (?:a )?folder (?:called |named )?(.+)", phrase)
    if match:
        return Action("special", "make_folder", arg=match.group(1))

    # Keyboard and mouse
    match = re.fullmatch(r"(?:type|write|type out|type this) (.+)", phrase)
    if match:
        return Action("special", "type_text", arg=match.group(1))
    if phrase in ("click", "left click", "mouse click", "click the mouse"):
        return Action("special", "mouse_click")
    if phrase in ("double click", "double click the mouse"):
        return Action("special", "mouse_double")
    if phrase in ("move mouse to center", "move mouse to the center", "move the mouse to the center", "move mouse to middle", "center the mouse"):
        return Action("special", "mouse_center")

    # Window layout
    if phrase in ("tile windows", "tile the windows", "arrange windows", "arrange the windows", "side by side", "windows side by side"):
        return Action("special", "tile_windows")

    # Fun
    if phrase in ("roll a dice", "roll a die", "roll the dice", "roll dice"):
        return Action("special", "dice")
    if phrase in ("flip a coin", "flip the coin", "coin flip", "toss a coin"):
        return Action("special", "coin")
    match = re.fullmatch(r"random number(?: between (\d+) and (\d+))?", phrase)
    if match:
        low = match.group(1) or "1"
        high = match.group(2) or "100"
        return Action("special", "random", arg=f"{low}|{high}")
    if phrase in ("tell me a joke", "joke", "make me laugh"):
        return Action("special", "joke")
    if phrase in ("compliment me", "say something nice", "cheer me up"):
        return Action("special", "compliment")
    if phrase in ("rock paper scissors", "play rock paper scissors"):
        return Action("special", "rps")
    match = re.fullmatch(r"(?:calculate|compute|what is|what s|how much is) (.+)", phrase)
    if match and re.search(r"\d", match.group(1)) and re.search(r"[+\-*/x]|plus|minus|times|divided|percent", match.group(1)):
        return Action("special", "calc", arg=match.group(1))

    # Routines
    for name in ("work", "gaming", "movie", "bed", "study", "chill"):
        if phrase in (f"{name} mode", f"start {name} mode", f"{name} setup"):
            return Action("special", "routine", arg=name)

    # Speaking and memory
    if phrase in ("repeat", "repeat that", "say that again", "what did you say", "what did you say again"):
        return Action("special", "repeat")
    match = re.fullmatch(r"(?:say|speak) (.+)", phrase)
    if match:
        return Action("special", "say", arg=match.group(1))

    return None

_PHRASES = {
    "play music": Action("open", "spotify"),
    "play some music": Action("open", "spotify"),
    "put on some music": Action("open", "spotify"),
    "what is the weather": Action("open", "weather"),
    "what s the weather": Action("open", "weather"),
    "check the weather": Action("open", "weather"),
    "tell me the weather": Action("open", "weather"),
}


def normalize(text: str) -> str:
    """Lowercase, drop punctuation, and collapse spaces."""
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def _close(left: str, right: str) -> bool:
    if left == right:
        return True
    return SequenceMatcher(None, left, right).ratio() >= _NAME_SIMILARITY


def _name_at(tokens: list[str], index: int, name: list[str]) -> bool:
    if not name or index + len(name) > len(tokens):
        return False
    return all(_close(tokens[index + i], name[i]) for i in range(len(name)))


def _wake_end(tokens: list[str], names: list[list[str]]) -> int | None:
    """Return the index after the wake phrase, or None if it is absent."""
    for index, token in enumerate(tokens[:4]):
        if token not in WAKE_WORDS:
            continue
        for name in names:
            if _name_at(tokens, index + 1, name):
                return index + 1 + len(name)
    for name in names:
        if _name_at(tokens, 0, name):
            return len(name)
    return None


def _strip_leadins(tokens: list[str]) -> list[str]:
    changed = True
    while changed and tokens:
        changed = False
        text = " ".join(tokens)
        for lead in _LEADINS:
            if text.startswith(lead + " "):
                tokens = text[len(lead) + 1 :].split()
                changed = True
                break
    return tokens


def _clean_target(words: list[str]) -> str:
    out = list(words)
    while out and out[0] in _TARGET_HEAD:
        out.pop(0)
    changed = True
    while changed and out:
        changed = False
        if out[-1] in _TARGET_TAIL:
            out.pop()
            changed = True
    text = " ".join(out).strip()
    for tail in (" for me", " thank you", " please", " now", " thanks"):
        if text.endswith(tail):
            text = text[: -len(tail)].strip()
    return text


def _browser_suffix(words: list[str]) -> tuple[str, list[str]]:
    """Read 'in brave' at the end of a target."""
    for index, word in enumerate(words):
        if word in ("in", "on", "with") and index + 1 < len(words):
            if words[index + 1] in _BROWSERS:
                return words[index + 1], words[:index]
    return "", words


def _search_action(words: list[str]) -> Action | None:
    """Read 'search for X', 'look X up', 'google X' or 'brave X'."""
    provider = ""
    rest: list[str] = []
    if len(words) > 1 and words[0] in _SEARCH_ENGINES:
        provider, rest = words[0], words[1:]
    elif len(words) > 2 and words[0] == "look" and "up" in words[1:]:
        cut = words.index("up", 1)
        rest = words[1:cut] + words[cut + 1 :]
    elif "search" in words:
        rest = words[words.index("search") + 1 :]
        if rest and rest[0] in _SEARCH_SITES:
            provider, rest = rest[0], rest[1:]
        if rest and rest[0] == "for":
            rest = rest[1:]
    if not rest:
        return None
    # "cats on brave" and "cats in wikipedia" pick the site.
    for index in range(len(rest) - 1):
        if rest[index] in ("on", "in", "with") and rest[index + 1] in _SEARCH_SITES:
            provider, rest = rest[index + 1], rest[:index]
            break
    query = " ".join(rest).strip()
    if not query:
        return None
    return Action("search", query, provider=provider or "google")


def _message_action(words: list[str], default_app: str = "") -> Action | None:
    """Read 'tell matthew on discord i am late'.

    The person is one word. The text is everything after the app name. The app
    comes from the words, or from the app the sentence opened just before.
    """
    app = default_app
    app_at = None
    for index, word in enumerate(words):
        if word in CHAT_APPS and index and words[index - 1] in ("on", "in", "via", "to"):
            app, app_at = word, index
            break
    if not app:
        return None
    verb_at = next((i for i, word in enumerate(words) if word in _MESSAGE_VERBS), None)
    if verb_at is None:
        return None
    if app_at is not None and verb_at < app_at:
        people = [w for w in words[verb_at + 1 : app_at - 1] if w not in _MESSAGE_FILLER]
        body = words[app_at + 1 :]
    else:
        people = [w for w in words[verb_at + 1 : verb_at + 2] if w not in _MESSAGE_FILLER]
        body = words[verb_at + 2 :]
    if people and people[0] in ("me", "him", "her", "them", "everyone", "you", "us", "it"):
        return None
    body = list(body)
    while body and body[0] in _MESSAGE_FILLER:
        body = body[1:]
    if not people or not body:
        return None
    text = " ".join(body)
    for tail in (" over text", " by text"):
        if text.endswith(tail):
            text = text[: -len(tail)]
    if not text.strip():
        return None
    return Action("message", app, verb=people[0], arg=f"{people[0]}|{text}")


def _split_keep(text: str) -> tuple[str, list[str]]:
    """Read 'close everything except X and Y'. Returns (rest, keep names)."""
    match = re.search(r"\b(?:except(?: for)?|apart from|but not|but|besides)\b", text)
    if not match:
        return text, []
    head = text[: match.start()].strip()
    tail = text[match.end() :].strip()
    words = head.split()
    index = next((i for i, word in enumerate(words) if word in _CLOSE_VERBS), None)
    if index is None or " ".join(words[index + 1 :]) not in _ALL_TARGETS:
        return text, []

    keep: list[str] = []
    extra: list[str] = []
    for part in re.split(r"\b(?:and|plus)\b|[,;]", tail):
        part = part.strip()
        if not part:
            continue
        first = part.split()[0]
        if first in _OPEN_VERBS or first in _CLOSE_VERBS or first in _WINDOW_VERBS:
            extra.append(part)
            continue
        name = " ".join(
            word for word in part.split() if word not in ("the", "my", "a", "an", "also", "just", "please")
        ).strip()
        if name and name not in _NOISE and name not in _ALL_TARGETS:
            keep.append(name)
    if extra:
        head = head + " and " + " and ".join(extra)
    return head, keep


def parse(text: str, pet_name: str) -> Parsed:
    """Read one sentence and return every command in it."""
    tokens = normalize(text).replace("full screen", "fullscreen").split()
    if not tokens:
        return Parsed("none")

    names = [normalize(part).split() for part in re.split(r"[,|/]", pet_name or "")]
    names = [name for name in names if name] or [["pet"]]
    end = _wake_end(tokens, names)
    woke = end is not None
    rest = tokens[end:] if woke else tokens

    joined, keep = _split_keep(" ".join(rest))
    # "calculate 5 plus 3" and "random number between 1 and 100" hold split
    # words. Read them before the sentence is cut into commands.
    whole = _special(joined)
    if whole is not None and whole.target in ("calc", "random"):
        return Parsed("open", whole.target, woke, (whole,))
    segments = [part.strip() for part in _SPLIT.split(joined) if part.strip()]
    actions: list[Action] = []
    last: Action | None = None

    for segment in segments:
        words = _strip_leadins(segment.split())
        while words and words[-1] in ("please", "now", "thanks"):
            words = words[:-1]
        if not words:
            continue
        phrase = " ".join(words)

        special = _PHRASES.get(phrase)
        if special is not None:
            actions.append(special)
            last = special
            continue

        system = _SYSTEM.get(phrase)
        if system is not None:
            action = Action("system", system)
            actions.append(action)
            last = action
            continue

        extra = _special(phrase)
        if extra is not None:
            actions.append(extra)
            last = extra
            continue

        if words[0] == "press" and len(words) > 1:
            key_words = [word for word in words[1:] if word not in ("the", "a", "key", "button")]
            if key_words:
                action = Action("system", "press:" + " ".join(key_words))
                actions.append(action)
                last = action
                continue

        if words[:2] == ["shut", "down"] and len(words) > 2:
            target = _clean_target(words[2:])
            if target:
                action = Action("close", target)
                actions.append(action)
                last = action
                continue

        if words[0] == "restart" and len(words) > 1:
            target = _clean_target(words[1:])
            if target and target not in ("computer", "pc", "system", "the computer"):
                action = Action("restart", target)
                actions.append(action)
                last = action
                continue

        chat = ""
        if last is not None and last.kind in ("open", "message"):
            chat = normalize(last.target)
        message = _message_action(words, chat if chat in CHAT_APPS else "")
        if message is not None:
            actions.append(message)
            last = message
            continue

        found = _search_action(words)
        if found is not None:
            actions.append(found)
            last = found
            continue

        verb_index: int | None = None
        kind = ""
        verb = ""
        for index, word in enumerate(words):
            if word in _CLOSE_VERBS:
                verb_index, kind, verb = index, "close", word
                break
            if word in _WINDOW_VERBS:
                verb_index, kind, verb = index, "window", _WINDOW_VERBS[word]
                break
            if word in _OPEN_VERBS:
                verb_index, kind, verb = index, "open", word
                break

        if verb_index is None:
            if last is None and not woke:
                continue
            if last is None:
                kind, verb = "open", "open"
                target_words = words
            elif last.kind in ("open", "close", "window", "restart"):
                kind, verb = last.kind, last.verb
                target_words = words
            else:
                continue
        elif kind == "window":
            target_words = words[:verb_index] + words[verb_index + 1 :]
        else:
            target_words = words[verb_index + 1 :]

        browser = ""
        if kind in ("open", "window"):
            browser, target_words = _browser_suffix(target_words)
        target = _clean_target(target_words)

        if kind in ("close", "window") and target in _PRONOUNS:
            target = ""
        if kind == "window":
            for head in ("this ", "that "):
                if target.startswith(head):
                    target = target[len(head) :]
            if target in ("video", "page", "screen", "site", "website"):
                target = ""

        if kind == "close" and (target in _ALL_TARGETS or "browsers" in target.split()):
            action = Action(
                "close_all",
                ",".join(keep),
                provider="browsers" if "browser" in target else "",
                verb=verb,
            )
            actions.append(action)
            last = action
            keep = []
            continue
        if kind == "open" and (not target or target in _NOISE):
            continue

        action = Action(kind, target, browser=browser, verb=verb)
        actions.append(action)
        last = action

    if actions:
        return Parsed("open", actions[-1].target, woke, tuple(actions))
    if woke:
        return Parsed("wake", "", True)
    return Parsed("none")
