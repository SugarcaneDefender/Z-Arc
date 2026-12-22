"""Voice previews for setup: runs in venv-voice, kept open while setup is, and says one line in whichever
Kokoro voice the page asks for. Each request is a JSON line on stdin ({"voice": "af_heart"}); each answer is
a JSON line on stdout with the WAV as base64, so nothing is ever written to disk. Offline, like her voice:
the voices were fetched by install.bat."""

import base64
import io
import json
import os
import sys
import wave

os.environ["HF_HUB_OFFLINE"] = "1"
TEXT = "Hello there! How are you today?"


def wav_bytes(audio, sr: int) -> bytes:
    import numpy as np
    pcm = (np.clip(np.asarray(audio, dtype=np.float32), -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm)
    return buf.getvalue()


def main() -> int:
    from .worker import Kokoro
    eng = Kokoro(Path_(os.environ.get("ZARC_VOICES_DIR", ".")))
    print(json.dumps({"ready": True, "device": eng.device}), flush=True)
    for line in sys.stdin:
        try:
            req = json.loads(line)
            voice = str(req.get("voice", "af_heart"))
            audio = eng.say(str(req.get("text") or TEXT), voice, float(req.get("speed", 1.0)))
            print(json.dumps({"voice": voice, "wav": base64.b64encode(wav_bytes(audio, eng.sr)).decode()}), flush=True)
        except Exception as e:
            print(json.dumps({"error": str(e)[:300]}), flush=True)
    return 0


def Path_(p):
    from pathlib import Path
    return Path(p)


if __name__ == "__main__":
    sys.exit(main())
