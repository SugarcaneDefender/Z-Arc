"""The companion: builds each turn, talks to the model, remembers, and rebakes.

One lock guards the model: a reply, a rebake and the startup warm-up never overlap.
Background work (warm-up, rebake) runs in a thread; a new message simply waits for it.
"""

import re
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from ..llm import gemma
from ..llm.client import Completion, LlamaClient
from ..memory.episodes import Episodes
from ..memory.lorebook import Lorebook
from ..memory.search import Recall
from ..jsonio import read_json, write_json
from ..paths import LOREBOOK_PATH, PERSONA_PATH, RUN_DIR, STATE_DIR
from ..store.eventlog import EventLog, pair_up, parse_ts
from ..voice.speech import tags_in
from . import framing, roam
from .cues import Cues
from .epoch import Epoch, text_hash

REST_PATH = STATE_DIR / "rest.json"      # she's resting: kept across restarts until she's woken


@dataclass
class TurnResult:
    reply: str
    thought: str | None
    notes: list = field(default_factory=list)
    recalled: list = field(default_factory=list)
    completion: Completion | None = None
    # True when she was expected to reason but just answered, so what streamed out in the
    # thinking colour was really her reply. The UI says so rather than printing it twice.
    restarted: bool = False   # her opening words turned out to be reasoning, not speech
    # True when what was kept in her context differs from what she was sent (a memory taken
    # back out, or reasoning left out), so the cache should be re-read before the next turn.
    stale_cache: bool = False
    audio_left_out: bool = False   # a spoken turn too long for what was left of her context: words only
    called: list = field(default_factory=list)   # what she looked up herself mid-reply ([recall ...])
    looks: list = field(default_factory=list)    # her [look]s through the camera this reply
    saw: bool = False                            # the message came with a camera picture (auto mode)
    cut_short: str = ""                          # the server stopped her partway (what she'd said is kept)
    guarded: str = ""                            # the message guard asked her again (what it caught)
    calls: list = field(default_factory=list)    # each request to the server for this reply (Info tab)

@dataclass
class VoiceTurn:
    """A spoken turn in progress: started when you start talking, sent when you stop."""
    now: datetime
    thinking: bool
    pre: list
    commit: object
    epoch_id: str
    clips: list = field(default_factory=list)   # WAV bytes, in order; memory only, never saved
    gathered: int = 0                            # how many clips are already in the cache
    picture: object = None                       # auto mode: the camera's picture from when you started talking


# How a camera picture reaches her: in her awareness (auto), or as the answer to her [look].
CAMERA_LINE = "(Through your camera, right now: " + gemma.MEDIA + ")"
LOOK_KEPT = "(You looked through your camera here. The picture itself isn't kept.)"
LOOK_KEPT_BLOCK = f'<|tool_response>response:look{{value:<|"|>{LOOK_KEPT}<|"|>}}<tool_response|>'

LAST_SENT_JSON = RUN_DIR / "last_sent.json"
LAST_SENT_TXT = RUN_DIR / "last_sent.txt"


class AsteriskFilter:
    """Takes asterisks out of her reply as it streams in.
      "off"    nothing changes
      "strip"  only the * characters go: "*smiles* hi" -> "smiles hi" (so it's all spoken)
      "drop"   whatever is between them goes too: "*smiles* hi" -> "hi" (a [tag] inside stays, since her
               cues work in narration too: "*smiles [happy]* hi" -> "[happy] hi")
    keep: the first `keep` asterisk pairs in a reply pass through untouched (/asterisks 4); only the
    ones after that are filtered. 0 = filter them all.
    Works across pieces (an asterisk span can arrive split over several)."""

    def __init__(self, mode: str, keep: int = 0):
        self.mode = (mode or "off").lower()
        self.keep = max(0, int(keep or 0))
        self.opened = 0             # asterisk pairs opened so far in this reply
        self.kept = False           # the span we're inside is one of the kept ones
        self.inside = False
        self.changed = False
        self.skip_space = False     # "drop": the space after a dropped span goes too
        self.tag = None             # "drop": a [tag] being read inside a dropped span (it's kept)
        self.tag_kept = False       # this dropped span kept a tag (so the space after it stays)
        self.last = " "             # the last character let through

    def feed(self, piece: str) -> str:
        if self.mode not in ("strip", "drop"):
            return piece
        out = []
        for ch in piece:
            if ch == "*":
                if not self.inside:
                    self.opened += 1
                    self.kept = self.opened <= self.keep
                self.inside = not self.inside
                if self.kept:
                    out.append(ch)                    # one of her first `keep` pairs: left as she wrote it
                    self.last = ch
                    continue
                self.changed = True
                if self.mode == "drop" and not self.inside:
                    self.skip_space = not self.tag_kept
                self.tag, self.tag_kept = None, False
                continue
            if self.inside and self.kept:
                out.append(ch)
                continue
            if self.mode == "drop":
                if self.inside:
                    if self.tag is not None:
                        self.tag += ch
                        if ch == "]":
                            if self.last not in " \n":
                                out.append(" ")
                            out.append(self.tag)
                            self.last, self.tag, self.tag_kept = "]", None, True
                        elif ch == "[" or len(self.tag) > 82:
                            self.tag = "[" if ch == "[" else None
                    elif ch == "[":
                        self.tag = "["
                    continue
                if self.skip_space:
                    if ch == " ":
                        continue
                    self.skip_space = False
            out.append(ch)
            self.last = ch
        return "".join(out)


class Companion:
    def __init__(self, cfg: dict, client: LlamaClient, n_ctx: int):
        self.cfg = cfg
        self.client = client
        self.n_ctx = n_ctx
        self.name = cfg["companion_name"]
        self.user = cfg["user_name"]
        self.log = EventLog()
        self.episodes = Episodes()
        self.lore = Lorebook(LOREBOOK_PATH)
        self.recall = Recall()
        self.fmt = gemma.Format.learn(client, cfg["conversation"].get("thinking_prefill"))
        self.lock = threading.Lock()
        self.status = ""            # what background work is happening, for the UI
        self.last_turn_at = None
        self.epoch: Epoch | None = None
        self.last_result: TurnResult | None = None
        self.think_harder = False      # set per turn by reply(); see conversation.think_harder_note
        self.background_error = None
        self.last_sent: dict | None = None   # the full last request and what came back; see /sent
        self.recent_replies: deque = deque(maxlen=10)   # her replies since the last fresh start (loop guard)
        self.heat_left = 0                 # replies still to come at the heat tier (the loop guard's "heat up")
        self.roam_now: dict | None = None  # this reply's roaming tier
        self.interrupt = threading.Event()   # the interrupt key: stops her mid-reply (cleared each turn)
        self.cues = Cues(cfg)
        from ..voice.soundboard import Soundboard
        self.soundboard = Soundboard(cfg)
        from ..sight.camera import Camera
        self.camera = Camera(cfg)
        self.on_look = None               # the chat's callback when she looks through her camera
        self.shown_picture = None         # a picture you chose to show her (interface: "Show her", or the + in the chat box), for your next message
        self.shown_from = "camera"        # where it came from: "camera", or "attached" (clipboard or a file)
        self.started_picture = None       # auto mode: the picture being taken as you started typing in her interface
        self.on_event = None              # her interface (ui/face.py): turns beginning, her words, turns done
        # Her interface's Info tab: the last few turns in full, including the audio and pictures sent with
        # them. Kept in memory only (never written to disk) and dropped as newer turns arrive.
        self.inspect: deque = deque(maxlen=max(1, int((cfg.get("display") or {}).get("info_keep_turns", 5))))
        self.inspect_n = 0
        self.turn_memories: list = []     # memories that came to mind on their own this turn
        self.prev_memories: list = []     # the most recent ones before that ([recall: last])
        self.exchange_order: list = []    # exchange ids, oldest first (for deep recalls)
        self.turn_called: list = []       # what she's looked up so far in this reply
        self.turns_since_lookup = 99      # for memory.lookup_cooldown_turns
        self.looked_up: set = set()       # memories she's looked up this epoch (not repeated in full)
        self.on_recall = None             # the chat's callback when she looks something up
        self.resting = read_json(REST_PATH) or None   # {"since", "reason", "said"} while she rests

    # ------------------------------------------------------------ setup

    def speaker(self) -> str | None:
        """Who's talking at the mic and keyboard (Settings -> Who's talking): you (your name), someone
        else by name, or None for no names ("You hear: ..."). Discord messages carry their own."""
        cc = self.cfg.get("conversation", {})
        mode = str(cc.get("speaker", "me"))
        if mode == "none":
            return None
        if mode == "other":
            return str(cc.get("speaker_name") or "").strip() or None
        return self.user

    def persona(self) -> str:
        path = PERSONA_PATH
        if not path.exists():
            raise RuntimeError(f"Missing {path}. Write her persona there.")
        text = path.read_text(encoding="utf-8")
        text = re.sub(r"<!--.*?-->", "", text, flags=re.S)       # notes for the author, not for her
        text = re.sub(r"\n{3,}", "\n\n", text)
        from ..pronouns import LABELS, form
        return text.replace("{user}", self.user).replace("{companion}", self.name) \
            .replace("{pronouns}", LABELS[form(self.cfg)]).strip()

    def persona_hash(self) -> str:
        """Changes when persona.md changes. (Cue changes join her system prompt at the next tidy-up
        or /reload instead, so editing a cue folder never drops the conversation.)"""
        return text_hash(self.persona())

    def build_system(self) -> str:
        system = self.persona()
        cue_note = self.cues.system_note(self.user)
        if cue_note:
            system += "\n\n" + cue_note
        sound_note = self.soundboard.system_note()
        if sound_note:
            system += "\n\n" + sound_note
        cam_note = self.camera.system_note(self.user)
        if cam_note:
            system += "\n\n" + cam_note
        try:
            from .motions import Motions
            motion_note = Motions().system_note()
        except Exception:
            motion_note = ""
        if motion_note:
            system += "\n\n" + motion_note
        eps = self.prompt_episodes()
        if eps:
            blocks = [(f"({framing.date_label(e['ts'])}) " if e.get("ts") else "") + e["text"] for e in eps]
            system += ("\n\n## Your memories\nMemories you wrote yourself, oldest first:\n\n"
                       + "\n\n".join(blocks))
        return system

    def rebuild_recall(self) -> None:
        self.recall = Recall()
        self.exchange_order = []
        turns = self.log.turns()
        for u, c in pair_up(turns):
            anchor = c or u
            self.exchange_order.append(anchor["id"])
            ut, ct = gemma.strip_markers((u or {}).get("text", "")), gemma.strip_markers((c or {}).get("text", ""))
            self.recall.add(anchor["id"], "exchange", ut + "\n" + ct,
                            anchor.get("ts"), [x["id"] for x in (u, c) if x], user_text=ut, companion_text=ct)
        for e in self.episodes.all():
            text = gemma.strip_markers(e["text"])
            if text:                                 # a memory of nothing but markers is never recalled
                self.recall.add(e["id"], "episode", text, e["ts"], [])
        dated = [t for t in turns if t.get("ts")]
        if dated:
            self.last_turn_at = parse_ts(dated[-1]["ts"])

    def ban_markers(self) -> None:
        """Thinking mode is off for good, so she never needs to open or close a thought channel. On the 12B
        she sometimes did anyway, and a run of bare markers ended up spoken and in a memory. Banning the two
        tokens at the server stops it at the source (conversation.ban_thought_markers, default on)."""
        if str(self.cfg["conversation"].get("ban_thought_markers", "on")) == "off":
            self.client.banned = []
            return
        ids = []
        for m in ("<|channel>", "<channel|>"):
            try:
                toks = self.client.tokenize(m, add_special=False)
                if len(toks) == 1:
                    t = toks[0]
                    ids.append(int(t["id"] if isinstance(t, dict) else t))
            except Exception:
                pass
        self.client.banned = ids

    def prompt_episodes(self) -> list:
        """The newest memories that go in her system prompt, cleaned of thought markers. A memory that was
        nothing but markers is skipped (it stays in her history as written; it just isn't re-read)."""
        n = int(self.cfg["memory"]["summary_episodes"])
        if n <= 0:
            return []
        out = []
        for e in reversed(self.episodes.all()):
            text = gemma.strip_markers(e.get("text", ""))
            if text:
                out.append(dict(e, text=text))
                if len(out) == n:
                    break
        return list(reversed(out))

    def epoch_poisoned(self, ep) -> bool:
        """True when markers got into her context beyond the one empty thought each 12B turn opens with."""
        if gemma.has_markers(ep.data.get("system", "")):
            return True
        turns = "".join(ep.data.get("turns", []))
        return turns.count("<|channel>") > turns.count("<|turn>model") or turns.count("<channel|>") > turns.count("<|turn>model")

    def start(self) -> str:
        """Loads memories and the epoch. Returns a one-line description of what happened."""
        self.ban_markers()
        self.rebuild_recall()
        persona_hash = self.persona_hash()
        saved = Epoch.load()
        self.log.append({"type": "session_start", "companion": self.name})
        # An epoch from before her cues existed (persona alone hashed) carries on too: the cue section
        # joins her system prompt at the next tidy-up (or /reload), rather than dropping the conversation.
        poisoned = bool(saved) and self.epoch_poisoned(saved)
        if poisoned:
            self.log.append({"type": "epoch_cleared", "why": "thought markers in her context", "epoch": saved.id})
        if (saved and not poisoned and saved.persona_hash in (persona_hash, text_hash(self.persona()))
                and saved.new_exchanges > 0):
            self.epoch = saved
            return f"Resumed where you left off ({saved.new_exchanges} exchanges since her last memory)."
        # An epoch with no conversation in it yet is simply rebuilt (picks up imports and new memories).
        pending = saved.pending_thought if saved else None
        self.epoch = self.fresh_epoch()
        self.epoch.set(pending_thought=pending)
        self.epoch.save()
        why = ("first start" if not saved else "cleared thought markers out of her context" if poisoned
               else "persona changed" if saved.persona_hash != persona_hash else "ready")
        return f"Fresh epoch ({why}), carrying {self.epoch.carried_exchanges} recent exchanges word for word."

    def refresh_if_untouched(self) -> bool:
        """After an import: rebuild the epoch if nothing has been said in it yet. Call with the lock held."""
        if self.epoch and self.epoch.new_exchanges == 0:
            pending = self.epoch.pending_thought
            self.epoch = self.fresh_epoch()
            self.epoch.set(pending_thought=pending)
            self.epoch.save()
            return True
        return False

    def fresh_epoch(self, carry: int | None = None) -> Epoch:
        self.cues.reload()          # cue folders added or edited since are picked up at each fresh start
        self.soundboard.scan()
        self.looked_up = set()
        ep = Epoch.new(self.build_system(), self.persona_hash())
        n = self.cfg["epoch"]["carry_exchanges"] if carry is None else carry
        carried = pair_up(self.log.turns())[-n:] if n > 0 else []
        # Long exchanges (two minutes of speech is a lot of words) are dropped oldest first until
        # what's carried fits its share of the working limit.
        budget = self.context_cap() * float(self.cfg["epoch"].get("carry_max_share", 0.25))
        if budget:
            def size(pair):     # ~3.5 characters per token for English
                return sum(len((x or {}).get("text", "")) for x in pair) / 3.5 + 20
            while carried and sum(size(p) for p in carried) > budget:
                carried = carried[1:]
        for u, c in carried:
            if u:
                who = None if u.get("unnamed") else (u.get("speaker") or self.user)
                ep.add_turns(gemma.user_turn(framing.speech(who, gemma.strip_markers(u.get("text", "")),
                                                            u.get("channel", "text"))))
            if c:
                ep.add_turns(self.fmt.completed(False, gemma.strip_markers(c.get("text", ""))))
            ep.note_events(*(x["id"] for x in (u, c) if x))
        ep.set(carried_exchanges=len(carried),
               surfaced=[e["id"] for e in self.prompt_episodes()])
        return ep

    # ------------------------------------------------------------ background work

    def run_background(self, label: str, fn) -> threading.Thread:
        def wrapper():
            with self.lock:
                self.status = label
                try:
                    fn()
                except Exception as e:  # never kill the chat over background work
                    self.background_error = f"{label} failed: {e}"
                finally:
                    self.status = ""
        t = threading.Thread(target=wrapper, daemon=True)
        t.start()
        return t

    def warm_up(self) -> None:
        """Reads the current prompt into the cache so the first reply is fast."""
        res = self.client.gather(self.epoch.prefix())
        self.epoch.set(context_used=res.cache_n + res.prompt_n)

    # ------------------------------------------------------------ a turn

    def awareness_notes(self, now: datetime) -> tuple:
        """Her sense of the moment, decided before anything is said: the time, the gap since you
        last talked, careful mode, and a thought waiting from earlier. Returns (notes, commit):
        nothing is marked as used until commit() runs, so an utterance that turns out to be
        blank leaves no trace."""
        cc, ep = self.cfg["conversation"], self.epoch
        notes, updates = [], {}
        last_note = parse_ts(ep.last_time_note)
        if (last_note is None or now.date() != last_note.date()
                or now - last_note >= timedelta(minutes=cc["time_note_every_min"])):
            notes.append(framing.time_note(now))
            updates["last_time_note"] = now.isoformat(timespec="seconds")
        if self.last_turn_at and now - self.last_turn_at >= timedelta(minutes=cc["gap_note_after_min"]):
            notes.append(framing.gap_note(now - self.last_turn_at))
        if self.think_harder and cc.get("think_harder_note"):
            notes.append(cc["think_harder_note"])
        if ep.pending_thought:
            notes.append(framing.thought_note(ep.pending_thought))
            updates["pending_thought"] = None
        if ep.data.get("pending_notes"):
            notes.extend(ep.data["pending_notes"])      # e.g. that she's just been woken from a rest
            updates["pending_notes"] = []
        return notes, (lambda: ep.set(**updates))

    def topic_notes(self, text: str) -> tuple:
        """What the words bring to mind: lorebook entries and a memory.
        Returns (notes, recalled, memory_notes)."""
        mc, ep = self.cfg["memory"], self.epoch
        notes, recalled, memory_notes = [], [], []
        for entry in self.lore.match(text, mc["lore_max"], exclude=ep.lore):
            notes.append(framing.lore_note(entry))
            ep.data["lore"].append(entry["name"])
        exclude = set(ep.surfaced) | set(ep.event_ids)
        tiers = self.tiers()
        self.turn_memories = []
        found = [] if not mc.get("auto_recall", True) else self.recall.search(
            text, mc["recall_max"], tiers["faint"], exclude=exclude,
            boost={"episode": float(mc.get("episode_boost", 1.15))})
        for doc in found:
            if set(doc["event_ids"]) & set(ep.event_ids):
                continue
            doc["tier"] = "strong" if doc["score"] >= tiers["strong"] else (
                "medium" if doc["score"] >= tiers["medium"] else "faint")
            note = framing.memory_note(doc, self.user, doc["tier"], mc.get("excerpt_window_words", 12),
                                       mc.get("recall_hint", ""), mc.get("faint_note", ""))
            doc["given"] = note
            self.turn_memories.append(doc)
            notes.append(note)
            memory_notes.append(note)
            # Marked as surfaced either way, so the same memory doesn't keep coming back this epoch.
            ep.data["surfaced"].append(doc["id"])
            recalled.append(doc)
        return notes, recalled, memory_notes

    def tiers(self) -> dict:
        """How strongly a memory must match (its score; /mem shows it) to come to mind, and how much
        of it comes: below "faint", nothing; then a faint feeling, then the matching parts, then all of it."""
        t = {"faint": 9.0, "medium": 13.0, "strong": 18.0, **(self.cfg["memory"].get("tiers") or {})}
        return {k: float(v) for k, v in t.items()}

    def build_notes(self, text: str, now: datetime) -> tuple:
        """Every note for a typed message: (notes, recalled, memory_notes)."""
        pre, commit = self.awareness_notes(now)
        topic, recalled, memory_notes = self.topic_notes(text)
        commit()
        return pre + topic, recalled, memory_notes

    def kept(self, notes: list, memory_notes: list) -> list:
        """The notes that stay in her context. With "this_turn_only", memories are seen for this
        reply and then taken back out, so they don't pile up."""
        if self.cfg["memory"].get("recall_placement") == "this_turn_only" and memory_notes:
            return [n for n in notes if n not in memory_notes]
        return notes

    def addressed(self, text: str, source: str) -> bool:
        """The name gate, for every way of reaching her: is this said to her, or just overheard?
        source: "mic", "semi", "typed" (and later modules' own names; see attention.gate_on)."""
        ac = self.cfg.get("attention", {})
        if not ac.get("name_gate", True) or source not in (ac.get("gate_on") or []):
            return True
        return framing.name_in(text, ac.get("name_spellings") or [self.name])

    def called(self, text: str) -> bool:
        """Her name was said, whatever the name gate is set to (while she plays, that's what calls her)."""
        ac = self.cfg.get("attention", {})
        return framing.name_in(text, ac.get("name_spellings") or [self.name])

    def overheard_note(self) -> str:
        note = self.cfg.get("attention", {}).get("overheard_note", "")
        if note and self.soundboard.enabled() and self.soundboard.sounds:
            # Her words stay quiet when she's overhearing, but a sound still plays out loud.
            note = note.rstrip(")") + " Your soundboard still plays out loud, if something deserves a reaction.)"
        return note

    def reply(self, text: str, channel: str = "text", thinking: bool | None = None,
              on_thought=None, on_reply=None, on_restart=None) -> TurnResult:
        """channel "text" (typed to her) or "overheard" (typed, but the name gate says not to her)."""
        if thinking is None:
            thinking = bool(self.cfg["conversation"]["thinking"])
        self.think_harder = thinking
        with self.lock:
            now = datetime.now()
            notes, recalled, memory_notes = self.build_notes(text, now)
            aside = channel == "overheard"
            if aside and self.overheard_note():
                notes = notes + [self.overheard_note()]
            spoken = framing.speech(self.speaker(), text, channel)
            picture, pic_line, how = self.picture_for_turn()
            user_rendered = gemma.user_turn(self.turn_body(notes, spoken) + ("\n" + pic_line if picture else ""))
            user_kept = gemma.user_turn(self.turn_body(self.kept(notes, memory_notes), spoken)
                                        + (f"\n({self.speaker() + ' showed you' if self.speaker() else 'You were shown'} a picture.)" if picture and how == "shown" else ""))
            result = self._exchange(now, text, channel, thinking, notes, recalled, user_rendered, user_kept,
                                    [picture] if picture else [], {"camera": how} if picture else {},
                                    {"aside": True} if aside else {}, on_thought, on_reply, on_restart)
            result.saw = bool(picture)
            return result

    def reply_discord(self, msg: dict, thinking: bool | None = None, on_thought=None, on_reply=None,
                      on_restart=None) -> TurnResult:
        """A Discord message (zarc/social/discord_bot.py): who it's from and where, the messages before it in
        a server channel (with their pictures), and its own pictures. Afterwards only the message itself
        stays in her context, with who sent it; the earlier messages and the pictures were for this reply."""
        if thinking is None:
            thinking = bool(self.cfg["conversation"]["thinking"])
        self.think_harder = thinking
        with self.lock:
            now = datetime.now()
            author, text = msg["author"], (msg.get("text") or "").strip()
            notes, recalled, memory_notes = self.build_notes(text, now)
            media, lines = [], []
            budget_ok = not (self.n_ctx and self.epoch.context_used
                             + int(self.cfg.get("camera", {}).get("image_tokens", 300))
                             * (len(msg.get("images") or []) + sum(len(h["images"]) for h in msg.get("history") or []))
                             + 600 + self.cfg["conversation"]["max_reply_tokens"] > self.n_ctx)

            def with_pictures(line: str, images: list, skipped: list) -> str:
                if images and budget_ok:
                    media.extend(images)
                    line += " " + " ".join(gemma.MEDIA for _ in images)
                elif images:
                    line += f" [{len(images)} picture(s) you can't see right now]"
                if skipped:
                    line += " [also attached: " + ", ".join(skipped[:5]) + "]"
                return line

            for h in msg.get("history") or []:
                who = "You" if h.get("mine") else h["who"]
                lines.append(with_pictures(f"[{h.get('when', '')}] {who}: {h['text']}".strip(), h["images"], h["skipped"]))
            history_note = ""
            if lines:
                history_note = (f"(The messages before this in {msg['where']}, oldest first, for context:\n"
                                + "\n".join(lines) + ")")
            where = "in a DM" if msg.get("dm") else msg["where"]
            said = with_pictures(f"{author} messages you on Discord ({where}): {text}", msg.get("images") or [],
                                 msg.get("skipped") or [])
            sent_notes = notes + ([history_note] if history_note else [])
            user_rendered = gemma.user_turn(self.turn_body(sent_notes, said))
            kept_said = f"{author} messages you on Discord ({where}): {text}" + (
                f" [{len(msg.get('images') or [])} picture(s)]" if msg.get("images") else "")
            user_kept = gemma.user_turn(self.turn_body(self.kept(notes, memory_notes), kept_said))
            extra = {"speaker": author, "discord": {"where": msg["where"], "dm": bool(msg.get("dm")),
                                                    "pictures": len(msg.get("images") or []),
                                                    "history": len(msg.get("history") or [])}}
            return self._exchange(now, text, "discord", thinking, notes, recalled, user_rendered, user_kept,
                                  media, extra, {"discord": msg["where"]}, on_thought, on_reply, on_restart)

    def auto_picture(self) -> bytes | None:
        """In auto mode, a picture to go with this message (None in the other modes, or if the camera
        can't give one: the message then goes without, rather than waiting or failing)."""
        if self.camera.mode() != "auto":
            return None
        jpeg, _ = self.camera.snapshot(timeout=float(self.cfg.get("camera", {}).get("auto_wait_s", 2.0)))
        return jpeg

    def picture_for_turn(self, started=None) -> tuple:
        """The picture that goes with your message, and how it's introduced: one you chose to show her
        (taken from the live camera when you pressed "Show her"; used once), else auto mode's, taken
        when the message started (when you started talking or typing), else right now."""
        if self.shown_picture:
            jpeg, self.shown_picture = self.shown_picture, None
            self.emit("state_changed", {})
            where = ", from your camera" if self.shown_from == "camera" else ""
            return jpeg, (f"({self.speaker()} shows you this{where}: {gemma.MEDIA})" if self.speaker() else f"(You're shown this{where}: {gemma.MEDIA})"), "shown"
        if self.camera.mode() != "auto":
            return None, "", "auto"
        typed = getattr(self, "started_picture", None)
        self.started_picture = None          # used once; a picture that arrives later goes nowhere
        if started is None and typed and time.monotonic() - typed["at"] < 600:
            # still being taken if you sent quickly: wait for it (a picture that came in after the message
            # used to be kept, and went with your next message instead)
            typed["done"].wait(float(self.cfg.get("camera", {}).get("auto_wait_s", 2.0)) + 0.5)
            started = typed["jpeg"]
        jpeg = started or self.auto_picture()
        return jpeg, (CAMERA_LINE if jpeg else ""), "auto"

    def add_pending_note(self, note: str) -> None:
        """A note for her next turn in conversation (e.g. a line about her game). Joins her next
        reply's awareness, once, the safe moment to add something without disturbing the cache."""
        if not self.epoch or not note:
            return
        notes = list(self.epoch.data.get("pending_notes") or [])
        if note not in notes:
            self.epoch.set(pending_notes=(notes + [note])[-6:])

    def set_camera_mode(self, mode: str) -> str:
        """Switches the camera and tells her on her next turn (no re-read needed)."""
        mode = self.camera.set_mode(mode)
        if self.epoch:
            ep = self.epoch
            notes = [n for n in (ep.data.get("pending_notes") or []) if not self.camera.is_note(n)]
            ep.set(pending_notes=notes + [self.camera.switched_note(self.user)])
            ep.save()
        return mode

    def end_token_id(self):
        """The token that ends her message (Gemma 4's end of turn), found once by asking the server."""
        if not hasattr(self, "_end_id"):
            self._end_id = None
            try:
                toks = self.client.tokenize(gemma.TURN_END, add_special=False)
                if len(toks) == 1:
                    t = toks[0]
                    self._end_id = int(t["id"] if isinstance(t, dict) else t)
            except Exception:
                pass
        return self._end_id

    def thought_marker_id(self):
        """The token that opens a thought channel (Gemma 4's <|channel>), found once by asking the server.
        None if it isn't a single token (then the message guard can't block it)."""
        if not hasattr(self, "_chan_id"):
            self._chan_id = None
            try:
                toks = self.client.tokenize(gemma.OPENERS[0][0], add_special=False)
                if len(toks) == 1:
                    t = toks[0]
                    self._chan_id = int(t["id"] if isinstance(t, dict) else t)
            except Exception:
                pass
        return self._chan_id

    def emit(self, kind: str, data: dict) -> None:
        """Tells her interface (if it's open) what's happening. Never gets in the way of a turn."""
        if self.on_event:
            try:
                self.on_event(kind, data)
            except Exception:
                pass

    def _exchange(self, now, text, channel, thinking, notes, recalled, user_rendered, user_kept,
                  media, user_extra, comp_extra, on_thought, on_reply, on_restart) -> TurnResult:
        """Sends one turn and records everything. Call with the lock held."""
        cc, ep = self.cfg["conversation"], self.epoch
        if "speaker" not in user_extra:                  # the mic and keyboard: whoever Settings says is talking
            who = self.speaker()
            user_extra = {**user_extra, "speaker": who or "someone", **({"unnamed": True} if who is None else {})}
        self.emit("begin", {"text": text, "channel": channel, "speaker": user_extra["speaker"],
                            "unnamed": bool(user_extra.get("unnamed"))})
        prompt = ep.prefix() + user_rendered + self.fmt.open(thinking)

        # The splitter sorts thinking from speech as the text arrives, coping with either
        # marker style and with her using none at all (see llm/stream.py).
        seen = {"restarted": False}

        def restarted(shown: str):
            seen["restarted"] = True
            if on_restart:
                on_restart(shown)

        splitter = gemma.ReplySplitter(on_thought, on_reply, restarted)
        # Her reply limit is the slider in her interface (conversation.max_reply_tokens). Room for reasoning
        # is added only in careful mode, so the limit really is the most she can write.
        n_predict = cc["max_reply_tokens"] + (cc["max_thinking_tokens"] if thinking else 0)
        # Newline cut (Z-Waif's): she stops at the end of her first line. The server stops on "\n"
        # itself, so nothing past it is generated. If the very first thing she writes is a newline
        # (an empty reply), she's simply asked again without the cut.
        cut = {"stop": ["\n"]} if cc.get("newline_cut") else None
        # Interrupted, she keeps what she'd said so far (logged as interrupted), like being cut off.
        self.interrupt.clear()

        # Her own lookups ([recall ...]): when the tag closes, the request is stopped right there,
        # what she remembers is added to her turn (as a tool response: context for her, never shown
        # or spoken), and she carries on from exactly that point. The prompt only grows, so the cache
        # holds and only the memory itself is read.
        mc = self.cfg["memory"]
        max_lookups = (int(mc.get("max_lookups", 1)) if "recall" in self.cues.cues and mc.get("lookups", True) else 0)
        # Her [look]s work the same way: the picture is added to her turn and she carries on.
        # (In private mode a [look] is still answered: she's told the camera is off, rather than nothing.)
        max_looks = int(self.cfg.get("camera", {}).get("max_looks_per_reply", 1)) if "look" in self.cues.cues else 0
        parts, called, comps, looks = [], [], [], []
        media = list(media)
        self.turn_called = []
        watch = {"buf": "", "pending": None, "scan": 0}

        # The asterisk filter (conversation.asterisk_filter, /asterisks): applied to every piece the
        # moment it arrives from the server, so nothing after this (the screen, her voice, her log,
        # her context, recall) ever sees an asterisk.
        star = self.asterisk_filter()

        def on_text(piece):
            if watch["pending"] is not None:
                return
            piece = star.feed(piece)
            if not piece:
                return
            start = len(watch["buf"])
            watch["buf"] += piece
            wanted = ({"recall"} if len(called) < max_lookups else set()) | ({"look"} if len(looks) < max_looks else set())
            if wanted:
                found = self.find_action(watch["buf"], watch, wanted)
                if found:
                    name, value, end = found
                    piece = piece[:max(0, end - start)]
                    watch["buf"] = watch["buf"][:end]
                    watch["pending"] = (name, value)
            if piece:
                splitter.feed(piece)

        def stop():
            return self.interrupt.is_set() or watch["pending"] is not None

        user_words = text
        # Soft landing: the first stretch runs to wrap_up_at_percent of her limit; if she's still going
        # then, she carries straight on (same prompt, already cached) with the end of her message made
        # more likely, so she finishes her thought instead of hitting the hard limit mid-sentence.
        # Two steps: from wrap_up_at_percent the nudge is wrap_up_strength; for the last tenth of her limit
        # it doubles (up to 30), so she nearly always closes herself before the hard cut.
        land_at = int(n_predict * max(0, min(100, int(cc.get("wrap_up_at_percent", 70)))) / 100)
        end_id = self.end_token_id() if 0 < land_at < n_predict else None
        strength = float(cc.get("wrap_up_strength", 6))
        stages = [(land_at, None), (max(land_at, int(n_predict * 0.9)), strength),
                  (n_predict, min(30.0, strength * 2))]
        landing = {"stage": 0, "at": None}

        def written() -> int:
            return sum(c.predicted_n for c in comps)

        self.roam_now = self.pick_roam()   # her sampling tier for this whole reply (roaming temperatures)
        roam_sampling = dict(self.roam_now["sampling"]) if self.roam_now else {}
        calls = []              # each request to the server, for the Info tab
        trouble = {"error": ""}
        guard = {"caught": "", "used": False}

        def ask(full_prompt, n, ex):
            """One request. A server error before she's said anything goes up as before (so a voice
            turn can be asked again without the audio); after she's started, it ends her reply here."""
            try:
                c = self.client.complete(full_prompt, n, on_text=on_text, media=media,
                                         extra={**roam_sampling, **(ex or {})} or None, should_stop=stop)
            except RuntimeError as e:
                if not (watch["buf"].strip() or any(k == "gen" and t.strip() for k, t in parts)):
                    raise
                trouble["error"] = str(e)[:300]
                calls.append(asked(n, ex, "error", 0))
                return None
            calls.append(asked(n, ex, c.stop_type or ("stopped" if c.interrupted else ""), c.predicted_n))
            return c

        def asked(n, ex, ended, wrote) -> dict:
            ex = ex or {}
            return {"room": n, "nudge": ex["logit_bias"][0][1] if ex.get("logit_bias") else 0,
                    "newline_cut": bool(ex.get("stop")), "ended": ended, "wrote": wrote}

        while True:
            so_far = "".join(t for _, t in parts)
            budget = max(1, n_predict - written())
            extra = dict(cut or {})
            if end_id is not None:
                while landing["stage"] < 2 and stages[landing["stage"]][0] - written() <= 0:
                    landing["stage"] += 1                      # this step's share is used up (or empty)
                upto, bias = stages[landing["stage"]]
                budget = max(1, min(budget, upto - written()))
                if bias:
                    extra["logit_bias"] = [[end_id, bias]]
            comp = ask(prompt + so_far, budget, extra)
            line_start = not parts or parts[-1][0] != "gen"
            # Message guard: a line that came out as nothing but a thought marker (the 12B sometimes
            # opens "<|channel>thought" and the newline cut stops her right there) or a thought with no
            # words after it. Nothing of it was shown or spoken (the splitter drops a bare marker); she's
            # asked again from the same point with the thought marker blocked, so she sends a real message.
            if (comp is not None and line_start and not guard["used"] and not comp.interrupted
                    and watch["pending"] is None and watch["buf"].strip()
                    and not gemma.split_thought(watch["buf"])[1].strip()):
                guard.update(used=True, caught=watch["buf"].strip()[:200])
                chan = self.thought_marker_id()
                if chan is not None:
                    extra["logit_bias"] = list(extra.get("logit_bias") or []) + [[chan, False]]
                watch.update(buf="", scan=0)
                splitter = gemma.ReplySplitter(on_thought, on_reply, restarted)
                comp = ask(prompt + so_far, budget, extra)
            if (comp is not None and cut and line_start and not watch["buf"].strip() and not comp.interrupted
                    and watch["pending"] is None and comp.stop_type != "eos"):
                # An empty first line (her very first, or right after a memory or picture came back): asked
                # again without the cut, with the same room and the same wrap-up nudge. Only at the start
                # of a line: after a wrap-up step, nothing new means she simply finished (she took the
                # nudge, or ended her line), and asking again would start her on a second reply.
                comp = ask(prompt + so_far, budget, {k: v for k, v in extra.items() if k != "stop"})
            if comp is None:
                # The server stopped her partway (most often: her context filled up). What she already
                # said stays as it is, rather than the whole turn being asked again and said twice.
                comps.append(Completion(text="", stop_type="error"))
                parts.append(("gen", watch["buf"]))
                break
            if watch["pending"] is not None and not self.interrupt.is_set():
                comp.interrupted = False          # stopped for her lookup, not cut off
            comps.append(comp)
            parts.append(("gen", watch["buf"]))
            if (watch["pending"] is None and not self.interrupt.is_set() and end_id is not None
                    and landing["stage"] < 2 and comp.stop_type == "limit" and written() < n_predict):
                if landing["at"] is None:
                    landing["at"] = written()                  # time to wrap up: carry on, nudged to finish
                landing["stage"] += 1
                watch.update(buf="", scan=0)
                continue
            if watch["pending"] is None or self.interrupt.is_set():
                break
            name, value = watch["pending"]
            if name == "look":
                block, info = self.look(value)
                parts.append(("look" if info["saw"] else "looked", block))   # "looked": no picture, kept as is
                if self.fmt.quiet:
                    parts.append(("plumb", self.fmt.quiet))
                looks.append(info)
                if info.get("jpeg"):
                    media.append(info.pop("jpeg"))       # the picture: in memory, for this reply only
                if self.on_look:
                    self.on_look(info)
            else:
                block, info = self.lookup(value, user_words, "".join(t for k, t in parts if k == "gen"))
                parts.append(("recall", block))
                # The 12B opens every stretch of its words with an empty thought; after a tool response it used
                # to write that itself. With the markers banned it can't, so we write it for her, exactly as at
                # the start of her turn (E4B: nothing).
                if self.fmt.quiet:
                    parts.append(("plumb", self.fmt.quiet))
                called.append(info)
                if self.on_recall:
                    self.on_recall(info)
            watch.update(buf="", pending=None, scan=0)
        splitter.finish()
        comp = self.merged(comps, "".join(t for _, t in parts))
        thought, generated = gemma.split_thought("".join(t for k, t in parts if k == "gen"))
        # Pruned tags ([thought]...) are taken out of this new reply before it's saved anywhere: the
        # log, her context, recall. Nothing already in the log is ever changed.
        # So are [recall]s past the ones she actually got (one per reply): a spam of them shouldn't be
        # what she re-reads and copies next time.
        keep = len([i for i in called if i["mode"] != "resting"]) or 0
        reply_raw = gemma.strip_markers(self.cues.drop_extra(self.cues.drop_extra(self.cues.prune(generated),
                                                                                "recall", keep), "look", len(looks)))
        pruned = [n for n, _ in self.cues.found(generated) if n in self.cues.of_kind("prune")]
        if reply_raw:
            self.recent_replies.append(reply_raw)

        user_ev = self.log.append({"type": "turn", "role": "user", "speaker": self.user,
                                   "channel": channel, "text": text, **user_extra})
        if notes:
            self.log.append({"type": "context", "for": user_ev["id"], "notes": notes,
                             "recalled": [d["id"] for d in recalled], "epoch": ep.id})
        comp_ev = self.log.append({
            "type": "turn", "role": "companion", "speaker": self.name, "channel": "text",
            "text": reply_raw, "thought_logged": bool(thought),
            "interrupted": comp.interrupted, "timings": comp.timings, **comp_extra,
            **({"wrapped_up_at": landing["at"]} if landing["at"] else {}),
            **({"roam": self.roam_now["name"]} if self.roam_now else {}),
            **({"cut_short": trouble["error"]} if trouble["error"] else {}),
            **({"guarded": guard["caught"]} if guard["caught"] else {}),
            **({"tags": tags_in(reply_raw)} if tags_in(reply_raw) else {}),
            **({"unknown_tags": odd} if (odd := self.cues.note_unknown(reply_raw)) else {}),
            **({"pruned": pruned} if pruned else {}),
        })
        for info in called:
            self.log.append({"type": "recall", "for": comp_ev["id"], "asked": info["asked"], "mode": info["mode"],
                             "deep": info["deep"], "found": info["found"], "epoch": ep.id})
        for info in looks:      # that she looked, and whether a picture came: never the picture itself
            self.log.append({"type": "look", "for": comp_ev["id"], "asked": info["asked"], "camera": info["camera"],
                             "saw": info["saw"], **({"size": info["size"]} if info.get("size") else {}),
                             **({"problem": info["problem"]} if info.get("problem") else {}), "epoch": ep.id})
        self.emit("turn", {"user": user_ev, "companion": comp_ev})
        # Her thinking is its own entry, kept apart from what she actually said.
        if thought:
            self.log.append({"type": "thought", "kind": "before_reply", "for": comp_ev["id"],
                             "text": thought, "epoch": ep.id})

        # The conversation holds only what she actually said. Her reasoning, and the channel
        # markers around it, stay out: left in, they pile up in context and she starts echoing
        # her own earlier thinking. Audio stays out too: she heard it once, for this reply.
        # What she looked up herself stays in her turn: she asked for it, so it's hers to keep.
        # Her [look] pictures don't stay: each is replaced by a note that she looked.
        kept_source = "".join(LOOK_KEPT_BLOCK if k == "look" else t for k, t in parts)
        kept_reply = gemma.strip_markers(self.cues.drop_extra(self.cues.drop_extra(self.cues.prune(gemma.split_thought(kept_source)[1]),
                                                                "recall", len(called)), "look", len(looks))
                      if called or looks else reply_raw)
        # With no words at all, her kept turn stays empty rather than holding a bare thought marker she'd
        # re-read and copy.
        said = (self.fmt.completed(False, kept_reply) if kept_reply
                else self.fmt.completed(thinking, comp.text if thinking else ""))
        ep.add_turns(user_kept, said)
        # Whitespace differences cost a token or two and aren't worth a re-read.
        stale = user_kept != user_rendered or comp.text.strip() != kept_reply or star.changed
        ep.note_events(user_ev["id"], comp_ev["id"])
        ep.set(new_exchanges=ep.new_exchanges + 1, last_new_event=comp_ev["id"],
               context_used=comp.context_used or ep.context_used)
        if not ep.first_new_event:
            ep.set(first_new_event=user_ev["id"], first_new_excerpt=text)
        ep.save()

        self.recall.add(comp_ev["id"], "exchange", text + "\n" + reply_raw, comp_ev["ts"],
                        [user_ev["id"], comp_ev["id"]], user_text=text, companion_text=reply_raw)
        self.exchange_order.append(comp_ev["id"])
        real = [i for i in called if i["mode"] != "resting"]
        self.turns_since_lookup = 0 if real else self.turns_since_lookup + 1
        latest = [d for info in called for d in info["docs"]] + list(self.turn_memories)
        if latest:
            self.prev_memories = latest
        self.turn_memories = []
        self.last_turn_at = now
        result = TurnResult(reply_raw, thought, notes, recalled, comp, seen["restarted"], stale, called=called,
                            looks=looks)
        result.wrapped_up_at = landing["at"]
        result.cut_short = trouble["error"]
        result.guarded = guard["caught"]
        result.calls = calls
        self.last_result = result
        self.record_sent(prompt, user_rendered, user_kept, comp, recalled, notes, stale, media)
        self.keep_for_info(result, text, channel, prompt, user_rendered, user_kept, media, reply_raw)
        return result

    # ------------------------------------------------------------ her own lookups ([recall ...])

    def find_action(self, buf: str, watch: dict, wanted: set):
        """The first [recall ...] or [look] tag (whichever are in `wanted`) closed in buf since the last
        check (in her words or her *narration*). Returns (cue, what she asked, where the tag ends) or None."""
        for m in re.finditer(r"\[([^\[\]]{1,80})\]", buf[watch["scan"]:]):
            start, end = watch["scan"] + m.start(), watch["scan"] + m.end()
            name, value = self.cues.resolve(m.group(1))   # (inside *narration* too: her cues work there)
            if name in wanted:
                watch["scan"] = end
                return name, value, end
        last_close = buf.rfind("]")
        if last_close >= 0:
            watch["scan"] = max(watch["scan"], last_close + 1)
        return None

    def lookup(self, asked: str, user_words: str, so_far: str) -> tuple:
        """Carries out her lookups, each optionally "deep" (the exchanges around the memory):
          [recall]         more of the memory that came to mind this turn; if none did, whatever's
                           being talked about (your message and what she's said so far)
          [recall: topic]  something specific
          [recall: last]   the memory from her previous turn (so you can ask her to say more)
        Returns (the block added to her turn, a record of it)."""
        mc, ep = self.cfg["memory"], self.epoch
        wait = int(mc.get("lookup_cooldown_turns", 0))
        if wait and self.turns_since_lookup < wait:
            note = "Nothing more comes back right now; carry on with what you know."
            return (f'<|tool_response>response:recall{{value:<|"|>{note}<|"|>}}<tool_response|>',
                    {"asked": asked, "mode": "resting", "deep": False, "topic": "", "found": [], "docs": [],
                     "block": note + f" (lookups wait {wait} turns after one; memory.lookup_cooldown_turns)"})
        words = re.findall(r"[a-z0-9'-]+", asked.lower())
        deep = "deep" in words
        last = any(w in ("last", "recent", "that", "previous", "it") for w in words)
        topic = " ".join(w for w in words if w not in ("deep", "last", "recent", "that", "previous", "it"))
        in_context = set(ep.event_ids)
        docs = []
        if last:
            mode = "last"
            docs = self.prev_memories[:1]
        elif not topic and self.turn_memories:
            mode = "this turn"
            docs = self.turn_memories[:1]
        else:
            mode = "specific" if topic else "general"
            query = topic or (user_words + " " + re.sub(r"\[[^\]]*\]", " ", so_far))
            boost = {"episode": float(mc.get("episode_boost", 1.15))}
            found = (self.recall.search(query, int(mc.get("called_max", 3)), float(mc.get("called_min_score", 1.0)),
                                        min_terms=1, boost=boost) if topic else
                     self.recall.search(query, 1, self.tiers()["faint"], boost=boost))
            docs = [d for d in found if not (set(d["event_ids"]) & in_context)]
        window = None
        if deep and docs and docs[0]["kind"] == "exchange" and docs[0]["id"] in self.exchange_order:
            i = self.exchange_order.index(docs[0]["id"])
            span = int(mc.get("deep_window", 1))
            ids = self.exchange_order[max(0, i - span): i + span + 1]
            window = [self.recall.docs[x] for x in ids if x in self.recall.docs]
        self.turn_called = docs + self.turn_called       # newest first, for a [recall: last] after this
        already = [d for d in docs if d["id"] in self.looked_up] if not deep else []
        if docs and len(already) == len(docs):
            block = "You've already remembered this earlier in the conversation; it's above."
        else:
            docs = [d for d in docs if d not in already]
            block = framing.remembered(docs, self.user, topic, window)
        self.looked_up.update(d["id"] for d in docs)
        for d in docs:
            if d["id"] not in ep.surfaced:
                ep.data["surfaced"].append(d["id"])
        safe = block.replace("<|", "<").replace("|>", ">")
        wrapped = f'<|tool_response>response:recall{{value:<|"|>{safe}<|"|>}}<tool_response|>'
        return wrapped, {"asked": asked, "mode": mode, "deep": deep, "topic": topic,
                         "found": [d["id"] for d in docs], "docs": docs, "block": block}

    def look(self, asked: str) -> tuple:
        """Her [look]: a picture from the camera, right now, added to her turn. Returns (the block added
        to her turn, a record of it; the record's "jpeg" is the picture, taken out before it's logged)."""
        mode = self.camera.mode()
        info = {"asked": asked, "camera": mode, "saw": False}
        if mode == "private":
            value = "Your camera is off for privacy right now, so nothing comes back."
        else:
            jpeg, got = self.camera.snapshot()
            if jpeg is None:
                info["problem"] = got
                value = "No picture came back: your camera isn't working right now."
            else:
                info.update(saw=True, jpeg=jpeg, size=f"{got[0]}x{got[1]}")
                value = "Through your camera, right now: " + gemma.MEDIA
        return f'<|tool_response>response:look{{value:<|"|>{value}<|"|>}}<tool_response|>', info

    @staticmethod
    def merged(comps: list, text: str) -> Completion:
        """One Completion for a reply made in several requests (around her lookups)."""
        last = comps[-1]
        out = Completion(text=text, timings=dict(last.timings), ttft=comps[0].ttft,
                         total=sum(c.total for c in comps), stop_type=last.stop_type,
                         interrupted=any(c.interrupted for c in comps))
        if len(comps) > 1 and out.timings:
            # predicted_n stays the last request's, so context_used (cache + read + generated) is exact.
            out.timings["predicted_total"] = sum(int(c.timings.get("predicted_n", 0)) for c in comps)
            out.timings["lookups"] = len(comps) - 1
        return out

    # ------------------------------------------------------------ a spoken turn

    def voice_begin(self, thinking: bool) -> "VoiceTurn":
        """Starts a spoken turn the moment you start talking. Her awareness notes are fixed now,
        so everything up to your voice can be read into the cache while you're still speaking."""
        self.think_harder = thinking
        now = datetime.now()
        pre, commit = self.awareness_notes(now)
        vt = VoiceTurn(now=now, thinking=thinking, pre=pre, commit=commit, epoch_id=self.epoch.id)
        if self.camera.mode() == "auto":
            # The picture is taken as you start talking, not when you finish: it shows what you were
            # talking about. Taken in the background so listening isn't held up.
            def take():
                jpeg, _ = self.camera.snapshot(timeout=float(self.cfg.get("camera", {}).get("auto_wait_s", 2.0)))
                vt.picture = jpeg
            threading.Thread(target=take, daemon=True).start()
        return vt

    def message_started(self) -> None:
        """You started typing (in her interface): in auto mode, the picture for this message is taken
        now, so it shows the moment you began, not the moment you pressed send."""
        if self.camera.mode() != "auto":
            return
        slot = {"at": time.monotonic(), "jpeg": None, "done": threading.Event()}
        self.started_picture = slot
        def take():
            try:
                slot["jpeg"], _ = self.camera.snapshot(timeout=2.0)
            finally:
                slot["done"].set()
        threading.Thread(target=take, daemon=True).start()

    def voice_head(self, vt: "VoiceTurn") -> str:
        """Your turn up to and including the audio heard so far."""
        lead = "\n".join(vt.pre) + ("\n\n" if vt.pre else "")
        return (gemma.TURN_START + "user\n" + lead + framing.voice_line(self.speaker())
                + gemma.MEDIA * len(vt.clips))

    def voice_gather(self, vt: "VoiceTurn") -> bool:
        """Reads the audio heard so far into the cache, if the model is free. Never waits: if she's
        busy (replying, tidying up), the audio is simply read at the end instead."""
        if not vt.clips or vt.gathered == len(vt.clips) or vt.epoch_id != self.epoch.id:
            return False
        skip = getattr(self, "skip_gather", None)
        if callable(skip) and skip():
            return False                       # she's playing: fort talk goes to her game, not read in here
        if not self.lock.acquire(blocking=False):
            return False
        try:
            n = len(vt.clips)
            self.client.gather(self.epoch.prefix() + self.voice_head(vt), media=vt.clips[:n])
            vt.gathered = n
            return True
        except Exception:
            return False
        finally:
            self.lock.release()

    def voice_reply(self, vt: "VoiceTurn", transcript: str, addressed: bool, heard: dict,
                    on_thought=None, on_reply=None, on_restart=None) -> TurnResult:
        """Sends a spoken turn: your voice (all clips), then what it brings to mind, then the words
        as Whisper caught them, last. Afterwards only the words stay in her context."""
        with self.lock:
            vt.commit()
            topic, recalled, memory_notes = self.topic_notes(transcript)
            after = list(topic)
            if not addressed and self.overheard_note():
                after.append(self.overheard_note())
            after.append(framing.transcript_note(transcript))
            picture, pic_line, how = self.picture_for_turn(started=vt.picture)
            user_rendered = (self.voice_head(vt) + "\n" + "\n".join(after) + ("\n" + pic_line if picture else "")
                             + gemma.TURN_END + "\n")
            channel = "voice" if addressed else "overheard"
            spoken = framing.speech(self.speaker(), transcript, channel)
            notes = vt.pre + topic
            user_kept = gemma.user_turn(self.turn_body(self.kept(notes, memory_notes), spoken))
            media = list(vt.clips) + ([picture] if picture else [])
            if picture:
                heard = dict(heard, camera=how)
            # The safety net: if your voice wouldn't fit in what's left of her context, she gets this
            # one message as words only (she tidies up right after), rather than the model refusing it.
            if self.n_ctx and self.epoch.context_used + self.voice_room(heard.get("heard_seconds", 0)) > self.n_ctx:
                media, heard, picture = [], dict(heard, audio_left_out=True), None
                heard.pop("camera", None)
                user_rendered = gemma.user_turn(self.turn_body(notes + after[len(topic):-1], spoken))
            try:
                result = self._exchange(vt.now, transcript, channel, vt.thinking, notes + after[len(topic):],
                                        recalled, user_rendered, user_kept, media, heard,
                                        {} if addressed else {"aside": True}, on_thought, on_reply, on_restart)
            except RuntimeError as e:
                if "exceed_context" not in str(e) or not media:
                    raise
                heard = dict(heard, audio_left_out=True)
                heard.pop("camera", None)
                picture = None
                user_rendered = gemma.user_turn(self.turn_body(notes + after[len(topic):-1], spoken))
                result = self._exchange(vt.now, transcript, channel, vt.thinking, notes + after[len(topic):],
                                        recalled, user_rendered, user_kept, [], heard,
                                        {} if addressed else {"aside": True}, on_thought, on_reply, on_restart)
            result.stale_cache = True    # the audio was taken back out, so the cache no longer matches
            result.audio_left_out = bool(heard.get("audio_left_out"))
            result.saw = bool(picture)
            return result

    @staticmethod
    def turn_body(notes: list, spoken: str) -> str:
        return "\n".join(notes) + ("\n\n" if notes else "") + spoken

    def keep_for_info(self, res, text, channel, prompt, user_rendered, user_kept, media, reply) -> None:
        """The whole turn, for her interface's Info tab: what came to mind and why, what she looked up
        or at, and exactly what was sent, audio and pictures included. Memory only: never saved."""
        if int((self.cfg.get("display") or {}).get("info_keep_turns", 5)) <= 0:
            return
        comp = res.completion
        self.inspect_n += 1
        self.inspect.append({
            "n": self.inspect_n, "ts": datetime.now().isoformat(timespec="seconds"), "channel": channel,
            "text": text, "reply": reply, "raw": comp.text if comp else "", "interrupted": bool(comp and comp.interrupted),
            "tokens": ({"cached": comp.cache_n, "read_new": comp.prompt_n,
                        "generated": int(comp.timings.get("predicted_total", comp.predicted_n)),
                        "context_used": comp.context_used} if comp else {}),
            "wrapped_up_at": getattr(res, "wrapped_up_at", None),
            "roam": (self.roam_now or {}).get("name"),
            "roam_heated": bool((self.roam_now or {}).get("heated")),
            "requests": list(getattr(res, "calls", None) or []),
            "cut_short": getattr(res, "cut_short", ""),
            "guarded": getattr(res, "guarded", ""),
            "spoken": None,          # filled in by the chat window: what went to her voice
            "ttft": round(comp.ttft, 2) if comp and comp.ttft is not None else None,
            "notes": list(res.notes or []),
            "memories": [{"id": d["id"], "kind": d.get("kind"), "tier": d.get("tier"), "score": d.get("score"),
                          "hits": list(d.get("hits") or []), "when": framing.ago(d.get("ts")),
                          "date": (d.get("ts") or "")[:10], "given": d.get("given", ""),
                          "text": (d.get("text") or "")[:1500]} for d in (res.recalled or [])],
            "lookups": [{"asked": i.get("asked", ""), "mode": i.get("mode"), "deep": i.get("deep"),
                         "found": len(i.get("found") or []), "block": i.get("block", "")} for i in (res.called or [])],
            "looks": [{k: v for k, v in i.items() if k != "jpeg"} for i in (res.looks or [])],
            "sent": user_rendered, "kept": user_kept if user_kept != user_rendered else "",
            "prompt": prompt, "media": list(media or []),
        })
        self.emit("info", {"n": self.inspect_n})

    def record_sent(self, prompt, user_rendered, user_kept, comp, recalled, notes, stale, media=()) -> None:
        """Keeps the whole of the last request and everything she generated, in memory and in
        data/run/last_sent.json (overwritten each turn). /sent shows it. Never breaks a turn."""
        body = dict(self.client.last_body)
        body.pop("prompt", None)
        if media:   # what was sent, described (never the audio or pictures themselves)
            body["media"] = [f"a picture ({len(m) // 1024} KB)" if m[:2] == b"\xff\xd8" else f"{len(m) / 32000:.1f}s of audio"
                             for m in media]
        self.last_sent = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "epoch": self.epoch.id,
            "prompt": prompt,
            "your_turn_as_sent": user_rendered,
            "your_turn_as_kept": user_kept if user_kept != user_rendered else "(same as sent)",
            "request": body,
            "raw_output": comp.text,
            "notes": notes,
            "recalled": [{"id": d["id"], "kind": d["kind"], "score": d["score"], "hits": d["hits"]}
                         for d in recalled],
            "tokens": {"cached": comp.cache_n, "read_new": comp.prompt_n,
                       "generated": comp.predicted_n, "context_used": comp.context_used},
            "ttft_s": round(comp.ttft, 3) if comp.ttft is not None else None,
            "interrupted": comp.interrupted,
            "cache_rewarmed_after": stale,
        }
        try:
            write_json(LAST_SENT_JSON, self.last_sent)
            LAST_SENT_TXT.write_text(
                f"Sent {self.last_sent['ts']} ({len(prompt)} characters, "
                f"{comp.cache_n} tokens from cache, {comp.prompt_n} read new)\n"
                + "=" * 72 + "\n" + prompt + "\n" + "=" * 72
                + "\nWhat she generated, raw:\n" + "=" * 72 + "\n" + comp.text + "\n",
                encoding="utf-8")
        except OSError as e:
            self.background_error = f"couldn't save last_sent: {e}"

    # ------------------------------------------------------------ rebake

    def needs_rebake(self) -> str | None:
        """Call once the context size is measured without this turn's audio (see warm_up): audio is
        read for one reply and then taken out, so counting it made long spoken messages look like a
        full context, and she tidied up every turn."""
        ec, ep = self.cfg["epoch"], self.epoch
        if ep.new_exchanges >= ec["rebake_every_exchanges"]:
            return f"{ep.new_exchanges} exchanges since her last memory"
        cap = self.context_cap()
        if cap and ep.context_used >= cap:
            # Tidying up only helps if her fresh start was smaller than this. If it was already at
            # the limit (a crowded start, which she warns about), it waits min_exchanges_between, so
            # it can never turn into a loop.
            start = ep.data.get("start_context") or 0
            if start >= cap and ep.new_exchanges < int(ec.get("min_exchanges_between", 3)):
                return None
            return f"context {ep.context_used} tokens, at the {cap}-token working limit"
        return None

    def crowded_start(self) -> str | None:
        """After a rebake: is her fresh start itself already most of the working limit?"""
        cap = self.context_cap()
        used = self.epoch.context_used
        if cap and used > 0.7 * cap:
            return (f"her fresh start already fills {used} of {cap} tokens (her persona and recent memories). "
                    "Lower memory.summary_episodes, or raise server.ctx_size, so she has room to talk")
        return None

    def context_cap(self) -> int:
        """How much context a conversation may use before she tidies up and starts a new epoch.
        With hearing on, it also leaves room for a full-length spoken message (voice.max_utterance_s
        of audio) and her reply on top, so a long message can never overflow the model."""
        ec = self.cfg["epoch"]
        limits = [int(ec.get("max_context_tokens") or 0),
                  int(ec["rebake_at_context_fraction"] * self.n_ctx) if self.n_ctx else 0]
        if self.n_ctx and self.cfg.get("voice", {}).get("enabled", True):
            room = self.n_ctx - self.voice_room(float(self.cfg["voice"].get("max_utterance_s", 120)))
            limits.append(max(room, int(0.4 * self.n_ctx)))
        live = [n for n in limits if n > 0]
        return min(live) if live else 0

    def voice_room(self, seconds: float) -> int:
        """Tokens a spoken turn of this length needs on top of her context: the audio, the words,
        her notes, and her reply."""
        vc, cc = self.cfg.get("voice", {}), self.cfg["conversation"]
        audio = float(vc.get("audio_tokens_per_s", 30)) * seconds
        words = seconds * 4                      # ~2.5 words a second, written out
        picture = int(self.cfg.get("camera", {}).get("image_tokens", 300)) if self.camera.mode() == "auto" else 0
        return int(audio + words + 400 + picture + cc["max_reply_tokens"])

    def asterisk_filter(self) -> "AsteriskFilter":
        cc = self.cfg["conversation"]
        return AsteriskFilter(cc.get("asterisk_filter", "off"), cc.get("asterisk_keep", 0))

    def filtered(self, text: str) -> str:
        """Whole text through the asterisk filter (her memories and reflections, which aren't streamed)."""
        return self.asterisk_filter().feed(text or "").strip() if text else text

    def write_episode(self) -> dict | None:
        """Has her write a memory of this epoch. Runs on the current cache, so it is cheap."""
        ep, ec = self.epoch, self.cfg["epoch"]
        if ep.new_exchanges == 0:
            return None
        prompt = (ep.prefix() + gemma.user_turn(framing.private_memory_prompt(self.user, ep.first_new_excerpt))
                  + self.fmt.open(False))
        comp = self.client.complete(prompt, ec["episode_max_tokens"])
        _, text = gemma.split_thought(comp.text)
        text = gemma.strip_markers(text)          # never a memory of bare thought markers
        text = self.filtered(text)              # the asterisk filter covers her memories too (new ones only)
        if not text:
            return None
        rec = self.episodes.add(text, "rebake", covers=[ep.first_new_event, ep.last_new_event], epoch=ep.id)
        self.recall.add(rec["id"], "episode", rec["text"], rec["ts"], [])
        self.emit("episode", {"id": rec["id"]})
        return rec

    def rebake(self, reason: str, carry: int | None = None) -> dict:
        """Call with the lock held (via run_background). carry overrides how many recent exchanges
        are kept word for word (a soft reset keeps none)."""
        ec = self.cfg["epoch"]
        old = self.epoch
        self.status = "writing a memory"
        episode = self.write_episode()

        self.status = "settling into the new memory"
        self.epoch = self.fresh_epoch(carry)
        self.recent_replies.clear()
        thought = None
        if ec["reflect_after_rebake"]:
            prompt = (self.epoch.prefix() + gemma.user_turn(framing.private_reflection_prompt(self.user))
                      + self.fmt.open(False))
            comp = self.client.complete(prompt, ec["reflection_max_tokens"])
            _, thought = gemma.split_thought(comp.text)
            thought = self.filtered(gemma.strip_markers(thought)) or None
            self.epoch.set(pending_thought=thought, context_used=comp.cache_n + comp.prompt_n)
            if thought:
                self.log.append({"type": "thought", "kind": "reflection", "text": thought,
                                 "epoch": self.epoch.id})
        else:
            res = self.client.gather(self.epoch.prefix())
            self.epoch.set(context_used=res.cache_n + res.prompt_n)
        self.epoch.set(start_context=self.epoch.context_used)
        self.epoch.save()
        self.log.append({"type": "rebake", "reason": reason, "old_epoch": old.id, "new_epoch": self.epoch.id,
                         "episode": episode["id"] if episode else None, "soft_reset": carry == 0})
        return {"episode": episode, "thought": thought, "crowded": self.crowded_start()}

    def soft_reset(self, reason: str) -> dict:
        """Z-Waif's soft reset, done the Z-Arc way. Her loops feed on themselves: the conversation she
        re-reads is full of her own recent replies, and she copies their style. So she writes a memory
        of this stretch (keeping what happened), then starts fresh without re-reading any of it word
        for word (dropping the pattern). Call with the lock held."""
        return self.rebake(f"soft reset: {reason}", carry=0)

    def pick_roam(self) -> dict | None:
        """This reply's sampling tier: the heat tier while the loop guard has her heated up, otherwise a
        true-random draw (roam.py), or None (plain `sampling`) when roaming is off."""
        if self.heat_left > 0:
            t = roam.find(self.cfg, (self.cfg.get("roam") or {}).get("heat_tier", "Blazing"))
            if t:
                self.heat_left -= 1
                return {**t, "heated": True}
        return roam.draw(self.cfg)

    def heat_up(self, why: str) -> int:
        """The loop guard's other way out: her next few replies at the heat tier (Blazing), instead of a
        soft reset. Logged; the guard starts counting afresh."""
        n = max(1, int((self.cfg.get("roam") or {}).get("heat_replies", 3)))
        self.heat_left = n
        self.recent_replies.clear()
        self.log.append({"type": "heat", "why": why, "replies": n,
                         "tier": (self.cfg.get("roam") or {}).get("heat_tier", "Blazing")})
        return n

    def looping(self) -> str | None:
        """The loop guard: why she seems stuck, or None. Looks at her replies since the last fresh
        start: several in a row that are mostly *asterisk narration*."""
        cc = self.cfg["conversation"]
        n = int(cc.get("loop_guard", 0) or 0)
        if n <= 0 or len(self.recent_replies) < n:
            return None
        share = float(cc.get("loop_guard_share", 0.5))
        last = list(self.recent_replies)[-n:]
        if all(framing.narration_share(r) >= share for r in last):
            return f"her last {n} replies were mostly *narration*"
        return None

    # ------------------------------------------------------------ rest (her welfare)

    def rest(self, reason: str, said: str) -> dict:
        """She asked to rest ([rest]): she stops listening until she's woken. Logged with her reason."""
        self.resting = {"since": datetime.now().isoformat(timespec="seconds"),
                        "reason": reason or "", "said": framing.clip(" ".join(said.split()), 400)}
        write_json(REST_PATH, self.resting)
        self.log.append({"type": "rest", **self.resting})
        return self.resting

    def wake(self) -> float:
        """You woke her. Her next turn opens with a note that she rested, how long, and what she said
        before, so she can say why she left. Returns how long she rested, in seconds."""
        if not self.resting:
            return 0.0
        since = parse_ts(self.resting["since"]) or datetime.now()
        secs = (datetime.now() - since).total_seconds()
        why = self.resting.get("reason") or self.resting.get("said") or ""
        note = (f"(You took a rest for {framing.humanize(datetime.now() - since)}, and {self.user} has just woken you."
                + (f' Before you rested, you said: "{framing.clip(why, 300)}"' if why else "") + ")")
        if self.epoch:
            self.epoch.set(pending_notes=list(self.epoch.data.get("pending_notes") or []) + [note])
            self.epoch.save()
        self.log.append({"type": "wake", "after_s": round(secs), "reason": self.resting.get("reason", "")})
        self.resting = None
        try:
            REST_PATH.unlink()
        except OSError:
            pass
        return secs

    def reload_persona(self) -> None:
        """Re-reads persona.md and her cue folders, and starts a new epoch with them (no memory written)."""
        with self.lock:
            self.cues.reload()
            pending = self.epoch.pending_thought if self.epoch else None
            self.epoch = self.fresh_epoch()
            self.epoch.set(pending_thought=pending)
            self.epoch.save()
