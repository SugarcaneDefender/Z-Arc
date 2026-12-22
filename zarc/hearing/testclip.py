"""A spoken test clip for the self-check, made with the built-in Windows voice. In memory only."""

import os
import subprocess
import tempfile
from pathlib import Path

PHRASE = "Hello there. The secret word today is pineapple. Please remember it for me."
SECRET = "pineapple"

_PS_TTS = "; ".join([
    "Add-Type -AssemblyName System.Speech",
    "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer",
    "$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000, "
    "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, "
    "[System.Speech.AudioFormat.AudioChannel]::Mono)",
    "$s.SetOutputToWaveFile($env:ZARC_TTS_OUT, $f)",
    "$s.Speak($env:ZARC_TTS_TEXT)",
    "$s.Dispose()",
])


def spoken_clip(text: str = PHRASE) -> bytes | None:
    """16 kHz WAV bytes of the Windows voice saying text, or None where that isn't available.
    The temporary file exists only for the moment PowerShell writes it."""
    if os.name != "nt":
        return None
    out = Path(tempfile.gettempdir()) / f"zarc_selfcheck_{os.getpid()}.wav"
    env = dict(os.environ, ZARC_TTS_OUT=str(out), ZARC_TTS_TEXT=text)
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                        "-Command", _PS_TTS], env=env, capture_output=True, timeout=60,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if out.exists() and out.stat().st_size > 1000:
            return out.read_bytes()
    except Exception:
        pass
    finally:
        out.unlink(missing_ok=True)
    return None
