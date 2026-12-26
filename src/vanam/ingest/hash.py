"""Streaming SHA-256."""

from __future__ import annotations

import hashlib
from pathlib import Path

CHUNK = 1 << 20
FULL_CHECK_MAX = 16 << 20       # stored originals up to this size (every photo) are hashed in full
SAMPLES, SAMPLE = 16, 64 << 10  # longer ones are compared at this many places, of this many bytes


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK):
            h.update(chunk)
    return h.hexdigest()


def sample_file(path: str | Path, size: int) -> list[bytes]:
    """Pieces of a file of `size` bytes, spread evenly from its first to its last byte."""
    last = max(size - SAMPLE, 0)
    with open(path, "rb") as f:
        pieces = []
        for i in range(SAMPLES):
            f.seek(last * i // (SAMPLES - 1))
            pieces.append(f.read(SAMPLE))
    return pieces
