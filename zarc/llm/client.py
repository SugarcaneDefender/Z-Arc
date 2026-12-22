"""Raw /completion client. We send the fully rendered prompt (see gemma.py).

Server timings in each final response:
    cache_n    tokens reused from the KV cache (free)
    prompt_n   tokens processed for this request
    predicted_n / predicted_per_second   generation stats
"""

import base64
import json
import time
from dataclasses import dataclass, field

import requests

from . import gemma


@dataclass
class Completion:
    text: str = ""
    timings: dict = field(default_factory=dict)
    ttft: float | None = None
    total: float = 0.0
    stop_type: str = ""
    interrupted: bool = False

    @property
    def cache_n(self) -> int:
        return int(self.timings.get("cache_n", 0))

    @property
    def prompt_n(self) -> int:
        return int(self.timings.get("prompt_n", 0))

    @property
    def predicted_n(self) -> int:
        return int(self.timings.get("predicted_n", 0))

    @property
    def context_used(self) -> int:
        return self.cache_n + self.prompt_n + self.predicted_n


class LlamaClient:
    def __init__(self, base_url: str, sampling: dict, slot: int = 0):
        self.base_url = base_url
        self.slot = slot                     # llama-server slot (0: her conversation)
        self.sampling = dict(sampling)
        self.session = requests.Session()
        self.last_body: dict = {}
        self.banned: list = []               # token ids she may never produce (thought-channel markers)

    def _body(self, prompt: str, n_predict: int, stream: bool, extra: dict | None, media=None) -> dict:
        # With audio, the prompt carries it alongside: one <__media__> placeholder per clip, in order.
        sent = ({"prompt_string": prompt, "multimodal_data": [base64.b64encode(m).decode("ascii") for m in media]}
                if media else prompt)
        body = {
            "prompt": sent,
            "n_predict": n_predict,
            "stream": stream,
            "cache_prompt": True,
            "id_slot": self.slot,
            "preserved_tokens": gemma.PRESERVED_TOKENS,
            **self.sampling,
        }
        if extra:
            body.update(extra)
        if self.banned and n_predict > 0:
            body["logit_bias"] = list(body.get("logit_bias") or []) + [[t, False] for t in self.banned]
        self.last_body = dict(body, prompt=prompt)   # what went to the server (minus the audio), for /sent
        return body

    def gather(self, prompt: str, media=None) -> Completion:
        """Reads a prompt into the KV cache without generating anything."""
        res = Completion()
        t0 = time.perf_counter()
        r = self.session.post(self.base_url + "/completion", json=self._body(prompt, 0, False, None, media),
                              timeout=(10, 900))
        res.total = time.perf_counter() - t0
        if r.status_code != 200:
            raise RuntimeError(f"HTTP {r.status_code}: {r.text[:500]}")
        res.timings = r.json().get("timings", {})
        return res

    def complete(self, prompt: str, n_predict: int, on_text=None, extra: dict | None = None, media=None,
                 should_stop=None) -> Completion:
        """Streams a completion. on_text(chunk) gets each piece. Ctrl+C, or should_stop() turning true
        (the interrupt key), stops early; closing the stream makes the server stop generating too."""
        res = Completion()
        t0 = time.perf_counter()
        try:
            with self.session.post(self.base_url + "/completion",
                                   json=self._body(prompt, n_predict, True, extra, media),
                                   stream=True, timeout=(10, 900)) as r:
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:500]}")
                for raw in r.iter_lines(chunk_size=None):
                    if should_stop and should_stop():
                        res.interrupted = True
                        break
                    if not raw:
                        continue
                    line = raw.decode("utf-8", "replace")
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    obj = json.loads(data)
                    if "error" in obj:
                        raise RuntimeError(str(obj["error"]))
                    piece = obj.get("content") or ""
                    if piece:
                        if res.ttft is None:
                            res.ttft = time.perf_counter() - t0
                        res.text += piece
                        if on_text:
                            on_text(piece)
                        if should_stop and should_stop():
                            res.interrupted = True
                            break
                    if "timings" in obj:
                        res.timings = obj["timings"]
                    if obj.get("stop"):
                        res.stop_type = obj.get("stop_type", "")
                        break
        except KeyboardInterrupt:
            res.interrupted = True
        res.total = time.perf_counter() - t0
        return res

    def tokenize(self, text: str, add_special: bool = True) -> list:
        r = self.session.post(self.base_url + "/tokenize",
                              json={"content": text, "add_special": add_special, "with_pieces": True},
                              timeout=30)
        r.raise_for_status()
        return r.json().get("tokens", [])

    def apply_template(self, messages: list, enable_thinking: bool = False) -> str:
        r = self.session.post(self.base_url + "/apply-template",
                              json={"messages": messages,
                                    "chat_template_kwargs": {"enable_thinking": enable_thinking}},
                              timeout=30)
        r.raise_for_status()
        return r.json().get("prompt", "")

    def chat_template(self) -> str:
        try:
            return requests.get(self.base_url + "/props", timeout=10).json().get("chat_template", "")
        except Exception:
            return ""
