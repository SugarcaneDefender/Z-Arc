"""Gemma 4 prompt format, rendered by us so the server's KV cache always lines up.

How a model turn opens differs between Gemma 4 builds, so instead of hard-coding it we copy it
from the model's own chat template at start-up (Format.learn). That way our prompts match the
template exactly, whichever build is loaded.

This model decides for itself whether to reason, and marks reasoning inconsistently when it
does. Forcing that decision from the prompt proved unreliable, so Z-Arc leaves the turn opening
exactly as the template writes it and parses whatever comes back (stream.py). What steers how
carefully she answers is the note added to her turn: conversation.think_harder_note.

Her finished turn is replayed byte for byte exactly as it was generated, which is what keeps the
cached prefix valid from one request to the next.
"""

from .stream import CLOSERS, OPENERS, ReplySplitter, has_markers, split_thought, strip_markers  # noqa: F401

TURN_START = "<|turn>"
TURN_END = "<turn|>"
# Where a piece of audio goes in a raw prompt. llama.cpp swaps it for the audio's embeddings and
# adds Gemma 4's own <|audio> ... <audio|> markers around them (tools/mtmd/mtmd.cpp).
MEDIA = "<__media__>"
MODEL_HEAD = TURN_START + "model\n"

# The server must hand these back as text so we can tell thinking from speech.
PRESERVED_TOKENS = [m for m, _ in OPENERS] + list(CLOSERS)


def turn(role: str, body: str) -> str:
    return f"{TURN_START}{role}\n{body}{TURN_END}\n"


def system_turn(text: str) -> str:
    return turn("system", text.strip())


def user_turn(text: str) -> str:
    return turn("user", text.strip())


class Format:
    """How this model opens a model turn, copied from its own chat template."""

    def __init__(self, quiet: str = "", deep: str = ""):
        self.quiet = quiet    # follows "<|turn>model\n", straight from the model's template
        self.deep = deep      # an optional override for thinking turns; normally the same

    @property
    def can_toggle(self) -> bool:
        return self.quiet != self.deep

    def open(self, thinking: bool) -> str:
        return MODEL_HEAD + (self.deep if thinking else self.quiet)

    def completed(self, thinking: bool, raw: str) -> str:
        """Her finished turn, byte for byte as it was sent and generated."""
        return self.open(thinking) + raw + TURN_END + "\n"

    @classmethod
    def learn(cls, client, deep: str = "") -> "Format":
        """Copies the turn opening from the model's own template. `deep` optionally overrides it
        for thinking turns (config: conversation.thinking_prefill); normally empty."""
        probe = [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]
        try:
            rendered = client.apply_template(probe, enable_thinking=False)
        except Exception:
            rendered = ""
        cut = rendered.rfind(MODEL_HEAD)
        quiet = rendered[cut + len(MODEL_HEAD):] if cut >= 0 else ""
        return cls(quiet, deep or quiet)

    def describe(self) -> str:
        if not self.can_toggle:
            return f"{self.quiet!r} (she decides for herself whether to reason)"
        return f"normally {self.quiet!r}, thinking turns {self.deep!r}"
