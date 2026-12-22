"""Z-Arc's side of her voice: starts the voice worker, hands it sentences, tracks when she speaks.

See worker.py for the other side. If the worker isn't installed or dies, Z-Arc simply carries on
in text and says why.
"""

import json
import os
import subprocess
import threading
import time
from pathlib import Path

from ..jsonio import read_json, write_json
from ..paths import CONFIG_DIR, MODELS_DIR, ROOT, RUN_DIR
from .speech import spoken_text

VOICES_DIR = CONFIG_DIR / "voices"          # custom voices (.pt, e.g. from the voice forge)
HF_HOME = MODELS_DIR / "hf"                 # Kokoro's model and preset voices


def worker_python(cfg: dict) -> Path | None:
    p = (cfg.get("speech") or {}).get("python") or ""
    if p and Path(p).is_file():
        return Path(p)
    default = ROOT / "venv-voice" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return default if default.is_file() else None


def voice_settings(cfg: dict) -> dict:
    """Her voice: the speech section, overlaid by a saved profile from the voice test playground."""
    sc = cfg.get("speech") or {}
    out = {"voice": sc.get("voice", "af_heart"), "speed": sc.get("speed", 1.0), "fx": dict(sc.get("fx") or {})}
    prof = sc.get("profile") or ""
    if prof:
        p = Path(prof)
        p = p if p.is_absolute() else CONFIG_DIR / prof
        data = read_json(p)
        if not isinstance(data, dict):
            raise FileNotFoundError(f"speech.profile {prof} wasn't found in config\\")
        out.update({k: data[k] for k in ("voice", "speed") if k in data})
        out["fx"] = dict(data.get("fx") or {})
    return out


class VoiceOut:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.state = "off"                  # off -> starting -> ready | failed
        self.problem = ""
        self.info: dict = {}
        self.proc = None
        self.speaking = False
        self.level = 0.0                    # her loudness right now (for the pulse display)
        self.enabled = True                 # /speak toggles
        self.sink = None                    # the chat's event queue, for notices
        self._next_id = 0
        self._test = None
        self._test_done = threading.Event()
        self._lock = threading.Lock()

    def available(self) -> tuple:
        if not worker_python(self.cfg):
            return False, ("her voice isn't installed (it needs its own Python 3.10-3.12 environment). "
                           "Run install.bat.")
        return True, ""

    def start(self) -> None:
        ok, why = self.available()
        if not ok:
            self.state, self.problem = "failed", why
            return
        try:
            settings = voice_settings(self.cfg)
        except Exception as e:
            self.state, self.problem = "failed", str(e)
            return
        sc = self.cfg.get("speech") or {}
        VOICES_DIR.mkdir(parents=True, exist_ok=True)
        conf = {**settings, "voices_dir": str(VOICES_DIR), "output_device": sc.get("output_device", ""),
                "gap_ms": sc.get("sentence_gap_ms", 120), "trim": sc.get("trim_silence", True),
                "lead_ms": sc.get("trim_keep_ms", 80), "wake_ms": sc.get("wake_ms", 60),
                "mirror_device": sc.get("mirror_device", ""), "device": sc.get("device", "auto"),
                "levels": bool((self.cfg.get("display") or {}).get("pulse", True))}
        path = RUN_DIR / "voice_worker.json"
        write_json(path, conf)
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, HF_HOME=str(HF_HOME), HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                   PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.state = "starting"
        self.proc = subprocess.Popen([str(worker_python(self.cfg)), "-m", "zarc.voice.worker", "--config", str(path)],
                                     cwd=str(ROOT), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=open(RUN_DIR / "voice_worker.log", "w", encoding="utf-8"),
                                     text=True, encoding="utf-8", env=env, creationflags=flags)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self) -> None:
        for line in self.proc.stdout:
            try:
                ev = json.loads(line)
            except ValueError:
                continue
            kind = ev.get("ev")
            if kind == "ready":
                self.info, self.state = ev, "ready"
                self._tell(("voice", "ready"))
            elif kind == "level":
                self.level = float(ev.get("v", 0.0))
            elif kind == "mirror":
                self.info["mirror"] = ev.get("output", "")
                self._tell(("voice_note", f"Her voice also goes to {ev.get('output', '')}."))
            elif kind == "note":
                self._tell(("voice_note", ev.get("msg", "")))
            elif kind == "speaking":
                self.speaking = True
            elif kind in ("idle", "stopped"):
                self.speaking = False
            elif kind == "test":
                self._test = ev
                self._test_done.set()
            elif kind == "error":
                if ev.get("fatal"):
                    self.state, self.problem = "failed", ev.get("msg", "")
                    self._tell(("voice", "failed"))
                else:
                    self._tell(("voice_error", ev.get("msg", "")))
        self.speaking = False
        if self.state != "failed":
            self.state = "failed"
            self.problem = self.problem or "the voice worker stopped (see data\\run\\voice_worker.log)"
            self._tell(("voice", "failed"))

    def _tell(self, event) -> None:
        if self.sink:
            self.sink.put(event)

    def _send(self, **msg) -> None:
        if self.proc and self.proc.poll() is None:
            with self._lock:
                try:
                    self.proc.stdin.write(json.dumps(msg) + "\n")
                    self.proc.stdin.flush()
                except OSError:
                    pass

    def ready(self) -> bool:
        return self.state == "ready"

    def active(self) -> bool:
        return self.ready() and self.enabled

    def describe(self) -> str:
        if not self.ready():
            return self.problem or self.state
        fx = ", ".join(self.info.get("effects") or []) or "no effects"
        where = {"cuda": "on the graphics card", "cpu": "on the CPU"}.get(self.info.get("device", ""), "")
        return (f"Kokoro, voice {self.info.get('voice')}, {fx}, {where + ', ' if where else ''}playing on "
                f"{self.info.get('output')} (loaded in {self.info.get('load_s')}s)")

    def say(self, text: str, style: dict | None = None) -> bool:
        """Speaks the spoken part of a sentence (no *narration*, no [tags]), shaded by a feeling's style
        (speed, pitch, volume; see mind/cues.py). False if there's nothing to say."""
        sc = self.cfg.get("speech") or {}
        said = spoken_text(text, int(sc.get("emphasis_words", 1)), bool(sc.get("speak_after_colon", True)))
        if not said or not self.active():
            return False
        self._next_id += 1
        self.speaking = True                # straight away, so the mic pauses before the audio starts
        self._send(op="say", id=self._next_id, text=said, **({"style": style} if style else {}))
        return True

    def play_sound(self, path: str, gain_db: float = -3.0) -> bool:
        """A soundboard clip, queued in order with her sentences."""
        if not self.active():
            return False
        self._next_id += 1
        self.speaking = True
        self._send(op="sound", id=self._next_id, path=path, gain_db=gain_db)
        return True

    def stop(self) -> None:
        self._send(op="stop")
        self.speaking = False

    def test(self, text: str = "Hello! This is a voice check.", timeout: float = 120) -> dict:
        self._test_done.clear()
        self._send(op="test", text=text)
        if not self._test_done.wait(timeout):
            return {"error": "no answer from the voice worker"}
        return self._test or {}

    def shutdown(self) -> None:
        if self.proc and self.proc.poll() is None:
            self._send(op="quit")
            try:
                self.proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.proc.kill()
