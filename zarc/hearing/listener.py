"""Hearing: the mic and Whisper, toggled by hand exactly as in Z-Waif.

- Mic (Right Ctrl, or /mic) is a toggle: press once to start recording, press again to send.
  Nothing decides for you when you've finished talking.
- Semi-auto (Q, or /semi) is a continual mode: turning it on doesn't record anything yet; after each
  of her replies the mic switches itself back on, so you only press Right Ctrl to send each message.
  Two blank messages in a row turn semi-auto off.
- The name gate (attention.*, /spoken) decides whether what she hears was said to her; it lives in
  the companion so every input (mic, semi-auto, typing, later modules) shares it. When it wasn't,
  she murmurs to herself, and in semi-auto the mic keeps recording while she does.

While you talk, the recording is cut into pieces (voice.chunk_s, cut at the quietest moment near
that length so words aren't split). Each piece is read into her context straight away (the
gather) and, with voice.whisper_chunky on (Z-Waif's WHISPER_CHUNKY), transcribed by Whisper in the
background with the words before it as context. When you send, only the last piece is left to do.
With it off, Whisper does one pass over the whole recording when you send. A message that
runs past voice.max_utterance_s is sent on its own, as Z-Waif's chunk limit did, and one shorter
than voice.min_speech_ms (a double tap) isn't sent at all.

Silero VAD is used for one thing (voice.speech_gate, on by default): a recorded piece with no one talking in it
is never sent to Whisper, so silence can't turn into "thank you". Starting and stopping stay manual.
Audio stays in memory and is dropped once she has replied; only the words are kept.
"""

import queue
import re
import threading
import time
from dataclasses import dataclass, field

import numpy as np

from ..paths import MODELS_DIR
from .audio import FRAME, SR, Mic, seconds, wav_bytes


@dataclass
class Take:
    """One message being recorded."""
    turn: object                          # the companion's VoiceTurn
    semi: bool = False                    # recorded in semi-auto (the name gate applies)
    pieces: list = field(default_factory=list)      # finished pieces, in order
    texts: dict = field(default_factory=dict)       # piece index -> Whisper's words
    whisper_s: float = 0.0
    quiet: int = 0                        # pieces skipped because no one was talking in them (speech gate)
    done: threading.Condition = field(default_factory=threading.Condition)
    cut_off: bool = False                 # sent because it reached the length limit
    # Each take has its own stop switch: a take that was discarded can't be woken up again by the next one
    # starting (a shared switch was cleared by the new take while the old reader was still running, so two
    # readers split the mic's sound between them).
    stop: threading.Event = field(default_factory=threading.Event)
    discarded: bool = False

    @property
    def samples(self) -> np.ndarray:
        return np.concatenate(self.pieces) if self.pieces else np.zeros(0, dtype=np.int16)

    def text(self) -> str:
        return " ".join(self.texts[i] for i in sorted(self.texts) if self.texts[i]).strip()


def quietest_cut(buf: np.ndarray, search_s: float = 1.5) -> int:
    """Where to cut a piece: the quietest 32 ms in the last search_s seconds, by loudness alone."""
    n = len(buf) // FRAME
    lo = max(1, n - int(search_s * SR / FRAME))
    if n <= lo:
        return len(buf)
    frames = buf[:n * FRAME].reshape(n, FRAME).astype(np.float32)
    energy = (frames[lo:n] ** 2).mean(axis=1)
    return (lo + int(np.argmin(energy)) + 1) * FRAME


class Hearing:
    def __init__(self, cfg: dict, companion, get_thinking=lambda: False):
        self.cfg = cfg
        self.vc = cfg["voice"]
        self.me = companion
        self.get_thinking = get_thinking
        self.state = "off"                 # off -> loading -> ready | failed
        self.problem = ""
        self.notes: list = []
        self.whisper = None
        self.mic = None
        self.take: Take | None = None      # the message being recorded, if any
        self.semi = False
        self.blanks = 0
        self.quiets = 0                   # quiet recordings in a row (no one talking: the speech gate)
        self.sink = None                   # the chat's event queue (.put)
        self.gather_queue: queue.Queue = queue.Queue()
        self.whisper_queue: queue.Queue = queue.Queue()
        self._lock = threading.Lock()
        self.capture_thread = None
        # Set by main.py when her voice is on: while she's speaking (and a moment after, for the
        # room's echo) the mic's sound is dropped, so she doesn't hear herself. speech.pause_mic_while_speaking
        self.is_speaking = lambda: False

    # ------------------------------------------------------------ loading

    def available(self) -> tuple:
        """(True, "") if the voice packages and Whisper are installed, else (False, why)."""
        try:
            import openvino_genai  # noqa: F401  (this package's __init__ has already blocked telemetry)
            import sounddevice  # noqa: F401
        except Exception as e:
            return False, f"the voice packages aren't installed ({e.__class__.__name__}: {e}). Run install.bat."
        from pathlib import Path
        if not self.vc.get("whisper_model") or not Path(self.vc["whisper_model"]).is_dir():
            return False, "the Whisper model isn't installed. Run install.bat."
        return True, ""

    def load_async(self) -> None:
        if self.state in ("loading", "ready"):
            return
        self.state = "loading"
        threading.Thread(target=self._load, daemon=True).start()

    def _load(self) -> None:
        from . import privacy
        privacy.lock_down()
        self.notes.extend(privacy.notes)
        ok, why = self.available()
        if not ok:
            self.state, self.problem = "failed", why
            self._tell(("hearing", self.state))
            return
        try:
            from .whisper import Transcriber
            self.whisper = Transcriber(self.vc["whisper_model"], self.vc.get("whisper_device", "auto"),
                                       str(MODELS_DIR / "ov_cache"), self.vc.get("language", "en"))
            self.whisper.load()
            if self.whisper.problems:
                self.notes.append("Whisper fell back to the " + self.whisper.device + ": "
                                  + "; ".join(self.whisper.problems))
            threading.Thread(target=self._gather_loop, daemon=True).start()
            threading.Thread(target=self._whisper_loop, daemon=True).start()
            self.state = "ready"
        except Exception as e:
            self.state, self.problem = "failed", f"hearing couldn't start: {e}"
        finally:
            self._tell(("hearing", self.state))

    def describe(self) -> str:
        if self.state != "ready":
            return self.problem or self.state
        return f"Whisper on the {self.whisper.device} (loaded in {self.whisper.load_seconds:.1f}s)"

    def ready(self) -> bool:
        return self.state == "ready"

    def why_not(self) -> str:
        if self.state == "loading":
            return "Hearing is still loading (Whisper takes a little while the first time)."
        return f"Hearing isn't available: {self.problem or 'it is turned off (voice.enabled)'}"

    def _tell(self, event) -> None:
        if self.sink:
            self.sink.put(event)

    @property
    def recording(self) -> bool:
        return self.take is not None

    # ------------------------------------------------------------ switches

    def toggle_mic(self) -> str:
        """Right Ctrl / /mic: start recording, or send what's been recorded."""
        if not self.ready():
            return self.why_not()
        if self.recording:
            self.send()
            return "Sending."
        self.start_recording()
        return "Recording. Right Ctrl (or /mic) sends it."

    def toggle_semi(self) -> str:
        if not self.ready():
            return self.why_not()
        self.semi = not self.semi
        self.blanks = 0
        self.quiets = 0
        if self.semi:
            return ("Semi-auto ON: after each of her replies the mic turns itself on; Right Ctrl sends. "
                    + ("It's recording now." if self.recording else "Right Ctrl starts the first message."))
        return "Semi-auto OFF." + (" The message you're recording still sends with Right Ctrl." if self.recording else "")

    def fort(self, on: bool) -> str:
        """Fort mode, in one tap: semi-auto on, transcribing only when someone's talking, and listening now.
        Off: semi-auto off, and what was being heard is let go (fort chatter isn't sent)."""
        if not on:
            self.semi = False
            self.discard()
            return "Fort mode OFF: she's stopped listening (semi-auto off)."
        if not self.ready():
            return self.why_not()
        self.vc["speech_gate"] = "on"         # this session; the saved setting is yours (Settings)
        self.semi = True
        self.blanks = self.quiets = 0
        self.start_recording()
        return ("Fort mode ON: she's listening. What she hears goes to her game every "
                f"{int(float(self.take_limit() or 30)) if callable(getattr(self, 'take_limit', None)) else 30} seconds or so; "
                "saying her name gets her attention.")

    def start_recording(self) -> None:
        with self._lock:
            if self.take is not None or not self.ready():
                return
            self.take = Take(self.me.voice_begin(self.get_thinking()), semi=self.semi)
            if self.mic is None:
                self.mic = Mic()
            self.mic.start()
            self.capture_thread = threading.Thread(target=self._capture_loop, args=(self.take,), daemon=True)
            self.capture_thread.start()
        self._tell(("recording", "resumed" if self.semi else "started"))

    def send(self, cut_off: bool = False) -> None:
        """Stops recording and hands the message to the chat."""
        with self._lock:
            take = self.take
            if take is None:
                return
            self.take = None
            take.cut_off = cut_off
            take.stop.set()
        if self.capture_thread and self.capture_thread is not threading.current_thread():
            self.capture_thread.join(timeout=2)
        if seconds(take.samples) * 1000 < float(self.vc.get("min_speech_ms", 300)):
            self._tell(("discarded", None))          # a double tap, not a message
            self.rearm()
            return
        self._tell(("heard", take))

    def discard(self) -> None:
        with self._lock:
            take, self.take = self.take, None
            if take is not None:
                take.discarded = True
                take.stop.set()
        if self.mic:
            self.mic.stop()

    def shutdown(self) -> None:
        self.semi = False
        self.discard()

    # ------------------------------------------------------------ while recording

    def _capture_loop(self, take: Take) -> None:
        chunk = int(float(self.vc.get("chunk_s", 30.0)) * SR)
        limit = float(self.vc.get("max_utterance_s", 120))
        short = self.take_limit() if callable(getattr(self, "take_limit", None)) else None
        if short and take.semi:
            limit = min(limit, float(short))   # fort mode: sent every so often by itself, so her game hears it fresh
        buf = np.zeros(0, dtype=np.int16)
        total = 0
        quiet_until = 0.0
        try:
            while not take.stop.is_set():
                frame = self.mic.read(0.1)
                if frame is None:
                    continue
                if self.is_speaking():
                    quiet_until = time.monotonic() + 0.4
                if time.monotonic() < quiet_until:
                    continue                       # her own voice, not yours
                buf = np.concatenate([buf, frame])
                total += len(frame)
                if len(buf) >= chunk:
                    cut = quietest_cut(buf)
                    self._add_piece(take, buf[:cut])
                    buf = buf[cut:]
                if total / SR >= limit:            # Z-Waif's chunk limit: send it as it stands
                    self._add_piece(take, buf)
                    buf = np.zeros(0, dtype=np.int16)
                    threading.Thread(target=self.send, kwargs={"cut_off": True}, daemon=True).start()
                    break
            # Whatever is left when you press send (frames still in the mic's queue included);
            # nothing for a discarded take (those frames may already be the next take's)
            while not take.discarded:
                frame = self.mic.read(0.0) if self.mic else None
                if frame is None:
                    break
                buf = np.concatenate([buf, frame])
            if len(buf):
                self._add_piece(take, buf, last=True)
        except Exception as e:
            self._tell(("hearing_error", f"The mic stopped: {e}"))
        finally:
            if self.take is None and self.mic:
                self.mic.stop()

    def _add_piece(self, take: Take, samples: np.ndarray, last: bool = False) -> None:
        if not len(samples):
            return
        idx = len(take.pieces)
        take.pieces.append(samples)
        take.turn.clips.append(wav_bytes(samples))
        if not last:                      # the last piece is read in by finish(), alongside Whisper
            self.gather_queue.put(take.turn)
        if self.vc.get("whisper_chunky", True):
            self.whisper_queue.put((take, idx, samples))

    def _gather_loop(self) -> None:
        while True:
            turn = self.gather_queue.get()
            while not self.gather_queue.empty():        # only the newest state matters
                turn = self.gather_queue.get_nowait()
            try:
                self.me.voice_gather(turn)
            except Exception:
                pass

    def _whisper_loop(self) -> None:
        """Transcribes pieces in order, each with the words before it as context."""
        from .whisper import name_hints
        while True:
            take, idx, samples = self.whisper_queue.get()
            text, secs = "", 0.0
            try:
                talking = seconds(samples) >= 0.3
                if talking and str(self.vc.get("speech_gate", "on")).lower() not in ("off", "false", "0"):
                    talking = self.has_speech(samples)
                    if not talking:
                        with take.done:
                            take.quiet += 1          # no one talking: Whisper never sees it (no "thank you" from silence)
                if talking:
                    hints = ""
                    if self.vc.get("name_hints", True):
                        hints = name_hints(self.me.name, self.me.user, [e["name"] for e in self.me.lore.entries])
                    # The previous piece's words used to go along too, but that's how Whisper's loops
                    # spread from piece to piece ("I'm sorry" again and again), and English context
                    # nudges it toward English. voice.carry_context brings it back.
                    before = ""
                    if self.vc.get("carry_context", False):
                        before = " ".join(take.texts[i] for i in sorted(take.texts) if i < idx)[-80:]
                    text, secs = self.whisper.transcribe(samples, (hints + " " + before).strip())
            except Exception as e:
                last = str(e).strip().splitlines()[-1][:160] if str(e).strip() else repr(e)
                self._tell(("hearing_error", f"Whisper couldn't transcribe a piece of that: {last}"))
            with take.done:
                take.texts[idx] = text
                take.whisper_s += secs
                take.done.notify_all()

    def has_speech(self, samples) -> bool:
        """Silero VAD over a piece: at least voice.speech_min_ms of someone talking in it? Loaded on first
        use (a loudness detector stands in if Silero can't load)."""
        from .audio import FRAME
        from .vad import load_vad
        if getattr(self, "speech_vad", None) is None:
            self.speech_vad, problem = load_vad(self.vc.get("vad_model", ""))
            if problem:
                self._tell(("hearing_error", problem))
        vad = self.speech_vad
        vad.reset()
        need = float(self.vc.get("speech_min_ms", 250)) / 1000
        threshold = float(self.vc.get("speech_threshold", 0.5))
        heard = 0.0
        for i in range(0, len(samples) - FRAME + 1, FRAME):
            if vad.prob(samples[i:i + FRAME]) >= threshold:
                heard += FRAME / 16000
                if heard >= need:
                    return True
        return False

    # ------------------------------------------------------------ after you send

    def finish(self, take: Take) -> dict:
        """Waits for Whisper's last piece while the last of your voice is read in. Returns
        {"text", "blank", "addressed", "heard_seconds", "whisper_seconds", "gather_seconds"}."""
        if not self.vc.get("whisper_chunky", True) and take.pieces:
            # One pass over the whole recording, at the same time as the last piece is read in.
            self.whisper_queue.put((take, 0, take.samples))
            need = 1
        else:
            need = len(take.pieces)
        t0 = time.perf_counter()
        self.me.voice_gather(take.turn)
        gather_s = time.perf_counter() - t0
        with take.done:
            take.done.wait_for(lambda: len(take.texts) >= need, timeout=180)
        from .whisper import is_blank
        text = take.text()
        blank = not take.pieces or is_blank(text, self.vc.get("ignore_transcripts", []))
        # every piece was silence (the speech gate skipped them all): nobody talked, which isn't a "blank message"
        quiet = bool(take.pieces) and take.quiet >= len(take.texts) and not text
        addressed = self.me.addressed(text, "semi" if take.semi else "mic")
        return {"text": text, "blank": blank, "quiet": quiet, "addressed": addressed,
                "heard_seconds": round(seconds(take.samples), 2),
                "whisper_seconds": round(take.whisper_s, 2), "gather_seconds": round(gather_s, 2),
                "pieces": len(take.pieces), "cut_off": take.cut_off}

    def note_blank(self) -> str | None:
        """Counts blank messages in semi-auto. Returns a message if semi-auto turned itself off."""
        if not self.semi:
            return None
        self.blanks += 1
        if self.blanks >= int(self.vc.get("blank_limit", 2)):
            self.semi = False
            self.discard()
            return (f"Semi-auto turned itself off after {self.blanks} blank messages in a row "
                    "(nothing but noise). Q or /semi turns it back on.")
        return None

    def note_quiet(self) -> str | None:
        """Counts quiet recordings (nobody talking) in semi-auto: voice.quiet_limit in a row turns it off,
        so a mic left listening to an empty room stops by itself. Returns a message if it did."""
        if not self.semi:
            return None
        self.quiets += 1
        limit = int(self.vc.get("quiet_limit", 7))
        if limit and self.quiets >= limit:
            self.semi = False
            self.discard()
            n, self.quiets = self.quiets, 0
            return (f"Semi-auto turned itself off after {n} quiet recordings in a row (no one talking). "
                    "Q or /semi turns it back on.")
        return None

    def rearm(self) -> bool:
        """Semi-auto: the mic switches itself back on. Returns True if it did."""
        if self.semi and not self.recording:
            self.start_recording()
            return self.recording
        return False
