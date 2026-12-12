"""A simple drawn pet, used when the PNG sheets are missing.

It follows the same rules as the real art: 256x256 frames, the pet in the
middle 96 px, feet on the bottom edge.
"""

from __future__ import annotations

import tkinter as tk

TRANSPARENT = "#010203"
FRAME = 256
GRID = 16
CELL = FRAME // GRID

BODY = "#d9824a"
SHADE = "#b56636"
OUTLINE = "#2b1a10"
EYE = "#2b1a10"
MAGIC = "#fff3c4"

# 6 px wide, 8 px tall, feet on the last row.
_SHAPE = (
    ".B..B.",
    ".BBBB.",
    "BoBBoB",
    "BBBBBB",
    "BBBBBB",
    ".BBBB.",
    ".BBBB.",
    ".B..B.",
)

_LEGS = {
    "stand": ".B..B.",
    "spread": "B....B",
    "step": ".B.B..",
    "tuck": ".BBBB.",
}

_NO_EYES = "BBBBBB"


def _cells(legs: str, eyes: str, z: bool) -> list[list[str]]:
    shape = list(_SHAPE)
    shape[2] = eyes
    shape[7] = _LEGS[legs]

    cells = [[TRANSPARENT] * GRID for _ in range(GRID)]
    top = GRID - len(shape)
    left = 5
    for row_index, row in enumerate(shape):
        for col_index, char in enumerate(row):
            if char == ".":
                continue
            cells[top + row_index][left + col_index] = SHADE if char == "s" else (EYE if char == "o" else BODY)

    cells = _outline(cells)

    if z:
        for row, col in ((4, 10), (4, 11), (5, 11), (6, 10), (6, 11)):
            cells[row][col] = MAGIC
    return cells


def _outline(cells: list[list[str]]) -> list[list[str]]:
    out = [row[:] for row in cells]
    for row in range(GRID):
        for col in range(GRID):
            if cells[row][col] != TRANSPARENT:
                continue
            for drow in (-1, 0, 1):
                for dcol in (-1, 0, 1):
                    near_row, near_col = row + drow, col + dcol
                    if (
                        0 <= near_row < GRID
                        and 0 <= near_col < GRID
                        and cells[near_row][near_col] != TRANSPARENT
                    ):
                        out[row][col] = OUTLINE
                        break
                else:
                    continue
                break
    return out


def _photo(master: tk.Misc, cells: list[list[str]]) -> tk.PhotoImage:
    small = tk.PhotoImage(master=master, width=GRID, height=GRID)
    small.put(" ".join("{" + " ".join(row) + "}" for row in cells))
    return small.zoom(CELL)


def _grids() -> dict[str, list[list[list[str]]]]:
    """The colour grid of every frame."""
    open_eyes = _SHAPE[2]
    closed_eyes = _NO_EYES

    idle = [
        _cells("stand", open_eyes, False),
        _cells("stand", open_eyes, False),
        _cells("stand", closed_eyes, False),
        _cells("stand", open_eyes, False),
    ]
    walk = [
        _cells("step", open_eyes, False),
        _cells("spread", open_eyes, False),
        _cells("step", open_eyes, False),
        _cells("stand", open_eyes, False),
        _cells("spread", open_eyes, False),
        _cells("step", open_eyes, False),
    ]
    sleep = [
        _cells("tuck", closed_eyes, True),
        _cells("tuck", closed_eyes, False),
    ]
    drag = [_cells("spread", open_eyes, False)]

    return {"idle": idle, "walk": walk, "sleep": sleep, "drag": drag}


_BUILT: dict[str, list[list[list[str]]]] | None = None


def grids() -> dict[str, list[list[list[str]]]]:
    """Every frame as colours. Built once and kept."""
    global _BUILT
    if _BUILT is None:
        _BUILT = _grids()
    return _BUILT


def picture(state: str = "idle", frame: int = 0) -> list[list[str]]:
    """One frame as colours, so other code can draw it without a PhotoImage."""
    frames = grids().get(state) or grids()["idle"]
    return frames[frame % len(frames)]


def build(master: tk.Misc) -> dict[str, list[tk.PhotoImage]]:
    """Make four animation strips: idle, walk, sleep and drag."""
    return {
        name: [_photo(master, cells) for cells in frames]
        for name, frames in grids().items()
    }
