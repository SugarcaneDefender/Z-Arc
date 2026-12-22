"""Lorebook: facts that come to mind when their keywords are mentioned.

config/lorebook.json:
[
  {"name": "Basement", "keys": ["basement", "drywall"], "text": "Redcane is renovating the basement..."}
]
Keys match whole words, case-insensitive. The file is reloaded automatically when it changes.
"""

import re

from ..jsonio import read_json


class Lorebook:
    def __init__(self, path):
        self.path = path
        self.entries = []
        self._mtime = None
        self.error = None
        self.reload_if_changed()

    def reload_if_changed(self) -> None:
        try:
            mtime = self.path.stat().st_mtime
        except FileNotFoundError:
            self.entries, self._mtime = [], None
            return
        if mtime == self._mtime:
            return
        self._mtime = mtime
        try:
            data = read_json(self.path, []) or []
            self.error = None
        except Exception as e:  # keep the last good version if the file is mid-edit or broken
            self.error = f"lorebook.json could not be read: {e}"
            return
        entries = []
        for i, item in enumerate(data):
            keys = [k.strip() for k in item.get("keys", []) if k.strip()]
            text = (item.get("text") or "").strip()
            if not keys or not text:
                continue
            pattern = re.compile(r"\b(" + "|".join(re.escape(k) for k in keys) + r")\b", re.IGNORECASE)
            entries.append({"name": item.get("name") or keys[0], "keys": keys, "text": text, "pattern": pattern})
        self.entries = entries

    def match(self, text: str, limit: int, exclude=()) -> list:
        self.reload_if_changed()
        hits = []
        for e in self.entries:
            if e["name"] in exclude:
                continue
            if e["pattern"].search(text):
                hits.append(e)
            if len(hits) >= limit:
                break
        return hits
