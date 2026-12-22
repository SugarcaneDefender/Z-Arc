"""Voice activity detection: is someone talking in this 32 ms frame?

NOT USED FOR NOW (Redcane, 2026-10-29): the mic is switched by hand, as in Z-Waif. Silero is still
installed, and this module and segmenter.py are kept ready for when it's wanted.

Silero VAD v5.1.2 (MIT, the same version Z-Waif used), run on OpenVINO rather than torch or
onnxruntime. We use its 16 kHz-only model (silero_vad_half.onnx): OpenVINO can't convert the
main model's sample-rate branch, while this one converts once its input shapes are fixed, and
gives the same probabilities as the official model frame for frame (checked when built).

If Silero can't load, a simple loudness detector stands in, and the UI says so.
"""

import numpy as np

from .audio import FRAME, to_float

CONTEXT = 64        # Silero v5 at 16 kHz prepends the last 64 samples of the previous frame


class SileroVAD:
    name = "Silero VAD"

    def __init__(self, model_path: str, device: str = "CPU"):
        from . import privacy
        privacy.lock_down()
        import openvino as ov

        model = ov.convert_model(model_path, input=[("input", [1, CONTEXT + FRAME], ov.Type.f32),
                                                    ("state", [2, 1, 128], ov.Type.f32)])
        compiled = ov.Core().compile_model(model, device)
        self.request = compiled.create_infer_request()
        self.out_prob, self.out_state = compiled.outputs[0], compiled.outputs[1]
        self.reset()

    def reset(self) -> None:
        self.state = np.zeros((2, 1, 128), np.float32)
        self.context = np.zeros(CONTEXT, np.float32)

    def prob(self, frame: np.ndarray) -> float:
        x = to_float(frame)
        r = self.request.infer({"input": np.concatenate([self.context, x])[None, :], "state": self.state})
        self.state = r[self.out_state]
        self.context = x[-CONTEXT:]
        return float(r[self.out_prob][0, 0])


class LoudnessVAD:
    """Fallback: speech is anything clearly louder than the room's background level."""
    name = "loudness detector (Silero unavailable)"

    def __init__(self, ratio: float = 3.0, floor: float = 300.0):
        self.ratio, self.floor = ratio, floor
        self.reset()

    def reset(self) -> None:
        self.background = None

    def prob(self, frame: np.ndarray) -> float:
        rms = float(np.sqrt(np.mean(frame.astype(np.float32) ** 2))) + 1.0
        if self.background is None:
            self.background = rms
        loud = rms > max(self.floor, self.background * self.ratio)
        if not loud:                       # learn the room only from quiet frames
            self.background = 0.95 * self.background + 0.05 * rms
        return 0.9 if loud else 0.05


def load_vad(model_path: str):
    """Returns (vad, problem). problem is None when Silero loaded."""
    if model_path:
        try:
            return SileroVAD(model_path), None
        except Exception as e:
            return LoudnessVAD(), f"Silero VAD couldn't load ({e}); using a loudness detector instead."
    return LoudnessVAD(), "No Silero VAD model found (run install.bat); using a loudness detector instead."
