"""Audio basics and the microphone. Audio only ever lives in memory: nothing here writes to disk.

Everything is 16 kHz mono int16, which is what Silero, Whisper and Gemma's encoder all expect.
"""

import io
import queue
import wave

import numpy as np

SR = 16000
FRAME = 512                      # 32 ms; the size Silero VAD works in


def wav_bytes(samples: np.ndarray, sr: int = SR) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(np.asarray(samples, dtype=np.int16).tobytes())
    return buf.getvalue()


def read_wav(data: bytes) -> np.ndarray:
    """16 kHz mono int16 from 16-bit PCM WAV bytes (used by the self-check's test clips)."""
    with wave.open(io.BytesIO(data), "rb") as w:
        sr, ch, width = w.getframerate(), w.getnchannels(), w.getsampwidth()
        frames = w.readframes(w.getnframes())
    if width != 2:
        raise ValueError("only 16-bit WAV is supported")
    x = np.frombuffer(frames, dtype=np.int16)
    if ch > 1:
        x = x.reshape(-1, ch).mean(axis=1).astype(np.int16)
    return resample(x, sr)


def resample(x: np.ndarray, sr_from: int, sr_to: int = SR) -> np.ndarray:
    if sr_from == sr_to or len(x) == 0:
        return np.asarray(x, dtype=np.int16)
    n = int(round(len(x) * sr_to / sr_from))
    idx = np.linspace(0, len(x) - 1, n)
    return np.interp(idx, np.arange(len(x)), x.astype(np.float32)).astype(np.int16)


def to_float(x: np.ndarray) -> np.ndarray:
    return np.asarray(x, dtype=np.float32) / 32768.0


def seconds(x: np.ndarray) -> float:
    return len(x) / SR


class Mic:
    """The Windows default input device, read in 32 ms frames. read() blocks until a frame is ready.

    Some devices refuse 16 kHz; then it records at their own rate and converts.
    """

    def __init__(self, device=None):
        import sounddevice as sd

        self.sd = sd
        self.device = device
        self.frames: queue.Queue = queue.Queue(maxsize=2000)     # ~64 s of audio; old frames drop if stuck
        self.pending = np.zeros(0, dtype=np.int16)
        self.rate = SR
        self.stream = None
        self.name = ""

    def _callback(self, indata, n, time_info, status):
        block = indata[:, 0].copy()
        if self.rate != SR:
            block = resample(block, self.rate)
        self.pending = np.concatenate([self.pending, block])
        while len(self.pending) >= FRAME:
            frame, self.pending = self.pending[:FRAME], self.pending[FRAME:]
            try:
                self.frames.put_nowait(frame)
            except queue.Full:
                pass

    def start(self) -> None:
        if self.stream:
            return
        sd = self.sd
        try:
            self.rate = SR
            self.stream = sd.InputStream(samplerate=SR, channels=1, dtype="int16", blocksize=FRAME,
                                         device=self.device, callback=self._callback)
        except Exception:
            self.rate = int(sd.query_devices(self.device, "input")["default_samplerate"])
            self.stream = sd.InputStream(samplerate=self.rate, channels=1, dtype="int16",
                                         device=self.device, callback=self._callback)
        try:
            self.name = sd.query_devices(self.device, "input")["name"]
        except Exception:
            self.name = "default microphone"
        self.stream.start()

    def stop(self) -> None:
        if self.stream:
            try:
                self.stream.stop()
                self.stream.close()
            finally:
                self.stream = None
        self.clear()

    def clear(self) -> None:
        self.pending = np.zeros(0, dtype=np.int16)
        while True:
            try:
                self.frames.get_nowait()
            except queue.Empty:
                break

    def read(self, timeout: float = 0.2):
        try:
            return self.frames.get(timeout=timeout)
        except queue.Empty:
            return None

    @property
    def running(self) -> bool:
        return self.stream is not None
