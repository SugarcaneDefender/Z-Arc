"""Her voice, as its own process: Kokoro + the voice designer + playback.

Runs in Z-Arc's separate voice environment (venv-voice, Python 3.10-3.12), because Kokoro's text
front-end and its pinned numpy don't fit Z-Arc's main environment. Z-Arc starts it, sends it
sentences as she writes them, and it speaks them in order: the next sentence is synthesized while
the current one plays. "stop" cuts her off instantly and drops anything queued.

Network access is blocked for the whole life of the process (every attempt is counted and
reported); models load from disk only. The one exception is --prefetch, run by install.bat.

Protocol, one JSON object per line:
  to the worker:   {"op": "say", "id": 3, "text": "..."}   {"op": "stop"}
                   {"op": "sound", "id": 4, "path": "...wav", "gain_db": -3}   (soundboard, in order)
                   {"op": "test", "text": "..."}            {"op": "quit"}
  from the worker: {"ev": "ready", ...}   {"ev": "speaking"}   {"ev": "idle"}
                   {"ev": "said", "id": 3, "make_s": .., "audio_s": ..}   {"ev": "stopped"}
                   {"ev": "test", ...}    {"ev": "error", "msg": "..."}
"""

import argparse
import json
import os
import queue
import socket
import sys
import threading
import time
from pathlib import Path

KOKORO_PRESETS = ["af_heart", "af_alloy", "af_aoede", "af_bella", "af_jessica", "af_kore", "af_nicole", "af_nova",
                  "af_river", "af_sarah", "af_sky", "am_adam", "am_echo", "am_eric", "am_fenrir", "am_liam",
                  "am_michael", "am_onyx", "am_puck", "am_santa", "bf_alice", "bf_emma", "bf_isabella", "bf_lily",
                  "bm_daniel", "bm_fable", "bm_george", "bm_lewis",
                  # Japanese and Mandarin voices: they speak her English with their own accent (Kokoro's English
                  # front end; speaking Japanese or Chinese text would need misaki[ja] / misaki[zh] as well)
                  "jf_alpha", "jf_gongitsune", "jf_nezumi", "jf_tebukuro", "jm_kumo",
                  "zf_xiaobei", "zf_xiaoni", "zf_xiaoxiao", "zf_xiaoyi", "zm_yunjian", "zm_yunxi", "zm_yunxia",
                  "zm_yunyang"]

_out_lock = threading.Lock()
net_attempts = []


def emit(**ev):
    with _out_lock:
        sys.stdout.write(json.dumps(ev) + "\n")
        sys.stdout.flush()


def block_network():
    def refuse(what):
        net_attempts.append(what)
        raise OSError("network access is blocked in Z-Arc's voice worker")

    socket.socket.connect = lambda self, addr: refuse(f"connect {addr!r}")
    socket.socket.connect_ex = lambda self, addr: (net_attempts.append(f"connect {addr!r}"), 111)[1]
    socket.getaddrinfo = lambda host, *a, **k: refuse(f"lookup {host!r}")
    socket.create_connection = lambda addr, *a, **k: refuse(f"connect {addr!r}")


def load_voice(pipe, name: str):
    """A preset through Kokoro, or a custom .pt file loaded onto the CPU. KVoiceWalk saves its voices
    from the GPU it ran on, and Kokoro's own loader keeps them there, so on a machine without CUDA
    (Z-Arc's first home, an MSI Claw) they failed with "Attempting to deserialize object on a CUDA device"."""
    if not name.lower().endswith(".pt"):
        return pipe.load_single_voice(name)
    import torch
    return torch.load(name, map_location="cpu", weights_only=True).float()


def pick_device(wanted: str = "auto") -> str:
    """Where Kokoro runs: "cuda" when this environment's PyTorch can reach a graphics card (NVIDIA's CUDA,
    or AMD's ROCm, which PyTorch also calls "cuda"), else "cpu". install.bat puts the GPU build of
    PyTorch in venv-voice only after checking it works; this checks again, because drivers change."""
    if str(wanted).lower() == "cpu":
        return "cpu"
    try:
        import torch
        if torch.cuda.is_available():
            torch.zeros(8, device="cuda").sum().item()       # really reachable, not just listed
            return "cuda"
    except Exception:
        pass
    return "cpu"


class Kokoro:
    sr = 24000

    def __init__(self, voices_dir: Path, device: str = "auto"):
        self.voices_dir = voices_dir
        self.pipes = {}
        self.device = pick_device(device)

    def pipe(self, lang):
        if lang not in self.pipes:
            from kokoro import KPipeline
            model = next(iter(self.pipes.values())).model if self.pipes else True
            self.pipes[lang] = KPipeline(lang_code=lang, model=model, device=self.device)
        return self.pipes[lang]

    def to_cpu(self) -> None:
        """The graphics card failed mid-session (a driver reset, out of memory): carry on on the CPU."""
        self.device, self.pipes = "cpu", {}

    def _file(self, name):
        if name.lower().endswith(".pt"):
            p = Path(name)
            p = p if p.is_absolute() else self.voices_dir / name
            if not p.is_file():
                raise FileNotFoundError(f"no custom voice called {name} in config\\voices")
            return str(p)
        return name

    def voice(self, spec: str):
        """'af_heart', 'my_voice.pt' (in config\\voices), or a blend 'my_voice.pt:0.8+af_heart:0.2'."""
        parts = []
        for piece in spec.replace(",", "+").split("+"):
            name, sep, w = piece.strip().rpartition(":")
            try:
                weight = float(w) if sep else 1.0
            except ValueError:
                name, weight = piece.strip(), 1.0
            if not sep:
                name = w
            parts.append((self._file(name.strip()), weight))
        lang = "b" if Path(parts[0][0]).name.startswith("b") else "a"
        pipe = self.pipe(lang)
        if len(parts) == 1 and not parts[0][0].endswith(".pt"):
            return pipe, parts[0][0]
        total = sum(w for _, w in parts)
        return pipe, sum(load_voice(pipe, n) * (w / total) for n, w in parts)

    def say(self, text, spec, speed):
        try:
            return self._say(text, spec, speed)
        except RuntimeError as e:
            if self.device == "cpu":
                raise
            emit(ev="note", msg=f"her voice moved to the CPU (the graphics card failed: {str(e)[:120]})")
            self.to_cpu()
            return self._say(text, spec, speed)

    def _say(self, text, spec, speed):
        import numpy as np
        pipe, voice = self.voice(spec)
        chunks = []
        for r in pipe(text, voice=voice, speed=float(speed)):
            audio = r.audio if hasattr(r, "audio") else r[2]
            if audio is not None:
                chunks.append(audio.detach().cpu().numpy() if hasattr(audio, "detach") else np.asarray(audio))
        return np.concatenate(chunks) if chunks else np.zeros(0, np.float32)


def trim_silence(audio, sr, keep_ms: float = 80.0, floor_db: float = -50.0, tail_ms: float = 40.0):
    """Kokoro pads every sentence with a little silence at both ends; between sentences that adds up
    to a noticeable pause. Trimmed to the speech itself, keeping a few ms so no consonant is clipped."""
    import numpy as np
    if not len(audio):
        return audio
    a = np.abs(np.asarray(audio, dtype=np.float32))
    hop = max(1, int(sr * 0.005))
    n = len(a) // hop
    if n < 3:
        return audio
    level = a[: n * hop].reshape(n, hop).max(axis=1)
    loud = np.nonzero(level > float(level.max()) * 10 ** (floor_db / 20))[0]
    if not len(loud):
        return audio
    # Soft openings (an h, an f, a breath before a word) are quiet, so the cut is made well below the
    # speech (-50 dB) and keep_ms of lead-in is kept before it.
    lead, tail = int(sr * keep_ms / 1000), int(sr * tail_ms / 1000)
    return audio[max(0, loud[0] * hop - lead): min(len(audio), (loud[-1] + 1) * hop + tail)]


def find_output(sd, wanted: str):
    if not wanted:
        return None
    for i, d in enumerate(sd.query_devices()):
        if d.get("max_output_channels", 0) > 0 and wanted.lower() in d["name"].lower():
            return i
    raise RuntimeError(f"no output device matching {wanted!r}")


def prefetch(cfg) -> int:
    eng = Kokoro(Path(cfg.get("voices_dir", ".")))
    pipe = eng.pipe("a")
    for v in KOKORO_PRESETS:
        pipe.load_single_voice(v)
    eng.pipe("b")
    print("Kokoro and its voices are ready.")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--prefetch", action="store_true")
    args = ap.parse_args()
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    if args.prefetch:
        return prefetch(cfg)
    os.environ["HF_HUB_OFFLINE"] = "1"
    block_network()

    t0 = time.perf_counter()
    try:
        import sounddevice as sd

        from .designer import Designer
        eng = Kokoro(Path(cfg["voices_dir"]), cfg.get("device", "auto"))
        fx = Designer(cfg.get("fx") or {})
        spec, speed = cfg.get("voice") or "af_heart", cfg.get("speed", 1.0)
        device = find_output(sd, cfg.get("output_device", ""))
        eng.say("Ready.", spec, speed)                 # loads everything and warms it up
    except Exception as e:
        emit(ev="error", msg=f"the voice couldn't start: {e}", fatal=True)
        return 1
    dev_name = sd.query_devices(device if device is not None else sd.default.device[1])["name"]
    emit(ev="ready", load_s=round(time.perf_counter() - t0, 2), output=dev_name, voice=spec, device=eng.device,
         effects=fx.active(), net_attempts=len(net_attempts))

    # One output stream for the whole session, written to sentence after sentence, so there's no
    # pause for opening and closing the sound device each time. speech.sentence_gap_ms of silence
    # goes between sentences (after Kokoro's own padding is trimmed, if speech.trim_silence).
    import numpy as np
    gap = np.zeros(int(eng.sr * max(0.0, float(cfg.get("gap_ms", 120))) / 1000), dtype=np.float32)
    trim = bool(cfg.get("trim", True))
    lead_ms = float(cfg.get("lead_ms", 80))
    # Some outputs (Bluetooth especially) swallow the first moment of sound after a silence while
    # they wake up, so the first sentence after a pause starts with a little silence of its own.
    wake = np.zeros(int(eng.sr * max(0.0, float(cfg.get("wake_ms", 60))) / 1000), dtype=np.float32)
    block = int(eng.sr * 0.05)
    try:
        stream = sd.OutputStream(samplerate=eng.sr, channels=1, dtype="float32", device=device, latency="low")
        stream.start()
    except Exception as e:
        emit(ev="error", msg=f"couldn't open the sound output: {e}", fatal=True)
        return 1
    # A second copy of her voice, e.g. into a virtual audio cable for a VTuber model's lip sync
    # (speech.mirror_device). If it can't be opened she still speaks on the main output.
    streams = [stream]
    if cfg.get("mirror_device"):
        try:
            mirror = sd.OutputStream(samplerate=eng.sr, channels=1, dtype="float32", latency="low",
                                     device=find_output(sd, cfg["mirror_device"]))
            mirror.start()
            streams.append(mirror)
            emit(ev="mirror", output=sd.query_devices(mirror.device)["name"])
        except Exception as e:
            emit(ev="error", msg=f"the second output ({cfg['mirror_device']}) couldn't be opened: {e}")
    levels = bool(cfg.get("levels"))       # her loudness, 20 times a second, for the pulse display

    to_make: queue.Queue = queue.Queue()
    to_play: queue.Queue = queue.Queue()
    state = {"epoch": 0, "busy": 0, "speaking": False}
    lock = threading.Lock()
    synth = threading.Lock()                # one synthesis at a time (sentences and /voice tests)

    styled: dict = {}

    def shaded(style):
        """Her effects with a feeling's shading on top ([excited]: a little higher and louder...)."""
        if not style:
            return fx
        key = json.dumps(style, sort_keys=True)
        if key not in styled:
            base = dict(fx.settings)
            base["pitch"] = base["pitch"] + float(style.get("pitch", 0))
            base["volume"] = base["volume"] + float(style.get("volume", 0))
            styled[key] = Designer(base)
        return styled[key]

    clips: dict = {}

    def load_clip(path, gain_db):
        """A soundboard file as her output wants it: mono, 24 kHz, float, with the soundboard's gain."""
        if path not in clips:
            if path.lower().endswith(".wav"):
                from scipy.io import wavfile
                sr, data = wavfile.read(path)
                data = np.asarray(data)
                if data.dtype.kind in "iu":
                    info = np.iinfo(data.dtype)
                    data = (data.astype(np.float32) - (info.max + info.min + 1) / 2) / (info.max + 1)
            else:
                import soundfile                     # FLAC, OGG (and MP3 with a recent libsndfile)
                data, sr = soundfile.read(path, dtype="float32")
            data = np.asarray(data, dtype=np.float32)
            if data.ndim > 1:
                data = data.mean(axis=1)
            if sr != eng.sr:
                from math import gcd
                from scipy.signal import resample_poly
                g = gcd(int(sr), eng.sr)
                data = resample_poly(data, eng.sr // g, int(sr) // g).astype(np.float32)
            clips[path] = data
        return np.clip(clips[path] * (10 ** (float(gain_db) / 20)), -1.0, 1.0).astype(np.float32)

    def make(text, style=None):
        t = time.perf_counter()
        if isinstance(text, dict):                     # a soundboard clip, not a sentence
            return load_clip(text["path"], text.get("gain_db", -3)), time.perf_counter() - t
        rate = speed * float((style or {}).get("speed", 1.0))
        with synth:
            raw = eng.say(text, spec, rate)
            audio = shaded(style).apply(trim_silence(raw, eng.sr, keep_ms=lead_ms) if trim else raw, eng.sr)
        return np.asarray(audio, dtype=np.float32), time.perf_counter() - t

    def done_one(epoch):
        """A sentence finished (or failed). When none are left, she's quiet again: always say so,
        so Z-Arc's mic never stays paused waiting for a sentence that couldn't be voiced."""
        with lock:
            if epoch != state["epoch"]:
                return
            state["busy"] = max(0, state["busy"] - 1)
            if state["busy"]:
                return
            state["speaking"] = False
        if levels:
            emit(ev="level", v=0.0)
        emit(ev="idle")

    def maker():
        while True:
            epoch, sid, text, style = to_make.get()
            if epoch != state["epoch"]:
                continue
            try:
                audio, secs = make(text, style)
            except Exception as e:
                emit(ev="error", msg=f"couldn't voice a sentence: {e}")
                done_one(epoch)
                continue
            to_play.put((epoch, sid, audio, secs))

    def flush():
        """Drops whatever is still waiting in the sound device's buffer (after a stop)."""
        for s in streams:
            try:
                s.abort()
                s.start()
            except Exception as e:
                emit(ev="error", msg=f"couldn't reset the sound output: {e}")

    def player():
        while True:
            item = to_play.get()
            if item == "flush":
                flush()
                continue
            epoch, sid, audio, secs = item
            if epoch == state["epoch"] and len(audio):
                first = not state["speaking"]
                if first:
                    state["speaking"] = True
                    emit(ev="speaking")
                out = np.concatenate([wake, audio, gap] if first else [audio, gap]).reshape(-1, 1)
                try:
                    for i in range(0, len(out), block):    # in small blocks, so a stop cuts in fast
                        if epoch != state["epoch"]:
                            flush()
                            break
                        chunk = out[i:i + block]
                        if levels:
                            emit(ev="level", v=round(float(np.sqrt(np.mean(chunk ** 2))), 4))
                        stream.write(chunk)
                        for extra in streams[1:]:
                            try:
                                extra.write(chunk)
                            except Exception as e:
                                streams.remove(extra)
                                emit(ev="error", msg=f"the second output stopped: {e}")
                except Exception as e:
                    emit(ev="error", msg=f"playback failed: {e}")
                if epoch == state["epoch"]:
                    emit(ev="said", id=sid, make_s=round(secs, 3), audio_s=round(len(audio) / eng.sr, 3))
            done_one(epoch)

    threading.Thread(target=maker, daemon=True).start()
    threading.Thread(target=player, daemon=True).start()

    for line in sys.stdin:
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        op = msg.get("op")
        if op == "say" and msg.get("text", "").strip():
            with lock:
                state["busy"] += 1
            to_make.put((state["epoch"], msg.get("id"), msg["text"], msg.get("style")))
        elif op == "sound" and msg.get("path"):
            with lock:
                state["busy"] += 1
            to_make.put((state["epoch"], msg.get("id"), {"path": msg["path"], "gain_db": msg.get("gain_db", -3)}, None))
        elif op == "stop":
            with lock:
                state["epoch"] += 1
                state["busy"] = 0
            for q in (to_make, to_play):
                while not q.empty():
                    try:
                        q.get_nowait()
                    except queue.Empty:
                        break
            to_play.put("flush")
            state["speaking"] = False
            if levels:
                emit(ev="level", v=0.0)
            emit(ev="idle")
            emit(ev="stopped")
        elif op == "test":
            try:
                audio, secs = make(msg.get("text", "This is a voice check."))
                emit(ev="test", make_s=round(secs, 3), audio_s=round(len(audio) / eng.sr, 3),
                     net_attempts=len(net_attempts), attempts=net_attempts[:5])
            except Exception as e:
                emit(ev="test", error=str(e))
        elif op == "quit":
            break
    for s in streams:
        try:
            s.abort()
        except Exception:
            pass
    sys.stdout.flush()
    os._exit(0)          # straight out: a sentence half-made by torch can't trip up shutdown


if __name__ == "__main__":
    sys.exit(main())
