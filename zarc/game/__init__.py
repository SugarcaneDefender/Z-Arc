"""Activities: things she does on her own, between conversations.

Standard Edition ships none. Z-Arc's first activity was a handheld game she played by herself, reading the
game's memory and pressing buttons one turn at a time, while she overheard the room around her (her "fort
mode"). It lived here and was switched off before Standard Edition was made, and it isn't part of it. The
hooks it used (an activity that pauses while she talks, overheard speech going to it) are still in chat.py and
companion.py, idle, for whoever builds the next one.
"""

AVAILABLE = False


def retire_installed() -> list:
    """Nothing to retire in Standard Edition."""
    return []
