"""Is her window still on screen? (Windows only; ctypes, no packages.)

On a handheld's Modern Standby (the MSI Claw Z-Arc grew up on), Python keeps running in short bursts while Edge freezes her page and drops its
connection, so "no page connected" alone can't tell a sleeping window from a closed one. Windows can: her
window is a top-level Chromium window (Edge and Chrome both use the class Chrome_WidgetWin_1) titled with
her name.
"""
import sys


def window_open(title: str):
    """True if a top-level Chromium window with exactly this title exists, False if not, None if unknown."""
    if sys.platform != "win32" or not title:
        return None
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found = []
        proc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def each(hwnd, _):
            n = user32.GetWindowTextLengthW(hwnd)
            if n and n < 512:
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if buf.value == title:
                    cls = ctypes.create_unicode_buffer(64)
                    user32.GetClassNameW(hwnd, cls, 64)
                    if cls.value.startswith("Chrome_WidgetWin"):
                        found.append(hwnd)
                        return False
            return True

        user32.EnumWindows(proc(each), 0)
        return bool(found)
    except Exception:
        return None
