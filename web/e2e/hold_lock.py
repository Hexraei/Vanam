"""TEST-ONLY helper for the browser tests: holds one file open so that nobody else can read it.

Usage: python hold_lock.py <file>. Prints "locked" once the file is held, then waits until its
input is closed (or the process is stopped) and lets go. On Windows the file is opened with no
sharing; elsewhere its read permission is removed (this does not stop a root user).
"""

import os
import stat
import sys

path = sys.argv[1]
if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    handle = k32.CreateFileW(path, 0x80000000, 0, None, 3, 0x80, None)  # GENERIC_READ, no share
    if handle is None or handle == ctypes.c_void_p(-1).value:
        raise SystemExit(f"could not lock {path}: error {ctypes.get_last_error()}")
    print("locked", flush=True)
    sys.stdin.read()
    k32.CloseHandle(handle)
else:
    import signal

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # still give the file back
    mode = os.stat(path).st_mode
    os.chmod(path, 0)
    print("locked", flush=True)
    try:
        sys.stdin.read()
    finally:
        os.chmod(path, stat.S_IMODE(mode))
