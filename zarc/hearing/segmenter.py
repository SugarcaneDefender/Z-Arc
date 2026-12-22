"""Turns a stream of frames (with a speech probability each) into utterances.

NOT USED FOR NOW: hearing is switched by hand (see listener.py). Kept for when VAD returns.

Events returned by feed():
    ("start", None)            you started talking
    ("chunk", samples)         a finished piece of what you're saying, cut at a pause, so it can be
                               read into her context while you're still talking (the gather)
    ("end", samples)           you stopped; samples is the last piece not yet sent as a chunk
    ("discard", None)          it was too short to be speech (a click, a cough)

Pure logic, no audio devices, so it can be tested against recorded speech.
"""

from collections import deque

import numpy as np

from .audio import FRAME, SR

MS_PER_FRAME = FRAME * 1000 / SR          # 32 ms


class Segmenter:
    def __init__(self, start_prob=0.5, end_prob=0.35, start_ms=96, end_silence_ms=800,
                 pre_roll_ms=320, min_speech_ms=300, chunk_s=4.0, max_s=60.0, tail_ms=192):
        self.start_prob, self.end_prob = start_prob, end_prob
        self.start_frames = max(1, round(start_ms / MS_PER_FRAME))
        self.end_frames = max(1, round(end_silence_ms / MS_PER_FRAME))
        self.min_speech_frames = max(1, round(min_speech_ms / MS_PER_FRAME))
        self.tail_frames = round(tail_ms / MS_PER_FRAME)
        self.chunk_frames = max(16, round(chunk_s * 1000 / MS_PER_FRAME))
        self.max_frames = round(max_s * 1000 / MS_PER_FRAME)
        self.pre_roll = deque(maxlen=max(1, round(pre_roll_ms / MS_PER_FRAME)))
        self.reset()

    def reset(self) -> None:
        self.speaking = False
        self.frames = []            # frames of the current utterance not yet sent as a chunk
        self.probs = []             # speech probability of each of those frames
        self.total = 0              # frames in the whole utterance
        self.speech = 0             # frames that were speech
        self.loud_run = 0
        self.quiet_run = 0
        self.pre_roll.clear()

    def force_end(self) -> list:
        """Ends the current utterance now (the mic key pressed again mid-sentence)."""
        if not self.speaking:
            return []
        return self._finish(trim=False)

    def feed(self, frame: np.ndarray, prob: float) -> list:
        if not self.speaking:
            self.pre_roll.append(frame)
            self.loud_run = self.loud_run + 1 if prob >= self.start_prob else 0
            if self.loud_run >= self.start_frames:
                self.speaking = True
                self.frames = list(self.pre_roll)
                self.probs = [0.0] * (len(self.frames) - self.loud_run) + [1.0] * self.loud_run
                self.probs = self.probs[-len(self.frames):]
                self.total = len(self.frames)
                self.speech = self.loud_run
                self.quiet_run = 0
                self.pre_roll.clear()
                return [("start", None)]
            return []

        self.frames.append(frame)
        self.probs.append(prob)
        self.total += 1
        if prob >= self.end_prob:
            self.speech += 1
            self.quiet_run = 0
        else:
            self.quiet_run += 1

        if self.quiet_run >= self.end_frames or self.total >= self.max_frames:
            return self._finish(trim=self.quiet_run >= self.end_frames)

        # A chunk is cut at a pause once enough has built up. With no pause by 1.5x the length,
        # it's cut at the least speech-like moment of the last 1.5 s, so words aren't split.
        n = len(self.frames)
        if n >= self.chunk_frames and (self.quiet_run >= 2 or n >= self.chunk_frames * 1.5):
            cut = n - self.quiet_run // 2 if self.quiet_run >= 2 else self._quietest(n)
            chunk = np.concatenate(self.frames[:cut])
            self.frames, self.probs = self.frames[cut:], self.probs[cut:]
            return [("chunk", chunk)]
        return []

    def _quietest(self, n: int) -> int:
        lo = max(1, n - round(1500 / MS_PER_FRAME))
        window = self.probs[lo:n]
        return lo + int(np.argmin(window)) + 1 if window else n

    def _finish(self, trim: bool) -> list:
        frames, probs = self.frames, self.probs
        if trim:  # drop the trailing silence, keeping a short natural tail
            keep = max(0, len(frames) - self.quiet_run + self.tail_frames)
            frames, probs = frames[:keep], probs[:keep]
        speech = self.speech
        sent_chunks = self.total > len(self.frames)
        self.reset()
        if speech < self.min_speech_frames and not sent_chunks:
            return [("discard", None)]
        # After earlier chunks, a leftover with no speech in it is just the pause: send nothing.
        if sent_chunks and not any(p >= self.end_prob for p in probs):
            frames = []
        tail = np.concatenate(frames) if frames else np.zeros(0, dtype=np.int16)
        return [("end", tail)]
