"""Separating her reasoning from her speech, live, without assuming what the model will do.

This model is not consistent about how it marks reasoning. All of these happen:

    <|channel>thought\n<channel|>Hello!                an empty channel, then speech
    <|channel>thought\nLet me see...<channel|>Hello!   real reasoning, then speech
    <think>Let me see...</think>Hello!                 plain think tags from reasoning training
    Let me see...<channel|>Hello!                      reasoning that never opened a marker
    Hello!                                             no markers at all
    <|channel>thought                                  a thought opened, then cut at its newline
    Hello! <|channel>thought\nhmm<channel|>Okay.        a thought opened partway through her words

An unfinished marker on its own (the newline cut stops her right after "<|channel>thought") is
plumbing, never speech: it is dropped rather than spoken. A marker partway through her words starts
a thought there; what came before it stays speech, and speech resumes after its closing marker.

So we never assume. The first few characters are held back, just long enough to tell whether an
opening marker is starting; after that the text either streams straight through as speech or
counts as reasoning until a closing marker arrives. Speech almost never starts with "<", so in
practice nothing is held back beyond the first character.

When reasoning turns up with no opening marker, its first words look like speech until the
closing marker appears. Whatever already went out as speech is reported through on_restart(text)
so the display can relabel it in place, rather than being repeated through on_thought: a terminal
cannot unprint, and repeating it would show the same words twice. Anything still held back has
not been seen, so it goes out as thinking normally. on_thought plus whatever on_restart reports
always adds up to what split_thought returns; the tests check that across every chunking.
"""

import re

# Each opener is (marker, needs_terminator). The channel form runs "<|channel>word\n", so it is
# complete only once its newline (or a closing marker) arrives; <think> stands on its own.
OPENERS = (("<|channel>", True), ("<think>", False))
CLOSERS = ("<channel|>", "</think>")
HOLD_LIMIT = 48                              # never hold back more than this while deciding
TAIL = max(len(c) for c in CLOSERS) - 1      # enough to catch a closer split across chunks
WORD = re.compile(r"\w*")


def find_open(text: str) -> tuple:
    """Looks for a leading opening marker.

    Returns (end, waiting): `end` is where the marker stops if one is definitely there, and
    `waiting` is True while more text could still complete one.
    """
    body = text.lstrip()
    lead = len(text) - len(body)
    for marker, needs_terminator in OPENERS:
        if not body.startswith(marker):
            continue
        if not needs_terminator:
            return lead + len(marker), False
        rest = body[len(marker):]
        end = lead + len(marker) + WORD.match(rest).end()
        after = text[end:]
        if after.startswith("\n"):
            return end + 1, False
        if any(after.startswith(c) for c in CLOSERS):
            return end, False
        if after == "" or any(c.startswith(after) for c in CLOSERS):
            return None, True        # waiting for the newline or a closing marker
        return end, False            # the marker ended; whatever follows is content
    if not body:
        return None, True
    return None, any(m.startswith(body) for m, _ in OPENERS)


def strip_open(text: str) -> str:
    """Removes a leading opening marker, which is plumbing rather than thinking."""
    end, _ = find_open(text)
    return text[end:] if end is not None else text


MARKER_RE = re.compile(r"<\|channel>[ \t]*(?:thought\b)?|<channel\|>|</?think>"
                       r"|</?(?:thought|thinking|response|tool_response)>")   # text look-alikes she sometimes types


def strip_markers(text: str) -> str:
    """Removes every thought-channel marker left anywhere in a text (and the lines they leave empty).
    For text that is kept or re-read: her replies, her memories, her prompt. Never for the log itself."""
    if not text or ("<" not in text):
        return (text or "").strip()
    out = MARKER_RE.sub("", text)
    out = "\n".join(line.rstrip() for line in out.split("\n"))
    out = re.sub(r"[ \t]{2,}", " ", out)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


def has_markers(text: str) -> bool:
    return bool(text) and MARKER_RE.search(text) is not None


def find_opener(text: str) -> int:
    """Position of the first opening marker anywhere in the text, or -1."""
    found = [at for at in (text.find(m) for m, _ in OPENERS) if at >= 0]
    return min(found) if found else -1


def find_close(text: str) -> tuple:
    """Position and length of the first closing marker, or (-1, 0)."""
    best, width = -1, 0
    for marker in CLOSERS:
        at = text.find(marker)
        if at >= 0 and (best < 0 or at < best):
            best, width = at, len(marker)
    return best, width


def _later(text: str) -> tuple:
    """Thoughts opened partway through her words: returns (thoughts, the words around them)."""
    i = find_opener(text)
    if i < 0:
        return "", text
    before, rest = text[:i], text[i:]
    end, _ = find_open(rest)
    if end is None:
        return "", before            # an unfinished marker at the very end: plumbing, dropped
    inner = rest[end:]
    at, width = find_close(inner)
    if at < 0:
        return inner.strip(), before  # opened and never closed: the rest is thought
    more, after = _later(inner[at + width:].lstrip())
    return "\n".join(t for t in (inner[:at].strip(), more) if t), before + after


def split_thought(raw: str) -> tuple:
    """Separates a finished reply into (her reasoning, what she actually says)."""
    end, waiting = find_open(raw)
    if end is None and waiting:
        return "", ""                # nothing but an unfinished marker (or nothing at all)
    opened = end is not None
    body = raw[end:] if opened else raw
    at, width = find_close(body)
    if not opened:
        i = find_opener(body)
        if i >= 0 and (at < 0 or i < at):
            thought, said = _later(body)
            return thought, said.strip()
    if at >= 0:
        more, said = _later(strip_open(body[at + width:].lstrip()).lstrip())
        return "\n".join(t for t in (body[:at].strip(), more) if t), said.strip()
    if opened:
        return body.strip(), ""      # she opened a thought and never finished it
    return "", body.strip()


class ReplySplitter:
    """Feeds streamed text to on_thought / on_reply, working out which is which as it goes."""

    def __init__(self, on_thought=None, on_reply=None, on_restart=None):
        self.on_thought = on_thought
        self.on_reply = on_reply
        self.on_restart = on_restart
        self.mode = "deciding"       # -> "thought" or "reply"
        self.after_close = False     # deciding right after a closing marker: a marker there is plumbing
        self.held = ""               # text held while deciding, or a part-formed closing marker
        self.spoken = ""             # what has gone out as speech, in case it turns out not to be

    def feed(self, piece: str) -> None:
        if self.mode == "deciding":
            self.held += piece
            self._decide()
        elif self.mode == "thought":
            self._think(piece)
        else:
            self._say(piece)

    def finish(self) -> None:
        """Flushes anything still held back when the reply ends."""
        text, self.held = self.held, ""
        if not text:
            return
        if self.mode == "thought":
            self._emit_thought(text)
        elif self.mode == "deciding" and find_open(text) == (None, True):
            return                    # only an unfinished marker: plumbing, not something she says
        else:
            self.mode = "reply"
            self._out(text)

    # ------------------------------------------------------------ internals

    def _decide(self) -> None:
        end, waiting = find_open(self.held)
        if end is not None and self.after_close:  # a marker straight after a closing one: plumbing
            rest, self.held = self.held[end:], ""
            self.after_close = False
            self.mode = "reply"
            self._say(rest.lstrip())
            return
        if end is not None:                       # a marker opened: reasoning may follow
            rest, self.held = self.held[end:], ""
            self.mode = "thought"
            if rest:
                self._think(rest)
            return
        if waiting and len(self.held) < HOLD_LIMIT:
            return
        text, self.held = self.held, ""
        if self.after_close:
            text = text.lstrip()                  # the space after a closing marker, wherever it fell
        self.after_close = False
        self.mode = "reply"
        self._say(text)

    def _hold_partial_close(self, markers=CLOSERS) -> str:
        """Returns the text safe to emit, keeping back a part-formed marker."""
        keep = next((k for k in range(min(TAIL, len(self.held)), 0, -1)
                     if any(c.startswith(self.held[-k:]) for c in markers)), 0)
        out, self.held = (self.held[:-keep], self.held[-keep:]) if keep else (self.held, "")
        return out

    def _think(self, piece: str) -> None:
        self.held += piece
        at, width = find_close(self.held)
        if at >= 0:
            before, after = self.held[:at], self.held[at + width:]
            self.held = ""
            self._emit_thought(before)
            self.mode = "deciding"
            self.after_close = True
            self.held = after.lstrip()
            self._decide()
            return
        self._emit_thought(self._hold_partial_close())

    def _say(self, piece: str) -> None:
        self.held += piece
        at, width = find_close(self.held)
        i = find_opener(self.held)
        if i >= 0 and (at < 0 or i < at):
            # A thought opens partway through her words: what came before is speech, the rest is
            # sorted out as at the start of a reply (an unfinished marker at the end is dropped).
            before, rest = self.held[:i], self.held[i:]
            self.held = ""
            self._out(before)
            self.mode = "deciding"
            self.after_close = False
            self.held = rest
            self._decide()
            return
        if at >= 0:
            # It was reasoning all along, just without an opening marker.
            before, after = self.held[:at], self.held[at + width:]
            self.held = ""
            # Whatever already went out as speech is reported for relabelling rather than
            # repeated; anything still held back has not been seen, so it goes out as thinking.
            shown, self.spoken = self.spoken, ""
            if shown:
                if self.on_restart:
                    self.on_restart(shown)
                else:
                    self._emit_thought(shown)
            self._emit_thought(before)
            self._out(after.lstrip())
            return
        self._out(self._hold_partial_close(CLOSERS + tuple(m for m, _ in OPENERS)))

    def _out(self, piece: str) -> None:
        if not piece:
            return
        self.spoken += piece
        if self.on_reply:
            self.on_reply(piece)

    def _emit_thought(self, piece: str) -> None:
        if self.on_thought and piece:
            self.on_thought(piece)
