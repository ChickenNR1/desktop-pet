"""Download the voice models this pet needs.

Run it once:  python -m voice.setup_models
It puts everything in voice/models/ (~450 MB).
Safe to run again: files that are already there are skipped, and an
interrupted download continues where it stopped.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"

BASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download"

# key -> (url, folder inside the archive or None for a plain file)
FILES = {
    # Natural voice. 54 voices, American and British English plus more.
    "kokoro": (
        f"{BASE}/tts-models/kokoro-multi-lang-v1_0.tar.bz2",
        "kokoro-multi-lang-v1_0",
    ),
    # Wake word ("hey pet"). Small English model, 3.3M.
    "kws": (
        f"{BASE}/kws-models/sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01.tar.bz2",
        "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01",
    ),
    # German voice. Kokoro has no German, Supertonic has 10 German voices.
    "supertonic": (
        f"{BASE}/tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2",
        "sherpa-onnx-supertonic-3-tts-int8-2026-05-11",
    ),
    # Speech to text for English commands.
    "asr": (
        f"{BASE}/asr-models/sherpa-onnx-whisper-tiny.en.tar.bz2",
        "sherpa-onnx-whisper-tiny.en",
    ),
    # Speech to text for German and other languages.
    "asr_multi": (
        f"{BASE}/asr-models/sherpa-onnx-whisper-small.tar.bz2",
        "sherpa-onnx-whisper-small",
    ),
    # Better speech to text for commands. 25 European languages, fast on CPU.
    "asr_parakeet": (
        f"{BASE}/asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2",
        "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
    ),
    # Speaker ID. One file, no archive. English, clear on real and synth speech.
    "speaker": (
        f"{BASE}/speaker-recongition-models/nemo_en_titanet_small.onnx",
        None,
    ),
}


def _report(block: int, block_size: int, total: int) -> None:
    if total <= 0:
        return
    done = min(100, int(block * block_size * 100 / total))
    sys.stdout.write(f"\r  {done:3d}%")
    sys.stdout.flush()


def _curl(url: str, part: Path) -> bool:
    exe = shutil.which("curl")
    if not exe:
        return False
    cmd = [exe, "-L", "--fail", "--retry", "5", "--retry-delay", "2",
           "--connect-timeout", "20", "-C", "-", "-o", str(part), url]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"\n  curl said: {result.stderr.strip()[:200]}")
        return False
    return True


def _urllib(url: str, part: Path) -> bool:
    for attempt in range(3):
        try:
            start = part.stat().st_size if part.exists() else 0
            request = urllib.request.Request(url)
            if start:
                request.add_header("Range", f"bytes={start}-")
            with urllib.request.urlopen(request, timeout=60) as response:
                mode = "ab" if start and response.status == 206 else "wb"
                with open(part, mode) as out:
                    while True:
                        chunk = response.read(1 << 16)
                        if not chunk:
                            break
                        out.write(chunk)
            return True
        except Exception as exc:
            print(f"\n  retry {attempt + 1}/3: {exc}")
            time.sleep(2)
    return False


def download(url: str, target: Path) -> None:
    part = target.with_name(target.name + ".part")
    target.parent.mkdir(parents=True, exist_ok=True)
    if part.exists():
        print(f"  continuing a partial download ({part.stat().st_size // 1048576} MB already here)")
    print(f"  downloading {target.name}")
    ok = _curl(url, part) or _urllib(url, part)
    if not ok or not part.exists():
        raise RuntimeError(f"Could not download {url}. Check the internet and run again.")
    part.replace(target)


def get(key: str, force: bool = False) -> Path:
    url, folder = FILES[key]
    MODELS.mkdir(parents=True, exist_ok=True)
    if folder:
        target = MODELS / folder
        if target.exists() and any(target.iterdir()) and not force:
            print(f"{key}: already there -> {target.name}")
            return target
        archive = MODELS / Path(url).name
        if not archive.exists() or force:
            download(url, archive)
        print(f"{key}: unpacking")
        with tarfile.open(archive, "r:bz2") as tar:
            tar.extractall(MODELS)
        archive.unlink(missing_ok=True)
        return target

    target = MODELS / Path(url).name
    if target.exists() and not force:
        print(f"{key}: already there -> {target.name}")
        return target
    download(url, target)
    return target


def main() -> None:
    for key in FILES:
        get(key)
    print("\nModels are ready in", MODELS)


if __name__ == "__main__":
    main()
