"""Terminal chat with her: typing, and (Stage 2) hearing. The Unity body comes later.

Typing and hearing happen at once, so everything arrives as an event on one queue: a line you
typed (read on its own thread), a hotkey, or something she heard. The main thread handles them
one at a time, so she never answers two things at once.
"""

import queue
import re
import sys
import threading
import time

from ..llm import gemma
from ..mind import framing
from ..term import STYLES, _w, c, err, info, warn
from ..voice.speech import SentenceStream

HELP = """
  Just type to talk. Commands:
    /think        careful mode: each message asks her to take a moment over her answer
                  (dimmed text is her *narration*; plain text is what she says)
    /mem          what came to mind for her on the last turn (each memory in full, its tier and
                  score), and anything she looked up herself with [recall]
    /sent         everything she was sent last turn, and everything she generated, raw
    /sent last    just your last message as she received it, and what she generated
    /memories     list her recent memories (episodes)
    /recalltoggle memories off/on: both those that come to mind and her [recall] lookups
                  (/recalltoggle auto or /recalltoggle lookups for just one)
    /thoughts     her private thoughts from between conversations
    /rebake       write a memory now and start a fresh epoch
    /reset        soft reset: a memory of this stretch, then a fresh start without re-reading it
                  (for when she's stuck in a loop; she also does this by herself, see loop_guard)
    /newline      newline cut on/off: she stops at the end of her first line
    /reload       re-read persona.md (and lorebook) and start a fresh epoch
    /stats        speed and context usage for the last reply
  Hearing:
    /mic          start recording; again to stop and send (hotkey: Right Ctrl)
    /semi         semi-auto on/off: the mic turns itself on after each of her replies (hotkey: Q)
    /spoken       name gate on/off: she answers only when her name is said, otherwise she just
                  overhears (applies to the mic and semi-auto; add "typed" to attention.gate_on for typing)
    /hearing      what hearing is running on (and which language Whisper is writing in)
    /lang X       Whisper's language: auto (detect and keep it), en, ja, ... (until restart)
    /hotkeys      lock or unlock the hotkeys (or tap ` then \\ quickly). Locked when Z-Arc starts.
  Her cues ([tags] she writes; never spoken):
    /cues         what her tags do, and any she used that mean nothing yet
    /colors       the colours her [tags] can be shown in (display.tag_color)
    /asterisks    asterisk filter on/off: takes * out of her replies before they're shown or saved
                  (/asterisks drop also removes the words between them; /asterisks 4 lets her first
                  4 pairs per reply through and filters the rest; /asterisks 0 filters them all)
    /soundboard   her soundboard on/off ([soundboard: name] plays config\\soundboard\\name.wav);
                  /soundboard list shows the sounds
    /wake         wake her when she's resting (she rests with [rest]; hotkey: W)
  Her camera (nothing is ever saved; a picture is seen for one reply, then dropped):
    /camera       cycle private -> manual -> auto (controller: D-pad up). Manual: she writes [look]
                  when she wants to see. Auto: every message comes with a picture. Private: no looks.
                  /camera test takes one picture to check it works (nobody sees it)
  Her voice:
    /speak        her voice on/off (she still writes everything)
    /stop         stop her talking (hotkey: Right Alt, works even while hotkeys are locked; it also
                  stops her writing, keeping what she'd said so far)
    /voice        what her voice is running on, and a quick speed test
    /help         this list
    /back         back to the menu
  Ctrl+C while she's writing stops her too (what she said so far is kept).
  *Asterisks* (her narration and thoughts) and [tags] she makes up are shown but never spoken.
"""


class Narration:
    """Prints her words, dimming anything she wraps in *asterisks*.

    She narrates her actions and inner voice that way, a habit carried over from Z-Waif, so it is
    shown dimmed, apart from speech. A single word in asterisks inside a sentence ("that's *so*
    cool") is emphasis instead: shown bold and spoken (speech.emphasis_words). Pieces stream in,
    so an opened asterisk is held back until it's clear which one it is (a space past the word
    limit means narration; the closing asterisk decides the rest).
    """

    def __init__(self, emphasis_words: int = 1, tag_color: str = "silver", drop=None, colon: bool = True):
        self.inside = False
        self.colon = colon
        self.colon_span = False        # this span opened right after a colon: spoken, whatever its length
        self.drop = drop               # drop(tag inside) -> True for tags she shouldn't write (pruned)
        self.tag_buf = None            # a [tag] being held until it closes, in case it's pruned
        self.tag_style = tuple(s for s in str(tag_color or "").split() if s in STYLES) or ("silver",)
        self.max_words = emphasis_words
        self.pending = None            # held-back text of an asterisk span that might be emphasis
        self.before = ""               # recent visible text, to see if a span sits inside a sentence

    def _out(self, text: str, *style) -> None:
        if self.runs and self.runs[-1][1] == style:
            self.runs[-1][0] += text                    # same style as the last bit: one colour code
        else:
            self.runs.append([text, style])
        self.before = (self.before + text)[-40:]

    def write(self, piece: str) -> None:
        from ..voice.speech import is_emphasis
        self.runs = []
        for ch in piece:
            if ch == "*":
                if not self.inside:
                    self.inside = True
                    self.colon_span = self.colon and self.before.rstrip().endswith(":")
                    if self.colon_span or is_emphasis(self.before, "x", self.max_words, False):
                        self.pending = ""                                 # could be emphasis: wait and see
                    else:
                        self._out("*", "gray")
                elif self.pending is not None:
                    word, self.pending, self.inside = self.pending, None, False
                    if is_emphasis(self.before, word, self.max_words, self.colon_span):
                        self._out(word, "bold")
                    else:
                        self._out("*" + word + "*", "gray")
                else:
                    self.inside = False
                    self._out("*", "gray")
            elif (not self.inside or self.pending is None) and (self.tag_buf is not None or ch == "["):
                # her [tags] are cues in her words and her *narration* alike (shown as tags, pruned ones hidden)
                self.tag_buf = (self.tag_buf or "") + ch
                if ch == "]" or len(self.tag_buf) > 90:
                    tag, self.tag_buf = self.tag_buf, None
                    if not (self.drop and tag.endswith("]") and self.drop(tag[1:-1])):
                        self._out(tag, *self.tag_style)
                    elif not self.before.strip() or self.before.endswith(" "):
                        self.skip_space = True
            elif self.inside and self.pending is not None:
                self.pending += ch
                if not self.colon_span and (len(self.pending.split()) > self.max_words
                                            or (ch.isspace() and self.max_words <= 1)):
                    self._out("*" + self.pending, "gray")              # more than a word: narration
                    self.pending = None
            elif self.inside:
                self._out(ch, "gray")
            elif ch == " " and getattr(self, "skip_space", False):
                self.skip_space = False                       # no double space where a tag was hidden
            else:
                self.skip_space = False
                self._out(ch)
        print("".join(c(t, *st) if st else t for t, st in self.runs), end="")
        sys.stdout.flush()

    def finish(self) -> None:
        """Her reply ended with an asterisk span still open: show what was held back, dimmed."""
        if self.pending:
            print(c("*" + self.pending, "gray"), end="", flush=True)
            self.pending = None


def fmt_stats(res, n_ctx: int) -> str:
    comp = res.completion
    if comp is None:
        return ""
    t = comp.timings
    parts = []
    if comp.ttft is not None:
        parts.append(f"TTFT {comp.ttft:.2f}s")
    if t:
        parts.append(f"read {comp.prompt_n} new + {comp.cache_n} cached tok")
        parts.append(f"{int(t.get('predicted_n', 0))} tok @ {t.get('predicted_per_second', 0):.1f} t/s")
        if n_ctx:
            parts.append(f"context {comp.context_used}/{n_ctx}")
    return c("  [" + " | ".join(parts) + "]", "gray")


def set_title(text: str) -> None:
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.kernel32.SetConsoleTitleW(text)
        except Exception:
            pass


class Chat:
    def __init__(self, companion, hearing=None, hotkeys=None, voice=None):
        self.me = companion
        self.hearing = hearing
        self.hotkeys = hotkeys
        self.voice = voice
        self.controller = None             # set by main.py: rumbles to confirm a toggle
        self.discord = None                # set by main.py: her Discord module, when it's on
        self.game = None                   # set by main.py: her game session (the Game tab)
        self.game_held = False             # her game is waiting for a reply of hers to finish
        companion.skip_gather = lambda: bool(self.game and self.game.playing())
        if hearing:
            # Fort mode: while she plays, semi-auto sends what it hears every game.fort_take_s by itself.
            hearing.take_limit = lambda: (float((self.me.cfg.get("game") or {}).get("fort_take_s", 30))
                                          if self.game and self.game.playing() else None)
        self.fort_heard = []               # what she overheard while playing, for when she's next talked to
        companion.on_recall = self.on_recall
        companion.on_look = self.on_look
        self.thinking = bool(companion.cfg["conversation"]["thinking"])
        self.show_stats = True
        self.events: queue.Queue = queue.Queue()
        self.input_ready = threading.Event()
        # After a typed /mic sends a message, the typing prompt waits until she has replied, so
        # it's drawn once, after everything else, rather than in the middle of it.
        self.hold_input = False
        # The typing prompt shows the mic, like Z-Waif's [RECORDING]: "Redcane [RECORDING]>" while it's
        # on, "Redcane [SEMI]>" while semi-auto waits to switch it on. Redrawn whenever that changes.
        self.at_prompt = False
        self.drawn_state = None
        self.title_state = None

    def mic_state(self) -> str:
        h = self.hearing
        if self.me.resting:
            return "resting"
        if h and h.recording:
            return "recording"
        return "semi" if h and h.semi else ""

    def lang(self) -> str:
        """Whisper's language when it's set by hand ("en", "ja"), or "" on auto."""
        w = self.hearing.whisper if self.hearing else None
        code = (w.language if w else "") or ""
        return "" if code.lower() == "auto" else code.lower()

    def status_key(self) -> tuple:
        return (self.mic_state(), self.lang(), self.me.camera.mode())

    CAMERA_TAGS = {"auto": "[CAM]", "manual": "[LOOK]"}      # private shows nothing

    def prompt_line(self) -> str:
        state = self.mic_state()
        self.drawn_state = self.status_key()
        tag = {"recording": " " + c("[RECORDING]", "red", "bold"), "semi": " " + c("[SEMI]", "yellow"),
               "resting": " " + c(f"[{self.me.name.upper()} RESTING]", "magenta")}.get(state, "")
        if self.lang():
            tag += " " + c(f"[{self.lang().upper()}]", "sky")
        cam = self.CAMERA_TAGS.get(self.me.camera.mode())
        if cam:
            tag += " " + c(cam, "peach" if cam == "[CAM]" else "gray")
        return c(self.me.user, "cyan", "bold") + tag + c("> ", "cyan", "bold")

    def set_lang(self, code: str) -> str:
        """Whisper's language: "auto", "en", "ja"... Until restart (voice.language keeps it)."""
        w = self.hearing.whisper if self.hearing else None
        if not w:
            return "Whisper isn't loaded."
        w.language = "" if code == "auto" else code
        self.me.cfg["voice"]["language"] = w.language
        if not w.language:
            return "Whisper detects the language of each piece and keeps it."
        return (f"Whisper now writes everything down as '{code}' (speech in another language gets translated "
                "into it). Until Z-Arc restarts; voice.language in config.json keeps it.")

    @property
    def prompt(self) -> str:
        return "\n" + self.prompt_line()

    def refresh_status(self) -> None:
        """Between events: redraws the prompt if the mic changed while you were at it, and keeps the
        window title in step (Z-Arc - her name [RECORDING])."""
        state = self.mic_state()
        key = self.status_key()
        if self.at_prompt and key != self.drawn_state:
            print("\r\033[2K" + self.prompt_line(), end="", flush=True)
        if key != self.title_state:
            self.title_state = key
            cam = self.CAMERA_TAGS.get(self.me.camera.mode())
            set_title(f"Z-Arc - {self.me.name}" + {"recording": " [RECORDING]", "semi": " [SEMI]",
                                                    "resting": " [RESTING]"}.get(state, "")
                      + (f" [{self.lang().upper()}]" if self.lang() else "") + (f" {cam}" if cam else ""))

    def hold_game(self) -> None:
        """She's about to answer someone: her game waits (its half-finished turn is let go at once, rather
        than you waiting for it), and carries on after her reply (release_game)."""
        game = self.game
        if game and game.playing() and not self.game_held:
            game.pause("she's talking with someone")
            self.game_held = True

    def release_game(self) -> None:
        if self.game_held:
            self.game_held = False
            if self.game:
                self.game.resume()

    def wait_if_busy(self) -> None:
        self.hold_game()
        if not self.me.lock.locked():
            return
        shown = False
        while self.me.lock.locked():
            if not shown and self.me.status:
                print(c(f"  ({self.me.name} is {self.me.status}, one moment...)", "gray"))
                shown = True
            time.sleep(0.1)

    def report_background(self) -> None:
        if self.me.background_error:
            warn(self.me.background_error)
            self.me.background_error = None

    def say(self, text: str) -> None:
        if self.me.resting:
            self.resting_notice()
            return
        self.cut_in()
        self.wait_if_busy()
        self.report_background()
        addressed = self.me.addressed(text, "typed")
        if not addressed:
            print(c("  (overheard: no name, and the name gate covers typing)", "gray"))
        self.show_turn(lambda cb: self.me.reply(text, "text" if addressed else "overheard", thinking=self.thinking, **cb),
                       aside=not addressed)
        if self.hearing:
            self.note_rearm(self.hearing.rearm())      # semi-auto: the mic comes on after her reply

    def discord_notes(self) -> None:
        cam = self.me.camera
        while cam.events:
            print()
            info(cam.events.pop(0))
            print(self.prompt, end="", flush=True)
        d = self.discord
        while d and d.notes:
            print()
            info(d.notes.pop(0))
            print(self.prompt, end="", flush=True)

    def from_discord(self, msg: dict) -> None:
        """A Discord message for her (already checked: a DM, or her name in a server chat). Her reply goes
        back to Discord, and is never spoken out loud here (no voice, no soundboard)."""
        reply = msg.get("reply") or (lambda text: None)
        try:
            if self.me.resting:
                return reply("")
            self.discord_notes()
            pics = len(msg.get("images") or [])
            print("\n" + c(f"{msg['author']} (Discord, {'DM' if msg.get('dm') else msg['where']}): ", "cyan", "bold")
                  + msg.get("text", "") + (c(f"  [{pics} picture(s)]", "gray") if pics else "")
                  + (c(f"  (+{len(msg['history'])} earlier messages)", "gray") if msg.get("history") else ""))
            self.wait_if_busy()
            res = self.show_turn(lambda cb: self.me.reply_discord(msg, thinking=self.thinking, **cb),
                                 silent=True)
            reply(res.reply if res and not (res.completion and res.completion.interrupted and not res.reply) else "")
        except Exception as e:
            reply("")
            err(f"Discord message: {e}")

    def discord_command(self, msg: dict) -> None:
        """A /command from her owner in a Discord DM (zarc/social/discord_bot.py). Done here, in turn,
        and what happened is sent back."""
        reply = msg.get("reply") or (lambda text: None)
        cmd = msg.get("cmd", "")
        print("\n" + c(f"{msg.get('author', 'Someone')} (Discord DM, command): ", "cyan", "bold") + msg.get("text", ""))
        try:
            reply(self.discord_command_text(cmd))
        except Exception as e:
            err(f"Discord command /{cmd}: {e}")
            reply(f"That didn't work: {e}")

    def discord_command_text(self, cmd: str) -> str:
        from .. import config
        me, cc = self.me, self.me.cfg["conversation"]
        if cmd in ("allow_newlines", "disallow_newlines", "cut_newlines", "newline"):
            cut = (not cc.get("newline_cut")) if cmd == "newline" else cmd != "allow_newlines"
            config.save_setting(me.cfg, ("conversation", "newline_cut"), cut)
            info("New lines: " + ("cut at her first line" if cut else "allowed") + " (from Discord).")
            return ("New lines are cut: she stops at the end of her first line." if cut
                    else "New lines are on: she can write several lines.")
        if cmd in ("reset", "rebake"):
            self.wait_if_busy()
            info(("Soft reset" if cmd == "reset" else "Rebake") + " (from Discord)...")
            with me.lock:
                out = me.soft_reset("asked for") if cmd == "reset" else me.rebake("asked for")
            self.show_rebake(out, "Done")
            if cmd == "reset":
                me.run_background("waking up", me.warm_up)
            wrote = framing.clip(out["episode"]["text"], 600) if out.get("episode") else ""
            head = ("Soft reset done: she wrote a memory of this stretch and started fresh." if cmd == "reset"
                    else "Done: she wrote a memory and started a fresh epoch.")
            return head + (f"\nShe wrote down: {wrote}" if wrote else "")
        if cmd == "wake":
            if not me.resting:
                return f"{me.name} isn't resting."
            secs = me.wake()
            info(f"{me.name} is awake (woken from Discord).")
            return f"{me.name} is awake (she rested {int(secs // 60)} min {int(secs % 60)} s)."
        if cmd == "stop":
            self.interrupt()
            return "Stopped."
        if cmd == "status":
            ep, cap = me.epoch, me.context_cap()
            return "\n".join([
                f"{me.name} is " + ("resting." if me.resting else "awake."),
                "New lines: " + ("cut at her first line." if cc.get("newline_cut") else "allowed."),
                "Her voice: " + ("on." if self.voice and self.voice.enabled else "off."),
                f"Context: ~{ep.context_used} tokens" + (f" (tidies up at {cap})" if cap else "")
                + f", {ep.new_exchanges} new + {ep.carried_exchanges} carried exchanges."])
        return "Not a command."

    def show_turn(self, run, aside: bool = False, extra_stats: str = "", silent: bool = False):
        """Streams one reply to the screen. aside: she's murmuring to herself (overheard speech),
        so it's all dimmed. Her game waits while she talks (one brain), and carries on after."""
        self.hold_game()
        try:
            return self._show_turn(run, aside, extra_stats, silent)
        finally:
            self.release_game()

    def _show_turn(self, run, aside: bool = False, extra_stats: str = "", silent: bool = False):
        mode = {"now": None}

        def on_thought(piece):
            if mode["now"] != "thought":
                print(c("\n  (thinking) " if self.thinking else "\n  (thinking...)", "gray"),
                      end="", flush=True)
                mode["now"] = "thought"
            if self.thinking:
                print(c(piece, "gray"), end="", flush=True)

        recalls = {"recall": 0, "look": 0}
        allowed = {"recall": int(self.me.cfg["memory"].get("max_lookups", 1)),
                   "look": int(self.me.cfg.get("camera", {}).get("max_looks_per_reply", 1))}

        def hidden(tag):
            """Pruned tags, and [recall]s or [look]s past the ones she gets per reply, aren't shown."""
            if self.me.cues.pruned(tag):
                return True
            name = self.me.cues.resolve(tag)[0]
            if name in recalls:
                recalls[name] += 1
                return recalls[name] > allowed[name]
            return False

        narration = Narration(int(self.me.cfg.get("speech", {}).get("emphasis_words", 1)),
                              self.me.cfg.get("display", {}).get("tag_color", "silver"), hidden,
                              bool(self.me.cfg.get("speech", {}).get("speak_after_colon", True)))
        sc = self.me.cfg["speech"]
        speaking = bool(self.voice and self.voice.active() and (not aside or sc.get("speak_asides")) and not silent)
        sentences = SentenceStream()
        shade = {"style": None, "sounds": 0}   # a feeling tag colours its sentence and the ones after it
        board = self.me.soundboard
        sbc = self.me.cfg.get("soundboard") or {}

        # When she's only murmuring to herself (the name gate said it wasn't to her), her words stay
        # quiet, but her soundboard still plays: reacting to what she overhears is what it's for.
        sounds_only = bool(not speaking and aside and self.voice and self.voice.active() and board.enabled())

        aloud = []                             # what went to her voice this reply (for the Info tab)

        def speak(sentence):
            aloud.append(sentence)
            shade["style"] = self.me.cues.style_after(sentence, shade["style"])
            if not board.enabled():
                self.voice.say(sentence, shade["style"])
                return
            for part in board.split(sentence):         # sentence, sound, sentence... in the order she wrote them
                if part[0] == "text":
                    if not sounds_only:
                        self.voice.say(part[1], shade["style"])
                elif shade["sounds"] < int(sbc.get("max_per_reply", 2)):
                    shade["sounds"] += 1
                    self.voice.play_sound(part[2], float(sbc.get("gain_db", -3.0)))

        def on_reply(piece):
            self.me.emit("piece", {"text": piece, "aside": aside})
            if mode["now"] != "reply":
                label = c(f"{self.me.name} {_w('(to herself)')}: ", "gray") if aside else c(f"{self.me.name}: ", "magenta", "bold")
                print("\n" + label, end="")
                mode["now"] = "reply"
                piece = piece.lstrip()
            if aside:
                print(c(piece, "gray"), end="", flush=True)
            else:
                narration.write(piece)
            if (speaking or sounds_only) and not self.me.interrupt.is_set():
                for sentence in sentences.feed(piece):
                    speak(sentence)                # only the spoken part: no *narration*, no [tags]

        def on_restart(text):
            # Those words were reasoning, not speech. They are already on screen, so they get
            # relabelled where they stand rather than repeated.
            print(c(_w("\n  ^ that was her working it out, not something she said"), "gray"))
            narration.inside = False
            if speaking:
                self.voice.stop()
                sentences.flush()
                aloud.append("(her voice stopped here: the words before were her reasoning)")
            mode["now"] = None

        res = run({"on_thought": on_thought, "on_reply": on_reply, "on_restart": on_restart})
        narration.finish()
        print()
        interrupted = bool(res.completion and res.completion.interrupted)
        if (speaking or sounds_only) and not interrupted:
            for sentence in sentences.flush():
                speak(sentence)
        if aloud and res is not None and self.me.inspect and self.me.inspect[-1].get("reply") == res.reply:
            self.me.inspect[-1]["spoken"] = "\n".join(aloud)
            self.me.emit("info", {"n": self.me.inspect[-1]["n"]})
        if getattr(res, "guarded", ""):
            print(c(_w("  (message guard: her line came out as only ") + repr(res.guarded)
                    + _w("; she was asked again for a real message)"), "yellow"))
        if getattr(res, "cut_short", ""):
            print(c(_w(f"  (the model server stopped her partway, so her reply ends there: {res.cut_short})"), "yellow"))
        if getattr(res, "audio_left_out", False):
            print(c(_w("  (that was too long to fit with her context as full as it was, so she got your words "
                    "without the audio this once; she's tidying up now)"), "yellow"))
        if interrupted:
            if speaking:
                self.voice.stop()
            print(c("  (stopped)", "yellow"))
        if not res.reply:
            print(c(_w(f"  ({self.me.name} didn't say anything; she may have run out of room while thinking)"), "yellow"))
        if self.show_stats:
            print(fmt_stats(res, self.me.n_ctx) + (c(extra_stats, "gray") if extra_stats else ""))

        reason = self.me.cues.rest_reason(res.reply or "")
        if reason is not None and not self.me.resting:
            self.start_rest(reason, res.reply)
        loop = self.me.looping()
        action = str(self.me.cfg["conversation"].get("loop_guard_action", "reset")).lower()
        if loop and action == "heat":
            n = self.me.heat_up(loop)
            tier = (self.me.cfg.get("roam") or {}).get("heat_tier", "Blazing")
            print(c(_w(f"  ({self.me.name} seems stuck: {loop}. Turning up the heat: her next {n} replies are "
                    f"{tier}, to break out.)"), "gray"))
            loop = None
        elif loop and action == "off":
            loop = None
        if loop:
            print(c(_w(f"  ({self.me.name} seems stuck: {loop}. She's taking a soft reset in the background: "
                    "a memory of this stretch, then a fresh start.)"), "gray"))
            self.me.run_background("collecting herself", lambda: self.reset_and_report(loop))
        elif res.stale_cache:
            # What stayed in her context isn't what she was sent (your audio, a memory taken back out,
            # or reasoning left out). Re-reading it now, while you type, keeps the next reply fast, and
            # measures her real context, without the audio, before deciding whether to tidy up.
            self.me.run_background("settling in", self.settle_then_check)
        else:
            reason = self.me.needs_rebake()
            if reason:
                print(c(_w(f"  ({self.me.name} will tidy up her memories in the background: {reason})"), "gray"))
                self.me.run_background("tidying up her memories", lambda: self.rebake_and_report(reason))
        return res

    def settle_then_check(self) -> None:
        """Runs in the background, lock held."""
        self.me.warm_up()
        reason = self.me.needs_rebake()
        if reason:
            print(c(_w(f"\n  ({self.me.name} is tidying up her memories in the background: {reason})"), "gray"))
            self.me.status = "tidying up her memories"
            self.rebake_and_report(reason)

    # ------------------------------------------------------------ her voice

    def interrupt(self) -> None:
        """The interrupt key: runs on the key's own thread, so it cuts in even mid-reply."""
        if self.me.lock.locked():
            self.me.interrupt.set()            # stops her writing; what she'd said so far is kept
        if self.voice:
            self.voice.stop()

    def cut_in(self) -> None:
        """You started talking (typed, or turned the mic on): she stops speaking (speech.stop_when_you_talk)."""
        if self.voice and self.voice.speaking and self.me.cfg["speech"].get("stop_when_you_talk", True):
            self.voice.stop()

    def show_voice(self) -> None:
        v = self.voice
        if not v:
            warn("Her voice is off (speech.enabled in config\\config.json, or it isn't installed: run install.bat).")
            return
        if v.state == "starting":
            info("Her voice is still loading.")
            return
        if not v.ready():
            warn(f"Her voice isn't available: {v.problem}")
            return
        info(f"Her voice: {v.describe()}. {'On' if v.enabled else 'Off (/speak)'}.")
        t = v.test("Hello! This is how fast my voice comes together.")
        if t.get("error"):
            warn(f"Voice test failed: {t['error']}")
        elif t.get("audio_s"):
            rtf = t["make_s"] / t["audio_s"]
            print(c(_w(f"  {t['audio_s']:.1f}s of speech made in {t['make_s']:.2f}s (RTF {rtf:.2f}; under 1 keeps up "
                    f"with her talking). Network attempts blocked: {t.get('net_attempts', 0)}."), "gray"))

    def rebake_and_report(self, reason: str) -> None:
        out = self.me.rebake(reason)
        self.show_rebake(out, "She tidied up her memories")

    def reset_and_report(self, reason: str) -> None:
        out = self.me.soft_reset(reason)
        self.show_rebake(out, "Soft reset: she wrote a memory and started fresh")

    def do_soft_reset(self) -> None:
        self.wait_if_busy()
        info("Soft reset: she writes a memory of this stretch, then starts fresh without re-reading it...")
        with self.me.lock:
            out = self.me.soft_reset("asked for")
        self.show_rebake(out, "Done")
        self.me.run_background("waking up", self.me.warm_up)

    def show_rebake(self, out: dict, headline: str) -> None:
        print(c(f"\n  --- {headline} ---", "magenta"))
        if out["episode"]:
            print(c(_w("  She wrote down:\n  "), "magenta") + framing.clip(out["episode"]["text"], 900))
        if out["thought"]:
            print(c(_w("\n  Then, to herself:\n  "), "gray") + c(framing.clip(out["thought"], 700), "gray"))
            print(c(_w(f"  ({self.me.name} will bring this into her next reply.)"), "gray"))
        if out.get("crowded"):
            warn(f"Heads up: {out['crowded']}.")
        if self.at_prompt:                      # this was printed in the background, over the prompt
            print(self.prompt, end="", flush=True)

    def show_mem(self) -> None:
        res = self.me.last_result
        if not res:
            print("  Nothing yet.")
            return
        if not res.notes:
            print("  Nothing extra came to mind on the last turn.")
        memory_given = {d.get("given") for d in res.recalled}
        for n in res.notes:
            if n not in memory_given:
                print(c("  " + n, "cyan"))
        placement = self.me.cfg["memory"].get("recall_placement", "in_chat")
        tiers = self.me.tiers()
        for d in res.recalled:
            when = (framing.date_label(d["ts"]) + ", " + framing.ago(d["ts"])) if d.get("ts") else "undated"
            print(c(f"\n  Memory ({d['kind']}, {when}) - {d.get('tier', '?')}, score {d['score']} on: "
                    f"{', '.join(d['hits'])}", "magenta"))
            if d["kind"] == "episode":
                print("  " + " ".join(d["text"].split()))
            else:
                if d.get("user_text"):
                    print(c(f"  {self.me.user}: ", "cyan") + " ".join(d["user_text"].split()))
                if d.get("companion_text"):
                    print(c(f"  {self.me.name}: ", "magenta") + " ".join(d["companion_text"].split()))
            print(c(_w("  What she was given:"), "gray"))
            print(c("  " + d.get("given", ""), "cyan"))
            print(c("  (seen for that reply only, then taken back out)" if placement == "this_turn_only"
                    else "  (stays in her context until she next tidies up)", "gray"))
        if res.recalled:
            print(c(f"  (tiers: faint from {tiers['faint']:g}, medium from {tiers['medium']:g}, strong from "
                    f"{tiers['strong']:g}; memory.tiers in config.json)", "gray"))
        for info_ in res.called:
            what = {"resting": "something, too soon after her last lookup", "last": "the memory from her previous turn",
                    "this turn": "more of the memory that came to mind",
                    "general": "whatever's being talked about", "specific": f'"{info_["topic"]}"'}[info_["mode"]]
            print(c(_w(f"\n  She looked up {what}{' (deep)' if info_['deep'] else ''}: "
                    f"{len(info_['found'])} found. What came back to her (kept in her context):"), "magenta"))
            print(c("  " + info_["block"].replace("\n", "\n  "), "cyan"))
        if res.thought:
            print(c(_w("  Her thinking: ") + framing.clip(res.thought, 400), "gray"))

    def on_recall(self, info_: dict) -> None:
        """She looked something up mid-reply: a quiet marker where it happened (details in /mem)."""
        n = len(info_["found"])
        print(c(f" (remembering... {n} found)" if n else " (remembering... nothing)", "gray"), end="", flush=True)

    def on_look(self, info_: dict) -> None:
        """She looked through her camera mid-reply: a quiet marker where it happened."""
        text = (" (looking...)" if info_["saw"] else
                " (looking... camera private)" if info_["camera"] == "private" else
                f" (looking... no picture: {info_.get('problem', 'camera unavailable')})")
        print(c(text, "gray"), end="", flush=True)

    CAMERA_INFO = {
        "private": "Camera PRIVATE: closed. She can't see anything, and [look] gets her nothing.",
        "manual": "Camera MANUAL [LOOK]: on standby. She writes [look] when she wants to see, and gets a picture "
                  "right then, for that reply only.",
        "auto": "Camera AUTO [CAM]: every message you send comes with a picture from the camera, for that "
                "reply only. (The camera stays open, so its light stays on.)",
    }

    def switch_camera(self, mode: str | None = None) -> str:
        cam = self.me.camera
        mode = self.me.set_camera_mode(mode or cam.next_mode())
        msg = self.CAMERA_INFO[mode] + " Nothing is ever saved. She'll hear about it on her next turn."
        if mode != "private":
            msg += f" ({cam.problem}.)" if cam.problem else ""
        return msg

    def show_sent(self, which: str = "") -> None:
        sent = self.me.last_sent
        if not sent:
            print("  Nothing sent yet this session.")
            return
        tok = sent["tokens"]
        print(c(f"  Sent {sent['ts']}: {len(sent['prompt'])} characters, {tok['cached']} tokens from cache, "
                f"{tok['read_new']} read new, {tok['generated']} generated"
                + (f", first word after {sent['ttft_s']}s" if sent["ttft_s"] is not None else ""), "gray"))
        shown = sent["your_turn_as_sent"] if which == "last" else sent["prompt"]
        print(c("  " + "-" * 60 + (" your last turn, as she received it" if which == "last" else " the whole prompt"), "gray"))
        for line in shown.split("\n"):
            if line.startswith(gemma.TURN_START):
                print(c(line, "yellow", "bold"))      # where each turn starts: system, user, model
            elif line.startswith("(") and line.endswith(")"):
                print(c(line, "cyan"))                # her awareness: time, memories, lore, thoughts
            else:
                print(line)
        print(c("  " + "-" * 60 + " what she generated, raw (markers and all)", "gray"))
        print(sent["raw_output"] or c("(nothing)", "yellow"))
        print(c("  " + "-" * 60, "gray"))
        if sent["your_turn_as_kept"] != "(same as sent)":
            print(c(_w("  Kept in her context afterwards (audio and any this-turn-only memory taken out):"), "gray"))
            print(c("  " + sent["your_turn_as_kept"].replace("\n", "\n  "), "gray"))
        print(c("  Saved in data\\run\\last_sent.json (everything, including request settings) and "
                "last_sent.txt (easy to read). Both are overwritten each turn.", "gray"))

    def show_memories(self) -> None:
        eps = self.me.episodes.all()
        if not eps:
            print(_w("  No memories yet. Import her Z-Waif summaries, or chat until her first rebake."))
            return
        for e in eps[-6:]:
            when = framing.date_label(e["ts"]) if e.get("ts") else "undated"
            src = "from Z-Waif" if e["source"] == "zwaif-summary" else "written in Z-Arc"
            print(c(f"\n  {when} ({src})", "magenta"))
            print("  " + framing.clip(e["text"], 500))
        print(c(_w(f"\n  {len(eps)} memories in total; the last {self.me.cfg['memory']['summary_episodes']}"
                   " are in her system prompt, the rest come to mind when relevant."), "gray"))

    def do_rebake(self) -> None:
        self.wait_if_busy()
        info("Writing a memory and starting a fresh epoch...")
        with self.me.lock:
            out = self.me.rebake("asked for")
        self.show_rebake(out, "Done")

    def show_thoughts(self) -> None:
        every = [e for e in self.me.log.iter_all() if e.get("type") == "thought"]
        before_reply = [e for e in every if e.get("kind") == "before_reply"]
        thoughts = [e for e in every if e.get("kind") != "before_reply"]
        if not thoughts:
            if before_reply:
                print(_w(f"  No quiet moments yet, but {len(before_reply)} time(s) she thought something "
                         "through before answering. Those are in the log too."))
                return
            print(_w(f"  {self.me.name} hasn't had a quiet moment yet. She writes one each time she "
                  "tidies up her memories (/rebake makes that happen now)."))
            return
        for e in thoughts[-5:]:
            print(c(f"\n  {framing.date_label(e.get('ts'))}", "magenta"))
            print("  " + c(framing.clip(e["text"], 600), "gray"))
        pending = self.me.epoch.pending_thought
        print(c(f"\n  {len(thoughts)} quiet moment(s), plus {len(before_reply)} time(s) she thought "
                "something through before answering."
                + (" The most recent quiet moment is waiting to reach her next reply."
                   if pending else ""), "gray"))

    # ------------------------------------------------------------ hearing

    def hear(self, take) -> None:
        """You sent a spoken message: finish the words while the last of your voice is read in, then reply."""
        h = self.hearing
        self.report_background()
        if self.me.resting:
            self.resting_notice()
            return
        game = self.game
        fort = bool(game and (game.playing() or getattr(game, "pad_on", False)))   # (you playing it counts too)
        if take.cut_off and not fort:
            print()
            warn(f"The mic was on for {self.me.cfg['voice'].get('max_utterance_s', 120)}s, so it's been sent "
                 "(voice.max_utterance_s).")
        print(c(f"\r  (sent {sum(len(p) for p in take.pieces) / 16000:.1f}s of voice, catching the last words...)", "gray"))
        r = h.finish(take)
        if r.get("quiet"):
            # Nobody talked (the speech gate found no voice): not a blank message, just quiet. Keep listening.
            print(c("  (quiet: no one talking; nothing sent)", "gray"))
            stopped = h.note_quiet()
            if stopped:
                warn(stopped)
            self.note_rearm(h.rearm())
            return
        h.quiets = 0                           # someone talked
        if r["blank"]:
            print(c("  (no words in that; nothing sent)", "gray"))
            stopped = h.note_blank()
            if stopped:
                warn(stopped)
            self.note_rearm(h.rearm())
            return
        h.blanks = 0
        if fort:
            # While she plays, her name is what calls her (whatever the name gate says); the rest is the fort.
            r["addressed"] = self.me.called(r["text"])
        if fort and not r["addressed"]:
            # She's playing: what she overhears goes to her game (only the newest bit), not to a murmur.
            print(c(f"(overheard while playing) {self.me.user}: ", "gray") + c(r["text"], "gray"))
            clip = None
            try:
                from ..hearing.audio import SR, wav_bytes
                samples = getattr(take, "samples", None)
                if samples is not None and len(samples):
                    clip = wav_bytes(samples[-int(float((self.me.cfg.get("game") or {}).get("fort_listen_s", 20)) * SR):])
            except Exception:
                clip = None
            game.mind.fort_heard(r["text"], self.me.user, clip)
            self.fort_heard = (self.fort_heard + [r["text"]])[-8:]
            self.note_rearm(h.rearm())
            return
        paused_game = False
        if game and game.playing() and r["addressed"]:
            game.pause("someone's talking to her")
            paused_game = True
        if game and game.active() and r["addressed"]:
            if self.fort_heard:
                self.me.add_pending_note("(While you played your game, you overheard around you: \""
                                         + " / ".join(self.fort_heard[-5:]) + "\")")
                self.fort_heard = []
        if r["addressed"]:
            print(c(f"{self.me.user} (voice): ", "cyan", "bold") + r["text"])
        else:
            print(c(f"(overheard) {self.me.user}: ", "gray") + c(r["text"], "gray"))
            # Semi-auto, as in Z-Waif: when she's only overhearing, the mic comes straight back on
            # and keeps recording while she murmurs; when she's answering you, it waits for her reply.
            self.note_rearm(h.rearm())
        heard = {"heard_seconds": r["heard_seconds"], "whisper_seconds": r["whisper_seconds"],
                 "whisper_device": h.whisper.device}
        extra = (f" | {r['heard_seconds']}s of voice in {r['pieces']} piece(s), "
                 f"Whisper {r['whisper_seconds']}s on the {h.whisper.device}")
        self.wait_if_busy()
        try:
            self.show_turn(lambda cb: self.me.voice_reply(take.turn, r["text"], r["addressed"], heard, **cb),
                           aside=not r["addressed"], extra_stats=extra)
        finally:
            if paused_game:
                game.resume()                  # back to her game once she's answered (not one you paused yourself)
        self.note_rearm(h.rearm())

    def start_rest(self, reason: str, said: str) -> None:
        """She wrote [rest]: she stops listening until she's woken (W or /wake), never by voice."""
        self.me.rest(reason, said)
        if self.hearing:
            self.hearing.semi = False
            if self.hearing.recording:
                self.hearing.discard()
        why = f": {reason}" if reason else ""
        print(c(_w(f"\n  ({self.me.name} is resting{why}. She's stopped listening; the mic and semi-auto are off. "
                "Press W (hotkeys unlocked) or type /wake when it's time.)"), "magenta"))

    def resting_notice(self) -> None:
        r = self.me.resting or {}
        why = f' ("{r["reason"]}")' if r.get("reason") else ""
        print(c(_w(f"  ({self.me.name} is resting{why} since {str(r.get('since', ''))[11:16]}. "
                "W or /wake wakes her; nothing reaches her until then.)"), "magenta"))

    def do_wake(self) -> None:
        if not self.me.resting:
            info(f"{self.me.name} isn't resting.")
            return
        secs = self.me.wake()
        info(f"{self.me.name} is awake (she rested {int(secs // 60)} min {int(secs % 60)} s). Her next reply "
             "knows she rested and what she said before, so she can tell you why.")

    def show_cues(self) -> None:
        cues = self.me.cues
        for kind, title in (("feeling", "Feelings (shade her voice from that sentence on; later, emotes)"),
                            ("sound", "Sounds (a clip for each comes with the soundboard)"),
                            ("action", "Actions")):
            group = cues.of_kind(kind)
            if not group:
                continue
            print(c(f"  {title}:", "gray"))
            for name, cue in group.items():
                v = cue.get("voice") or {}
                detail = (f"speed x{v.get('speed', 1.0)}, pitch {v.get('pitch', 0):+}, volume {v.get('volume', 0):+} dB"
                          if kind == "feeling" else "")
                if cue.get("resets_voice"):
                    detail = "back to her usual voice"
                if name == "rest" and self.me.resting:
                    detail = "she's resting now"
                syn = cue.get("synonyms") or []
                exact = c("  exact", "yellow") if cues.exact(name) else ""
                print(f"    [{name}]  {detail}{exact}" + (c(f"  (also {', '.join(syn[:5])})", "gray") if syn else ""))
        for p in cues.problems:
            warn(p)
        print(c(_w(f"  Each cue is a folder in config\\cues\\ (cue.json). Add or edit one, then /reload. "
                f"Hints in her prompt: {self.me.cfg['cues'].get('cue_hints', 'Automatic')}."), "gray"))
        if cues.unknown:
            used = ", ".join(f"[{k}] x{v}" for k, v in sorted(cues.unknown.items(), key=lambda kv: -kv[1]))
            print(c(_w(f"  Tags she used this session that mean nothing yet: {used}"), "yellow"))
        else:
            print(c("  No unknown tags this session.", "gray"))

    def gate_summary(self) -> str:
        ac = self.me.cfg["attention"]
        return f"ON for {', '.join(ac.get('gate_on') or []) or 'nothing'}" if ac.get("name_gate", True) else "off"

    def toggle_name_gate(self) -> str:
        ac = self.me.cfg["attention"]
        ac["name_gate"] = not ac.get("name_gate", True)
        if ac["name_gate"]:
            return (f"Name gate ON ({', '.join(ac.get('gate_on') or [])}): she answers only when her name is said, "
                    "and otherwise just overhears and murmurs to herself.")
        return "Name gate OFF: she answers everything."

    def note_rearm(self, rearmed: bool) -> None:
        if rearmed:
            key = "Right Ctrl" if self.hotkeys and self.hotkeys.bound and not self.hotkeys.locked else "/mic"
            print(c(f"  (mic back on: recording. {key} sends it)", "gray"))

    def on_hearing_event(self, kind: str, data) -> bool:
        """Returns True if something was printed (so the prompt is shown again)."""
        h = self.hearing
        if kind == "heard":
            self.hear(data)
            return True
        if kind == "recording":
            return False          # whoever turned it on has already said so
        if kind == "discarded":
            print(c("\r  (too short to send; nothing recorded)", "gray"))
            return True
        if kind == "hearing":
            if data == "ready":
                print()
                info(f"Hearing ready: {h.describe()}.")
            else:
                print()
                warn(f"Hearing unavailable: {h.problem}")
            for n in h.notes:
                print(c(f"  ({n})", "gray"))
            h.notes.clear()
            return True
        if kind == "hearing_error":
            print()
            warn(str(data))
            return True
        if kind == "voice":
            print()
            if data == "ready":
                info(f"Her voice is ready: {self.voice.describe()}.")
            else:
                warn(f"Her voice isn't available: {self.voice.problem}")
            return True
        if kind == "voice_error":
            print()
            warn(f"Voice: {data}")
            return True
        if kind == "voice_note":
            print()
            info(str(data))
            return True
        return False

    def on_key(self, action: str, value) -> None:
        print()
        if action == "hotkeys":
            info("Hotkeys LOCKED." if value else "Hotkeys UNLOCKED: " + (self.hotkeys.describe() if self.hotkeys else ""))
        elif action == "wake":
            self.do_wake()
        elif action in ("mic", "semi") and self.me.resting:
            self.resting_notice()
        elif action == "mic":
            if self.hearing and not self.hearing.recording:
                self.cut_in()
            info(self.hearing.toggle_mic() if self.hearing else "Hearing isn't set up.")
        elif action == "semi":
            info(self.hearing.toggle_semi() if self.hearing else "Hearing isn't set up.")
        elif action == "fort":
            # One tap from her game screen: everything set up for listening to the fort (or all off again).
            if self.me.resting:
                self.resting_notice()
            elif not self.hearing:
                info("Hearing isn't set up.")
            else:
                info(self.hearing.fort(not self.hearing.semi))
        elif action == "name_gate":
            info(self.toggle_name_gate())
        elif action == "lang":
            # Flips between Japanese and English (from auto, it goes to Japanese first).
            msg = self.set_lang("en" if self.lang() == "ja" else "ja")
            info({"ja": "Whisper: Japanese [JA].", "en": "Whisper: English [EN]."}.get(self.lang(), msg))
        elif action == "speak" and self.voice:
            self.voice.enabled = not self.voice.enabled
            if not self.voice.enabled:
                self.voice.stop()
            info("Her voice ON." if self.voice.enabled else "Her voice OFF: she writes, but doesn't speak.")
        elif action == "reset":
            self.do_soft_reset()
        elif action == "camera":
            info(self.switch_camera())
        self.confirm(action)

    def confirm(self, action: str) -> None:
        """A rumble on the controller: one buzz if what was toggled is now on, two if it's off."""
        if not self.controller:
            return
        if action == "camera":     # auto: one long buzz; manual: two short; private: three short
            mode = self.me.camera.mode()
            self.controller.buzz(True) if mode == "auto" else self.controller.buzz(None, 2 if mode == "manual" else 3)
            return
        state = {"mic": bool(self.hearing and self.hearing.recording),
                 "semi": bool(self.hearing and self.hearing.semi),
                 "fort": bool(self.hearing and self.hearing.semi),
                 "name_gate": bool(self.me.cfg["attention"].get("name_gate")),
                 "speak": bool(self.voice and self.voice.enabled),
                 "wake": not self.me.resting,
                 "lang": self.lang() == "ja"}.get(action)
        if state is not None:
            self.controller.buzz(state)

    # ------------------------------------------------------------ the loop

    def _read_input(self) -> None:
        """Reads typed lines on their own thread, one at a time: the next line is only asked for
        once the last one has been handled, so her reply never gets tangled with the prompt."""
        eofs = 0
        while True:
            self.input_ready.wait()
            self.input_ready.clear()
            try:
                self.at_prompt = True
                line = input(self.prompt)
                self.at_prompt = False
                eofs = 0
            except (EOFError, KeyboardInterrupt):
                self.at_prompt = False
                eofs += 1                 # Ctrl+C can surface here as a one-off EOF on Windows
                if eofs >= 3:
                    self.events.put(("eof", None))
                    return
                time.sleep(0.2)
                self.input_ready.set()
                continue
            self.events.put(("text", line))

    def run(self) -> None:
        print(_w(HELP))
        cap = self.me.context_cap()
        info(f"Talking as {self.me.user}. Careful mode {'ON' if self.thinking else 'off'}"
             + (f". She tidies up at {cap} tokens or {self.me.cfg['epoch']['rebake_every_exchanges']}"
                " exchanges." if cap else "."))
        if self.hearing:
            self.hearing.sink = self.events
            if self.hearing.ready():
                info(f"Hearing ready: {self.hearing.describe()}.")
            elif self.hearing.state == "loading":
                print(c("  (hearing is loading in the background...)", "gray"))
        if self.me.resting:
            self.resting_notice()
        if self.voice:
            self.voice.sink = self.events
            if self.voice.ready():
                info(f"Her voice is ready: {self.voice.describe()}.")
            elif self.voice.state == "starting":
                print(c(_w("  (her voice is loading in the background...)"), "gray"))
            elif self.voice.problem:
                warn(f"Her voice isn't available: {self.voice.problem}")
        cam_mode = self.me.camera.mode()
        print(c(f"  Camera: {cam_mode} (D-pad up or /camera to change; nothing is ever saved)", "gray"))
        if self.hotkeys:
            lock = "locked (tap ` then \\ to unlock)" if self.hotkeys.locked else "UNLOCKED"
            print(c(f"  Hotkeys {lock}: {self.hotkeys.describe()}", "gray"))
        threading.Thread(target=self._read_input, daemon=True).start()
        self.input_ready.set()
        try:
            while True:
                try:
                    kind, data = self.events.get(timeout=0.25)
                except queue.Empty:
                    self.refresh_status()
                    self.discord_notes()
                    continue
                except KeyboardInterrupt:
                    print(c("\n  (type /back to return to the menu)", "gray"))
                    continue
                try:
                    if kind == "eof":
                        return
                    if kind == "text":
                        try:
                            went = self.handle_line(data.strip())
                        finally:
                            self.release_game()
                        if went == "back":
                            return
                        if not self.hold_input:
                            self.input_ready.set()
                        continue
                    if kind == "discord_cmd":
                        try:
                            self.discord_command(data)
                        finally:
                            self.release_game()
                        print(self.prompt, end="", flush=True)
                        continue
                    if kind == "discord":
                        try:
                            self.from_discord(data)
                        finally:
                            self.release_game()
                        print(self.prompt, end="", flush=True)
                        continue
                    if kind == "web":
                        # Typed in her interface: handled like a typed line (commands too, except /back).
                        # The terminal's own prompt is left as it is, still waiting for you there.
                        print(c(f"\n{self.me.user} (screen): ", "cyan", "bold") + data)
                        if data.strip().lower() not in ("/back", "/quit", "/exit", "/q"):
                            try:
                                self.handle_line(data.strip())
                            finally:
                                self.release_game()
                        print(self.prompt, end="", flush=True)
                        continue
                    if kind == "key":
                        self.on_key(*data)
                        print(self.prompt, end="", flush=True)
                        continue
                    printed = self.on_hearing_event(kind, data)
                    if self.hold_input and kind in ("heard", "discarded"):
                        self.hold_input = False
                        self.input_ready.set()           # the typing thread draws the prompt
                    elif printed:
                        print(self.prompt, end="", flush=True)
                except KeyboardInterrupt:
                    print(c("\n  (cancelled)", "yellow"))
                    self.input_ready.set()
                except Exception as e:
                    err(str(e))
                    self.input_ready.set()
        finally:
            if self.hearing:
                self.hearing.shutdown()
                self.hearing.sink = None
            if self.voice:
                self.voice.stop()
                self.voice.sink = None
            set_title(f"Z-Arc - {self.me.name}")

    def handle_line(self, line: str) -> str | None:
        if not line:
            return None
        if not line.startswith("/"):
            self.say(line)
            return None
        cmd = line[1:].split(" ", 1)[0].lower()
        if cmd in ("back", "quit", "exit", "q"):
            return "back"
        if cmd == "help":
            print(_w(HELP))
        elif cmd == "think":
            self.thinking = not self.thinking
            info("Careful mode ON: she'll take a moment over each answer"
                 if self.thinking else "Careful mode OFF: she answers normally")
        elif cmd == "mem":
            self.show_mem()
        elif cmd == "sent":
            self.show_sent(line[1:].split(" ", 1)[1].strip().lower() if " " in line else "")
        elif cmd == "memories":
            self.show_memories()
        elif cmd == "thoughts":
            self.show_thoughts()
        elif cmd == "rebake":
            self.do_rebake()
        elif cmd == "reset":
            self.do_soft_reset()
        elif cmd == "newline":
            cc = self.me.cfg["conversation"]
            cc["newline_cut"] = not cc.get("newline_cut")
            info("Newline cut ON: she stops at the end of her first line." if cc["newline_cut"]
                 else "Newline cut OFF: she can write several lines.")
        elif cmd == "reload":
            self.wait_if_busy()
            self.me.reload_persona()
            info("Persona and cues reloaded; fresh epoch started. Her next reply re-reads everything once.")
            self.me.run_background("waking up", self.me.warm_up)
        elif cmd == "stats":
            if self.me.last_result:
                print(fmt_stats(self.me.last_result, self.me.n_ctx))
            ep = self.me.epoch
            cap = self.me.context_cap()
            print(c(f"  epoch: {ep.new_exchanges} new + {ep.carried_exchanges} carried exchanges, "
                    f"~{ep.context_used} tokens in context"
                    + (f" (tidies up at {cap})" if cap else ""), "gray"))
        elif cmd in ("asterisks", "asterisk"):
            cc = self.me.cfg["conversation"]
            words = (line[1:].split(" ", 1)[1].strip().lower() if " " in line else "").split()
            current = (cc.get("asterisk_filter") or "off").lower()
            nums = [w for w in words if w.isdigit()]
            mode_word = next((w for w in words if w in ("off", "strip", "drop")), None)
            if nums:                                   # /asterisks 4: keep her first 4 pairs, filter the rest
                cc["asterisk_keep"] = int(nums[0])
                cc["asterisk_filter"] = mode_word or (current if current != "off" else "strip")
            elif mode_word:
                cc["asterisk_filter"] = mode_word
            else:
                cc["asterisk_filter"] = "off" if current != "off" else "strip"
            mode, keep = cc["asterisk_filter"], int(cc.get("asterisk_keep", 0))
            allowance = (f" Her first {keep} asterisk pair{'s' if keep != 1 else ''} in each reply stay as she "
                         f"wrote {'them' if keep != 1 else 'it'}; only the ones after that are filtered."
                         if keep and mode != "off" else "")
            info({"off": "Asterisk filter OFF: her replies come through as she writes them.",
                  "strip": "Asterisk filter ON: the * characters are taken out of her replies (and the memories "
                           "she writes) as they arrive, before anything sees or saves them. The words between "
                           "them stay, and are spoken.",
                  "drop": "Asterisk filter ON (drop): asterisks and the words between them are taken out of "
                          "her replies (and the memories she writes) as they arrive."}[mode]
                 + allowance + " Until restart; conversation.asterisk_filter and asterisk_keep keep it.")
        elif cmd == "soundboard":
            board = self.me.soundboard
            sbc = self.me.cfg.setdefault("soundboard", {})
            arg = line[1:].split(" ", 1)[1].strip().lower() if " " in line else ""
            n = board.scan()
            if arg != "list":
                sbc["enabled"] = not sbc.get("enabled", False)
                if self.me.epoch:                     # she's told on her next turn: no re-read needed
                    ep = self.me.epoch
                    ep.set(pending_notes=list(ep.data.get("pending_notes") or []) + [board.switched_note()])
                    ep.save()
            names = ", ".join(board.names()) or "none yet"
            info(f"Soundboard {'ON' if sbc.get('enabled') else 'OFF'}. {n} sound(s) in config\\soundboard: {names}."
                 + (" She'll hear about it on her next turn." if arg != "list" else "")
                 + ("" if self.voice and self.voice.ready() else " (Her voice isn't running, so nothing will play.)"))
        elif cmd == "camera":
            arg = line[1:].split(" ", 1)[1].strip().lower() if " " in line else ""
            if arg == "test":
                info("Taking one test picture...")
                info(self.me.camera.test())
            elif arg == "reconnect":
                info("Reconnecting the camera...")
                info(self.me.camera.reconnect())
            elif arg in ("", "private", "manual", "auto"):
                info(self.switch_camera(arg or None))
                self.confirm("camera")
            else:
                info("/camera cycles private -> manual -> auto. Or /camera private, /camera manual, "
                     "/camera auto, /camera test, /camera reconnect.")
        elif cmd == "recalltoggle":
            mc = self.me.cfg["memory"]
            arg = line[1:].split(" ", 1)[1].strip().lower() if " " in line else ""
            if arg.startswith("auto"):
                mc["auto_recall"] = not mc.get("auto_recall", True)
            elif arg.startswith("look"):
                mc["lookups"] = not mc.get("lookups", True)
            else:
                on = not (mc.get("auto_recall", True) or mc.get("lookups", True))
                mc["auto_recall"] = mc["lookups"] = on
            auto, look = mc.get("auto_recall", True), mc.get("lookups", True)
            info(f"Memories coming to mind on their own: {'ON' if auto else 'OFF'}. Her [recall] lookups: "
                 f"{'ON' if look else 'OFF'}. (Until restart; memory.auto_recall / memory.lookups keep it.)"
                 + ("" if auto or look else " Her memories are safe; she just isn't reminded of them."))
        elif cmd in ("colors", "colours"):
            for name in ("gray", "slate", "silver", "offwhite", "lavender", "sky", "mint", "peach", "cyan", "magenta", "yellow"):
                print("    " + c(f"[excited] {name}", name))
            print(c(_w(f"  Her [tags] are {self.me.cfg.get('display', {}).get('tag_color', 'silver')}: display.tag_color "
                    "in config.json, then restart."), "gray"))
        elif cmd == "wake":
            self.do_wake()
        elif cmd == "cues":
            self.show_cues()
        elif cmd in ("mic", "semi") and self.me.resting:
            self.resting_notice()
        elif cmd == "lang":
            arg = line[1:].split(" ", 1)[1].strip().lower() if " " in line else ""
            w = self.hearing.whisper if self.hearing else None
            if not w:
                warn("Whisper isn't loaded.")
            elif not arg:
                info(f"Whisper language: {w.language or 'auto'}. /lang auto, /lang en, /lang ja ...")
            else:
                info(self.set_lang(arg))
        elif cmd == "spoken" and not self.hearing:
            info(self.toggle_name_gate())
        elif cmd in ("mic", "semi", "spoken", "hearing"):
            if not self.hearing:
                warn("Hearing is off (voice.enabled in config\\config.json).")
            elif cmd == "mic":
                was_recording = self.hearing.recording
                if not was_recording:
                    self.cut_in()
                info(self.hearing.toggle_mic())
                self.hold_input = was_recording and not self.hearing.recording
            elif cmd == "semi":
                info(self.hearing.toggle_semi())
            elif cmd == "spoken":
                info(self.toggle_name_gate())
            else:
                h = self.hearing
                info(f"Hearing: {h.describe()}. {'Recording' if h.recording else 'Not recording'}, semi-auto "
                     f"{'ON' if h.semi else 'off'}, name gate {self.gate_summary()}.")
                w = h.whisper
                if w:
                    lang = w.language if w.language and w.language.lower() != "auto" else "detected per piece"
                    print(c(f"  Whisper language: {lang} (/lang to change). Repeat loops caught and removed: {w.loops}.", "gray"))
                    if w.recent:
                        print(c(f"  Last transcripts came out in: {', '.join(w.recent)}", "gray"))
                    hints_on = self.me.cfg["voice"].get("name_hints", True) and w.hints_ok
                    print(c("  Name hints (yours, hers, the lorebook's): "
                            + ("sent, Whisper is writing English" if hints_on and w.english()
                               else "off" if not hints_on else "not sent, Whisper isn't writing English"), "gray"))
                    if w.stuck:
                        print(c(f"  (Whisper had remembered the language {w.stuck} from an earlier piece; "
                                "it's cleared before each one now)", "gray"))
                    for p in w.problems:
                        print(c(f"  ({p})", "gray"))
        elif cmd == "speak":
            if not self.voice:
                self.show_voice()
            else:
                self.voice.enabled = not self.voice.enabled
                if not self.voice.enabled:
                    self.voice.stop()
                info("Her voice ON." if self.voice.enabled else "Her voice OFF: she writes, but doesn't speak.")
        elif cmd == "stop":
            self.interrupt()
            info("Stopped.")
        elif cmd == "voice":
            self.show_voice()
        elif cmd == "hotkeys":
            if not self.hotkeys or not self.hotkeys.bound:
                warn("Hotkeys aren't available" + (f": {'; '.join(self.hotkeys.problems)}" if self.hotkeys else "."))
            else:
                self.hotkeys.locked = not self.hotkeys.locked
                self.on_key("hotkeys", self.hotkeys.locked)
        else:
            warn(f"Unknown command /{cmd}. Type /help.")
        return None
