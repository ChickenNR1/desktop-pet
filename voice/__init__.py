"""The pet's voice: natural speech, wake word, speaker ID, speech to text."""

from __future__ import annotations

import os
import sys

# pythonw has no console. print() must not crash the pet there.
if sys.stdout is None or sys.stderr is None:
    _null = open(os.devnull, "w", encoding="utf-8")
    sys.stdout = sys.stdout or _null
    sys.stderr = sys.stderr or _null

from . import lines, settings
from .voice_io import Voice

__all__ = ["Voice", "lines", "settings"]
