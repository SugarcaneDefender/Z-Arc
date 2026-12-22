"""What this computer has to run her brain on: its graphics memory (and RAM), for first-run setup's
brain picker. Nothing is sent anywhere; it only asks this computer.

Three ways in, best first:
  1. llama.cpp itself (llama-server --list-devices). The most honest answer, because it's the program that
     will actually hold her brain, and it works the same for Intel, AMD and NVIDIA (through Vulkan, or CUDA).
     For a chip that shares the computer's memory (Intel Arc in handhelds and laptops, AMD's APUs), it
     reports the share the graphics can use.
  2. nvidia-smi, which every NVIDIA driver installs.
  3. Windows' own record of each display adapter's memory (the registry), for anything else.
If none answers, setup still works: you pick by the sizes shown, and the bar is measured against RAM.
"""

import os
import re
import subprocess
import sys

from ..paths import BIN_DIR

_NO_WINDOW = 0x08000000 if os.name == "nt" else 0     # CREATE_NO_WINDOW: no console flashing up


def _run(args: list, timeout: float = 20) -> str:
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, creationflags=_NO_WINDOW)
        return (r.stdout or "") + "\n" + (r.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return ""


def from_llama(backend: str = "") -> list:
    """llama-server --list-devices: '  Vulkan0: NVIDIA GeForce RTX 3060 (12288 MiB, 11520 MiB free)'."""
    exe = "llama-server.exe" if os.name == "nt" else "llama-server"
    folders = ([BIN_DIR / f"llama-{backend}"] if backend else []) + sorted(BIN_DIR.glob("llama-*"))
    for folder in folders:
        if not (folder / exe).exists():
            continue
        out = _run([str(folder / exe), "--list-devices"])
        found = []
        for m in re.finditer(r"^\s*(\w+?\d*):\s*(.+?)\s*\((\d+)\s*MiB,\s*(\d+)\s*MiB free\)", out, re.M):
            dev, name, total, free = m.group(1), m.group(2), int(m.group(3)), int(m.group(4))
            if dev.upper().startswith("CPU") or total <= 0:
                continue
            found.append({"name": name, "total_mb": total, "free_mb": free, "source": f"llama.cpp ({dev})"})
        if found:
            return found
    return []


def from_nvidia() -> list:
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"])
    found = []
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) == 3 and parts[1].isdigit():
            found.append({"name": parts[0], "total_mb": int(parts[1]), "free_mb": int(parts[2] or 0),
                          "source": "nvidia-smi"})
    return found


def from_windows() -> list:
    """Each display adapter's memory, as Windows recorded it (HardwareInformation.qwMemorySize)."""
    if os.name != "nt":
        return []
    import winreg
    key = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as root:
            i = 0
            while True:
                try:
                    sub = winreg.EnumKey(root, i)
                except OSError:
                    break
                i += 1
                try:
                    with winreg.OpenKey(root, sub) as k:
                        name = str(winreg.QueryValueEx(k, "DriverDesc")[0])
                        size = 0
                        for value in ("HardwareInformation.qwMemorySize", "HardwareInformation.MemorySize"):
                            try:
                                raw = winreg.QueryValueEx(k, value)[0]
                                size = int.from_bytes(raw, "little") if isinstance(raw, bytes) else int(raw)
                                break
                            except OSError:
                                continue
                        if size > 256 * 1024 * 1024:
                            found.append({"name": name, "total_mb": size // (1024 * 1024), "free_mb": 0,
                                          "source": "Windows"})
                except OSError:
                    continue
    except OSError:
        return []
    return found


def ram_mb() -> int:
    if os.name == "nt":
        import ctypes

        class MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        st = MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(st)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            return int(st.ullTotalPhys // (1024 * 1024))
        return 0
    try:
        return int(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // (1024 * 1024))
    except (ValueError, OSError, AttributeError):
        return 0


def vendor(name: str) -> str:
    n = name.lower()
    if "nvidia" in n or "geforce" in n or "rtx" in n or "quadro" in n:
        return "nvidia"
    if "amd" in n or "radeon" in n:
        return "amd"
    if "intel" in n or "arc" in n:
        return "intel"
    return ""


def detect(backend: str = "") -> dict:
    """{"gpus": [...], "gpu": the one her brain will use (the most memory), "ram_mb", "budget_gb",
    "how": a sentence for setup}. budget_gb is what the bar is measured against."""
    gpus = from_llama(backend) or from_nvidia() or from_windows()
    gpus.sort(key=lambda g: g["total_mb"], reverse=True)
    for g in gpus:
        g["vendor"] = vendor(g["name"])
    ram = ram_mb()
    gpu = gpus[0] if gpus else None
    if gpu:
        budget = gpu["total_mb"] / 1024
        how = f"{gpu['name']}: {budget:.1f} GB of graphics memory (found by {gpu['source']})."
    else:
        budget = ram / 1024 if ram else 0
        how = ("No graphics card answered, so the bar is measured against your RAM "
               f"({budget:.1f} GB). She'll run on the processor: slower, but she works.") if ram else \
              "This computer didn't say how much memory it has: pick by the sizes shown."
    return {"gpus": gpus, "gpu": gpu, "ram_mb": ram, "budget_gb": round(budget, 2), "how": how}


if __name__ == "__main__":
    import json
    print(json.dumps(detect(sys.argv[1] if len(sys.argv) > 1 else ""), indent=2))
