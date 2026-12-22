"""DISABLED ON PURPOSE: rewriting imported memories into first person.

Imported Z-Waif history stays exactly as it was written, so nothing calls this module: it is
not in the menu or the import flow. It is kept for reference only. If it is ever turned back
on, revisions go through Episodes.revise(), which appends a new version and keeps the original.
"""

import re

from ..llm import gemma
from ..memory.episodes import Episodes


def mentions_self(text: str, name: str) -> bool:
    return re.search(rf"\b{re.escape(name)}('s)?\b", text) is not None


def rewrite_prompt(text: str, name: str, user: str, pronoun: str = "she") -> str:
    pronoun_pos = {"he": "his", "they": "their"}.get(pronoun, "her")
    return (
        f"Below is a memory note that {name} wrote about {pronoun_pos} own life. In places it talks about {name} in the "
        f"third person. Rewrite it so it is entirely in {name}'s own first-person voice: change every "
        f"third-person reference to {name} into \"I\", \"me\", \"my\". Keep everything else exactly the same: "
        f"the facts, the feelings, the names (including {user}) and the formatting. "
        f"Reply with only the rewritten note.\n\n---\n{text}\n---"
    )


def rewrite_first_person(client, cfg, ids=None) -> int:  # pragma: no cover - intentionally unused
    episodes = Episodes()
    name, user = cfg["companion_name"], cfg["user_name"]
    todo = [e for e in episodes.all()
            if e["source"] == "zwaif-summary" and (ids is None or e["id"] in ids)
            and "original" not in e and mentions_self(e["text"], name)]
    done = 0
    for e in todo:
        prompt = (gemma.system_turn("You carefully rewrite text exactly as instructed.")
                  + gemma.user_turn(rewrite_prompt(e["text"], name, user, cfg.get("companion_pronouns", "she"))) + gemma.MODEL_HEAD)
        res = client.complete(prompt, 900, extra={"temperature": 0.3})
        new = res.text.strip()
        if res.interrupted or len(new) < 0.5 * len(e["text"]):
            continue
        episodes.revise(e["id"], new, rewritten="first-person")
        done += 1
    return done
