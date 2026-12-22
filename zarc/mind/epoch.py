"""The current epoch: the prompt as it stands, kept append-only between rebakes.

Within an epoch, every request is the previous prompt plus new turns, so the server's
cache covers everything except what is new. A rebake starts a new epoch with a refreshed
system prompt (newer memories) and a few recent exchanges carried over word for word.

Saved to data/state/epoch.json after every change, so a restart resumes the same epoch.
"""

import hashlib
from datetime import datetime

from ..jsonio import read_json, write_json
from ..llm import gemma
from ..paths import STATE_DIR

PATH = STATE_DIR / "epoch.json"


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


class Epoch:
    def __init__(self, data: dict):
        self.data = data

    @classmethod
    def new(cls, system: str, persona_hash: str) -> "Epoch":
        return cls({
            "id": datetime.now().strftime("epoch_%Y%m%d_%H%M%S"),
            "started": datetime.now().isoformat(timespec="seconds"),
            "persona_hash": persona_hash,
            "system": system,
            "turns": [],              # rendered turn strings, exactly as sent/generated
            "event_ids": [],          # events whose words are in the prompt (not recalled again)
            "surfaced": [],           # memory ids that came to mind this epoch
            "lore": [],               # lorebook entries that came to mind this epoch
            "carried_exchanges": 0,
            "new_exchanges": 0,
            "first_new_event": None,
            "first_new_excerpt": None,
            "last_new_event": None,
            "last_time_note": None,
            "pending_thought": None,
            "context_used": 0,
        })

    @classmethod
    def load(cls) -> "Epoch | None":
        data = read_json(PATH)
        return cls(data) if data else None

    def save(self) -> None:
        write_json(PATH, self.data)

    def __getattr__(self, key):
        try:
            return self.__dict__["data"][key]
        except KeyError:
            raise AttributeError(key)

    def set(self, **kw) -> None:
        self.data.update(kw)

    def prefix(self) -> str:
        return gemma.system_turn(self.data["system"]) + "".join(self.data["turns"])

    def add_turns(self, *rendered: str) -> None:
        self.data["turns"].extend(rendered)

    def note_events(self, *ids) -> None:
        self.data["event_ids"].extend(i for i in ids if i)
