"""Only one Z-Arc at a time.

Two copies running at once would both hear your microphone, both answer (her voice twice, over itself),
and both write to her log and memories. So Z-Arc holds a lock while it runs: on Windows a named mutex
(Windows lets go of it by itself if Z-Arc crashes or is closed, so it can never get stuck), elsewhere a
locked file. A second copy sees it and doesn't start.

The lock belongs to this folder: a second, separate Z-Arc install (its own data\\) isn't blocked.
"""

import hashlib
import os

from ..paths import ROOT, RUN_DIR

_held = None          # kept for as long as Z-Arc runs; released when the process ends


def _name() -> str:
    return "Local\\Z-Arc-" + hashlib.sha1(str(ROOT).lower().encode("utf-8")).hexdigest()[:16]


def hold() -> bool:
    """Takes the lock for this run. False if another Z-Arc (from this folder) is already running."""
    global _held
    if _held is not None:
        return True
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.restype = wintypes.HANDLE
        k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        ctypes.set_last_error(0)                           # (so a stale code can't read as "already running")
        handle = k.CreateMutexW(None, False, _name())
        already = ctypes.get_last_error() == 183           # ERROR_ALREADY_EXISTS
        if not handle:
            return True                                    # couldn't even ask: don't stop her starting
        if already:
            k.CloseHandle(handle)
            return False
        _held = handle
        return True
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    f = open(RUN_DIR / "zarc.lock", "a+")
    try:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.close()
        return False
    except Exception:
        pass
    _held = f
    return True


def running_elsewhere() -> bool:
    """For update.bat: is Z-Arc running right now (without taking the lock)?"""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenMutexW.restype = wintypes.HANDLE
        k.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        handle = k.OpenMutexW(0x00100000, False, _name())  # SYNCHRONIZE
        if handle:
            k.CloseHandle(handle)
            return True
        return False
    try:
        import fcntl
        with open(RUN_DIR / "zarc.lock", "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(f, fcntl.LOCK_UN)
        return False
    except BlockingIOError:
        return True
    except Exception:
        return False
