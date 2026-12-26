"""Neutralise spreadsheet formulas in CSV cells (D-160).

Free text typed by a person (labels, camera names, notes) can start with = + - @
tab or CR. A spreadsheet would run such a cell as a formula, so those cells get a
single leading quote. Real numbers, and strings that are plain numbers (a negative
longitude), are left exactly as they are.
"""

from __future__ import annotations

import re
from typing import Any

_LEADS = ("=", "+", "-", "@", "\t", "\r")
_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?")


def safe_cell(value: Any) -> Any:
    if not isinstance(value, str) or not value.startswith(_LEADS):
        return value
    if value in ("-", "+") or _NUMBER.fullmatch(value):  # a lone dash is only a placeholder
        return value
    return "'" + value
