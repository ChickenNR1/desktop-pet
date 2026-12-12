"""Find a newer version of the pet and read what changed.

The pet reads `version.json` in this folder for its own version. To look for a
newer one it downloads a small file with the same shape, usually one line of
JSON on a web page:

    {"version": "1.5", "download": "https://.../desktop-pet-1.5.zip",
     "notes": ["One change.", "Another change."]}

`check()` compares the two and returns the new `Release`, or `None` when this
copy is already the newest. Nothing is downloaded or replaced here: the popup
only offers the link. The address of that file lives in `config.json`
(`update_url`) and in Settings, Update.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION_PATH = ROOT / "version.json"
FALLBACK_VERSION = "1.0"
TIMEOUT = 12.0
_AGENT = "DesktopPet"


class UpdateError(Exception):
    """The update file could not be read."""


@dataclass
class Release:
    """One version of the pet, with its notes and its download link."""

    version: str
    notes: list[str] = field(default_factory=list)
    download: str = ""
    page: str = ""

    @property
    def label(self) -> str:
        return label(self.version)

    def link(self) -> str:
        """The best address to send the user to."""
        return (self.download or self.page).strip()


def clean_url(url: str) -> str:
    """Accept an address without `https://` and without a slash at the end."""
    text = (url or "").strip()
    if not text:
        return ""
    if not text.startswith(("http://", "https://")):
        text = "https://" + text
    return text.rstrip("/")


def label(version: str) -> str:
    """`1.4` becomes `V1.4`."""
    text = str(version or "").strip()
    if not text:
        return "V?"
    return "V" + text


def clean(version) -> str:
    """Keep the number part: `V1.4 ` becomes `1.4`."""
    text = str(version or "").strip()
    text = re.sub(r"^[vV]\s*", "", text)
    return text[:32]


def parts(version: str) -> tuple[int, ...]:
    """`1.4.2` becomes `(1, 4, 2)`. Letters are ignored."""
    found = re.findall(r"\d+", clean(version))
    return tuple(int(item) for item in found)


def newer(remote: str, local: str) -> bool:
    """True when `remote` is a later version than `local`."""
    left, right = parts(remote), parts(local)
    if not left:
        return False
    width = max(len(left), len(right))
    return left + (0,) * (width - len(left)) > right + (0,) * (width - len(right))


def notes_of(value) -> list[str]:
    """Read the notes as a list of short lines, from a list or one text."""
    if isinstance(value, str):
        items = value.splitlines()
    elif isinstance(value, (list, tuple)):
        items = [str(item) for item in value]
    else:
        items = []
    found = []
    for item in items:
        text = " ".join(str(item).split()).lstrip("-*• ").strip()
        if text:
            found.append(text)
    return found[:12]


def read(data) -> Release:
    """Make a Release from a decoded JSON object."""
    if not isinstance(data, dict):
        raise UpdateError("The update file is not a JSON object.")
    version = clean(data.get("version"))
    if not version:
        raise UpdateError("The update file has no version.")
    return Release(
        version=version,
        notes=notes_of(data.get("notes") or data.get("changes")),
        download=str(data.get("download") or "").strip(),
        page=str(data.get("page") or data.get("url") or "").strip(),
    )


def local() -> Release:
    """The version and notes of this copy of the pet."""
    try:
        data = json.loads(VERSION_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return Release(version=FALLBACK_VERSION)
    try:
        return read(data)
    except UpdateError:
        return Release(version=FALLBACK_VERSION)


def current_version() -> str:
    return local().version


def fetch(url: str, timeout: float = TIMEOUT) -> Release:
    """Download the update file and read it."""
    address = (url or "").strip()
    if not address:
        raise UpdateError("No update address is set.")
    if not address.startswith(("http://", "https://")):
        address = "https://" + address
    request = urllib.request.Request(address, method="GET")
    request.add_header("User-Agent", _AGENT)
    request.add_header("Cache-Control", "no-cache")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:
            raw = answer.read(200_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raise UpdateError(f"The update page answered {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError("I cannot reach the update page. Check the internet.") from exc
    data = None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        # A page may wrap the JSON in a `window.NAME = {...};` line.
        start, end = raw.find("{"), raw.rfind("}")
        if start >= 0 and end > start:
            try:
                data = json.loads(raw[start : end + 1])
            except json.JSONDecodeError:
                data = None
    if data is None:
        raise UpdateError("The update page is not readable as JSON.")
    return read(data)


def check(url: str, current: str | None = None, timeout: float = TIMEOUT) -> Release | None:
    """The newer release, or None when this copy is the newest."""
    if not (url or "").strip():
        return None
    found = fetch(url, timeout=timeout)
    here = current if current is not None else current_version()
    return found if newer(found.version, here) else None
