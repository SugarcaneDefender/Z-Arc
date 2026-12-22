"""The voice designer: effects applied after any voice, to shape a character of her own.

Plain signal processing, no AI: a few milliseconds per sentence on the CPU (WORLD-based pitch,
formant and monotone changes take a little longer, and only run when those are set).

    pitch      semitones up or down (0 = unchanged)
    formant    how big or small the voice sounds, separately from pitch (1.0 = unchanged;
               1.1 smaller/younger, 0.9 bigger/deeper)
    robot      flattens the natural pitch movement: 0 natural, 0.5 calm and synthetic, 1 monotone
    ring_hz    ring modulation, the classic sci-fi shimmer (0 = off; try 30-80)
    ring_mix   how much of it (0-1)
    bits       bit depth for a crunchy digital edge (0 = off; try 8-12)
    crush      sample-rate reduction (1 = off; try 2-4)
    chorus     layered, metallic doubling (0-1)
    eq         none, radio, intercom, bright, warm
    reverb     a sense of space (0-1)
    compress   evens out loud and quiet parts so she sounds fuller and louder (0-1; try 0.3-0.5)
    volume     overall loudness in dB (0 = unchanged; try 2-4). A soft limiter keeps it from clipping.

Uses numpy, scipy and pyworld (WORLD vocoder, MIT). All local.
"""

import numpy as np

DEFAULTS = {"pitch": 0.0, "formant": 1.0, "robot": 0.0, "ring_hz": 0.0, "ring_mix": 0.5,
            "bits": 0, "crush": 1, "chorus": 0.0, "eq": "none", "reverb": 0.0, "compress": 0.0, "volume": 0.0}
EQ_PRESETS = ("none", "radio", "intercom", "bright", "warm")


class Designer:
    def __init__(self, settings: dict | None = None):
        self.settings = dict(DEFAULTS)
        if settings:
            self.set(**settings)

    def set(self, **kw):
        for k, v in kw.items():
            if k not in DEFAULTS:
                raise KeyError(f"no effect called {k}")
            if k == "eq":
                if v not in EQ_PRESETS:
                    raise ValueError(f"eq must be one of: {', '.join(EQ_PRESETS)}")
                self.settings[k] = v
            elif k in ("bits", "crush"):
                self.settings[k] = int(float(v))
            else:
                self.settings[k] = float(v)

    def reset(self):
        self.settings = dict(DEFAULTS)

    def active(self) -> list:
        return [k for k, v in self.settings.items() if v != DEFAULTS[k] and not (k == "ring_mix" and not self.settings["ring_hz"])]

    def describe(self) -> str:
        on = self.active()
        return "effects: " + (", ".join(f"{k} {self.settings[k]}" for k in on) if on else "none")

    # ------------------------------------------------------------ the chain

    def apply(self, audio: np.ndarray, sr: int) -> np.ndarray:
        s = self.settings
        x = np.asarray(audio, dtype=np.float64).reshape(-1)
        if not len(x) or not self.active():
            return np.asarray(audio, dtype=np.float32)
        peak_in = float(np.max(np.abs(x))) or 1.0
        if s["pitch"] or s["formant"] != 1.0 or s["robot"]:
            x = self._world(x, sr)
        if s["ring_hz"] > 0 and s["ring_mix"] > 0:
            t = np.arange(len(x)) / sr
            x = x * ((1 - s["ring_mix"]) + s["ring_mix"] * np.sin(2 * np.pi * s["ring_hz"] * t))
        if s["chorus"] > 0:
            x = self._chorus(x, sr, s["chorus"])
        if s["crush"] > 1:
            x = np.repeat(x[::s["crush"]], s["crush"])[:len(x)]
        if s["bits"] > 0:
            q = 2 ** (s["bits"] - 1)
            x = np.round(x * q) / q
        if s["eq"] != "none":
            x = self._eq(x, sr, s["eq"])
        if s["reverb"] > 0:
            x = self._reverb(x, sr, s["reverb"])
        peak = float(np.max(np.abs(x))) or 1.0
        x = x * min(peak_in / peak, 0.98 / peak)          # same peak level as before the effects
        if s["compress"] > 0:
            x = self._compress(x, sr, s["compress"], peak_in)
        if s["volume"]:
            x = x * 10 ** (s["volume"] / 20)
        return self._limit(x).astype(np.float32)

    @staticmethod
    def _compress(x, sr, amount, peak_in):
        """A gentle compressor: the loudest moments are turned down, then everything is brought
        back up to the original peak, so the quieter syllables end up louder."""
        win = max(1, int(sr * 0.010))
        env = np.sqrt(np.convolve(x ** 2, np.ones(win) / win, mode="same")) + 1e-9
        top = float(np.percentile(env, 99)) or 1e-9
        threshold = top * 10 ** (-(6 + 18 * amount) / 20)   # -6 dB (light) to -24 dB (heavy)
        ratio = 1 + 5 * amount                               # 1:1 to 6:1
        gain = np.where(env > threshold, (env / threshold) ** (1 / ratio - 1), 1.0)
        smooth = max(1, int(sr * 0.020))                     # no pumping or crackle
        gain = np.convolve(gain, np.ones(smooth) / smooth, mode="same")
        y = x * gain
        peak = float(np.max(np.abs(y))) or 1.0
        return y * (min(peak_in, 0.98) / peak)

    @staticmethod
    def _limit(x, knee=0.8):
        """Soft limiter: untouched below the knee, eased smoothly toward full scale above it."""
        a = np.abs(x)
        over = a > knee
        if not over.any():
            return x
        y = x.copy()
        y[over] = np.sign(x[over]) * (knee + (1 - knee) * np.tanh((a[over] - knee) / (1 - knee)))
        return y * 0.99

    def _world(self, x, sr):
        import warnings
        with warnings.catch_warnings():          # pyworld still imports the old pkg_resources
            warnings.simplefilter("ignore")
            import pyworld as pw
        s = self.settings
        period = 5.0
        f0, t = pw.dio(x, sr, f0_floor=70.0, f0_ceil=800.0, frame_period=period)
        f0 = pw.stonemask(x, f0, t, sr)
        sp = pw.cheaptrick(x, f0, t, sr)
        ap = pw.d4c(x, f0, t, sr)
        f0 = self._clean_voicing(f0, ap, sr)
        voiced = f0 > 0
        if voiced.any():
            if s["robot"]:
                centre = np.exp(np.mean(np.log(f0[voiced])))
                f0[voiced] = np.exp(np.log(centre) + (np.log(f0[voiced]) - np.log(centre)) * (1 - s["robot"]))
            if s["pitch"]:
                f0[voiced] *= 2 ** (s["pitch"] / 12)
        if s["formant"] != 1.0:
            bins = sp.shape[1]
            src = np.clip(np.arange(bins) / s["formant"], 0, bins - 1)
            sp = np.stack([np.interp(src, np.arange(bins), row) for row in sp])
        y = pw.synthesize(f0, np.ascontiguousarray(sp), ap, sr, frame_period=period)
        y = y[:len(x)] if len(y) >= len(x) else np.pad(y, (0, len(x) - len(y)))
        # Unvoiced sounds (s, f, sh, t, the breath between words) have no pitch to change, and
        # re-synthesizing them is where WORLD adds a low thump, like breath hitting a microphone.
        # So they're passed through as they were, with short crossfades into the voiced parts.
        hop = int(sr * period / 1000)
        mask = np.repeat(voiced.astype(np.float64), hop)
        mask = np.pad(mask, (0, max(0, len(x) - len(mask))))[:len(x)]
        ramp = max(1, int(sr * 0.008))
        mask = np.convolve(mask, np.ones(ramp) / ramp, mode="same")
        return mask * y + (1 - mask) * x

    @staticmethod
    def _clean_voicing(f0, ap, sr):
        """dio sometimes hears pitch in an s or f. Those frames (noisy in the low band, where real
        voicing is clean) and voiced blips shorter than 20 ms are set back to unvoiced."""
        f0 = f0.copy()
        low = ap[:, : max(2, int(ap.shape[1] * 3000 / (sr / 2)))].mean(axis=1)
        f0[low > 0.6] = 0
        voiced = f0 > 0
        i, n = 0, len(f0)
        while i < n:
            if voiced[i]:
                j = i
                while j < n and voiced[j]:
                    j += 1
                if j - i < 4:
                    f0[i:j] = 0
                i = j
            else:
                i += 1
        return f0

    @staticmethod
    def _chorus(x, sr, amount):
        out = x.copy()
        n = np.arange(len(x))
        for delay_ms, rate, depth_ms in ((18, 0.6, 3.0), (27, 0.9, 4.0)):
            d = (delay_ms + depth_ms * np.sin(2 * np.pi * rate * n / sr)) * sr / 1000
            idx = np.clip(n - d, 0, len(x) - 1)
            lo = np.floor(idx).astype(int)
            frac = idx - lo
            hi = np.minimum(lo + 1, len(x) - 1)
            out += amount * 0.6 * ((1 - frac) * x[lo] + frac * x[hi])
        return out

    @staticmethod
    def _eq(x, sr, preset):
        from scipy.signal import butter, sosfilt
        nyq = sr / 2
        if preset == "radio":
            sos = butter(4, [300 / nyq, 3400 / nyq], btype="band", output="sos")
            return np.tanh(1.5 * sosfilt(sos, x)) / np.tanh(1.5)
        if preset == "intercom":
            sos = butter(4, [500 / nyq, 2500 / nyq], btype="band", output="sos")
            return sosfilt(sos, x)
        if preset == "bright":
            return x + 0.6 * sosfilt(butter(2, 3000 / nyq, btype="high", output="sos"), x)
        if preset == "warm":
            return x + 0.6 * sosfilt(butter(2, 400 / nyq, btype="low", output="sos"), x)
        return x

    @staticmethod
    def _reverb(x, sr, amount):
        from scipy.signal import fftconvolve
        rng = np.random.default_rng(7)                      # the same room every time
        n = int(sr * (0.3 + 1.2 * amount))
        ir = rng.standard_normal(n) * np.exp(-np.linspace(0, 6, n))
        ir /= np.sqrt(np.sum(ir ** 2))
        wet = fftconvolve(x, ir)[:len(x)]
        return (1 - 0.5 * amount) * x + amount * 0.5 * wet
