"""Her camera: three modes, cycled with D-pad up (or /camera).

    private  the camera is closed. She can't see anything. (The default.)
    manual   on standby: she writes [look] when she wants to see, and the picture comes back to her
             right away, mid-reply, the same way a [recall] does.
    auto     every message you send carries a picture from the camera.

Nothing is ever saved. A picture lives in memory for the one reply it belongs to and is then
dropped, like your audio: her context keeps only a note that she looked, and her log notes that
a picture was taken (never the picture itself).

Two ways to reach the camera (camera.source):
  "interface" (the default)  while her interface is open and showing, the page itself holds the camera,
             the way the Windows Camera app does (decoded by the graphics chip: smooth, quick to wake),
             and Z-Arc asks it for a still whenever she needs a picture. The moment the page is closed,
             minimised for a while, or can't get the camera, Z-Arc's own reader (below) takes over again.
  "python"   always Z-Arc's own reader.

Z-Arc's own reader uses OpenCV (no network, no telemetry) to read a plain USB webcam. The camera is opened when it's
first needed and kept open while it's in use (always in auto; in manual too with camera.keep_awake,
which keeps the camera awake so its focus and exposure are settled and a [look] is instant; else for
keep_open_s after a look in
manual), so its light is on exactly when it can see. Private closes it at once.
"""

import threading
import time

MODES = ("private", "manual", "auto")          # the order D-pad up cycles through


class Camera:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.cap = None
        self.frame = None              # the newest frame read (in memory only)
        self.frame_at = 0.0
        self.frames = 0                # frames read since it was opened (the first few are dark)
        self.last_used = 0.0
        self.problem = ""
        self.lock = threading.Lock()
        self.opening = threading.Lock()
        self.stop_reader = threading.Event()
        self.reader = None
        self.opened_at = 0.0
        self.failed_at = 0.0
        self.backend_shift = 0          # after a camera that opens but stays dark, try the other backend
        self.events: list = []         # "camera unplugged" / "camera back", for the chat window
        # Her interface holding the camera (camera.source "interface"): which page, when it last checked in,
        # and the pictures asked of it (request id -> [Event, (jpeg, size) or None, problem]).
        self.page_id = ""
        self.page_at = 0.0
        self.page_problem = ""
        self.page_waits: dict = {}
        self.page_n = 0
        self.on_page_request = None    # set by her interface: asks the page for a picture
        if self.mode() == "auto" or (self.mode() == "manual" and self.awake()):
            self.open_soon()
        threading.Thread(target=self._keeper, daemon=True).start()

    def wanted_open(self) -> bool:
        """Should the camera be open right now? Auto always; manual when it's kept awake."""
        if self.page_live():
            return False                                  # her interface has it
        mode = self.mode()
        return mode == "auto" or (mode == "manual" and self.awake())

    def _keeper(self) -> None:
        """Unplugging and plugging back in: if the camera should be open but isn't (it was pulled out,
        or wasn't there yet), try again every few seconds, so it comes back on its own when it's
        plugged in. A camera that stops sending pictures without saying so is treated as unplugged."""
        lost = False
        while True:
            time.sleep(float(self.cc.get("reconnect_s", 3)))
            try:
                if self.page_live():
                    if self.is_open():
                        self.close()                      # her interface has the camera now
                    continue
                if self.is_open() and self.frames and time.monotonic() - self.frame_at > 6:
                    self.problem = "the camera stopped sending pictures (unplugged?)"
                    self.drop()
                elif self.is_open() and not self.frames and time.monotonic() - self.opened_at > 6:
                    self.problem = "the camera opened but sent no pictures"
                    self.backend_shift += 1               # next time, ask Windows the other way
                    self.drop()
                if not self.wanted_open():
                    continue
                if not self.is_open():
                    if not lost and self.problem:
                        lost = True
                        self.events.append(f"Camera: {self.problem}. It reconnects by itself when it's plugged back in.")
                    if self.open() and lost:
                        lost = False
                        self.events.append("Camera: reconnected.")
            except Exception:
                pass

    @property
    def cc(self) -> dict:
        return self.cfg.setdefault("camera", {})

    def mode(self) -> str:
        m = str(self.cc.get("mode", "private")).lower()
        return m if m in MODES else "private"

    def awake(self) -> bool:
        """camera.keep_awake: hold the camera open whenever it isn't private (manual included)."""
        return str(self.cc.get("keep_awake", "on")).lower() in ("on", "true", "1", "yes")

    def set_awake(self, on: bool) -> None:
        self.cc["keep_awake"] = "on" if on else "off"
        if on and self.mode() != "private":
            self.open_soon()

    def set_mode(self, mode: str) -> str:
        mode = mode if mode in MODES else "private"
        self.cc["mode"] = mode
        if mode == "private":
            self.page_id = ""                          # her interface lets go too (it sees the switch)
            self.close()
        elif mode == "auto" or self.awake():
            self.open_soon()           # ready (and focused) by the time it's needed
        return mode

    def source(self) -> str:
        return "python" if str(self.cc.get("source", "interface")).lower() == "python" else "interface"

    # ------------------------------------------------------------ her interface holding the camera

    def page_live(self) -> bool:
        """Her interface holds the camera (and checked in within the last 12 seconds)."""
        return (self.source() == "interface" and bool(self.page_id) and self.mode() != "private"
                and time.monotonic() - self.page_at < 12)

    def page_claim(self, pid: str) -> str:
        """Her interface wants the camera: Z-Arc's own reader lets go first, so the page can open it."""
        if self.mode() == "private":
            return "the camera is private"
        if self.source() != "interface":
            return "the camera is set to Z-Arc's own reader (camera.source)"
        if self.page_id and self.page_id != pid and time.monotonic() - self.page_at < 12:
            return "another window of her interface has the camera"
        self.page_id, self.page_at, self.page_problem = str(pid)[:40], time.monotonic(), ""
        if self.is_open():
            self.close()
        return ""

    def page_alive(self, pid: str, problem: str = "") -> str:
        if not pid or pid != self.page_id:
            return "another window has the camera"
        if self.mode() == "private" or self.source() != "interface":
            self.page_id = ""
            return "let go"
        self.page_at, self.page_problem = time.monotonic(), str(problem or "")[:200]
        return ""

    def page_release(self, pid: str, problem: str = "") -> None:
        """The page let go (closed, minimised, or it couldn't get the camera): Z-Arc's reader takes over."""
        if pid and pid == self.page_id:
            self.page_id, self.page_problem = "", str(problem or "")[:200]
            if self.wanted_open():
                self.open_soon()

    def page_frame(self, rid, jpeg: bytes | None, size, problem: str = "") -> None:
        slot = self.page_waits.get(rid)
        if slot:
            if jpeg:
                slot[1] = (jpeg, size)
            slot[2] = str(problem or "")[:200]
            slot[0].set()

    def from_page(self, timeout: float):
        """A still from the live video her interface is showing: (jpeg, (w, h)) or (None, why not)."""
        hook = self.on_page_request
        if not hook:
            return None, "her interface isn't connected"
        self.page_n += 1
        rid = self.page_n
        slot = [threading.Event(), None, ""]
        self.page_waits[rid] = slot
        try:
            hook(rid)
            slot[0].wait(max(0.5, timeout))
        finally:
            self.page_waits.pop(rid, None)
        if slot[1]:
            self.last_used = time.monotonic()
            return slot[1]
        return None, slot[2] or self.page_problem or "her interface didn't send a picture in time"

    def next_mode(self) -> str:
        return MODES[(MODES.index(self.mode()) + 1) % len(MODES)]

    # ------------------------------------------------------------ the device

    def is_open(self) -> bool:
        return self.cap is not None

    def open_soon(self) -> None:
        threading.Thread(target=self.open, daemon=True).start()

    def open(self, force: bool = False) -> bool:
        with self.opening:
            if self.cap is not None:
                return True
            if not force and time.monotonic() - self.failed_at < 2:
                return False                           # it just failed: don't hammer a missing camera
            if not self.open_now():
                self.failed_at = time.monotonic()
                return False
            return True

    def open_now(self) -> bool:
        """Opens the camera (call with self.opening held)."""
        try:
            import cv2
        except Exception:
            self.problem = "OpenCV isn't installed (run install.bat once to add the camera package)"
            return False
        try:                                       # (in case OpenCV was loaded before zarc.sight set it)
            cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
        except Exception:
            pass
        cc = self.cc
        ways = {"dshow": getattr(cv2, "CAP_DSHOW", 0), "msmf": getattr(cv2, "CAP_MSMF", 0),
                "any": getattr(cv2, "CAP_ANY", 0)}
        first = str(cc.get("backend", "dshow")).lower()
        order = [first] + [w for w in ("dshow", "msmf") if w != first]
        backend = ways.get(order[self.backend_shift % len(order)], 0)
        try:
            cap = cv2.VideoCapture(int(cc.get("device", 0)), backend)
            if not cap.isOpened():
                cap.release()
                self.problem = f"no camera found at camera.device {cc.get('device', 0)}"
                return False
            # Compressed frames (MJPG) first: over USB, uncompressed 720p is often stuck at 5-10 fps.
            fourcc = str(cc.get("fourcc", "MJPG") or "")
            if len(fourcc) == 4:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*fourcc))
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, int(cc.get("width", 1280)))
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, int(cc.get("height", 720)))
            cap.set(cv2.CAP_PROP_FPS, int(cc.get("fps", 30)))
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception as e:
            self.problem = f"the camera wouldn't open: {e}"
            return False
        self.cap, self.frames, self.frame, self.problem = cap, 0, None, ""
        self.last_used = time.monotonic()
        self.frame_at = self.opened_at = time.monotonic()
        stop = threading.Event()                   # each reader has its own stop, so an old one that's
        self.stop_reader = stop                    # still stuck on a pulled-out camera never revives
        self.reader = threading.Thread(target=self._read_loop, args=(cap, stop), daemon=True)
        self.reader.start()
        return True

    def _read_loop(self, cap, stop) -> None:
        """Keeps reading so the newest frame is always fresh (a webcam queues old ones otherwise).
        Closes the camera when it's switched to private, or after keep_open_s unused in manual."""
        misses = 0
        health = {"sig": None, "same_since": None, "dark_since": None, "seen_light": False, "n": 0}
        while not stop.is_set():
            mode = self.mode()
            idle = time.monotonic() - self.last_used
            if mode == "private" or (mode == "manual" and not self.awake()
                                     and idle > float(self.cc.get("keep_open_s", 60))):
                break
            try:
                ok, frame = cap.read()
            except Exception:
                ok, frame = False, None
            if stop.is_set():
                break
            if ok and frame is not None:
                misses = 0
                if not self.healthy(frame, health):
                    break
                with self.lock:
                    self.frame, self.frame_at = frame, time.monotonic()
                    self.frames += 1
            else:
                misses += 1
                if misses > 50:
                    self.problem = "the camera stopped sending pictures (unplugged?)"
                    break
                time.sleep(0.05)
        if self.cap is cap:
            with self.lock:
                self.frame = None
        try:
            cap.release()
        except Exception:
            pass
        if self.cap is cap:
            self.cap = None

    def healthy(self, frame, h: dict) -> bool:
        """Some cameras, pulled out and put back, keep "sending" the same frozen or black picture instead
        of an error. A picture identical for 4 seconds (a live camera always has a little noise), or
        black for 4 seconds after it had shown something, counts as lost, and the camera is reopened.
        (A lens cover makes it black from the start, so that alone never causes a reopen.)"""
        h["n"] += 1
        if h["n"] % 3:
            return True                               # every third frame is plenty
        import cv2
        try:
            tiny = cv2.resize(frame, (16, 9), interpolation=cv2.INTER_AREA)
        except Exception:
            return True
        now, sig, light = time.monotonic(), tiny.tobytes(), float(tiny.mean())
        if sig == h["sig"]:
            h["same_since"] = h["same_since"] or now
            if now - h["same_since"] > 4:
                self.problem = "the camera's picture froze (unplugged?)"
                return False
        else:
            h["sig"], h["same_since"] = sig, None
        if light < 3:
            h["dark_since"] = h["dark_since"] or now
            if h["seen_light"] and now - h["dark_since"] > 4:
                self.problem = "the camera's picture went black (unplugged?)"
                return False
        else:
            h["dark_since"], h["seen_light"] = None, True
        return True

    def drop(self) -> None:
        """Lets go of the camera now (the reader releases it as soon as it can), so it can be reopened."""
        self.stop_reader.set()
        self.cap = None
        with self.lock:
            self.frame = None

    def reconnect(self) -> str:
        """For /camera reconnect and the preview's Reconnect button: start the camera afresh."""
        if self.mode() == "private":
            return "The camera is private; switch it to manual or auto first."
        if self.page_live():
            return "Her interface has the camera: use Reconnect in her camera preview there."
        self.drop()
        time.sleep(0.6)
        if self.open(force=True):
            return "Camera reconnected."
        self.backend_shift += 1
        if self.open(force=True):
            return "Camera reconnected (the other way of asking Windows for it)."
        return f"Couldn't reconnect: {self.problem}."

    def close(self) -> None:
        self.stop_reader.set()
        reader = self.reader
        if reader and reader.is_alive() and reader is not threading.current_thread():
            reader.join(timeout=2)

    # ------------------------------------------------------------ a picture

    def snapshot(self, timeout: float = 4.0):
        """A fresh picture as JPEG bytes, in memory: (jpeg, (width, height)) or (None, why not)."""
        if self.mode() == "private":
            return None, "the camera is private"          # never even opened
        if self.page_live():
            return self.from_page(timeout)
        self.last_used = time.monotonic()
        if not self.is_open() and not self.open():
            return None, self.problem or "the camera isn't available"
        warm = int(self.cc.get("warmup_frames", 8))      # the first frames after opening are dark
        asked = time.monotonic()
        deadline = asked + timeout
        frame = None
        while time.monotonic() < deadline:
            with self.lock:
                if self.frame is not None and self.frames >= warm and self.frame_at >= asked - 0.5:
                    frame = self.frame.copy()
                    break
            if not self.is_open():
                break
            time.sleep(0.02)
        self.last_used = time.monotonic()
        if frame is None:
            return None, self.problem or "no picture came from the camera in time"
        return self.encode(frame)

    def encode(self, frame, max_side: int | None = None, quality: int | None = None):
        import cv2
        cc = self.cc
        rot = int(cc.get("rotate", 0)) % 360
        if rot in (90, 180, 270):
            frame = cv2.rotate(frame, {90: cv2.ROTATE_90_CLOCKWISE, 180: cv2.ROTATE_180,
                                       270: cv2.ROTATE_90_COUNTERCLOCKWISE}[rot])
        if cc.get("mirror"):
            frame = cv2.flip(frame, 1)
        h, w = frame.shape[:2]
        side = int(max_side or cc.get("max_side", 768))
        if side and max(h, w) > side:
            scale = side / max(h, w)
            frame = cv2.resize(frame, (max(1, int(w * scale)), max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
        h, w = frame.shape[:2]
        ok, buf = cv2.imencode(".jpg", frame, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality or cc.get("jpeg_quality", 85))])
        if not ok:
            return None, "the picture couldn't be encoded"
        return buf.tobytes(), (w, h)

    def preview(self, max_side: int = 480):
        """The newest frame, small, for the live preview in her interface (keeps the camera open while
        you watch). None in private mode or before the camera has a picture. Never saved."""
        if self.mode() == "private" or self.page_live():
            return None                                   # (the page shows its own live video)
        self.last_used = time.monotonic()
        if not self.is_open() and not self.open():
            return None
        with self.lock:
            frame = None if self.frame is None or self.frames < int(self.cc.get("warmup_frames", 8)) else self.frame.copy()
        if frame is None:
            return None
        jpeg, _ = self.encode(frame, max_side=max_side, quality=70)
        return jpeg

    def test(self) -> str:
        """For /camera test: takes one picture and describes it. Nobody sees it; it isn't kept."""
        if self.mode() == "private":
            return "The camera is private, so it stays closed. Switch to manual or auto (D-pad up) to test it."
        t0 = time.monotonic()
        jpeg, info = self.snapshot()
        took = time.monotonic() - t0
        if jpeg is None:
            return f"No picture: {info}."
        with self.lock:
            frame = None if self.page_live() else self.frame
        light = ""
        if frame is not None:
            level = float(frame.mean())
            light = f", brightness {level:.0f}/255" + (" (very dark: lens covered, or the room's dark?)"
                                                       if level < 25 else "")
        via = " (from her interface's live video)" if self.page_live() else ""
        return (f"The camera works{via}: a {info[0]}x{info[1]} picture ({len(jpeg) // 1024} KB) in {took:.1f} s{light}. "
                "Nobody saw it, and it wasn't saved.")

    # ------------------------------------------------------------ what she's told

    def system_note(self, user: str) -> str:
        mode = self.mode()
        if mode == "manual":
            return ("## Your camera\nYou have a camera. When seeing something would really help, write [look] "
                    "and a picture of what's in front of your camera comes back to you right away. Only you "
                    "see it, and it isn't kept afterwards. Once is enough per reply.")
        if mode == "auto":
            return ("## Your camera\nWith each message you also get a picture from your camera, showing what's "
                    "in front of it right then. It's for that reply only and isn't kept afterwards.")
        return ""

    def switched_note(self, user: str) -> str:
        """Told to her on her next turn when the mode changes, so no re-read is needed."""
        return {
            "auto": "(Your camera is on now: each message comes with a picture of what's in front of it, "
                    "for that reply only.)",
            "manual": "(Your camera is on standby now: write [look] when you want to see what's in front of "
                      "it. The picture comes back right away, for you alone, and isn't kept afterwards.)",
            "private": f"(Your camera is off now, for privacy: you can't see anything until {user} turns it "
                       "back on.)",
        }[self.mode()]

    @staticmethod
    def is_note(note: str) -> bool:
        return note.startswith("(Your camera is ")
