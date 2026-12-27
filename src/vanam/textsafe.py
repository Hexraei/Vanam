"""File names as text that SQLite, JSON and any screen can hold."""

from __future__ import annotations


def storable(text: str) -> str:
    """Names from a damaged card can hold characters that are not valid Unicode (lone
    surrogates). They are written as ``\\udcff``; every other name is returned unchanged."""
    return text.encode("utf-8", "backslashreplace").decode("utf-8")
