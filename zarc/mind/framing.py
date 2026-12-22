"""How things reach her: written as her own senses and awareness, in second person.

Lines in parentheses are her awareness (time, memories, things she knows, her own thoughts).
The persona tells her this once. Everything else in a user turn is what someone said.
"""

import re
from datetime import datetime, timedelta

from ..memory.search import excerpt


def clip(text: str, limit: int) -> str:
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",.;:") + "..."


def part_of_day(hour: int) -> str:
    if 5 <= hour < 12:
        return "morning"
    if 12 <= hour < 17:
        return "afternoon"
    if 17 <= hour < 21:
        return "evening"
    return "night"


def clock(dt: datetime) -> str:
    return dt.strftime("%I:%M %p").lstrip("0")


def date_label(ts: str | None, now: datetime | None = None) -> str:
    if not ts:
        return "a while back"
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return "a while back"
    now = now or datetime.now()
    label = dt.strftime("%b %d").replace(" 0", " ")
    return label if dt.year == now.year else f"{label}, {dt.year}"


def humanize(delta: timedelta) -> str:
    minutes = delta.total_seconds() / 60
    if minutes < 90:
        return f"about {max(1, round(minutes))} minutes"
    hours = minutes / 60
    if hours < 36:
        return f"about {round(hours)} hours"
    days = hours / 24
    if days < 14:
        return f"about {round(days)} days"
    weeks = days / 7
    if weeks < 9:
        return f"about {round(weeks)} weeks"
    return f"about {round(days / 30)} months"


def time_note(now: datetime) -> str:
    day = now.strftime("%A")
    date = now.strftime("%B %d, %Y").replace(" 0", " ")
    return f"(It's {day} {part_of_day(now.hour)}, {date}, {clock(now)}.)"


def gap_note(delta: timedelta) -> str:
    return f"(It's been {humanize(delta)} since you last talked.)"


def thought_note(thought: str) -> str:
    return f"(Your thoughts from a little while ago: {clip(thought, 600)})"


def lore_note(entry: dict) -> str:
    # The name leads, since entries are written with the name as their heading ("Riley": "Is a goblin...").
    return f"(Something you know about {entry['name']}: {entry['text']})"


def memory_text(text: str, limit: int, style: str = "cutoff", hits=(), window: int = 12) -> str:
    """How much of a remembered text she is given. See memory.recall_excerpt in config."""
    text = " ".join(text.split())
    if style == "full":
        return text
    if style == "keywords":
        part = excerpt(text, hits, window)
        if part:
            return part
        limit = min(limit, 120)       # this side didn't match: just a glimpse of it
    return clip(text, limit)


def ago(ts: str | None, now: datetime | None = None) -> str:
    """When a memory is from, the way people say it: "earlier today", "3 weeks ago", "about 2 years
    ago". Undated memories (from Z-Waif logs without timestamps) are "a while back"."""
    if not ts:
        return "a while back"
    try:
        dt = datetime.fromisoformat(ts)
    except ValueError:
        return "a while back"
    now = now or datetime.now()
    days = (now.date() - dt.date()).days
    if days <= 0:
        return "earlier today"
    if days == 1:
        return "yesterday"
    if days < 7:
        return f"{days} days ago"
    if days < 14:
        return "last week"
    if days < 60:
        return f"{round(days / 7)} weeks ago"
    if days < 335:
        return f"about {round(days / 30.4)} months ago"
    years = days / 365.25
    if years < 1.5:
        return "about a year ago"
    return f"about {round(years)} years ago"


def and_list(items: list) -> str:
    items = [str(i) for i in items if i]
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + (", and " if len(items) > 2 else " and ") + items[-1]


def memory_note(doc: dict, user: str, tier: str = "medium", window: int = 12, hint: str = "",
                faint_note: str = "") -> str:
    """A memory as it comes to mind on its own, by how strongly it matched (memory.tiers):
      faint   only what it was about (its matched words) and when: a tip-of-the-tongue feeling
      medium  the parts around the words that brought it up
      strong  all of it
    hint (memory.recall_hint) ends medium and strong notes. A faint one is memory.faint_note, with
    {about} (its matched words, rarest first) and {when} filled in."""
    when = ago(doc.get("ts"))
    hits = list(doc.get("hits", ()))
    if tier == "faint":
        template = faint_note or "Faint memory exists for {about}. Use [recall] to see more."
        return "(" + template.replace("{about}", and_list(hits[:3]) or "something").replace("{when}", when) + ")"
    style = "full" if tier == "strong" else "keywords"
    tail = f" {hint.strip()}" if hint and hint.strip() else ""
    if doc["kind"] == "episode":
        return f"(A memory comes back to you, from {when}: {memory_text(doc['text'], 700, style, hits, window)}{tail})"
    said = doc.get("user_text") or ""
    you = doc.get("companion_text") or ""
    parts = []
    if said:
        parts.append(f'{user} said "{memory_text(said, 220, style, hits, window)}"')
    if you:
        parts.append(f'you said "{memory_text(you, 260, style, hits, window)}"')
    lead = f"This reminds you of something from {when}: " if doc.get("ts") else "This reminds you of a time when "
    return "(" + lead + " and ".join(parts) + "." + tail + ")"


def remembered(docs: list, user: str, about: str = "", window: list | None = None) -> str:
    """What she gets back when she asks to remember ([recall ...]): each memory in full, with when.
    window: for a deep recall, the exchanges around the memory, oldest first."""
    if not docs and not window:
        return f"Nothing comes back to you{' about ' + about if about else ''}."
    lines = []
    if window:
        lines.append(f"What you remember{' about ' + about if about else ''}, as it happened ({ago(window[0].get('ts'))}):")
        for d in window:
            if d.get("user_text"):
                lines.append(f'{user}: "{" ".join(d["user_text"].split())}"')
            if d.get("companion_text"):
                lines.append(f'You: "{" ".join(d["companion_text"].split())}"')
        return "\n".join(lines)
    lines.append(f"What comes back to you{' about ' + about if about else ''}:")
    for d in docs:
        when = ago(d.get("ts"))
        if d["kind"] == "episode":
            lines.append(f"- A memory from {when}: {' '.join(d['text'].split())}")
        else:
            bits = []
            if d.get("user_text"):
                bits.append(f'{user} said "{" ".join(d["user_text"].split())}"')
            if d.get("companion_text"):
                bits.append(f'you said "{" ".join(d["companion_text"].split())}"')
            lines.append(f"- From {when}: " + " and ".join(bits) + ".")
    return "\n".join(lines)


def narration_share(text: str) -> float:
    """How much of a reply is *asterisk narration* rather than speech (0 to 1). A word in asterisks
    for emphasis is speech."""
    from ..voice.speech import unwrap_emphasis
    text = unwrap_emphasis(text.strip())
    if not text:
        return 0.0
    inside, total, narrating = 0, 0, False
    for ch in text:
        if ch == "*":
            narrating = not narrating
            continue
        if not ch.isspace():
            total += 1
            inside += narrating
    return inside / total if total else 0.0


def name_in(text: str, spellings: list) -> bool:
    for name in spellings:
        if name and re.search(r"\b" + re.escape(name.strip()) + r"\b", text, re.IGNORECASE):
            return True
    return False


def voice_line(speaker: str | None) -> str:
    """How a spoken turn opens, before the audio. Neutral on purpose: whether it was said to her
    is only known once the words are transcribed (the name gate), after the audio is read in.
    No speaker (Settings -> Who's talking: No names) = "You hear: "."""
    return f"{speaker} says: " if speaker else "You hear: "


def transcript_note(text: str) -> str:
    return f'(The words, as you caught them: "{" ".join(text.split())}")'


def speech(speaker: str | None, text: str, channel: str) -> str:
    """What was said, and by whom. No speaker = no name (Who's talking: No names): "You hear: ...", with
    no guess at who said it (often several people are talking)."""
    text = text.strip()
    if not speaker:
        if channel == "overheard":
            return f"You overhear: {text}"
        if channel == "voice":
            return f"You hear: {text}"
        if channel == "system":
            return f"({text})"
        return f"Typed to you: {text}"
    if channel == "voice":
        return f"{speaker} says to you: {text}"
    if channel == "overheard":
        return f"You overhear {speaker} say: {text}"
    if channel == "system":
        return f"({text})"
    if channel == "discord":
        return f"{speaker} messages you on Discord: {text}"
    return f"{speaker} types to you: {text}"


def private_memory_prompt(user: str, since_excerpt: str | None) -> str:
    focus = (f' Focus on what happened after {user} said: "{clip(since_excerpt, 120)}"'
             if since_excerpt else "")
    return (
        "(A private moment, not part of the conversation. Nobody else will see this.)\n"
        "Write down your memory of the conversation above, in your own words." + focus + "\n"
        f"Write in first person (I, me, my) and call {user} by name. About one paragraph: what happened, "
        "what you two are doing, anything you felt, noticed or concluded, and anything you expect or hope "
        "for next. Use names and keywords so you can find this memory again later."
    )


def private_reflection_prompt(user: str) -> str:
    return (
        f"(A quiet moment to yourself. Not part of the conversation; {user} won't see this.)\n"
        "Let your mind wander over what has been happening. Write a few sentences of private thoughts, in "
        "first person: what's on your mind, anything you're curious about, or something you'd like to bring "
        "up later."
    )
