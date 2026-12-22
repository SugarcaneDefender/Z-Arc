"""Whisper large-v3-turbo on OpenVINO: the words, for her log, her memory and her grounding.

Runs through openvino-genai's WhisperPipeline (the same OpenVINO that optimum-intel uses, without
torch). It tries the NPU first, which keeps the Arc GPU free for Gemma, then falls back to the CPU.
Each call costs about the same however short the clip (Whisper always reads a 30 s window), so
an utterance is transcribed once, when you stop talking.
"""

import re
import threading
import time

import numpy as np

from .audio import seconds, to_float

DEVICE_ORDER = {"auto": ["NPU", "CPU"], "npu": ["NPU", "CPU"], "cpu": ["CPU"], "gpu": ["GPU", "CPU"]}


def short(e: Exception) -> str:
    s = str(e).strip()
    return s.splitlines()[-1][:100] if s else e.__class__.__name__


def script_of(text: str) -> str:
    """Which writing a transcript came out in (Japanese kana, English letters...), as a rough sign of
    the language Whisper chose."""
    counts = {"Japanese": len(re.findall(r"[\u3040-\u30ff]", text)),
              "Chinese/Kanji": len(re.findall(r"[\u4e00-\u9fff]", text)),
              "Korean": len(re.findall(r"[\uac00-\ud7af]", text)),
              "English letters": len(re.findall(r"[A-Za-z]", text))}
    if counts["Japanese"]:
        return "Japanese"
    best = max(counts, key=counts.get)
    return best if counts[best] else "?"


def normalize(text: str) -> str:
    return re.sub(r"[^\w\s']", "", text.lower()).strip()


def is_blank(text: str, ignore: list) -> bool:
    """Whisper's answer to silence and noise: nothing, punctuation, or a stock phrase like " you"."""
    plain = normalize(text)
    if len(plain.replace(" ", "")) < 2:
        return True
    return plain in {normalize(x) for x in ignore}


# Whisper's best-known failure: on music, noise or a pause it can loop on one phrase ("I'm sorry.
# I'm sorry. I'm sorry..."). Three or more repeats in a row are collapsed to one; a piece that is
# nothing but one phrase on repeat is dropped as a hallucination.
REPEAT = re.compile(r"(.{4,80}?)(?:[\s,.!?…、。！？]*\1){2,}", re.IGNORECASE | re.DOTALL)


def collapse_repeats(text: str) -> tuple:
    """Returns (cleaned text, True if a repeat loop was found)."""
    found = False

    def one(m):
        nonlocal found
        found = True
        return m.group(1)

    cleaned = REPEAT.sub(one, text).strip()
    if found and len(normalize(cleaned)) <= 80 and len(normalize(text)) >= 3 * len(normalize(cleaned)):
        # the whole piece was one phrase looping: not something anyone said
        rest = REPEAT.sub("", text).strip(" ,.!?…、。！？")
        if not rest:
            return "", True
    return cleaned, found


class Transcriber:
    def __init__(self, model_dir: str, device: str = "auto", cache_dir: str = "", language: str = "en"):
        self.model_dir = model_dir
        self.wanted = device
        self.cache_dir = cache_dir
        self.language = language
        self.pipe = None
        self.device = ""
        self.load_seconds = 0.0
        self.problems: list = []
        self.lock = threading.Lock()
        # Whether Whisper accepts context text (initial_prompt) here. On the NPU it runs with fixed
        # sizes, and too much context overflows them ("roi_end <= max_dim"); after one such failure
        # it carries on without context.
        self.hints_ok = True
        self.loops = 0               # repeat loops caught (see collapse_repeats)
        self.recent: list = []       # the writing of the last few transcripts (Latin, Japanese...)
        self.stuck = ""              # a remembered language found (and cleared) before a piece
        self.settled = ""            # on auto: the writing of the session's first transcript

    def load(self) -> str:
        """Loads on the first device that works. Returns the device name; raises if none did."""
        from . import privacy
        privacy.lock_down()
        import openvino_genai as og

        order = DEVICE_ORDER.get(str(self.wanted).lower(), [str(self.wanted).upper(), "CPU"])
        t0 = time.perf_counter()
        for dev in order:
            try:
                props = {"CACHE_DIR": self.cache_dir} if self.cache_dir else {}
                self.pipe = og.WhisperPipeline(self.model_dir, dev, **props)
                self.device = dev
                break
            except Exception as e:
                self.problems.append(f"{dev}: {str(e).strip().splitlines()[-1][:160]}")
        if self.pipe is None:
            raise RuntimeError("Whisper couldn't load on " + " or ".join(order) + ": " + "; ".join(self.problems))
        self.load_seconds = time.perf_counter() - t0
        return self.device

    def transcribe(self, samples: np.ndarray, hints: str = "") -> tuple:
        """Returns (text, seconds taken)."""
        if self.pipe is None:
            raise RuntimeError("Whisper isn't loaded")
        if seconds(samples) < 0.1:
            return "", 0.0
        with self.lock:
            t0 = time.perf_counter()
            # The name hints (her name, yours, the lorebook's) are English text, and Whisper follows the
            # language of its context, so they're only sent while Whisper is writing English: with
            # /lang en, or on auto once the session has settled into English. (On the NPU, the first
            # language it detects stays for the whole session.) With Japanese they'd pull it toward
            # translating. voice.name_spellings still catches her name however it's spelled.
            if not self.english():
                hints = ""
            text = self._attempt(samples, hints)
            text, looped = collapse_repeats(text)
            if looped:
                self.loops += 1
            if text:
                self.recent.append(script_of(text))
                del self.recent[:-6]
                if self.auto() and not self.settled:
                    self.settled = self.recent[-1]
            return text, time.perf_counter() - t0

    def auto(self) -> bool:
        return not self.language or self.language.lower() == "auto"

    def english(self) -> bool:
        if self.auto():
            return self.settled == "English letters"
        return self.language.lower() == "en"

    def _attempt(self, samples: np.ndarray, hints: str) -> str:
        """With hints, then without (the NPU's fixed sizes can overflow), and only if both fail with
        language detection on, in English. (A hints failure used to switch detection off for good,
        which is why some transcripts kept coming out in English.)"""
        if hints and self.hints_ok:
            try:
                return self._generate(samples, hints)
            except Exception as e:
                self.hints_ok = False
                self.problems.append(f"context hints turned off ({short(e)})")
        try:
            return self._generate(samples, "")
        except Exception as e:
            if self.language and self.language.lower() != "auto":
                raise
            self.language = "en"
            self.problems.append(f"Whisper couldn't detect languages on the {self.device}, so it's set to "
                                 f"English ({short(e)})")
            return self._generate(samples, "")

    def _generate(self, samples: np.ndarray, hints: str) -> str:
        # language "" (or "auto"): Whisper detects the language of each piece and writes it down in
        # that language (Japanese stays Japanese). Forcing "en" on foreign speech makes Whisper
        # translate it instead. task is always "transcribe", never "translate".
        auto = not self.language or self.language.lower() == "auto"
        cfg = self.pipe.get_generation_config()
        if not auto:
            cfg.language = f"<|{self.language}|>"
        else:
            # Whatever language Whisper detected first used to stick for the whole session (English
            # first: everything English; Japanese first: everything Japanese), because the detected
            # language stays in the pipeline's settings. It's cleared before every piece, so each
            # one is detected afresh.
            if cfg.language:
                self.stuck = cfg.language
            try:
                cfg.language = None
            except Exception:
                pass
            if cfg.language:
                raise RuntimeError(f"couldn't clear Whisper's remembered language ({cfg.language})")
        cfg.task = "transcribe"
        if hints:
            cfg.initial_prompt = hints
        return self.pipe.generate(to_float(samples), cfg).texts[0].strip()


def name_hints(companion: str, user: str, lore_names: list, limit: int = 120) -> str:
    """Tells Whisper how names are spelled ("Jarod", not "Jared"). Built from her name, yours, and
    the lorebook's entry names."""
    names, seen = [], set()
    for n in [companion, user] + list(lore_names):
        n = (n or "").strip()
        if n and n.lower() not in seen and not n.lower().startswith("example"):
            seen.add(n.lower())
            names.append(n)
    text = ""
    for n in names:
        nxt = (text + ", " + n) if text else n
        if len(nxt) > limit:
            break
        text = nxt
    return text + "." if text else ""
