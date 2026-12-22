"""A read-only look at one day of her log (check_log.bat, or python main.py --check-log [YYYY-MM-DD]).

Nothing is changed, moved or rewritten: it only reads and reports. It says:
  - how many entries the day has, and whether any line is damaged (Z-Arc skips those when it reads)
  - each time Z-Arc started that day (two starts close together: maybe two copies at once)
  - things you said that were written twice, close together (two copies both heard you), and the
    replies after them
"""

import difflib
import json
from datetime import date, datetime

from ..paths import BACKUP_DIR, LOG_DIR


def _ts(e):
    try:
        return datetime.fromisoformat(e.get("ts") or "")
    except ValueError:
        return None


def _norm(text: str) -> str:
    return " ".join("".join(ch.lower() if ch.isalnum() else " " for ch in (text or "")).split())


def check(day: str | None = None) -> str:
    day = day or date.today().isoformat()
    path = LOG_DIR / f"{day}.jsonl"
    out = [f"Her log for {day}: {path}"]
    if not path.exists():
        return out[0] + "\n  (no log file for that day)"
    events, broken = [], []
    with open(path, "r", encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                events.append((n, json.loads(line)))
            except json.JSONDecodeError:
                broken.append((n, line.strip()[:100]))
    turns = [(n, e) for n, e in events if e.get("type") == "turn"]
    out.append(f"  {len(events)} entries, {len(turns)} of them turns (yours and hers).")
    if broken:
        out.append(f"  {len(broken)} damaged line(s) (Z-Arc skips these when it reads; the file is left as is):")
        out += [f"    line {n}: {txt}" for n, txt in broken[:10]]
    else:
        out.append("  No damaged lines: every entry reads cleanly.")

    starts = [(n, e) for n, e in events if e.get("type") == "session_start"]
    if starts:
        out.append("  Z-Arc started at: " + ", ".join((e.get("ts") or "?")[11:19] for _, e in starts))
        close = [(a, b) for (_, a), (_, b) in zip(starts, starts[1:])
                 if _ts(a) and _ts(b) and (_ts(b) - _ts(a)).total_seconds() < 15 * 60]
        for a, b in close:
            out.append(f"    {a['ts'][11:19]} and {b['ts'][11:19]} are close together: if the first wasn't closed "
                       "before the second, two copies were running from then on.")
    # The same words from you, twice, within 90 seconds: both copies heard (or got) the same message.
    yours = [(n, e) for n, e in turns if e.get("role") == "user"]
    pairs, used = [], set()
    for i, (n1, a) in enumerate(yours):
        if n1 in used:
            continue
        for n2, b in yours[i + 1:]:
            ta, tb = _ts(a), _ts(b)
            if not ta or not tb or (tb - ta).total_seconds() > 90:
                break
            if n2 in used:
                continue
            x, y = _norm(a.get("text")), _norm(b.get("text"))
            if x and y and (x == y or difflib.SequenceMatcher(None, x, y).ratio() >= 0.8
                            or (len(x) > 12 and (x in y or y in x))):
                pairs.append(((n1, a), (n2, b)))
                used.update((n1, n2))
                break
    if pairs:
        out.append(f"  {len(pairs)} thing(s) you said appear twice, close together (two copies heard you):")
        for (n1, a), (n2, b) in pairs[:40]:
            out.append(f"    {a['ts'][11:19]} (line {n1}) and {b['ts'][11:19]} (line {n2}): \"{(a.get('text') or '')[:70]}\"")
        if len(pairs) > 40:
            out.append(f"    ...and {len(pairs) - 40} more")
        first = min(_ts(a) for (_, a), _ in pairs if _ts(a))
        last = max(_ts(b) for _, (_, b) in pairs if _ts(b))
        out.append(f"  The doubled stretch runs from about {first:%H:%M} to {last:%H:%M}. Everything outside it is "
                   "one conversation, as usual.")
    else:
        out.append("  Nothing you said appears twice close together.")
    snap = BACKUP_DIR / f"zarc_{day}.zip"
    if snap.exists():
        out.append(f"  That day's backup (made when Z-Arc first started that day): {snap}")
    out.append("  Nothing was changed: this only reads.")
    return "\n".join(out)
