"""Which file system a folder lives on, so a second card in the same slot can be told apart."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def volume_identity(path: Path) -> str | None:
    """Windows: the volume serial number; elsewhere: the device number. None when unknown."""
    try:
        if not os.path.isdir(path):
            return None
        if sys.platform == "win32":
            return _windows_serial(str(path))
        return f"dev:{os.stat(path).st_dev}"
    except (OSError, ValueError, AttributeError):
        return None


def _windows_serial(path: str) -> str | None:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32")  # type: ignore[attr-defined,unused-ignore]
    kernel32.GetVolumePathNameW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD]
    kernel32.GetVolumePathNameW.restype = wintypes.BOOL
    kernel32.GetVolumeInformationW.argtypes = [
        wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD), ctypes.POINTER(wintypes.DWORD), wintypes.LPWSTR,
        wintypes.DWORD]
    kernel32.GetVolumeInformationW.restype = wintypes.BOOL
    root = ctypes.create_unicode_buffer(max(len(path) + 2, 261))
    if not kernel32.GetVolumePathNameW(path, root, len(root)):
        return None
    serial = wintypes.DWORD()
    if not kernel32.GetVolumeInformationW(root.value, None, 0, ctypes.byref(serial), None, None,
                                          None, 0):
        return None
    return f"win:{serial.value:08X}" if serial.value else None   # 0 means "has no serial"
