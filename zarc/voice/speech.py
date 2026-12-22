"""What she says out loud, and when: pure text logic, no audio.

- Text in *asterisks* is her narration and inner thinking: shown, never spoken. Except emphasis:
  a single word in asterisks in the middle of a sentence ("that's *so* cool") is spoken, since
  that's her stressing a word, not narrating. A lone action word (*smiles*, *nods*) stays narration.
- Text in [brackets] is a tag she makes up herself ([laugh], [sigh], [excited]...): never spoken.
  The tags are collected so later stages (a voice that can laugh, emotes, the soundboard) can act on them.
- Her reply is cut into sentences as it streams, so each can be spoken while the next is written.
"""

import re

TAG = re.compile(r"\[([^\[\]]{1,40})\]")

# Single words in asterisks that are always actions, never emphasis.
ACTION_WORDS = {"smiles", "smile", "nods", "nod", "laughs", "giggles", "grins", "sighs", "winks", "waves",
                "blushes", "shrugs", "chuckles", "pouts", "hums", "gasps", "beams", "frowns", "yawns",
                "stretches", "bows", "claps", "squeals", "huffs", "snickers", "gulps", "blinks", "pauses",
                "thinks", "ponders", "hugs", "giggle", "laugh", "sigh", "wink", "shrug", "gasp", "yawn"}
SPAN = re.compile(r"\*([^*\n]{1,300})\*")


def after_colon(before: str) -> bool:
    """The asterisk opens right after a colon ("the answer is: *yes, really*"). Only a colon outside
    asterisks counts: callers check it's an opening asterisk, so "*hmm: wait*" isn't caught."""
    return before.rstrip().endswith(":")


def is_emphasis(before: str, inner: str, max_words: int = 1, colon: bool = True) -> bool:
    """*word* is emphasis (spoken) when it sits inside a sentence (a word or comma right before it), is
    at most max_words words, and isn't an action word like *smiles*. Right after a colon, any length
    counts (speech.speak_after_colon): she uses that for stressing a whole phrase."""
    if not inner.strip() or inner != inner.strip():
        return False
    if re.sub(r"[^a-z]", "", inner.lower()) in ACTION_WORDS:
        return False
    if colon and after_colon(before):
        return True
    if max_words <= 0 or len(inner.split()) > max_words:
        return False
    prev = before.rstrip()
    return bool(prev) and (prev[-1].isalnum() or prev[-1] in ",'\"-")


def unwrap_emphasis(text: str, max_words: int = 1, colon: bool = True) -> str:
    """'that's *so* cool' -> 'that's so cool'; narration like '*smiles warmly*' is left alone."""
    if (max_words <= 0 and not colon) or "*" not in text:
        return text
    out, last = [], 0
    for m in SPAN.finditer(text):
        if text[:m.start()].count("*") % 2:
            continue                                  # this asterisk closes a span, it doesn't open one
        if is_emphasis(text[:m.start()], m.group(1), max_words, colon):
            out.append(text[last:m.start()] + m.group(1))
            last = m.end()
    return "".join(out) + text[last:]


def spoken_text(text: str, emphasis_words: int = 1, colon: bool = True) -> str:
    """The part of text that's actually said: no *narration*, no [tags], tidy spacing. A word in
    asterisks for emphasis is said (see is_emphasis)."""
    text = unwrap_emphasis(text, emphasis_words, colon)
    out, narrating, bracket = [], False, 0
    for ch in text:
        if ch == "*":
            narrating = not narrating
            out.append(" ")
            continue
        if ch == "[":
            bracket += 1
            continue
        if ch == "]" and bracket:
            bracket -= 1
            out.append(" ")
            continue
        if not narrating and not bracket:
            out.append(ch)
    said = re.sub(r"\s+", " ", "".join(out)).strip()
    said = re.sub(r"\s+([,.!?;:])", r"\1", said)
    return said if re.search(r"[A-Za-z0-9]", said) else ""


def tags_in(text: str) -> list:
    """Her [tags], in order (inside *narration* too: her cues work there)."""
    return [t.strip().lower() for t in TAG.findall(text)]


ENDERS = ".!?…"
ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "st", "vs", "etc", "jr", "sr", "prof", "mt", "no", "approx", "e.g", "i.e"}


class SentenceStream:
    """Feed streamed pieces; get back finished sentences (raw, markup and all).

    A sentence ends at . ! ? or ... followed by a space and then a capital letter (or more markup),
    or at a line break; never inside *narration* or a [tag], never after "Dr." and friends, and not
    at a trailing "..." that carries on in lower case ("Did the drywall... work out?").
    """

    def __init__(self):
        self.buf = ""

    def feed(self, piece: str) -> list:
        self.buf += piece
        done = []
        while True:
            cut = self._boundary()
            if cut is None:
                break
            sentence, self.buf = self.buf[:cut], self.buf[cut:].lstrip()
            if sentence.strip():
                done.append(sentence.strip())
        return done

    def flush(self) -> list:
        rest, self.buf = self.buf.strip(), ""
        return [rest] if rest else []

    def _boundary(self):
        narrating, bracket = False, 0
        b = self.buf
        for i, ch in enumerate(b):
            if ch == "*":
                narrating = not narrating
            elif ch == "[":
                bracket += 1
            elif ch == "]" and bracket:
                bracket -= 1
            if narrating or bracket:
                continue
            if ch == "\n":
                return i + 1
            if ch in ENDERS:
                j = i + 1
                while j < len(b) and (b[j] in ENDERS or b[j] in "\"')"):
                    j += 1
                if j >= len(b) or not b[j].isspace():
                    continue
                k = j
                while k < len(b) and b[k].isspace():
                    k += 1
                if k >= len(b):
                    return None                      # wait to see how the next word starts
                word = re.findall(r"[A-Za-z.]+$", b[:i])
                if ch == "." and word and word[0].lower().rstrip(".") in ABBREVIATIONS:
                    continue
                if b[k].islower():
                    continue
                return j
        return None
