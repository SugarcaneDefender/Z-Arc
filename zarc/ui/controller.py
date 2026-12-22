"""A gamepad as Z-Arc's buttons: A mic, X semi-auto, Y name gate, B interrupt,
D-pad down Japanese/English (Whisper's language), D-pad up her camera (private, manual, auto).

Reads the gamepad through XInput, the driver Windows already has (xinput1_4.dll), so there's nothing
to install and nothing that talks to the network. Any XInput pad works: Xbox controllers, most PC pads,
and handhelds' built-in controllers. (Z-Arc grew up on an MSI Claw, whose controller is XInput in its
normal gamepad mode; in its "desktop mode" it acts as a mouse and keyboard and Z-Arc won't see it.)

Works whichever window has focus, like the keyboard hotkeys. A short rumble confirms each toggle:
one buzz for on, two quick ones for off, so you don't need to look at the screen.
"""

import ctypes
import sys
import threading
import time

BUTTONS = {"DPAD_UP": 0x0001, "DPAD_DOWN": 0x0002, "DPAD_LEFT": 0x0004, "DPAD_RIGHT": 0x0008,
           "START": 0x0010, "BACK": 0x0020, "LEFT_THUMB": 0x0040, "RIGHT_THUMB": 0x0080,
           "LB": 0x0100, "RB": 0x0200, "A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000}
DEFAULT_MAP = {"A": "mic", "X": "semi", "Y": "name_gate", "B": "interrupt", "DPAD_DOWN": "lang", "DPAD_UP": "camera"}
NAMES = {"mic": "mic", "semi": "semi-auto", "name_gate": "name gate", "interrupt": "interrupt",
         "reset": "soft reset", "wake": "wake her", "speak": "her voice on/off", "lang": "Japanese/English",
         "camera": "camera mode"}


# The pad as a Game Boy Advance's (libretro joypad ids), from when she had a game she could hand you the
# controller for (Back + Start). Unused in Standard Edition: kept for a future activity (see zarc/game).
TO_GAME = {"A": 8, "B": 0, "START": 3, "BACK": 2, "LB": 10, "RB": 11,
           "DPAD_UP": 4, "DPAD_DOWN": 5, "DPAD_LEFT": 6, "DPAD_RIGHT": 7}


def to_game(buttons: int, stick=(0, 0)) -> int:
    mask = 0
    for name, bit in TO_GAME.items():
        if buttons & BUTTONS[name]:
            mask |= 1 << bit
    x, y = stick
    dead = 12000
    if x < -dead: mask |= 1 << 6
    if x > dead: mask |= 1 << 7
    if y > dead: mask |= 1 << 4
    if y < -dead: mask |= 1 << 5
    return mask


class _Gamepad(ctypes.Structure):
    _fields_ = [("wButtons", ctypes.c_ushort), ("bLeftTrigger", ctypes.c_ubyte),
                ("bRightTrigger", ctypes.c_ubyte), ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short),
                ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short)]


class _State(ctypes.Structure):
    _fields_ = [("dwPacketNumber", ctypes.c_uint), ("Gamepad", _Gamepad)]


class _Vibration(ctypes.Structure):
    _fields_ = [("wLeftMotorSpeed", ctypes.c_ushort), ("wRightMotorSpeed", ctypes.c_ushort)]


class Controller:
    def __init__(self, cfg: dict, on_action):
        cc = cfg.get("controller") or {}
        self.on_action = on_action
        self.rumble_on = bool(cc.get("rumble", True))
        self.map = {}
        self.problems: list = []
        for button, action in (cc.get("buttons") or DEFAULT_MAP).items():
            if button.upper() in BUTTONS and action:
                self.map[BUTTONS[button.upper()]] = (button.upper(), action)
            elif action:
                self.problems.append(f"no controller button called {button}")
        self.xinput = None
        self.pad = None              # which of the 4 XInput slots the controller is in
        self.held = 0
        self._stop = threading.Event()
        self.game = None             # set by main.py: her game session (the controller can be handed to you)
        self.on_note = None          # set by main.py: where "you have the controller" messages go
        self._combo_since = None

    def start(self) -> bool:
        if sys.platform != "win32":
            self.problems.append("controller support is for Windows (XInput)")
            return False
        for dll in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
            try:
                self.xinput = getattr(ctypes.windll, dll)
                break
            except OSError:
                continue
        if not self.xinput:
            self.problems.append("Windows' XInput driver wasn't found")
            return False
        threading.Thread(target=self._loop, daemon=True).start()
        return True

    def stop(self) -> None:
        self._stop.set()

    def connected(self) -> bool:
        return self.pad is not None

    def describe(self) -> str:
        return ", ".join(f"{b} {NAMES.get(a, a)}" for b, a in self.map.values())

    def _read(self):
        """The buttons held right now, or None if no controller is connected."""
        state = _State()
        slots = [self.pad] if self.pad is not None else range(4)
        for i in slots:
            if self.xinput.XInputGetState(i, ctypes.byref(state)) == 0:
                self.pad = i
                return state.Gamepad.wButtons
        self.pad = None
        return None

    def _loop(self) -> None:
        missing_since = time.monotonic()
        while not self._stop.is_set():
            buttons = self._read()
            if buttons is None:
                self.held = 0
                time.sleep(1.0 if time.monotonic() - missing_since > 5 else 0.25)   # look for it now and then
                continue
            missing_since = time.monotonic()
            pressed = buttons & ~self.held          # just went down: one press, one action
            self.held = buttons
            g = self.game
            # Back + Start held for a second: the controller to her game, or back again.
            combo = BUTTONS["BACK"] | BUTTONS["START"]
            if g and buttons & combo == combo:
                if self._combo_since is None:
                    self._combo_since = time.monotonic()
                elif self._combo_since and time.monotonic() - self._combo_since > 1.0:
                    self._combo_since = 0          # once per hold
                    self.hand_over(not g.pad_on)
            else:
                self._combo_since = None
            if g and g.pad_on:
                emu = g.emu
                if emu:
                    emu.user = 0 if self._combo_since is not None else to_game(buttons, self.stick())
                time.sleep(0.008)
                continue
            for mask, (_, action) in self.map.items():
                if pressed & mask:
                    try:
                        self.on_action(action, None)
                    except Exception:
                        pass
            time.sleep(0.016)

    def stick(self):
        try:
            state = _State()
            if self.pad is not None and self.xinput.XInputGetState(self.pad, ctypes.byref(state)) == 0:
                return state.Gamepad.sThumbLX, state.Gamepad.sThumbLY
        except Exception:
            pass
        return 0, 0

    def hand_over(self, on: bool) -> None:
        """The controller to her game (on) or back to Z-Arc's buttons; a buzz says which."""
        g = self.game
        if not g:
            return
        msg = g.set_pad(on)
        self.buzz(g.pad_on)
        if msg and self.on_note:
            try:
                self.on_note(msg)
            except Exception:
                pass

    def buzz(self, on, times: int = 0) -> None:
        """One buzz for on, two short ones for off; or `times` short ones (the camera: 1 private... see chat)."""
        if not (self.rumble_on and self.xinput and self.pad is not None):
            return

        def run():
            if times:
                pattern = [(0.07, 0.08)] * (times - 1) + [(0.07, 0.0)]
            else:
                pattern = [(0.18, 0.0)] if on else [(0.07, 0.08), (0.07, 0.0)]
            for length, gap in pattern:
                self._vibrate(30000)
                time.sleep(length)
                self._vibrate(0)
                time.sleep(gap)
        threading.Thread(target=run, daemon=True).start()

    def _vibrate(self, speed: int) -> None:
        try:
            self.xinput.XInputSetState(self.pad, ctypes.byref(_Vibration(speed, speed)))
        except Exception:
            pass
