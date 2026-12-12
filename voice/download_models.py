"""Download the voice models in small parts, for the app build.

The app build has no console, so this module writes a progress file instead:
`models_progress.json` in the models folder. The pet reads it and shows a bar.

    from voice.download_models import start

    start()   # runs in a thread, or in a small worker process
"""

from __future__ import annotations

import json
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from . import settings, setup_models

PART = 8 * 1024 * 1024  # one piece of a download
TRIES = 3  # one piece is asked again this often before the run stops
PROGRESS_NAME = "models_progress.json"
_lock = threading.Lock()
_thread: threading.Thread | None = None


def progress_path() -> Path:
    return settings.MODELS / PROGRESS_NAME


def write_progress(**values) -> None:
    """Save the state, so the pet can show it. Never fails the download."""
    path = progress_path()
    found = read_progress()
    found.update(values)
    found["time"] = round(time.time(), 1)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(found), encoding="utf-8")
    except OSError:
        pass


def read_progress() -> dict:
    try:
        data = json.loads(progress_path().read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def download(url: str, target: Path) -> None:
    """Fetch one file in parts. A part that is already here is kept."""
    part = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    request = urllib.request.Request(url, method="HEAD")
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            size = int(answer.headers.get("Content-Length") or 0)
    except (urllib.error.URLError, OSError, ValueError):
        size = 0

    got = part.stat().st_size if part.exists() else 0
    if size and got > size:
        part.unlink()
        got = 0

    # No Range support: the whole file comes at once and the part starts again.
    fresh = False
    with open(part, "r+b" if got else "wb") as out:
        out.seek(got)
        while not size or got < size:
            end = (got + PART - 1) if size else ""
            ask = urllib.request.Request(url, method="GET")
            ask.add_header("Range", f"bytes={got}-{end}")
            chunk = b""
            answer_size = 0
            whole = False
            done = False
            for attempt in range(TRIES):
                try:
                    with urllib.request.urlopen(ask, timeout=60) as answer:
                        chunk = answer.read()
                        answer_size = int(answer.headers.get("Content-Length") or 0)
                        whole = answer.status == 200 and got > 0
                    done = True
                    break
                except urllib.error.HTTPError as exc:
                    if exc.code == 416:
                        done = True
                        size = got
                        break  # the file is complete already
                    if attempt + 1 >= TRIES or exc.code < 500:
                        raise
                except (urllib.error.URLError, TimeoutError, OSError):
                    if attempt + 1 >= TRIES:
                        raise
                    time.sleep(2.0)
            if not done:
                break
            if whole:
                # The site ignored the Range and sent the whole file.
                got = 0
                fresh = True
                out.seek(0)
                out.truncate()
            if not size and answer_size:
                size = answer_size
            if not chunk:
                break
            out.write(chunk)
            got += len(chunk)
            if not size:
                # A site without a size sends everything in one answer.
                size = got if whole or fresh else answer_size
            write_progress(
                done_bytes=got,
                total_bytes=size or got,
                step=target.name,
            )
    if not size and part.stat().st_size > 0:
        size = part.stat().st_size
    if size and got < size:
        raise RuntimeError(f"The download of {target.name} stopped at {got} of {size} bytes.")
    part.replace(target)


def _get(key: str) -> None:
    url, folder = setup_models.FILES[key]
    settings.MODELS.mkdir(parents=True, exist_ok=True)
    if folder:
        target = settings.MODELS / folder
        if target.exists() and any(target.iterdir()):
            return
        archive = settings.MODELS / Path(url).name
        if not archive.exists():
            download(url, archive)
        write_progress(step="unpacking " + archive.name, done_bytes=0, total_bytes=0)
        with tarfile.open(archive, "r:bz2") as tar:
            tar.extractall(settings.MODELS)
        archive.unlink(missing_ok=True)
        return
    target = settings.MODELS / Path(url).name
    if not target.exists():
        download(url, target)


def _run(keys: list[str] | None = None) -> None:
    order = list(keys or setup_models.FILES)
    # Small files first, so the pet can talk sooner.
    order.sort(key=lambda key: 0 if setup_models.FILES[key][1] is None else 1)
    write_progress(step="starting", done=0, total=len(order), done_bytes=0, total_bytes=0, error="")
    for index, key in enumerate(order):
        try:
            _get(key)
        except Exception as exc:  # noqa: BLE001
            write_progress(step=key, error=str(exc)[:300], done=index)
            print(f"[voice] model {key} failed: {exc}", file=sys.stderr)
            return
        write_progress(step=key, done=index + 1, total=len(order), done_bytes=0, total_bytes=0)
    write_progress(step="done", done=len(order), total=len(order), error="")


def running() -> bool:
    return _thread is not None and _thread.is_alive()


def start(keys: list[str] | None = None) -> bool:
    """Start the download once. True when a new run began."""
    global _thread
    if running():
        return False
    state = read_progress()
    if state.get("step") == "done" and not state.get("error"):
        return False
    _thread = threading.Thread(target=_run, name="pet-model-download", args=(keys,), daemon=True)
    _thread.start()
    return True


def needed() -> bool:
    """True when the voice models are not all here yet."""
    for key in setup_models.FILES:
        url, folder = setup_models.FILES[key]
        if folder:
            target = settings.MODELS / folder
            if not (target.exists() and any(target.iterdir())):
                return True
        elif not (settings.MODELS / Path(url).name).exists():
            return True
    return False


def human(byte_count: float) -> str:
    size = float(byte_count or 0)
    if size >= 1_000_000_000:
        return f"{size / 1_000_000_000:.1f} GB"
    if size >= 1_000_000:
        return f"{size / 1_000_000:.0f} MB"
    return f"{size / 1000:.0f} KB"


def describe() -> str:
    """One short line for the window, from the progress file."""
    state = read_progress()
    step = str(state.get("step") or "")
    if state.get("error"):
        return "The voice download failed. The pet still works. Try again later."
    if step == "done":
        return "The voice is ready."
    if not step:
        return ""
    total = float(state.get("total_bytes") or 0)
    done = float(state.get("done_bytes") or 0)
    if total > 0:
        return f"Downloading the voice, {human(done)} of {human(total)}."
    if step.startswith("unpacking"):
        return "Unpacking the voice."
    count, all_count = int(state.get("done") or 0), int(state.get("total") or 0)
    if all_count:
        return f"Voice models: {count} of {all_count} ready."
    return "Preparing the voice."
