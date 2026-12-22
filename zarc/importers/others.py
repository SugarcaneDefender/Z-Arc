"""Bringing a companion over from other apps: their chats, and their character.

What's read (everything word for word; nothing is rewritten, no timestamp is invented):

  SillyTavern chats (.jsonl)   The first line is the chat's header (user_name, character_name); every line
                               after it is a message: name, is_user, send_date, mes. Many other apps export
                               to this format too (JanitorAI, ChatGPT exporters, Agnai...), so it's the widest
                               door in.
  Character cards (.png .json) Recognised (V1, V2 "chara_card_v2", V3 "chara_card_v3"; in a PNG, a base64 JSON
                               in a "chara" or "ccv3" text chunk) but not brought over: Z-Arc's own system
                               prompt is where a companion's personality goes. card_section() is kept for
                               anyone who wants to add them back.
  Character.AI, official       The data export (Settings -> Manage Account & Data -> Export Data): message.json
                               is every message of every chat in one list (chat_id, candidate_id, raw_content,
                               create_time), with nothing saying who wrote it or which character a chat was
                               with. So each chat is sorted by time and read as alternating turns, starting
                               with the character's greeting (Character.AI chats always open with one); you
                               choose which chats to bring, and can flip the order if a chat starts with you.
                               character.json (the characters you made: name, description, greeting,
                               definition) is read like a card, and its greetings name the chats they open.
  Character.AI, exporters      Browser exporters and API dumps that keep "turns" (author.is_human, author.name,
                               candidates, primary_candidate_id) say who spoke, so nothing needs guessing.
  Kindroid                     The data export is one .jsonl of the whole account (characters, settings,
                               chats, memories); its message records are picked out by their fields (Kindroid's
                               API names them sender, sender_type, display_name, timestamp, message).
  Anything else that looks like a chat: any .json / .jsonl whose records have a text field (message, mes,
                               content, text, raw_content) and a speaker (is_user, role, sender, author, name...).
                               When it says who spoke by name only, you pick which name is your companion.

Messages become turns in her history (data/log/imported, one file per conversation, in the order imported),
like Z-Waif's: yours as you (or the other person's name, in a group chat), hers as her. Re-importing is safe:
each message is fingerprinted, and anything seen before is skipped.
"""

import base64
import json
import re
import struct
import zlib
from datetime import datetime, timezone
from pathlib import Path

from .zwaif import INDEX_PATH, fingerprint, load_index   # one index of everything imported, whatever from
from ..jsonio import append_jsonl_many, write_json
from ..paths import IMPORT_DIR

TEXT_KEYS = ("raw_content", "mes", "message", "content", "text", "body")
TIME_KEYS = ("send_date", "create_time", "created_at", "timestamp", "time", "date", "created", "sent_at")
CONV_KEYS = ("chat_id", "conversation_id", "chatId", "conversationId", "thread_id", "ai_id", "kin_id", "aiId",
             "room_id", "character_id", "chat")
NAME_KEYS = ("display_name", "name", "sender", "from", "author", "speaker", "character_name")
USER_WORDS = {"user", "human", "me", "you", "player", "self"}
BOT_WORDS = {"assistant", "ai", "bot", "model", "character", "char", "kin", "kindroid", "companion", "replika", "npc"}
SKIP_ROLES = {"system", "tool", "function", "narrator"}


# ------------------------------------------------------------ small readers

def load_any(path: Path):
    """JSON, or JSON Lines (one object per line). (None, why) if it's neither."""
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        return None, "unreadable text encoding"
    try:
        return json.loads(text), ""
    except ValueError:
        pass
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except ValueError:
            return None, "not JSON or JSON Lines"
    return (rows, "") if rows else (None, "empty")


def parse_ts(v):
    """A timestamp in any of the usual shapes, as local time (Z-Arc's log is in local time). None if unsure."""
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        if isinstance(v, (int, float)) or (isinstance(v, str) and re.fullmatch(r"\d{9,13}(\.\d+)?", v.strip())):
            n = float(v)
            n = n / 1000 if n > 1e11 else n                 # milliseconds
            return datetime.fromtimestamp(n).replace(microsecond=0).isoformat()
        s = str(v).strip()
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00").replace(" UTC", "+00:00"))
        except ValueError:
            d = None
            for fmt in ("%B %d, %Y %I:%M%p", "%B %d, %Y %I:%M %p", "%B %d, %Y %I:%M:%S %p", "%Y-%m-%d %H:%M:%S",
                        "%d/%m/%Y %H:%M", "%m/%d/%Y %I:%M %p"):
                try:
                    d = datetime.strptime(s, fmt)
                    break
                except ValueError:
                    continue
            if d is None:
                return None
        if d.tzinfo is not None:
            d = d.astimezone().replace(tzinfo=None)
        return d.replace(microsecond=0).isoformat()
    except (ValueError, OverflowError, OSError):
        return None


def text_of(v) -> str:
    if isinstance(v, str):
        return v
    if isinstance(v, list):                      # e.g. content parts
        return "\n".join(x if isinstance(x, str) else str((x or {}).get("text", "")) for x in v
                         if isinstance(x, (str, dict))).strip()
    if isinstance(v, dict):
        return text_of(v.get("text") or v.get("parts") or v.get("content") or "")
    return ""


def macros(text: str, companion: str, user: str) -> str:
    """{{char}} / {{user}} (and the older <BOT> / <USER>) as the real names."""
    for a in ("{{char}}", "{{Char}}", "{{CHAR}}", "<BOT>", "<bot>", "{char}"):
        text = text.replace(a, companion)
    for a in ("{{user}}", "{{User}}", "{{USER}}", "<USER>", "<user>", "{user}"):
        text = text.replace(a, user)
    return text


# ------------------------------------------------------------ character cards

def png_text_chunks(data: bytes) -> dict:
    out = {}
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return out
    pos = 8
    while pos + 8 <= len(data):
        n = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        body = data[pos + 8:pos + 8 + n]
        pos += 12 + n
        try:
            if kind == b"tEXt":
                k, _, v = body.partition(b"\x00")
                out[k.decode("latin-1")] = v.decode("latin-1")
            elif kind == b"zTXt":
                k, _, rest = body.partition(b"\x00")
                out[k.decode("latin-1")] = zlib.decompress(rest[1:]).decode("latin-1")
            elif kind == b"iTXt":
                k, _, rest = body.partition(b"\x00")
                comp, rest = rest[0], rest[2:]
                _lang, _, rest = rest.partition(b"\x00")
                _tk, _, txt = rest.partition(b"\x00")
                out[k.decode("latin-1")] = (zlib.decompress(txt) if comp else txt).decode("utf-8")
        except (ValueError, zlib.error, UnicodeDecodeError):
            continue
        if kind == b"IEND":
            break
    return out


def card_from(obj) -> dict | None:
    """A character card (V1 flat, V2/V3 with "data") as {name, description, personality, scenario, greeting,
    examples, system_prompt, lore}. None if it isn't one."""
    if not isinstance(obj, dict):
        return None
    d = obj.get("data") if isinstance(obj.get("data"), dict) and str(obj.get("spec", "")).startswith("chara_card") else obj
    if not isinstance(d, dict) or not d.get("name") or not any(d.get(k) for k in ("description", "personality", "first_mes",
                                                                                     "definition", "greeting")):
        return None
    lore = []
    book = d.get("character_book") or {}
    for e in (book.get("entries") or []) if isinstance(book, dict) else []:
        if isinstance(e, dict) and e.get("content") and e.get("enabled", True) is not False:
            keys = [k for k in (e.get("keys") or e.get("key") or []) if isinstance(k, str) and k.strip()]
            if keys:
                lore.append({"name": str(e.get("name") or e.get("comment") or keys[0])[:60], "keys": keys[:12],
                             "text": str(e["content"])})
    return {"name": str(d.get("name", "")).strip(), "description": str(d.get("description") or ""),
            "personality": str(d.get("personality") or ""), "scenario": str(d.get("scenario") or ""),
            "greeting": str(d.get("first_mes") or d.get("greeting") or ""),
            "examples": str(d.get("mes_example") or d.get("definition") or ""),
            "system_prompt": str(d.get("system_prompt") or ""), "title": str(d.get("title") or ""), "lore": lore}


def card_section(card: dict, companion: str, user: str) -> str:
    """A card as a section for the end of her system prompt (left in its own words: cards are often written
    about the character, "She is...", so the note says to turn it into "You are..." in time)."""
    parts = []
    for label, key in (("Description", "description"), ("Personality", "personality"), ("Scenario", "scenario"),
                       ("Their own instructions", "system_prompt")):
        if card.get(key, "").strip():
            parts.append(f"{label}: {card[key].strip()}")
    ex = re.sub(r"^\s*<START>\s*$\n?", "", card.get("examples", ""), flags=re.M | re.I).strip()   # (SillyTavern's separators)
    if ex:
        parts.append("Examples of how you talk:\n" + ex)
    if not parts:
        return ""
    body = macros("\n\n".join(parts), companion, user)
    return (f"\n\n<!-- Brought over from the character card \"{card['name']}\". Cards are often written ABOUT the "
            f"character (\"She is...\"); rewriting this to \"You are...\" in time makes her steadier. -->\n"
            f"## From your old character\n{body}\n")


# ------------------------------------------------------------ chats

def conv(source: str, key: str, title: str, messages: list, **extra) -> dict:
    names = {}
    for m in messages:
        if m.get("speaker"):
            names[m["speaker"]] = names.get(m["speaker"], 0) + 1
    known = all(m.get("user") is not None for m in messages)
    return {"source": source, "key": key, "title": title, "messages": messages, "speakers": names,
            "who": "known" if known else ("names" if len(names) >= 2 else "alternate"), **extra}


def from_sillytavern(rows: list, name: str) -> list:
    head = rows[0] if isinstance(rows[0], dict) and "user_name" in rows[0] and "mes" not in rows[0] else {}
    msgs = []
    for r in rows[1:] if head else rows:
        if not isinstance(r, dict) or r.get("is_system") or "mes" not in r:
            continue
        t = text_of(r.get("mes")).strip()
        if t:
            msgs.append({"user": bool(r.get("is_user")), "speaker": str(r.get("name") or ""), "text": t,
                         "ts": parse_ts(r.get("send_date"))})
    title = head.get("character_name") or next((m["speaker"] for m in msgs if not m["user"]), "") or name
    return [conv("sillytavern", name, f"{title} (SillyTavern)", msgs)] if msgs else []


def from_cai_official(rows: list, name: str, greetings: dict) -> list:
    """Character.AI's message.json: grouped by chat, sorted by time, read as alternating turns."""
    chats = {}
    for r in rows:
        if isinstance(r, dict) and r.get("chat_id") and isinstance(r.get("raw_content"), str):
            chats.setdefault(str(r["chat_id"]), []).append(r)
    out = []
    for cid, items in chats.items():
        items.sort(key=lambda r: str(r.get("create_time") or ""))
        msgs = [{"user": None, "speaker": "", "text": r["raw_content"].strip(), "ts": parse_ts(r.get("create_time"))}
                for r in items if r["raw_content"].strip()]
        if not msgs:
            continue
        who = greetings.get(msgs[0]["text"].strip())
        first_day = (msgs[0]["ts"] or "")[:10]
        title = (who or "Character.AI chat") + (f", from {first_day}" if first_day else "") + f" ({len(msgs)} messages)"
        out.append(conv("characterai", f"{name}#{cid}", title, msgs, character=who or ""))
    out.sort(key=lambda c: c["messages"][0]["ts"] or "")
    return out


def from_cai_turns(obj, name: str) -> list:
    """Character.AI exporters / API dumps: {"turns": [{author: {is_human, name}, candidates, primary_candidate_id,
    create_time}]} (one chat, or a list of them)."""
    chats = obj if isinstance(obj, list) else [obj]
    out = []
    for i, ch in enumerate(chats):
        if not isinstance(ch, dict) or not isinstance(ch.get("turns"), list):
            continue
        msgs = []
        for t in ch["turns"]:
            a = t.get("author") or {}
            cands = t.get("candidates") or []
            pick = next((c for c in cands if c.get("candidate_id") == t.get("primary_candidate_id")), cands[-1] if cands else {})
            text = text_of(pick.get("raw_content") or pick.get("text") or "").strip()
            if text:
                msgs.append({"user": bool(a.get("is_human")), "speaker": str(a.get("name") or ""), "text": text,
                             "ts": parse_ts(t.get("create_time") or pick.get("create_time"))})
        msgs.sort(key=lambda m: m["ts"] or "")
        if msgs:
            who = next((m["speaker"] for m in msgs if not m["user"] and m["speaker"]), "Character.AI")
            out.append(conv("characterai", f"{name}#{ch.get('chat_id') or i}", f"{who} (Character.AI)", msgs))
    return out


def as_message(r: dict):
    """Any record that looks like a chat message: {user: True/False/None, speaker, text, ts}. None if it isn't."""
    if not isinstance(r, dict):
        return None
    tk = next((k for k in TEXT_KEYS if isinstance(r.get(k), (str, list)) and text_of(r.get(k)).strip()), None)
    if tk is None:
        return None
    user, speaker = None, ""
    if isinstance(r.get("is_user"), bool):
        user = r["is_user"]
    elif isinstance(r.get("is_human"), bool):
        user = r["is_human"]
    author = r.get("author")
    if isinstance(author, dict):
        if isinstance(author.get("is_human"), bool):
            user = author["is_human"]
        speaker = str(author.get("name") or author.get("role") or "")
        role = str(author.get("role") or "").lower()
        if user is None and role:
            user = True if role in USER_WORDS else False if role in BOT_WORDS else None
    for k in ("role", "sender_type", "type", "from_type", "senderType"):
        v = str(r.get(k) or "").lower()
        if v in SKIP_ROLES:
            return None
        if user is None and v:
            user = True if v in USER_WORDS else False if v in BOT_WORDS else None
    if not speaker:
        speaker = next((str(r[k]) for k in NAME_KEYS if isinstance(r.get(k), str) and r.get(k).strip()), "")
    if user is None and speaker.lower() in USER_WORDS:
        user = True
    ts = next((parse_ts(r.get(k)) for k in TIME_KEYS if r.get(k) not in (None, "")), None)
    return {"user": user, "speaker": speaker, "text": text_of(r[tk]).strip(), "ts": ts}


def message_lists(obj, path=""):
    """Every list of message-like records in a JSON tree, with the key path that led to it (a title)."""
    if isinstance(obj, list):
        dicts = [x for x in obj if isinstance(x, dict)]
        if dicts and sum(1 for x in dicts if as_message(x)) >= max(1, len(dicts) // 2):
            yield path, dicts
            return
        for i, x in enumerate(obj):
            if isinstance(x, (dict, list)):
                title = (x.get("name") or x.get("title") or x.get("character_name")) if isinstance(x, dict) else None
                yield from message_lists(x, str(title) if title else f"{path}[{i}]")
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                yield from message_lists(v, path or str(obj.get("name") or obj.get("title") or k))


def from_generic(obj, name: str, source: str = "other") -> list:
    out = []
    for i, (where, recs) in enumerate(message_lists(obj)):
        groups = {}
        for r in recs:
            m = as_message(r)
            if not m:
                continue
            key = next((str(r[k]) for k in CONV_KEYS if r.get(k) not in (None, "") and not isinstance(r.get(k), (dict, list))), "")
            groups.setdefault(key, []).append(m)
        for key, msgs in groups.items():
            if any(m["ts"] for m in msgs):
                msgs.sort(key=lambda m: m["ts"] or "")
            first_day = next((m["ts"][:10] for m in msgs if m["ts"]), "")
            bot = next((m["speaker"] for m in msgs if m["user"] is False and m["speaker"]), "")
            if not bot:
                names = sorted({m["speaker"] for m in msgs if m["speaker"]})
                bot = " & ".join(names[:3]) if names else ""
            title = (bot or where or name) + (f", from {first_day}" if first_day else "") + f" ({len(msgs)} messages)"
            out.append(conv(source, f"{name}#{i}#{key}", title, msgs))
    return out


# ------------------------------------------------------------ one file

def read(path: Path, greetings: dict | None = None) -> dict:
    """What's in a file: {"kind", "conversations": [...], "cards": [...], "problem"}."""
    path = Path(path)
    name = path.name
    if path.suffix.lower() == ".png":
        chunks = png_text_chunks(path.read_bytes())
        for key in ("ccv3", "chara"):
            if key in chunks:
                try:
                    card = card_from(json.loads(base64.b64decode(chunks[key]).decode("utf-8")))
                except (ValueError, UnicodeDecodeError):
                    card = None
                if card:
                    return {"kind": "card", "conversations": [], "cards": [card], "problem": ""}
        return {"kind": "unknown", "conversations": [], "cards": [], "problem": f"{name}: a picture with no character card in it"}
    obj, why = load_any(path)
    if obj is None:
        return {"kind": "unknown", "conversations": [], "cards": [], "problem": f"{name}: {why}"}
    rows = obj if isinstance(obj, list) else []
    dict_rows = [r for r in rows[:50] if isinstance(r, dict)]
    # 1. SillyTavern chat (header line, then messages with "mes")
    if dict_rows and any("mes" in r for r in dict_rows):
        return {"kind": "sillytavern", "conversations": from_sillytavern(rows, name), "cards": [], "problem": ""}
    # 2. Character.AI's own export: message.json
    if dict_rows and all("chat_id" in r and "raw_content" in r for r in dict_rows[:10]):
        return {"kind": "characterai", "conversations": from_cai_official(rows, name, greetings or {}),
                "cards": [], "problem": ""}
    # 3. Character.AI exporters / API dumps, with turns that say who spoke
    if (isinstance(obj, dict) and isinstance(obj.get("turns"), list)) or any(isinstance(r.get("turns"), list) for r in dict_rows):
        return {"kind": "characterai", "conversations": from_cai_turns(obj, name), "cards": [], "problem": ""}
    # 4. A character card, or a list of characters (Character.AI's character.json)
    holders = [obj] if isinstance(obj, dict) else rows
    if isinstance(obj, dict) and not card_from(obj):
        holders = next((v for v in obj.values() if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)), [obj])
    cards = [c for c in (card_from(x) for x in holders) if c]
    if cards:
        return {"kind": "card" if len(cards) == 1 and isinstance(obj, dict) else "characters",
                "conversations": [], "cards": cards, "problem": ""}
    # 5. Anything else that holds chat messages (Kindroid, Replika exporters, other apps)
    convs = from_generic(obj, name, "kindroid" if "kindroid" in name.lower() else "other")
    if convs:
        return {"kind": "chat", "conversations": convs, "cards": [], "problem": ""}
    return {"kind": "unknown", "conversations": [], "cards": [], "problem": f"{name}: no chat or character found in it"}


# ------------------------------------------------------------ into her history

def import_conversation(c: dict, cfg: dict, companion_speaker: str = "", first: str = "companion") -> dict:
    """Writes one conversation into her history. companion_speaker: which name is her (when names are all
    there is); first: who spoke first, for chats that only alternate ("companion" or "user")."""
    index = load_index()
    seen = set(index["seen"])
    user_name, companion = cfg["user_name"], cfg["companion_name"]
    events, added, dupes = [], 0, 0
    for i, m in enumerate(c["messages"]):
        if c["who"] == "known":
            mine = not m["user"]
        elif c["who"] == "names":
            mine = m["speaker"] == companion_speaker
        else:
            mine = (i % 2 == 0) == (first == "companion")
        fp = fingerprint("import", c["source"], c["key"], str(i), m["text"])
        if fp in seen:
            dupes += 1
            continue
        seen.add(fp)
        other = c["who"] == "names" and not mine and m["speaker"] and len(c["speakers"]) > 2
        events.append({"type": "turn", "ts": m["ts"], "source": c["source"], "source_file": c["key"].split("#")[0],
                       "id": f"im_{fp}_{'c' if mine else 'u'}", "role": "companion" if mine else "user",
                       "speaker": companion if mine else (m["speaker"] if other else user_name),
                       "channel": "text", "text": macros(m["text"], companion, user_name),
                       "imported_speaker": m["speaker"] or None})
        added += 1
    if events:
        seq = len(index["files"]) + 1
        stem = re.sub(r"[^A-Za-z0-9_-]+", "_", c["title"])[:48].strip("_") or c["source"]
        out = IMPORT_DIR / f"{seq:04d}_{c['source']}_{stem}.jsonl"
        append_jsonl_many(out, events)
        index["files"].append({"file": out.name, "source": c["key"], "imported": datetime.now().isoformat(timespec="seconds")})
    index["seen"] = sorted(seen)
    write_json(INDEX_PATH, index)
    return {"file": c["title"], "added": added, "duplicates": dupes}
