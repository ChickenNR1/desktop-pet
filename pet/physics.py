"""Throw physics for the pet window.

The pet holds a small speed when you let go. Gravity pulls it down, and every
screen edge gives some speed back, so the pet bounces and then lies still.

Units are pixels and seconds. This module has no tkinter code, so it can run
on its own.
"""

from __future__ import annotations

from collections.abc import Sequence

GRAVITY = 2600.0  # downward pull, pixels per second squared
AIR_DRAG = 0.25  # part of the speed lost each second in the air
BOUNCE = 0.55  # part of the speed an edge gives back
FLOOR_GRIP = 0.80  # part of the sideways speed kept when the floor is hit
STOP_SPEED = 25.0  # below this speed on the floor the pet stays still
MAX_SPEED = 4200.0  # top speed in any direction
THROW_LOOKBACK = 0.12  # seconds of mouse movement used for one throw
THROW_SCALE = 0.85  # mouse speed to pet speed
THROW_LIMIT = 3200.0  # top throw speed
_SUB_STEP = 120.0  # physics steps per second


class Body:
    """One thrown pet: a point at the window top left, plus its speed."""

    def __init__(self, x: float, y: float) -> None:
        self.x = float(x)
        self.y = float(y)
        self.vx = 0.0
        self.vy = 0.0
        self.airborne = False

    def stop(self) -> None:
        """Hold the pet where it is, as if it were pinned in the air."""
        self.vx = 0.0
        self.vy = 0.0
        self.airborne = False

    def launch(self, vx: float, vy: float) -> None:
        """Let go with this speed. Gravity starts to pull at once."""
        self.vx = min(max(vx, -MAX_SPEED), MAX_SPEED)
        self.vy = min(max(vy, -MAX_SPEED), MAX_SPEED)
        self.airborne = True

    def step(
        self,
        dt: float,
        left: float,
        right: float,
        top: float,
        bottom: float,
    ) -> None:
        """Move the pet for `dt` seconds inside the box and bounce off its edges."""
        if not self.airborne or dt <= 0.0:
            return
        pieces = max(1, int(dt * _SUB_STEP) + 1)
        h = dt / pieces
        for _ in range(pieces):
            self._move(h, left, right, top, bottom)
        if self.y >= bottom - 0.5 and abs(self.vy) < STOP_SPEED and abs(self.vx) < STOP_SPEED:
            self.stop()

    def _move(self, h: float, left: float, right: float, top: float, bottom: float) -> None:
        self.vy += GRAVITY * h
        leak = 1.0 - AIR_DRAG * h
        self.vx *= leak
        self.vy *= leak
        self.x += self.vx * h
        self.y += self.vy * h

        if self.x < left:
            self.x = left
            if self.vx < 0.0:
                self.vx = -self.vx * BOUNCE
        elif self.x > right:
            self.x = right
            if self.vx > 0.0:
                self.vx = -self.vx * BOUNCE

        if self.y < top:
            self.y = top
            if self.vy < 0.0:
                self.vy = -self.vy * BOUNCE
        elif self.y > bottom:
            self.y = bottom
            if self.vy > 0.0:
                self.vy = -self.vy * BOUNCE
                self.vx *= FLOOR_GRIP


def throw_velocity(
    samples: Sequence[tuple[float, float, float]],
    now: float,
) -> tuple[float, float]:
    """Turn the last mouse samples into a speed, in pixels per second.

    Each sample is (time, x, y) in screen pixels. Old samples do not count, so
    a pet that was held still before the mouse came up gets no throw.
    """
    recent = [sample for sample in samples if now - sample[0] <= THROW_LOOKBACK]
    if len(recent) < 2:
        return 0.0, 0.0
    t0, x0, y0 = recent[0]
    t1, x1, y1 = recent[-1]
    span = t1 - t0
    if span < 0.008:
        return 0.0, 0.0
    vx = (x1 - x0) / span * THROW_SCALE
    vy = (y1 - y0) / span * THROW_SCALE
    fast = abs(vx) + abs(vy)
    if fast > THROW_LIMIT:
        scale = THROW_LIMIT / fast
        vx *= scale
        vy *= scale
    return vx, vy
