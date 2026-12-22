"""Your battery (laptops and handhelds), for her interface's header. Read straight from Windows (GetSystemPowerStatus,
built in; no package, nothing sent anywhere). None where there's no battery (a desktop) or it can't be read, and then the header shows none."""

import ctypes
import os
import time


class _PowerStatus(ctypes.Structure):
    _fields_ = [("ACLineStatus", ctypes.c_ubyte), ("BatteryFlag", ctypes.c_ubyte),
                ("BatteryLifePercent", ctypes.c_ubyte), ("SystemStatusFlag", ctypes.c_ubyte),
                ("BatteryLifeTime", ctypes.c_ulong), ("BatteryFullLifeTime", ctypes.c_ulong)]


_cache = {"at": 0.0, "value": None}


def battery():
    """{"percent", "plugged", "charging", "minutes_left"} or None. Read at most every 5 seconds."""
    if os.name != "nt":
        return None
    now = time.monotonic()
    if now - _cache["at"] < 5:
        return _cache["value"]
    _cache["at"] = now
    st = _PowerStatus()
    try:
        if not ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(st)):
            _cache["value"] = None
            return None
    except Exception:
        _cache["value"] = None
        return None
    if st.BatteryFlag == 128 or st.BatteryLifePercent == 255:      # no battery, or unknown
        _cache["value"] = None
        return None
    secs = st.BatteryLifeTime
    _cache["value"] = {"percent": int(st.BatteryLifePercent), "plugged": st.ACLineStatus == 1,
                       "charging": bool(st.BatteryFlag & 8),
                       "minutes_left": None if secs in (0xFFFFFFFF, -1) else int(secs // 60)}
    return _cache["value"]
