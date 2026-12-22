"""Global hotkeys, as in Z-Waif: locked when Z-Arc starts, unlocked with ` then \\ in quick order.

config/keybinds.json uses Z-Waif's own format, so a Z-Waif Keybinds.json can be copied over:
    [["GRAVE", "Input Lock 1"], ["BACKSLASH", "Input Lock 2"],
     ["RIGHT_CTRL", "Speak Toggle"], ["Q", "Semi Auto Chat"]]
Z-Arc's own additions: ["R", "Soft Reset"], ["RIGHT_ALT", "Interrupt"].

Interrupt works even while the hotkeys are locked: it only ever stops her, so it's always safe.

Uses the `keyboard` library (the same one Z-Waif used): local key hooks only, nothing sent anywhere.
Actions don't run here; they're handed to on_action, which queues them for the chat.
"""

import threading
import time

from ..jsonio import read_json

DEFAULT_BINDS = [["GRAVE", "Input Lock 1"], ["BACKSLASH", "Input Lock 2"],
                 ["RIGHT_CTRL", "Speak Toggle"], ["Q", "Semi Auto Chat"], ["R", "Soft Reset"],
                 ["RIGHT_ALT", "Interrupt"], ["W", "Wake"]]

# What each of Z-Waif's actions becomes here. None = not in Z-Arc (yet).
ACTIONS = {
    "Input Lock 1": "lock1", "Input Lock 2": "lock2",
    "Speak Toggle": "mic", "Semi Auto Chat": "semi",
    "Soft Reset": "reset", "Interrupt": "interrupt", "Wake": "wake",
    "Next": None, "Undo": None, "Autochat": None, "Autochat Sensitivity": None,
    "View Image": None, "Cancel Image": None, "Send Blank": None, "Toggle Hangout Mode": None,
}

# Key names the keyboard library may not know on every layout: try these next, then the raw key.
ALIASES = {"GRAVE": ["`", "~", 41], "BACKSLASH": ["\\", "|", 43], "RIGHT_CTRL": ["right ctrl", "right control"],
           "RIGHT_ALT": ["right alt", "alt gr", "right menu"]}
ALWAYS_ON = {"interrupt"}    # work even while locked

LOCK_WINDOW_S = 0.9          # Z-Waif's: the second lock key must follow the first within this


class Hotkeys:
    def __init__(self, keybinds_path, on_action, locked: bool = True):
        self.path = keybinds_path
        self.on_action = on_action
        self.locked = locked
        self.lock1_at = 0.0
        self.held = set()
        self.bound: list = []          # (key as typed, action)
        self.skipped: list = []        # actions from the file that Z-Arc doesn't have
        self.problems: list = []
        self.kb = None
        self._lock = threading.Lock()

    def binds(self) -> list:
        data = read_json(self.path) if self.path.exists() else None
        return data if isinstance(data, list) and data else DEFAULT_BINDS

    def start(self) -> bool:
        try:
            import keyboard
        except Exception as e:
            self.problems.append(f"the keyboard library isn't available ({e})")
            return False
        self.kb = keyboard
        for item in self.binds():
            if not (isinstance(item, list) and len(item) == 2):
                continue
            key, name = str(item[0]), str(item[1])
            action = ACTIONS.get(name, "unknown")
            if action is None or action == "unknown":
                self.skipped.append(name)
                continue
            for candidate in [key] + ALIASES.get(key.upper(), []):
                try:
                    keyboard.on_press_key(candidate, lambda e, a=action, k=key: self._press(a, k))
                    keyboard.on_release_key(candidate, lambda e, k=key: self.held.discard(k))
                    self.bound.append((key, name))
                    break
                except Exception:
                    continue
            else:
                self.problems.append(f"couldn't bind {key} ({name})")
        return bool(self.bound)

    def stop(self) -> None:
        if self.kb:
            try:
                self.kb.unhook_all()
            except Exception:
                pass

    def _press(self, action: str, key: str) -> None:
        if key in self.held:          # holding a key down repeats it; one press is one action
            return
        self.held.add(key)
        with self._lock:
            if action == "lock1":
                self.lock1_at = time.monotonic()
                return
            if action == "lock2":
                if time.monotonic() - self.lock1_at <= LOCK_WINDOW_S:
                    self.locked = not self.locked
                    self.lock1_at = 0.0
                    self.on_action("hotkeys", self.locked)
                return
            if self.locked and action not in ALWAYS_ON:
                return
        self.on_action(action, None)

    def describe(self) -> str:
        keys = {name: key for key, name in self.bound}
        parts = []
        if "Input Lock 1" in keys and "Input Lock 2" in keys:
            parts.append(f"{keys['Input Lock 1']} then {keys['Input Lock 2']} locks/unlocks")
        if "Speak Toggle" in keys:
            parts.append(f"{keys['Speak Toggle']} mic")
        if "Semi Auto Chat" in keys:
            parts.append(f"{keys['Semi Auto Chat']} semi-auto")
        if "Soft Reset" in keys:
            parts.append(f"{keys['Soft Reset']} soft reset")
        if "Interrupt" in keys:
            parts.append(f"{keys['Interrupt']} interrupt (always on)")
        if "Wake" in keys:
            parts.append(f"{keys['Wake']} wake her from a rest")
        return ", ".join(parts)
