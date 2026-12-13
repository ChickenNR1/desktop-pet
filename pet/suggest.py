"""The suggestion box: send a note to the owner, and read the notes back.

A sender needs no account. The pet sends one short text to the site, and the
site keeps it. Only the owner can read the list, with the owner key from
`config.json` (`suggest_key`). The owner key is not in the public download.

    send(config, "The voice is too fast")   -> (ok, message)
    inbox(config)                           -> (ok, [Item, ...], message)
    mark_done(config, item.id)              -> (ok, message)
"""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from dataclasses import dataclass

from . import update

TIMEOUT = 20.0
MAX_TEXT = 2000


class SuggestError(Exception):
    """The box could not be used."""


@dataclass
class Item:
    """One note in the inbox."""

    id: int
    created_at: str
    text: str
    version: str
    done: bool

    @property
    def when(self) -> str:
        """`2026-12-12T16:20:00Z` becomes `2026-12-12 16:20`."""
        text = (self.created_at or "").replace("T", " ")
        return text[:16]


def address(config) -> str:
    return update.clean_url(getattr(config, "suggest_url", "") or "")


def key(config) -> str:
    return str(getattr(config, "suggest_key", "") or "").strip()


def ready(config) -> bool:
    return bool(address(config))


def can_read(config) -> bool:
    return bool(address(config) and key(config))


def _call(config, path: str, body: dict | None = None, owner: bool = False) -> dict:
    base = address(config)
    if not base:
        raise SuggestError("No suggestion address is set.")
    url = base + path
    data = json.dumps(body).encode("utf-8") if body is not None else None
    request = urllib.request.Request(url, data=data, method="POST" if data else "GET")
    request.add_header("Content-Type", "application/json")
    request.add_header("User-Agent", "DesktopPet")
    if owner:
        if not key(config):
            raise SuggestError("No owner key is set.")
        request.add_header("X-Owner-Key", key(config))
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            raw = answer.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")
        try:
            note = json.loads(detail).get("error") or ""
        except (json.JSONDecodeError, AttributeError):
            note = ""
        if exc.code == 401:
            raise SuggestError("The owner key is wrong.") from exc
        if exc.code == 429:
            raise SuggestError("Too many notes. Try again later.") from exc
        raise SuggestError(note or f"The box answered {exc.code}.") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise SuggestError("I cannot reach the suggestion box. Check the internet.") from exc
    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SuggestError("The box sent an answer I cannot read.") from exc


def send(config, text: str) -> tuple[bool, str]:
    """Send one note. Returns (ok, message)."""
    note = " ".join(str(text or "").split())[:MAX_TEXT]
    if len(note) < 3:
        return False, "Write a little more first."
    try:
        answer = _call(
            config,
            "/api/suggest",
            {"text": note, "version": update.current_version()},
        )
    except SuggestError as exc:
        return False, str(exc)
    if not answer.get("ok"):
        return False, str(answer.get("error") or "The box did not take the note.")
    return True, "Thank you. Your note is on its way."


def inbox(config) -> tuple[bool, list[Item], str]:
    """Read the notes. Only the owner can do this."""
    try:
        answer = _call(config, "/api/suggestions", owner=True)
    except SuggestError as exc:
        return False, [], str(exc)
    items = []
    for row in answer.get("items") or []:
        try:
            items.append(
                Item(
                    id=int(row.get("id") or 0),
                    created_at=str(row.get("created_at") or ""),
                    text=str(row.get("text") or ""),
                    version=str(row.get("version") or ""),
                    done=bool(row.get("done")),
                )
            )
        except (TypeError, ValueError):
            continue
    return True, items, ""


def mark_done(config, item_id: int) -> tuple[bool, str]:
    try:
        _call(config, f"/api/suggestions/{int(item_id)}/done", {}, owner=True)
    except SuggestError as exc:
        return False, str(exc)
    return True, "Marked as read."


def share_link(config) -> str:
    """The page a person can open to send a note."""
    base = address(config)
    return base + "/suggest" if base else ""
