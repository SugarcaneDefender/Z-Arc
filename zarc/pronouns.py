"""Her, him or them: the companion's pronouns (config "companion_pronouns": "she", "he" or "they"), chosen
in setup.

Z-Arc's own wording (menus, settings, notes in the console and in the interface) was written with "she"
and "her", because Z-Arc's first companion was a she. Rather than keep three copies of every sentence,
swap() turns that wording into his or theirs as it's shown. It only ever touches Z-Arc's own wording:
never anything said in a conversation, a memory, her card or the lorebook. (The interface does the same
in JavaScript: swapPronouns in face.html and setup.html. Keep the two in step.)

English makes this a little interesting:
  "her" is either "his" or "him" ("her voice" / "talk to her"), and "their" or "them". It's an object
    when what follows can't be a noun it owns: nothing, punctuation, or a word like "to", "a", "when".
  "they" takes plural verbs: "she answers" -> "they answer", "she's" -> "they're", "she has" -> "they have".
"""

import re

FORMS = {
    "she": {"she": "she", "her_pos": "her", "her_obj": "her", "hers": "hers", "herself": "herself"},
    "he": {"she": "he", "her_pos": "his", "her_obj": "him", "hers": "his", "herself": "himself"},
    "they": {"she": "they", "her_pos": "their", "her_obj": "them", "hers": "theirs", "herself": "themself"},
}
LABELS = {"she": "she/her", "he": "he/him", "they": "they/them"}

# What may follow "her" when it's an object ("show her a picture", "talk to her when..."), not an owner.
OBJECT_NEXT = set("""to and or a an the that this these those what when where while if as at in on for from with
by about up down out off back again too so but now then know first once feel go be more less anything something
nothing how why who which than into over through until before after yet also later here there whether away
around right straight one some all any every each is was are were will would can could should might must has
have had does did do doesn't don't isn't won't can't speak say tell see hear think""".split())
OBJECT_NEXT |= {"far", "close", "closer", "awake", "asleep", "alone", "warm", "quiet", "partway", "halfway"}
OBJECT_NEXT -= {"first"}
# Words that, after "her", always mean it's hers: "her first line", "her own voice", "her next reply".
OWNER_NEXT = set("""first last next own new old other whole usual only best favourite favorite very main
little recent latest""".split())
# ...and what comes before it, when "her" is then the one doing something: "let her finish", "hear her speak".
OBJECT_AFTER = set("""let lets letting make makes made help helps helped hear hears heard watch watches""".split())
# "she's" + one of these is "she has": "she's written" -> "they've written".
PARTICIPLE = re.compile(r"\s+(been|got|gotten|had|gone|written|done|said|made|found|lost|heard|thought|felt)\b",
                        re.I)       # (not "-ed" words: "she's nudged", "she's finished" read as "she is")
ADVERBS = {"also", "still", "only", "always", "never", "just", "really", "usually", "sometimes", "often", "then",
           "now", "already", "even", "simply", "quietly", "actually", "probably", "rarely"}
IRREGULAR = {"is": "are", "was": "were", "has": "have", "does": "do", "doesn't": "don't", "isn't": "aren't",
             "wasn't": "weren't", "hasn't": "haven't", "goes": "go"}

_WORD = re.compile(r"\b(she's|she'd|she'll|she|herself|hers|her)\b", re.I)


def form(cfg_or_value) -> str:
    v = cfg_or_value.get("companion_pronouns", "she") if isinstance(cfg_or_value, dict) else cfg_or_value
    v = str(v or "she").lower()
    return v if v in FORMS else "she"


def _case(src: str, word: str) -> str:
    if src.isupper() and len(src) > 1:
        return word.upper()
    return word[:1].upper() + word[1:] if src[:1].isupper() else word


def _plural_verb(w: str) -> str:
    low = w.lower()
    if low in IRREGULAR:
        return _case(w, IRREGULAR[low])
    if len(low) > 3 and low.endswith("ies"):
        return w[:-3] + "y"
    if len(low) > 3 and re.search(r"(ss|sh|ch|x|zz|o)es$", low):
        return w[:-2]
    if len(low) > 2 and low.endswith("s") and not low.endswith("ss") and not low.endswith("us"):
        return w[:-1]
    return w


def swap(text: str, pronoun: str = "she") -> str:
    p = form(pronoun)
    if p == "she" or not text:
        return text
    f = FORMS[p]
    out, pos = [], 0
    for m in _WORD.finditer(text):
        word, low = m.group(0), m.group(0).lower()
        out.append(text[pos:m.start()])
        pos = m.end()
        after = text[m.end():]
        if low == "she's":
            has = PARTICIPLE.match(after) is not None
            out.append(_case(word, ("they've" if has else "they're") if p == "they" else "he's"))
        elif low in ("she'd", "she'll"):
            out.append(_case(word, f["she"] + low[3:]))
        elif low == "she":
            out.append(_case(word, f["she"]))
            if p == "they":
                # the verb that follows (past an adverb or two) agrees with "they"
                mm = re.match(r"((?:\s+(?:%s))*)(\s+)([A-Za-z']+)" % "|".join(ADVERBS), after)
                if mm and mm.group(3).lower() not in ("can", "will", "would", "could", "should", "might", "must", "may"):
                    verb = _plural_verb(mm.group(3))
                    out.append(mm.group(1) + mm.group(2) + verb)
                    pos = m.end() + mm.end()
        elif low == "herself":
            out.append(_case(word, f["herself"]))
        elif low == "hers":
            out.append(_case(word, f["hers"]))
        else:   # her: whose, or whom?
            nxt = re.match(r"\s*([A-Za-z'-]+)", after)
            ends = re.match(r"\s*($|[.,;:!?()\[\]\"'—–-]|\n)", after)
            prev = re.search(r"([A-Za-z']+)\s*$", text[:m.start()])
            owner = nxt is not None and nxt.group(1).lower() in OWNER_NEXT
            obj = not owner and (bool(ends) or (nxt is not None and nxt.group(1).lower() in OBJECT_NEXT)) or \
                (not owner and prev is not None and prev.group(1).lower() in OBJECT_AFTER and nxt is not None
                 and not nxt.group(1).lower().endswith("s"))
            out.append(_case(word, f["her_obj"] if obj else f["her_pos"]))
    out.append(text[pos:])
    return "".join(out)


if __name__ == "__main__":
    tests = ["Her voice is ready.", "Talk to her", "She answers when you say her name.", "she's resting",
             "Show her a picture: she sees it with your next message.", "She also writes her own memories.",
             "She goes to sleep and wakes herself.", "the book is hers.", "Wake her", "She has room to talk.",
             "Her brain: Gemma", "She can't hear you."]
    for p in ("he", "they"):
        for t in tests:
            print(p, "|", swap(t, p))
