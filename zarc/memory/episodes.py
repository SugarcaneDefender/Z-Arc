"""Episodes: memories she writes in her own words, one per rebake (or imported from Z-Waif).

Stored in data/memory/episodes.jsonl, append-only and versioned: editing an episode appends
a new version with the same id, so earlier versions are never lost. The newest version wins.

Fields: id, version, ts, text, source ("rebake" | "zwaif-summary"), covers [first, last event id]
Imported Z-Waif summaries have no date (ts is null); they keep their original order.
"""

from ..jsonio import append_jsonl, read_jsonl
from ..paths import MEMORY_DIR
from ..store.eventlog import new_id, now_iso

PATH = MEMORY_DIR / "episodes.jsonl"


class Episodes:
    def __init__(self):
        MEMORY_DIR.mkdir(parents=True, exist_ok=True)
        self._latest = {}
        self._order = []
        for rec in read_jsonl(PATH):
            self._remember(rec)

    def _remember(self, rec: dict) -> None:
        eid = rec["id"]
        if eid not in self._latest:
            self._order.append(eid)
        if rec.get("version", 1) >= self._latest.get(eid, {}).get("version", 0):
            self._latest[eid] = rec

    def add(self, text: str, source: str, **fields) -> dict:
        ts = fields.pop("ts") if "ts" in fields else now_iso()
        rec = {"id": fields.pop("id", None) or new_id("ep"), "version": 1,
               "ts": ts, "text": text.strip(), "source": source, **fields}
        append_jsonl(PATH, rec)
        self._remember(rec)
        return rec

    def revise(self, eid: str, text: str, **fields) -> dict:
        cur = self._latest[eid]
        rec = {**cur, **fields, "version": cur.get("version", 1) + 1, "text": text.strip(),
               "revised_at": now_iso()}
        rec.setdefault("original", cur["text"])
        append_jsonl(PATH, rec)
        self._remember(rec)
        return rec

    def all(self) -> list:
        """Oldest first."""
        return sorted((self._latest[i] for i in self._order), key=lambda r: r.get("ts") or "")

    def recent(self, n: int) -> list:
        return self.all()[-n:] if n > 0 else []

    def get(self, eid: str) -> dict | None:
        return self._latest.get(eid)
