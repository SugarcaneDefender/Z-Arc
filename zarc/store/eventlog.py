"""The event log: the source of truth for everything that happened.

- data/log/YYYY-MM-DD.jsonl    one file per day, append-only
- data/log/imported/*.jsonl    history imported from Z-Waif (read the same way)

Every prompt, memory and search index is built from this log; it is never edited.

Event fields (all events):  id, ts (ISO local time), type
Turn events:                role ("user" | "companion"), speaker, channel ("text" | "voice" |
                            "system"), text, plus optional thought, media, source
Imported events keep Z-Waif's timestamp when it had one; otherwise ts is null (never guessed),
and their order comes from the order of the imported files.
Other types:                session_start, context (what came to mind), thought, rebake, import
"""

import secrets
from datetime import datetime

from ..jsonio import append_jsonl, read_jsonl
from ..paths import IMPORT_DIR, LOG_DIR


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_id(prefix: str = "e") -> str:
    return f"{prefix}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{secrets.token_hex(3)}"


def parse_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts)
    except ValueError:
        return None


class EventLog:
    def __init__(self):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        IMPORT_DIR.mkdir(parents=True, exist_ok=True)

    def append(self, event: dict) -> dict:
        event = {"id": event.get("id") or new_id(), "ts": event.get("ts") or now_iso(), **event}
        day = event["ts"][:10]
        append_jsonl(LOG_DIR / f"{day}.jsonl", event)
        return event

    def files(self) -> list:
        imported = sorted(IMPORT_DIR.glob("*.jsonl"))
        native = sorted(LOG_DIR.glob("*.jsonl"))
        return imported + native

    def iter_all(self):
        """All events, imported history first, then native days in order."""
        for path in self.files():
            yield from read_jsonl(path)

    def chat_events(self) -> list:
        """What her chat log shows: the turns, and her game journal entries ("game") among them."""
        return [e for e in self.iter_all() if e.get("type") in ("turn", "game")]

    def turns(self) -> list:
        return [e for e in self.iter_all() if e.get("type") == "turn"]

    def last_turn_ts(self) -> datetime | None:
        last = None
        for e in self.iter_all():
            if e.get("type") == "turn" and e.get("ts"):
                last = e
        return parse_ts(last["ts"]) if last else None


def pair_up(turns: list) -> list:
    """Groups turns into exchanges: each user turn with the companion reply that follows it.
    A companion turn with no user turn before it becomes its own exchange (user=None)."""
    pairs, pending = [], None
    for t in turns:
        if t.get("role") == "user":
            if pending is not None:
                pairs.append((pending, None))
            pending = t
        else:
            pairs.append((pending, t))
            pending = None
    if pending is not None:
        pairs.append((pending, None))
    return pairs
