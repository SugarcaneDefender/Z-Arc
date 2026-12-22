"""Picks and installs PyTorch for her voice (Kokoro, in venv-voice), for the graphics card this computer has.
Run by install.bat:  venv\\Scripts\\python.exe -m zarc.voice.torch_setup venv-voice\\Scripts\\python.exe

  NVIDIA   PyTorch built for CUDA, from pytorch.org. CUDA 12.8 for RTX 20-series and newer (including the
           RTX 50-series, which needs it), CUDA 12.6 for older cards (GTX 10-series and before).
  AMD      PyTorch built for ROCm, AMD's own Windows wheels (ROCm 7.2.1), for the cards AMD supports on
           Windows: Radeon RX 7000 and 9000, Radeon PRO W7000 / AI PRO, Ryzen AI Max. Needs Python 3.12 in
           venv-voice and a recent Adrenalin driver (AMD names 26.2.2 or newer for these wheels).
  Anything else, or if the GPU build doesn't actually work here: PyTorch for the CPU, which always works
  (Kokoro is small: it runs in real time on a CPU, just with a little more delay before she speaks).

Every GPU build is tested after installing (it has to reach the card), and replaced with the CPU build if
it can't. Z-Arc checks again each time her voice starts (zarc/voice/worker.py), so a driver change later
can't leave her silent.
"""

import json
import re
import subprocess
import sys

CPU = ["torch==2.6.0", "--index-url", "https://download.pytorch.org/whl/cpu"]
CUDA_NEW = ["torch==2.7.1", "--index-url", "https://download.pytorch.org/whl/cu128"]     # Turing (RTX 20) and newer
CUDA_OLD = ["torch==2.7.1", "--index-url", "https://download.pytorch.org/whl/cu126"]     # Maxwell, Pascal, Volta too
ROCM_BASE = "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/"
ROCM = ["--no-cache-dir"] + [ROCM_BASE + f for f in (
    "rocm_sdk_core-7.2.1-py3-none-win_amd64.whl", "rocm_sdk_devel-7.2.1-py3-none-win_amd64.whl",
    "rocm_sdk_libraries_custom-7.2.1-py3-none-win_amd64.whl", "rocm-7.2.1.tar.gz")]
ROCM_TORCH = ["--no-cache-dir", ROCM_BASE + "torch-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl"]
# The Radeons AMD's Windows PyTorch supports (RX 7700 and up, RX 9000, PRO W7000 / AI PRO, and Strix Halo's
# Radeon 8040S-8060S). Others get the CPU build straight away instead of a big download that can't work.
AMD_OK = re.compile(r"RX\s*7(7|8|9)\d\d|RX\s*9\d\d\d|PRO\s*W7\d\d\d|AI\s*PRO|Ryzen\s*AI\s*Max|Radeon\S*\s*80[4-6]0S", re.I)

CHECK = ("import json, torch\n"
         "ok = False\n"
         "try:\n"
         "    ok = torch.cuda.is_available() and torch.zeros(8, device='cuda').sum().item() == 0\n"
         "except Exception:\n"
         "    ok = False\n"
         "print(json.dumps({'version': torch.__version__, 'gpu': bool(ok),"
         " 'name': torch.cuda.get_device_name(0) if ok else ''}))\n")


def say(tag: str, text: str) -> None:
    print(f"[{tag}] {text}", flush=True)


def nvidia() -> dict | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,compute_cap", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0]:
            try:
                cap = float(parts[2]) if len(parts) > 2 else 0.0
            except ValueError:
                cap = 0.0
            return {"name": parts[0], "driver": parts[1], "cap": cap}
    return None


def amd_card() -> str:
    from zarc.llm.hardware import from_windows
    for g in from_windows():
        if AMD_OK.search(g["name"]):
            return g["name"]
    return ""


def voice_python_version(py: str) -> tuple:
    try:
        out = subprocess.run([py, "-c", "import sys; print(sys.version_info[0], sys.version_info[1])"],
                             capture_output=True, text=True, timeout=60).stdout.split()
        return int(out[0]), int(out[1])
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return (0, 0)


def pip(py: str, args: list) -> bool:
    return subprocess.run([py, "-m", "pip", "install"] + args).returncode == 0


def check(py: str) -> dict:
    try:
        out = subprocess.run([py, "-c", CHECK], capture_output=True, text=True, timeout=300).stdout.strip()
        return json.loads(out.splitlines()[-1])
    except Exception:
        return {"version": "", "gpu": False, "name": ""}


def main(py: str) -> int:
    have = check(py)
    nv, amd = nvidia(), ""
    if nv:
        plan, label = (CUDA_NEW if (nv["cap"] >= 7.5 or nv["cap"] == 0.0) else CUDA_OLD), f"CUDA, for {nv['name']}"
    else:
        amd = amd_card()
        if amd and voice_python_version(py) == (3, 12):
            plan, label = "rocm", f"ROCm, for {amd}"
        else:
            if amd:
                say("..", f"{amd}: AMD's PyTorch for Windows needs Python 3.12 in venv-voice; using the CPU.")
            plan, label = CPU, "the CPU"

    if have["version"] and (have["gpu"] or plan is CPU):
        say("OK", f"PyTorch for the voice is already installed ({have['version']}"
                  + (f", on {have['name']}" if have["gpu"] else ", CPU") + ").")
        return 0

    say("..", f"Installing PyTorch for the voice: {label}."
        + (" This is a big download (1-4 GB); it happens once." if plan is not CPU else ""))
    if plan == "rocm":
        done = pip(py, ROCM) and pip(py, ROCM_TORCH)
    else:
        done = pip(py, plan)
    if plan is not CPU:
        got = check(py) if done else {"gpu": False}
        if got.get("gpu"):
            say("OK", f"The voice will run on the graphics card ({got['name']}).")
            return 0
        say("!!", "The graphics card build didn't work here" + (" (it didn't install)" if not done else
                  " (it couldn't reach the card: an older driver?)") + ". Using the CPU build instead: it still "
                  "talks, with a little more delay.")
        done = pip(py, ["--force-reinstall", "--no-deps"] + CPU) and pip(py, CPU)
    if not done:
        say("!!", "PyTorch didn't install.")
        return 1
    say("OK", "The voice will run on the CPU.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else sys.executable))
