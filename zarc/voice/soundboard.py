"""Her soundboard: [soundboard: airhorn] plays config/soundboard/airhorn.wav, in the middle of her reply,
right where she wrote it, through her voice's output (and its mirror, and the pulse wave).

Sound names are the file names, without the extension; any you add to the folder are picked up at
the next start (or /soundboard). /soundboard turns it on or off; when it's on, her prompt lists the
sounds she has. WAV always works; FLAC and OGG too once the voice environment has soundfile.
"""

import difflib
import re
from pathlib import Path

from ..paths import CONFIG_DIR

SOUND_DIR = CONFIG_DIR / "soundboard"
AUDIO = (".wav", ".flac", ".ogg", ".mp3")
TAG = re.compile(r"\[\s*(?:soundboard|sound|sfx)\s*:\s*([^\]\n]{1,60})\]", re.IGNORECASE)


def key(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


class Soundboard:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.sounds: dict = {}          # key -> (display name, path)
        self.scan()

    @property
    def sc(self) -> dict:
        return self.cfg.get("soundboard") or {}

    def enabled(self) -> bool:
        return bool(self.sc.get("enabled", False))

    def scan(self) -> int:
        SOUND_DIR.mkdir(parents=True, exist_ok=True)
        self.sounds = {key(p.stem): (p.stem, p) for p in sorted(SOUND_DIR.iterdir())
                       if p.is_file() and p.suffix.lower() in AUDIO and key(p.stem)}
        return len(self.sounds)

    def names(self) -> list:
        return [name for name, _ in self.sounds.values()]

    def find(self, asked: str):
        """The sound she meant: exact, or the closest name ("air horn" finds airhorn). (name, path) or None."""
        k = key(asked)
        if k in self.sounds:
            return self.sounds[k]
        close = difflib.get_close_matches(k, list(self.sounds), n=1, cutoff=0.75)
        if close:
            return self.sounds[close[0]]
        inside = [n for n in self.sounds if min(len(n), len(k)) >= 4 and (n in k or k in n)]   # "spooky sound" -> spooky
        return self.sounds[max(inside, key=len)] if inside else None

    def split(self, sentence: str) -> list:
        """A sentence as it should be played: [("text", "..."), ("sound", name, path), ...] in order.
        A tag naming no sound she has becomes nothing."""
        out, last = [], 0
        # A sound tag works inside *narration* too: the sentence is split there and each side keeps its
        # asterisk, so the narration around the sound stays narration (shown, never spoken).
        opened = lambda i: sentence[:i].count("*") % 2 == 1
        for m in TAG.finditer(sentence):
            if sentence[last:m.start()].strip(" *"):
                out.append(("text", ("*" if opened(last) else "") + sentence[last:m.start()] + ("*" if opened(m.start()) else "")))
            hit = self.find(m.group(1))
            if hit:
                out.append(("sound", hit[0], str(hit[1])))
            last = m.end()
        if sentence[last:].strip(" *"):
            out.append(("text", ("*" if opened(last) else "") + sentence[last:]))
        return out

    def system_note(self) -> str:
        if not self.enabled() or not self.sounds:
            return ""
        return ("## Your soundboard\nYou can play a sound out loud by writing [soundboard: name] where it "
                "fits, like a reaction. Use one only when it really adds something. Your sounds: "
                + ", ".join(self.names()) + ".")

    def switched_note(self) -> str:
        """Told to her on her next turn when /soundboard switches it, so no re-read is needed."""
        if self.enabled() and self.sounds:
            return ("(Your soundboard is on now: you can play a sound with [soundboard: name] when it really "
                    "adds something. Your sounds: " + ", ".join(self.names()) + ".)")
        return "(Your soundboard is off now; [soundboard] tags won't play anything.)"
