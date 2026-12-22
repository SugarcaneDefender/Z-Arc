"""Imports Z-Waif history exactly as it was: chat logs and summaries, word for word.

Z-Waif chat logs (Logs/ChatLog*.json and LiveLog.json) are lists of entries:
    [user, reply]
    [user, reply, tags, "YYYY-MM-DD HH:MM:SS"]          (newer Z-Waif versions)
    [user, reply, reply, tags, "YYYY-MM-DD HH:MM:SS"]   (Z-Waif's soft-reset entries)
User text that starts with "[System X]" is a Z-Waif system message:
    [System D]  soft reset (deletable)  -> skipped
    others (A alarm, C camera, L new-log marker, M memory, ...) -> kept, marked as system
Summaries (LiveSummaryLog.json) are a list of strings, oldest first; each becomes an episode.

Timestamps are kept only when Z-Waif recorded one. Older entries have none, and none is
invented: their place in history comes from the order of the files, which matches the order
Z-Waif itself read them in (Logs/ChatLog* by name, then LiveLog.json last).

Re-importing is safe: every entry is fingerprinted and anything seen before is skipped, so an
updated LiveLog only brings in its new entries. Imported text is never rewritten.
"""

import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

from ..jsonio import append_jsonl_many, read_json, write_json
from ..paths import IMPORT_DIR, STATE_DIR

INDEX_PATH = STATE_DIR / "import_index.json"
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$")
SYSTEM_RE = re.compile(r"^\s*\[System ?([A-Za-z]*)\]")


def fingerprint(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(p or "" for p in parts).encode("utf-8")).hexdigest()[:20]


def natural_key(path: Path):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", path.name)]


def load_json(path: Path):
    for enc in ("utf-8", "utf-8-sig", "cp1252"):
        try:
            return json.loads(path.read_text(encoding=enc))
        except UnicodeDecodeError:
            continue
    raise ValueError("unreadable text encoding")


def detect(data) -> str:
    if isinstance(data, list) and data:
        if all(isinstance(x, str) for x in data):
            return "summaries"
        if all(isinstance(x, list) for x in data):
            return "chatlog"
    return "unknown"


# ------------------------------------------------------------ finding and ordering files

def collect(inputs: list) -> tuple:
    """Expands folders (a Z-Waif folder or its Logs folder) and orders chat logs the way Z-Waif
    read them: ChatLog files by name, then LiveLog.json. Returns (chat_logs, summary_logs, problems)."""
    chats, summaries, problems = [], [], []
    seen = set()

    def add(path: Path):
        key = path.resolve()
        if key in seen:
            return
        seen.add(key)
        try:
            kind = detect(load_json(path))
        except Exception as e:
            problems.append(f"{path.name}: could not read it as JSON ({e})")
            return
        if kind == "chatlog":
            chats.append(path)
        elif kind == "summaries":
            summaries.append(path)
        else:
            problems.append(f"{path.name}: doesn't look like a Z-Waif chat log or summary log")

    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            logs = p / "Logs" if (p / "Logs").is_dir() else p
            for f in sorted(logs.glob("ChatLog*.json"), key=natural_key):
                add(f)
            for name in ("LiveLog.json", "LiveSummaryLog.json"):
                if (p / name).is_file():
                    add(p / name)
        elif p.is_file():
            add(p)
        else:
            problems.append(f"{raw}: not found")

    def chat_order(path: Path):
        is_live = path.name.lower().startswith("livelog")
        return (1 if is_live else 0, natural_key(path))

    chats.sort(key=chat_order)
    return chats, summaries, problems


# ------------------------------------------------------------ chat logs

def load_index() -> dict:
    data = read_json(INDEX_PATH, None) or {}
    data.setdefault("seen", [])
    data.setdefault("files", [])
    return data


def parse_entry(entry: list) -> dict | None:
    strings = [x for x in entry if isinstance(x, str)]
    if len(strings) < 2:
        return None
    ts = next((s.strip() for s in strings[2:] if TS_RE.match(s.strip())), None)
    tags = next((x for x in entry[2:] if isinstance(x, list)), [])
    return {"user": strings[0], "reply": strings[1], "ts": ts, "tags": tags}


def import_chatlog(path: Path, user_name: str, companion: str, index: dict) -> dict:
    data = load_json(path)
    seen = set(index["seen"])
    seq = len(index["files"]) + 1
    events, added, dupes, resets, bad, dated = [], 0, 0, 0, 0, 0
    for entry in data:
        row = parse_entry(entry) if isinstance(entry, list) else None
        if row is None:
            bad += 1
            continue
        fp = fingerprint("chat", row["user"], row["reply"])
        if fp in seen:
            dupes += 1
            continue
        seen.add(fp)
        m = SYSTEM_RE.match(row["user"])
        kind = (m.group(1) or "?").upper() if m else None
        if kind == "D":
            resets += 1
            continue
        ts = datetime.strptime(row["ts"], "%Y-%m-%d %H:%M:%S").isoformat() if row["ts"] else None
        dated += ts is not None
        common = {"type": "turn", "ts": ts, "source": "zwaif", "source_file": path.name}
        if row["user"].strip():
            events.append({**common, "id": f"zw_{fp}_u", "role": "user",
                           "speaker": "system" if kind else user_name,
                           "channel": "system" if kind else ("voice" if row["user"].startswith(" ") else "text"),
                           "text": row["user"].strip(), "zwaif_tags": row["tags"] or None, "zwaif_system": kind})
        if row["reply"].strip():
            events.append({**common, "id": f"zw_{fp}_c", "role": "companion", "speaker": companion,
                           "channel": "text", "text": row["reply"].strip()})
        added += 1

    out = None
    if events:
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", path.stem)
        out = IMPORT_DIR / f"{seq:04d}_{stem}.jsonl"   # file order = history order
        append_jsonl_many(out, events)
        index["files"].append({"file": out.name, "source": str(path), "imported": datetime.now().isoformat(timespec="seconds")})
    index["seen"] = sorted(seen)
    write_json(INDEX_PATH, index)
    return {"file": path.name, "added": added, "duplicates": dupes, "soft_resets": resets,
            "unreadable": bad, "dated": dated}


# ------------------------------------------------------------ summaries

def import_summaries(path: Path, episodes, index: dict) -> dict:
    data = load_json(path)
    seen = set(index["seen"])
    added, dupes = 0, 0
    for text in data:
        text = text.strip()
        if not text:
            continue
        fp = fingerprint("summary", text)
        if fp in seen:
            dupes += 1
            continue
        episodes.add(text, "zwaif-summary", id=f"zws_{fp}", ts=None, source_file=path.name)
        seen.add(fp)
        added += 1
    index["seen"] = sorted(seen)
    write_json(INDEX_PATH, index)
    return {"file": path.name, "added": added, "duplicates": dupes}


def import_all(chats: list, summaries: list, cfg: dict, episodes) -> list:
    index = load_index()
    reports = []
    for p in chats:
        reports.append({"kind": "chat", **import_chatlog(p, cfg["user_name"], cfg["companion_name"], index)})
    for p in summaries:
        reports.append({"kind": "summaries", **import_summaries(p, episodes, index)})
    return reports
