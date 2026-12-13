"""Put each pet into its own landscape, for the GitHub page and the site.

The landscape is a picture with no creature in it (`assets/pet/scenes/terrain/`).
The pet is the real sprite from `assets/pet/<name>/`, so its look is exact.

    python tools/make_scenes.py

Writes `assets/pet/scenes/<name>.png` at 1392x752.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
SCENES = ROOT / "assets" / "pet" / "scenes"
TERRAIN = SCENES / "terrain"
SIZE = (1392, 752)

# name: (feet x, feet y, height of the pet, shadow?)
PETS = {
    "chatty": (0.50, 0.86, 0.30, True),
    "deepfin": (0.50, 0.66, 0.28, False),
    "moony": (0.50, 0.88, 0.32, True),
    "vibey": (0.52, 0.84, 0.30, True),
    "snowy": (0.48, 0.86, 0.32, True),
}


def sprite(name: str) -> Image.Image:
    """The first idle frame of the pet, cut down to the pet itself."""
    frame = Image.open(ROOT / "assets" / "pet" / name / "frame-00.png").convert("RGBA")
    box = frame.getbbox()
    if box:
        frame = frame.crop(box)
    return frame


def shadow(width: int, height: int, strength: int) -> Image.Image:
    pad = 24
    layer = Image.new("RGBA", (width + pad * 2, height + pad * 2), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    draw.ellipse(
        (pad, pad, pad + width, pad + height),
        fill=(0, 0, 0, strength),
    )
    return layer.filter(ImageFilter.GaussianBlur(9))


def build(name: str) -> Path:
    fx, fy, height_f, has_shadow = PETS[name]
    land = Image.open(TERRAIN / f"{name}.jpg").convert("RGBA").resize(SIZE, Image.LANCZOS)

    pet = sprite(name)
    scale = (SIZE[1] * height_f) / pet.height
    pet = pet.resize(
        (max(1, round(pet.width * scale)), max(1, round(pet.height * scale))),
        Image.NEAREST,
    )

    feet_x = round(SIZE[0] * fx)
    feet_y = round(SIZE[1] * fy)
    left = feet_x - pet.width // 2
    top = feet_y - pet.height

    if has_shadow:
        size = max(80, round(pet.width * 0.95))
        soft = shadow(size, max(14, round(size * 0.26)), 120)
        land.alpha_composite(
            soft,
            (feet_x - soft.width // 2, feet_y - soft.height // 2 + 4),
        )

    land.alpha_composite(pet, (left, top))

    out = SCENES / f"{name}.png"
    land.convert("RGB").save(out, "PNG", optimize=True)
    print(f"{out.relative_to(ROOT)}  {pet.width}x{pet.height} at ({left},{top})")
    return out


def main() -> int:
    for name in PETS:
        if not (TERRAIN / f"{name}.jpg").is_file():
            print("no landscape for", name)
            continue
        build(name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
