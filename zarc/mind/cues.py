"""Her cues: the [tags] she writes that do something.

Every cue lives in its own folder, config/cues/<name>/cue.json, read when Z-Arc starts. Add a
folder and she has a new cue; edit one to change it; set "enabled": false to switch one off. The
folder is also where a cue's other parts will go: sound clips for [laugh], the emote Unity plays.

    {
      "kind": "feeling",                 feeling | sound | action | prune
      "enabled": true,
      "synonyms": ["excitedly", "thrilled"],     other ways she might write it
      "voice": {"speed": 1.08, "pitch": 1.0, "volume": 1.0},   feelings: speed x, pitch st, volume dB
      "exact": false,                    true: only the tag itself (or a synonym) triggers it, never a
                                         word inside a longer tag. Actions default to true.
      "emote": "",                       for the Unity body, later
      "hint": ""                         optional: a line in her system prompt about this cue
    }

Feelings are plain tags ([excited], [sad], [whisper]): one tag colours her voice now and drives an
emote later. A feeling colours the sentence it's in and the ones after it, until another feeling or
the end of her reply; a feeling with "resets_voice": true ([normal]) goes back to her usual voice.
Actions carry a value after a colon ([rest: I need a quiet minute]) and are backed by code.

Longer tags count too: a cue named inside one works ([an excited tone], [soft giggle]), unless the
cue is "exact" ([rest] is: [takes a break] must never put her to rest). cues.match_words turns
word matching off for every cue.

A "prune" cue is a tag she shouldn't be writing at all ([thought] before her narration): it's hidden
on screen and taken out of her new replies before they're saved (log, context, recall), so the habit
doesn't feed on itself. The log entry notes which were pruned. Nothing already in the log is touched.

Unknown tags are never an error: they're logged with the turn and counted, so you can see what she
reaches for (/cues) and make a folder for it.
"""

import re

from ..jsonio import read_json, write_json
from ..paths import CONFIG_DIR

CUES_DIR = CONFIG_DIR / "cues"
ACTIONS_IN_CODE = {"rest", "recall", "soundboard", "look"}   # actions Z-Arc knows how to carry out

# What a fresh install starts with (also shipped as folders in config/cues/).
DEFAULT_CUES = {
    "excited": {"kind": "feeling", "voice": {"speed": 1.08, "pitch": 1.0, "volume": 1.0},
                "synonyms": ["excitedly", "thrilled", "eager", "hyped"]},
    "happy": {"kind": "feeling", "voice": {"speed": 1.04, "pitch": 0.6, "volume": 0.5},
              "synonyms": ["happily", "cheerful", "cheerfully", "joyful", "smiling"]},
    "playful": {"kind": "feeling", "voice": {"speed": 1.05, "pitch": 0.8, "volume": 0.0},
                "synonyms": ["teasing", "teasingly", "mischievous", "giddy"]},
    "sad": {"kind": "feeling", "voice": {"speed": 0.90, "pitch": -1.0, "volume": -2.0},
            "synonyms": ["sadly", "melancholy", "down", "upset"]},
    "soft": {"kind": "feeling", "voice": {"speed": 0.95, "pitch": 0.0, "volume": -3.0},
             "synonyms": ["softly", "gently", "gentle", "quietly", "calm", "calmly"]},
    "whisper": {"kind": "feeling", "voice": {"speed": 0.92, "pitch": -0.3, "volume": -9.0},
                "synonyms": ["whispers", "whispering", "whispered"]},
    "serious": {"kind": "feeling", "voice": {"speed": 0.96, "pitch": -0.5, "volume": 0.0},
                "synonyms": ["seriously", "firm", "firmly"]},
    "nervous": {"kind": "feeling", "voice": {"speed": 1.06, "pitch": 0.5, "volume": -3.0},
                "synonyms": ["nervously", "shy", "shyly", "anxious", "flustered"]},
    "annoyed": {"kind": "feeling", "voice": {"speed": 1.04, "pitch": -0.6, "volume": 2.0},
                "synonyms": ["annoyance", "irritated", "grumpy", "frustrated", "huff"]},
    "normal": {"kind": "feeling", "voice": {"speed": 1.0, "pitch": 0.0, "volume": 0.0}, "resets_voice": True,
               "synonyms": ["neutral", "default"]},
    "laugh": {"kind": "sound", "synonyms": ["laughs", "laughing", "giggle", "giggles", "chuckle", "chuckles", "haha"]},
    "sigh": {"kind": "sound", "synonyms": ["sighs"]},
    "gasp": {"kind": "sound", "synonyms": ["gasps"]},
    "hum": {"kind": "sound", "synonyms": ["hums", "humming"]},
    "recall": {"kind": "action", "synonyms": ["remember", "remembering", "recalling", "recalls"],
               "hint": "Only when you really need a detail you can't remember, write [recall] (more of a "
                       "memory that just came to mind, or else whatever's being talked about), [recall: topic] "
                       "(something specific), or [recall: last] (the memory from your previous turn). Add deep "
                       "to see the conversation around it. Once is enough; what comes back is for you alone."},
    "thought": {"kind": "prune", "exact": True,
                "synonyms": ["thoughts", "thinking", "thinks", "inner thought", "inner thoughts", "internal",
                             "inner monologue", "action", "actions", "narration", "narrating"]},
    "soundboard": {"kind": "action", "synonyms": ["sound", "sfx"]},    # its prompt section: zarc/voice/soundboard.py
    "look": {"kind": "action", "synonyms": ["looks", "looking", "peek", "glance", "camera"]},   # zarc/sight/camera.py
    "rest": {"kind": "action", "synonyms": ["resting", "break", "nap"],
             "hint": "If you're overwhelmed or need a break, write [rest] (or [rest: why]). You'll stop listening "
                     "until {user} wakes you, and you can tell {user} why when you're back."},
}

TAG = re.compile(r"\[([^\[\]]{1,80})\]")


def write_defaults() -> int:
    """Creates config/cues/<name>/cue.json for any built-in cue whose folder is missing. Returns how many."""
    made = 0
    for name, spec in DEFAULT_CUES.items():
        path = CUES_DIR / name / "cue.json"
        if not path.exists():
            write_json(path, {"kind": spec["kind"], "enabled": True,
                              "exact": spec.get("exact", spec["kind"] in ("action", "prune")),
                              "synonyms": spec.get("synonyms", []),
                              **({"voice": spec["voice"]} if "voice" in spec else {}),
                              **({"resets_voice": True} if spec.get("resets_voice") else {}),
                              "emote": "", "hint": spec.get("hint", "")})
            made += 1
    return made


# Hints a build shipped before. A cue.json still holding one was never edited by you, so it's
# brought up to date (the same rule as config.json's changed defaults); anything you wrote is kept.
OLD_HINTS = {
    "recall": {
        "To remember something, write [recall] (about what's being said), [recall: topic] (something specific), "
        "or [recall: last] (the memory that just came to mind). Add deep to see the conversation around it: "
        "[recall: deep], [recall: last deep]. What comes back is for you alone; then carry on naturally.",
        "To remember something, write [recall] (more of a memory that just came to mind, or else whatever's "
        "being talked about), [recall: topic] (something specific), or [recall: last] (the memory from your "
        "previous turn). Add deep to see the conversation around it: [recall: deep], [recall: last deep]. "
        "What comes back is for you alone; then carry on naturally.",
    },
}


def update_hints() -> list:
    """Brings untouched built-in hints up to date. Returns the cues updated."""
    done = []
    for name, old in OLD_HINTS.items():
        path = CUES_DIR / name / "cue.json"
        data = read_json(path)
        if isinstance(data, dict) and data.get("hint") in old:
            data["hint"] = DEFAULT_CUES[name]["hint"]
            write_json(path, data)
            done.append(name)
    return done


def load_cues() -> tuple:
    """Reads every config/cues/*/cue.json. Returns (cues by name, problems)."""
    write_defaults()                # built-in cues added by an update appear (switch one off with "enabled": false)
    update_hints()
    cues, problems = {}, []
    for folder in sorted(p for p in CUES_DIR.iterdir() if p.is_dir()):
        data = read_json(folder / "cue.json")
        if not isinstance(data, dict):
            problems.append(f"config\\cues\\{folder.name} has no readable cue.json")
            continue
        if not data.get("enabled", True):
            continue
        kind = data.get("kind", "feeling")
        if kind == "action" and folder.name.lower() not in ACTIONS_IN_CODE:
            problems.append(f"[{folder.name}] is an action Z-Arc doesn't know how to do yet; skipped")
            continue
        cues[folder.name.lower()] = {**data, "kind": kind, "folder": str(folder)}
    return cues, problems


def tidy(text: str) -> str:
    """After tags are taken out: no doubled spaces, no space left before punctuation."""
    text = re.sub(r"(?<=\S) {2,}", " ", text)
    return re.sub(r"(?<=\S) +([!?.,;:])", r"\1", text).strip()


def parse(raw: str, synonyms: dict) -> tuple:
    """'[Excited]' -> ('excited', ''); '[rest: too much noise]' -> ('rest', 'too much noise')."""
    name, _, value = raw.partition(":")
    name = re.sub(r"[^a-z0-9 _-]", "", name.lower()).strip()
    return synonyms.get(name, name), value.strip()


class Cues:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.unknown: dict = {}          # this session: tag -> times she used it
        self.reload()

    def reload(self) -> None:
        self.cues, self.problems = load_cues()
        self.synonyms = {}
        for name, cue in self.cues.items():
            for s in cue.get("synonyms") or []:
                self.synonyms[str(s).lower()] = name

    @property
    def cc(self) -> dict:
        return self.cfg.get("cues", {})

    def found(self, text: str) -> list:
        """Every cue in text, in order, as (name, value). Tags inside *narration* count too."""
        return [self.resolve(t) for t in TAG.findall(text)]

    def resolve(self, raw: str) -> tuple:
        """The exact tag or a synonym first ([excited], [excitedly]). Failing that, a feeling or sound
        named inside a longer tag: [an excited tone] -> excited, [soft giggle] -> soft. Never a cue
        marked "exact" (actions by default): [takes a break] must not put her to rest. A word right
        after "not", "no", "without" or "never" doesn't count ([not sad at all] isn't sad)."""
        name, value = parse(raw, self.synonyms)
        if name in self.cues or not self.cc.get("match_words", True):
            return name, value
        words = re.findall(r"[a-z0-9_-]+", raw.lower())
        hits = []
        for i, w in enumerate(words):
            if i and words[i - 1] in ("not", "no", "without", "never"):
                continue
            cue = w if w in self.cues else self.synonyms.get(w)
            if cue and not self.exact(cue):
                hits.append(cue)
        feelings = [h for h in hits if self.cues[h]["kind"] == "feeling"]
        if feelings:
            return feelings[-1], ""      # [nervous but excited]: the last feeling named wins
        if hits:
            return hits[0], ""
        return name, value

    def exact(self, name: str) -> bool:
        """Whether only the tag itself (or a synonym) triggers this cue. Unset: actions yes, others no."""
        cue = self.cues[name]
        return bool(cue.get("exact", cue["kind"] in ("action", "prune")))

    def of_kind(self, kind: str) -> dict:
        return {n: c for n, c in self.cues.items() if c["kind"] == kind}

    def styles(self) -> dict:
        return {n: dict(c.get("voice") or {}) for n, c in self.of_kind("feeling").items()}

    def known(self, name: str) -> bool:
        return name in self.cues

    def note_unknown(self, text: str) -> list:
        """Logs (counts) the tags in her reply that mean nothing yet. Returns them."""
        odd = [n for n, _ in self.found(text) if n and not self.known(n)]
        for n in odd:
            self.unknown[n] = self.unknown.get(n, 0) + 1
        return odd

    def pruned(self, raw_tag: str) -> bool:
        """Whether a [tag] (its inside) is one she shouldn't be writing: hidden and kept out of context."""
        name, _ = self.resolve(raw_tag)
        return name in self.cues and self.cues[name]["kind"] == "prune"

    def prune(self, text: str) -> str:
        """Her text without pruned tags (anywhere, narration too), for what she re-reads."""
        if not self.of_kind("prune"):
            return text
        out, last = [], 0
        for m in TAG.finditer(text):
            if self.pruned(m.group(1)):
                out.append(text[last:m.start()].rstrip(" ") + (" " if m.start() and text[m.start() - 1] == " " else ""))
                last = m.end()
                while last < len(text) and text[last] == " ":
                    last += 1
        return tidy("".join(out) + text[last:]) if out else text

    def drop_extra(self, text: str, name: str, keep: int) -> str:
        """Removes every [name] tag after the first `keep` (anywhere), e.g. the [recall]s she
        writes once her one lookup for the reply is used. Only ever applied to a new reply."""
        seen, out, last = 0, [], 0
        for m in TAG.finditer(text):
            if self.resolve(m.group(1))[0] != name:
                continue
            seen += 1
            if seen > keep:
                out.append(text[last:m.start()].rstrip(" ") + (" " if m.start() and text[m.start() - 1] == " " else ""))
                last = m.end()
                while last < len(text) and text[last] == " ":
                    last += 1
        return tidy("".join(out) + text[last:]) if out else text

    def rest_reason(self, text: str) -> str | None:
        """None if she didn't ask to rest (or [rest] is switched off); otherwise her reason ("" if none)."""
        if "rest" not in self.cues:
            return None
        for name, value in self.found(text):
            if name == "rest":
                return value
        return None

    def style_after(self, sentence: str, current: dict | None) -> dict | None:
        """The voice style for this sentence: the last feeling tag in it, else whatever was set before."""
        if not self.cc.get("voice_shading", True):
            return None
        feelings = self.of_kind("feeling")
        for name, _ in self.found(sentence):
            if name in feelings:
                cue = feelings[name]
                current = None if cue.get("resets_voice") else dict(cue.get("voice") or {})
        return current

    def system_note(self, user: str) -> str:
        """cue_hints "Automatic": one short section in her system prompt, built from every enabled cue
        folder, so the list grows as cues are added. "Manual": nothing; write your own in persona.md."""
        if str(self.cc.get("cue_hints", "Automatic")).lower() != "automatic":
            return ""
        lines = []
        feelings = self.of_kind("feeling")
        if feelings and self.cc.get("voice_shading", True):
            names = ", ".join(f"[{n}]" for n, c in feelings.items() if not c.get("resets_voice"))
            resets = [f"[{n}]" for n, c in feelings.items() if c.get("resets_voice")]
            lines.append(f"Feeling tags colour how your voice sounds from there on: {names}."
                         + (f" {resets[0]} goes back to your usual voice." if resets else ""))
        for name, cue in self.cues.items():
            hint = (cue.get("hint") or "").strip()
            if hint:
                lines.append(hint.replace("{user}", user).replace("{name}", name))
        if not lines:
            return ""
        return ("## Your cues\nTags in [square brackets] are yours: never said aloud, only acted on. Use one "
                "only when it adds something; most replies need none. " + " ".join(lines))
