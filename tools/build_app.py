"""Build the Windows app for people who have no Python.

    python tools/build_app.py            # the app build and the zip
    python tools/build_app.py --quick    # only DesktopPet.exe, to test fast

What it makes, in `app_out/`:

- `DesktopPet.exe`  the pet. No console, no Python needed.
- `Launcher.exe`    the window that installs the pet, gets the voice files
                    and makes the desktop shortcut.
- `DesktopPet-<version>-Windows.zip`  the two programs, the art, the docs
                    and the example settings. The name says it is the app, so
                    nobody picks the source file by mistake.

The voice files are 1.4 GB, so they are not in the zip. Launcher.exe gets them
once on the new PC.

Rules:

- No `config.json` from this PC goes in, so no API key ships.
- `update_url` in the app is the live update page.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
OUT = ROOT / "app_out"
BUILD = ROOT / "app_build"
DIST = BUILD / "dist"
UPDATE_URL = "https://desktop-pet-download-3iz4pk.freebuff.site/update.js"

SPEC = """\
# Made by tools/build_app.py. Change that file, not this one.
from pathlib import Path

ROOT = Path(r"{root}")
BUILD = Path(r"{build}")

HIDDEN = [
    "tkinter", "pet.update", "pet.notice", "pet.setup", "pet.guesses",
    "voice", "voice.voice_io", "voice.listener", "voice.tts", "voice.asr",
    "voice.speaker", "voice.wake", "voice.audio", "voice.keywords",
    "voice.lines", "voice.lines_de", "voice.learn", "voice.settings",
    "voice.download_models", "voice.setup_models",
]
EXCLUDES = ["pytest", "IPython", "matplotlib", "scipy", "pandas"]
DATAS = [
    (str(ROOT / "assets" / "pet"), "assets/pet"),
    (str(ROOT / "config.example.json"), "."),
    (str(ROOT / "voice" / "config.example.json"), "voice"),
    (str(ROOT / "version.json"), "."),
    (str(ROOT / "build_info.json"), "."),
    (str(ROOT / "README.md"), "."),
]

a = Analysis(
    [str(ROOT / "run_pet.py")],
    pathex=[str(ROOT)],
    datas=DATAS,
    hiddenimports=HIDDEN,
    excludes=EXCLUDES,
)
ICON = str(ROOT / "assets" / "pet" / "pet.ico")

pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, a.binaries, a.datas, [],
    name="DesktopPet", console=False, debug=False, strip=False, upx=False,
    icon=ICON,
)

b = Analysis(
    [str(ROOT / "launcher_app.py")],
    pathex=[str(ROOT)],
    datas=DATAS,
    hiddenimports=HIDDEN,
    excludes=EXCLUDES,
)
pyz2 = PYZ(b.pure)
exe2 = EXE(
    pyz2, b.scripts, b.binaries, b.datas, [],
    name="Launcher", console=False, debug=False, strip=False, upx=False,
    icon=ICON,
)
"""


def run(cmd: list[str]) -> None:
    print("$", " ".join(cmd), flush=True)
    done = subprocess.run(cmd, cwd=str(ROOT))
    if done.returncode != 0:
        raise SystemExit(f"The command failed with code {done.returncode}.")


def version() -> str:
    return str(json.loads((ROOT / "version.json").read_text(encoding="utf-8"))["version"])


def clean() -> None:
    for folder in (DIST, BUILD / "build", OUT):
        shutil.rmtree(folder, ignore_errors=True)


def make_examples() -> None:
    """The example settings that go next to the program."""
    from pet import setup

    written = setup.generate_examples()
    print("examples:", ", ".join(written))
    (ROOT / "build_info.json").write_text(
        json.dumps({"update_url": UPDATE_URL}, indent=2) + "\n", encoding="utf-8"
    )


def write_spec() -> Path:
    BUILD.mkdir(parents=True, exist_ok=True)
    spec = BUILD / "desktop-pet.spec"
    spec.write_text(SPEC.format(root=ROOT, build=BUILD), encoding="utf-8")
    return spec


def collect_app(pack: Path) -> None:
    """Copy the two programs and the data files into one folder."""
    # The spec makes one file for each program. Everything is inside them.
    pet = DIST / "DesktopPet.exe"
    launcher = DIST / "Launcher.exe"
    if not pet.is_file():
        raise SystemExit(f"No DesktopPet.exe in {DIST}")
    if not launcher.is_file():
        raise SystemExit(f"No Launcher.exe in {DIST}")

    pack.mkdir(parents=True, exist_ok=True)
    shutil.copy2(pet, pack / "DesktopPet.exe")
    shutil.copy2(launcher, pack / "Launcher.exe")

    for extra in (ROOT / "version.json",):
        if extra.is_file():
            shutil.copy2(extra, pack / extra.name)

    guide = ROOT / "APP-README.txt"
    if guide.is_file():
        shutil.copy2(guide, pack / "START HERE.txt")


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    quick = "--quick" in args
    if "--no-clean" not in args:
        clean()
    make_examples()
    spec = write_spec()
    run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--distpath", str(DIST),
         "--workpath", str(BUILD / "build"), str(spec)])
    if quick:
        print("quick build ready:", DIST / "DesktopPet.exe")
        return 0

    pack = OUT / f"DesktopPet-{version()}-Windows"
    collect_app(pack)
    archive = OUT / f"DesktopPet-{version()}-Windows"
    shutil.make_archive(str(archive), "zip", pack)
    size = (OUT / f"DesktopPet-{version()}-Windows.zip").stat().st_size / 1_000_000
    print(f"made {archive}.zip ({size:.1f} MB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
