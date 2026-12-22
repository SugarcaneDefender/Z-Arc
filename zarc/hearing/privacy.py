"""Keeps the voice stack from phoning home. Call lock_down() before anything imports OpenVINO.

What it blocks, and why:
- OpenVINO's Python package sends a usage event to Google Analytics on every `import openvino`
  (openvino/tools/ovc/__init__.py: telemetry.send_event("ov", "import", "general_import")),
  unless an opt-out file says otherwise. It falls back to its own do-nothing stub when the
  `openvino_telemetry` package can't be imported, so we make that import fail.
- The opt-out file is written too, so OpenVINO stays quiet for anything else on this computer
  that uses it (Z-Waif included): %LOCALAPPDATA%\\Intel Corporation\\openvino_telemetry = "0".
- Hugging Face libraries are told not to send telemetry. Downloads still work: install.bat fetches
  Whisper with them. (An earlier build also forced them offline here, which blocked that download.)
"""

import os
import sys
from pathlib import Path

_done = False
notes: list = []          # what lock_down changed, for the UI to mention once


def consent_file() -> Path | None:
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA")
        return Path(base) / "Intel Corporation" / "openvino_telemetry" if base else None
    return Path.home() / "intel" / "openvino_telemetry"


def write_opt_out() -> None:
    path = consent_file()
    if path is None:
        return
    try:
        current = path.read_text(encoding="utf-8").strip() if path.exists() else None
        if current != "0":
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("0", encoding="utf-8")
            notes.append(f"Turned off OpenVINO's usage reporting for this computer ({path}).")
    except OSError as e:
        notes.append(f"Couldn't write OpenVINO's opt-out file ({e}); it's blocked in Z-Arc regardless.")


def lock_down() -> None:
    global _done
    if _done:
        return
    _done = True
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["DO_NOT_TRACK"] = "1"
    # A None entry makes `import openvino_telemetry` raise ImportError, so OpenVINO uses its stub.
    sys.modules["openvino_telemetry"] = None
    sys.modules["openvino_telemetry.backend"] = None
    write_opt_out()
