"""File names as text that SQLite, JSON and any screen can hold."""

from __future__ import annotations

import re

_ESCAPED = re.compile(r"\\u(d[89a-f][0-9a-f]{2})")


def storable(text: str) -> str:
    """Names from a damaged card can hold characters that are not valid Unicode (lone
    surrogates). They are written as ``\\udcff``; every other name is returned unchanged."""
    return text.encode("utf-8", "backslashreplace").decode("utf-8")


def original_name(text: str) -> str:
    """The inverse of ``storable`` for a name it had to escape."""
    return _ESCAPED.sub(lambda m: chr(int(m.group(1), 16)), text)
