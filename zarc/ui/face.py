"""Her interface: a full-screen page in your browser, http://127.0.0.1:8079 (display.face).

Half the screen is her chat log, the whole of it, scrolled with a finger: older history loads as you
scroll up. The other half is her pulse wave, what's switched on (mic, semi-auto, camera...), big
buttons for the same things the controller does, and a box to type to her (Windows' touch keyboard
comes up when you tap it).

Served by the same little server as the pulse wave, on 127.0.0.1 only. Nothing in the page loads
from the internet. Two guards keep other things out: every request must name this computer as its
host (so a web page elsewhere can't sneak in by renaming itself), and anything that changes
something (sending a message, pressing a button) must carry a secret the page was given when it
loaded, which no other site can read.
"""

import base64
import json
import queue
import secrets
import shutil
import subprocess
import threading
from pathlib import Path

from ..pronouns import form as pronoun_form

PAGE_FILE = Path(__file__).with_name("face.html")
STATIC_DIR = Path(__file__).with_name("static")       # her body's script and its libraries
TYPES = {".js": "text/javascript; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".vrm": "model/gltf-binary"}

# How her feeling (and sound) tags show on her face, when a cue's "emote" is empty: VRM's five
# expressions, with how strongly. "" = back to neutral.
DEFAULT_EMOTES = {"happy": "happy", "excited": "happy:0.9,surprised:0.3", "playful": "happy:0.7", "sad": "sad",
                  "soft": "relaxed:0.6", "whisper": "relaxed:0.4", "serious": "angry:0.12",
                  "nervous": "surprised:0.35,sad:0.2", "annoyed": "angry:0.6", "normal": "",
                  "laugh": "happy", "sigh": "relaxed:0.5,sad:0.2", "gasp": "surprised", "hum": "relaxed:0.6"}
ACTIONS = {"mic", "semi", "name_gate", "interrupt", "camera", "lang", "speak", "wake", "reset", "fort"}

# The Settings tab. Each is saved to config.json the moment it changes, and used from her next reply.
SETTINGS = [
    {"path": ["user_name"], "label": "Your name", "kind": "text", "max_len": 40,
     "help": "What she calls you: in her persona ({user}), her memories, and your messages when Who's talking "
             "is set to You. Messages already in the chat keep the name they were said under."},
    {"path": ["conversation", "speaker"], "label": "Who's talking", "kind": "choice", "dynamic": "speaker",
     "options": [["me", "You"], ["other", "Someone else"], ["none", "No names"]],
     "help": "Whose name goes on what's said at the mic and typed here, for her and in the chat. Someone else: "
             "the name below (a friend on the mic). No names: she hears \"You hear: ...\" with no name, and the chat "
             "shows no names at all. Discord messages always carry their sender's name."},
    {"path": ["conversation", "speaker_name"], "label": "Their name (for Someone else)", "kind": "text", "max_len": 40,
     "help": "Used while Who's talking is set to Someone else."},
    {"path": ["conversation", "max_reply_tokens"], "label": "Her replies",
     "help": "The most she can write in one reply. Lower it if her replies run long; she's cut off at the limit.",
     "min": 32, "max": 1500, "step": 8, "unit": "tokens"},
    {"path": ["conversation", "wrap_up_at_percent"], "label": "Start wrapping up at",
     "help": "Once she's written this much of her reply limit, she's nudged to finish her thought, so she "
             "closes at a natural spot instead of being cut off. 100% turns it off.",
     "min": 30, "max": 100, "step": 5, "unit": "% of her limit"},
    {"path": ["conversation", "wrap_up_strength"], "label": "How firmly",
     "help": "How strongly she's nudged to finish once she's there: about 3 is gentle, 8 firm, 15 and up very "
             "firm (she may stop at the first comma). It doubles for the last tenth of her limit.",
     "min": 1, "max": 30, "step": 1, "unit": ""},
    {"path": ["conversation", "newline_cut"], "label": "New lines", "kind": "choice", "bool": True,
     "options": [["off", "She can write new lines"], ["on", "Stop at her first line"]],
     "help": "Whether she can start a new line in a reply. \"Stop at her first line\" (Z-Waif's newline cut) ends "
             "her reply where she'd start one: short replies, but she's cut off if she meant to go on. Same as /newline."},
    {"path": ["conversation", "asterisk_filter"], "label": "Asterisk filter", "kind": "choice",
     "options": [["off", "Off"], ["strip", "Strip *"], ["drop", "Drop *...*"]],
     "help": "Off: her replies as she writes them. Strip: the * characters come out, the words between stay "
             "(and are spoken). Drop: the asterisks and the words between them come out. Applies to her new "
             "replies and the memories she writes; nothing already saved changes."},
    {"path": ["conversation", "asterisk_keep"], "label": "Let through her first",
     "help": "With the filter on, this many asterisk pairs in each reply stay as she wrote them; only the ones "
             "after that are filtered. 0 filters them all.",
     "min": 0, "max": 10, "step": 1, "unit": "pairs per reply"},
    {"path": ["voice", "speech_gate"], "label": "Transcribe", "kind": "choice",
     "options": [["on", "Only when someone's talking"], ["off", "Everything"]],
     "help": "Only when someone's talking: each piece of what the mic hears is checked for a voice first (Silero), "
             "and a piece with nobody talking is skipped, so silence and room noise never turn into \"thank you\". "
             "Quiet stretches don't count toward semi-auto switching itself off."},
    {"path": ["camera", "keep_awake"], "label": "Keep the camera awake", "kind": "choice",
     "options": [["on", "Awake"], ["off", "Sleeps when idle"]],
     "help": "Awake: whenever the camera isn't private it stays open, so its focus and exposure are settled and "
             "pictures are instant (its light stays on). Sleeps when idle: it opens for a look and closes a "
             "minute later. Private always closes it."},
    {"path": ["camera", "source"], "label": "Camera through", "kind": "choice",
     "options": [["interface", "Her interface"], ["python", "Z-Arc's reader"]],
     "help": "Her interface: while this window is open, it holds the camera itself, the way the Windows Camera "
             "app does (smooth live video, quick to wake), and gives her a still whenever she needs a picture. "
             "When the window is closed or minimised for a while, Z-Arc's own reader takes over. Z-Arc's reader: "
             "always the reader (the older way)."},
    {"path": ["display", "theme"], "label": "Look", "kind": "choice",
     "options": [["aero", "Default"], ["orange", "Dorfic"], ["silver", "Silver"]],
     "help": "Dark glass and glossy buttons, Frutiger Aero style. Default: blue and green. Dorfic: burnt orange and "
             "amber (Daylight, Orange, Red, Futurism, Graphic). Silver: brushed steel and ice blue."},
    {"path": ["roam", "enabled"], "label": "Roaming temperatures", "kind": "choice",
     "options": [["on", "On"], ["off", "Off"]],
     "help": "Each of her replies draws a mood for how she picks her words: mostly Temperate, sometimes Tempered "
             "(a little warmer), rarely Blazing (a little wild, which also breaks her out of loops). {roam} "
             "The tiers and odds are in config.json under \"roam\". Off: always the plain sampling settings. "
             "The Info tab shows which one each reply got."},
    {"path": ["conversation", "loop_guard_action"], "label": "When she's stuck in *asterisks*", "kind": "choice",
     "options": [["reset", "Soft reset"], ["heat", "Heat up"], ["off", "Nothing"]],
     "help": "When several replies in a row are mostly *narration*. Soft reset: she writes a memory of the stretch "
             "and starts fresh. Heat up: her next 3 replies are Blazing instead, to shake her out of it. "
             "Nothing: let it be."},
    {"path": ["display", "bubbles"], "label": "Bubbles", "kind": "choice",
     "options": [["moving", "Rising"], ["calm", "Rising, pause while she works"], ["still", "Still"], ["off", "Off"]],
     "help": "The glass bubbles in the chat window (Aero looks). Rising: they always drift up. Rising, pause while "
             "she works: they stop while she's thinking or talking, so her model has the graphics chip to itself "
             "(try it if her replies slow down). Still: drawn, not moving. Off: none."},
    {"path": ["display", "pulse_palette"], "label": "Pulse colours", "kind": "choice",
     "options": [["aqua", "Aqua"], ["lime", "Lime"], ["aurora", "Aurora"], ["ocean", "Deep sea"], ["sunset", "Sunset"],
                 ["sakura", "Sakura"], ["ember", "Ember"], ["classic", "Night"], ["custom", "Your own (pulse_color)"]],
     "help": "The colours of her pulse (the waves of her voice, at /pulse, and on her stage when she has no body "
             "loaded). Your own uses display.pulse_color in config.json (one colour, or several to blend)."},
    {"path": ["display", "pulse_look"], "label": "Pulse look", "kind": "choice",
     "options": [["aero", "Aero (glass, reflection, bubbles)"], ["classic", "Classic (black, sparks)"]],
     "help": "Aero: dark glass with an aurora glow, the waves reflected on a glossy floor and bubbles rising. "
             "Classic: the original black look with little square sparks."},
    {"path": ["display", "start_talking"], "label": "When Z-Arc starts", "kind": "choice",
     "options": [["on", "Straight into Talk to her"], ["off", "Show the menu"]],
     "help": "Straight into Talk to her: the console goes right into talking with her at start. Type /back there "
             "for the menu (importing Z-Waif history, the self-check)."},
    {"path": ["display", "close_with_window"], "label": "Closing this window", "kind": "choice",
     "options": [["on", "Closes Z-Arc too"], ["off", "Leaves Z-Arc running"]],
     "help": "Closes Z-Arc too: when you close this window, Z-Arc stops her voice, lets her finish anything "
             "she's saving, and shuts down (its console window too). Reloading the page or the computer "
             "sleeping doesn't count."},
    {"path": ["epoch", "episode_max_tokens"], "label": "Her summaries",
     "help": "The most she can write in one memory (the summary she writes when she tidies up).",
     "min": 64, "max": 1500, "step": 8, "unit": "tokens"},
    {"path": ["display", "layout"], "label": "Layout", "kind": "choice",
     "options": [["auto", "Fits the window"], ["trifold", "Trifold"]],
     "help": "Trifold: her and her space fill the whole screen, with the chat floating on the left and her "
             "buttons on the right, see-through over her space. Fits the window: the chat and her side by side, or "
             "stacked in a narrow window. (A window too small for trifold uses the usual layout.)"},
    {"path": ["display", "body"], "label": "Her body", "kind": "choice",
     "options": [["auto", "Her body"], ["off", "Pulse only"]],
     "help": "Her body is a VRM model in config\\body (made in VRoid Studio). Without one there, or set to "
             "Pulse only, her pulse wave shows instead. The page reloads to switch."},
    {"path": ["display", "body_model"], "label": "Her outfit", "kind": "choice", "dynamic": "models", "options": [],
     "help": "Her models in config\\body (each .vrm is one; name the files the way you'd like them shown). "
             "She changes straight away. Her faces from the Face tab work in every outfit."},
    {"path": ["display", "light"], "label": "Her lighting", "kind": "choice", "closet": True,
     "options": [["studio", "Studio"], ["soft", "Soft"], ["warm", "Sunset"], ["night", "Night"], ["neon", "Neon"],
                 ["dramatic", "Dramatic"], ["space", "Match her space"]]},
    {"path": ["display", "light_level"], "label": "Brightness", "closet": True, "min": 40, "max": 160, "step": 5, "unit": "%"},
    {"path": ["display", "bg_brightness"], "label": "Brightness", "closet": True, "min": 30, "max": 130, "step": 5, "unit": "%"},
    {"path": ["display", "bg_contrast"], "label": "Contrast", "closet": True, "min": 40, "max": 150, "step": 5, "unit": "%"},
    {"path": ["display", "bg_saturation"], "label": "Colour", "closet": True, "min": 0, "max": 160, "step": 5, "unit": "%"},
    {"path": ["display", "bg_blur"], "label": "Blur", "closet": True, "min": 0, "max": 16, "step": 1, "unit": "px"},
    {"path": ["display", "detail"], "label": "Detail", "kind": "choice", "closet": True,
     "options": [["1", "Standard"], ["1.5", "Fine"], ["2", "Sharp"]]},
    {"path": ["display", "soften"], "label": "Soften edges", "closet": True, "min": 0, "max": 10, "step": 1, "unit": ""},
    {"path": ["display", "lens"], "label": "Lens", "closet": True, "min": 1, "max": 40, "step": 1, "unit": "°"},
    {"path": ["display", "brows"], "label": "Eyebrows over her hair", "closet": True, "min": 0, "max": 8, "step": 1, "unit": "cm"},
    {"path": ["display", "outlines"], "label": "Outlines", "closet": True, "min": 0, "max": 4, "step": 0.25, "unit": "×"},
    {"path": ["display", "hair_outlines"], "label": "Hair outlines", "closet": True, "min": 0, "max": 4, "step": 0.25, "unit": "×"},
    {"path": ["display", "eye_reach"], "label": "Eye reach", "closet": True, "min": 1, "max": 5, "step": 0.1, "unit": "×"},
    {"path": ["display", "shadows"], "label": "Shadows", "kind": "choice", "closet": True,
     "options": [["on", "On"], ["off", "Off"]]},
    {"path": ["display", "shadow_strength"], "label": "Shadow strength", "closet": True, "min": 0, "max": 100, "step": 5, "unit": "%"},
    {"path": ["display", "shadow_soft"], "label": "Shadow softness", "closet": True, "min": 1, "max": 12, "step": 1, "unit": ""},
    {"path": ["display", "light_side"], "label": "Light from the side", "closet": True, "min": -90, "max": 90, "step": 5, "unit": "°"},
    {"path": ["display", "light_height"], "label": "Light from above", "closet": True, "min": 0, "max": 85, "step": 5, "unit": "°"},
    {"path": ["display", "contour"], "label": "Face contour", "closet": True, "min": 0, "max": 100, "step": 5, "unit": "%"},
    {"path": ["display", "contour_width"], "label": "Contour width", "closet": True, "min": 0, "max": 10, "step": 1, "unit": ""},
    {"path": ["display", "eyes_through"], "label": "Eyes through hair", "kind": "choice", "closet": True,
     "options": [["on", "On"], ["off", "Off"]]},
    {"path": ["display", "eyes_through_pct"], "label": "Eyes through hair strength", "closet": True, "min": 0, "max": 100, "step": 5, "unit": "%"},
    {"path": ["display", "long_hair_arms"], "label": "Long hair and her arms", "kind": "choice", "closet": True,
     "options": [["through", "Falls past her arms"], ["drape", "Drapes over her arms"]]},
    {"path": ["display", "hair_guard"], "label": "Her hair and body", "kind": "choice", "closet": True,
     "options": [["on", "Hair stays off her"], ["off", "Model's own physics"]]},
    {"path": ["display", "shading"], "label": "Toon shading", "closet": True, "min": 0, "max": 100, "step": 5, "unit": "%"},
    {"path": ["display", "nose"], "label": "Her nose", "kind": "choice", "closet": True,
     "options": [["uma", "Uma line"], ["dot", "Dot"], ["side", "Side shadow"], ["none", "None"], ["original", "The model's own"]]},
    {"path": ["display", "nose_strength"], "label": "Nose strength", "closet": True, "min": 0, "max": 150, "step": 5, "unit": "%"},
    {"path": ["display", "nose_size"], "label": "Nose size", "closet": True, "min": 50, "max": 200, "step": 5, "unit": "%"},
    {"path": ["display", "nose_y"], "label": "Nose up/down", "closet": True, "min": -10, "max": 10, "step": 1, "unit": ""},
    {"path": ["display", "rim"], "label": "Rim light", "kind": "choice", "closet": True,
     "options": [["on", "On"], ["off", "Off"]]},
    {"path": ["display", "rim_strength"], "label": "Rim light strength", "closet": True, "min": 0, "max": 150, "step": 5, "unit": "%"},
    {"path": ["display", "rim_width"], "label": "Rim light width", "closet": True, "min": 1, "max": 10, "step": 1, "unit": ""},
    {"path": ["display", "rim_color"], "label": "Rim light colour", "kind": "choice", "closet": True,
     "options": [["lilac", "Lilac"], ["sky", "Sky"], ["rose", "Rose"], ["warm", "Warm"], ["white", "White"], ["mint", "Mint"]]},
    {"path": ["display", "head_follow"], "label": "Her head follows you", "kind": "choice", "closet": True,
     "options": [["on", "Head and eyes"], ["off", "Eyes only"]]},
    {"path": ["display", "face_font_px"], "label": "Text size",
     "help": "The size of everything on this page. Changes right away.",
     "min": 11, "max": 28, "step": 1, "unit": "px"},
]
LORE_BACKUPS_KEPT = 30


class Face:
    def __init__(self, cfg: dict, companion, get_chat, on_key):
        self.cfg = cfg
        self.me = companion
        self.get_chat = get_chat           # -> the Chat while you're in "Talk to her", else None
        self.on_key = on_key               # the same path as a controller button
        self.token = secrets.token_urlsafe(24)
        self.game = None                     # her game session (set by main.py)
        self.subs: set = set()
        self.subs_lock = threading.Lock()
        self.entries: list | None = None   # every turn, oldest first, as the page shows them
        self.entries_lock = threading.Lock()
        self.pages: dict = {}              # her interface's pages connected right now: page id -> streams
        self.said_bye: set = set()         # pages that said they're closing (or reloading)
        self.windows_seen = False          # one has been open at some point
        self.windows_lock = threading.Lock()
        companion.on_event = self.on_companion_event
        # A picture from the live video her interface shows: asked of the page that holds the camera.
        companion.camera.on_page_request = lambda rid: self.publish(
            {"t": "snap", "rid": rid, "owner": companion.camera.page_id})

    @property
    def dc(self) -> dict:
        return self.cfg.get("display") or {}

    # ------------------------------------------------------------ the page

    # ------------------------------------------------------------ her body

    def models(self) -> list:
        """Every .vrm in config\\body: her outfits."""
        from ..paths import CONFIG_DIR
        folder = CONFIG_DIR / "body"
        return sorted(folder.glob("*.vrm"), key=lambda p: p.name.lower()) if folder.is_dir() else []

    def outfits(self) -> dict:
        """Her outfits for the Closet tab: each .vrm in config\\body, and which one she's wearing."""
        cur = self.body_model()
        return {"current": cur.name if cur else "", "body_on": str(self.dc.get("body", "auto")).lower() != "off",
                "files": [{"name": m.name, "label": m.stem} for m in self.models()]}

    _thumbs: dict = {}

    def outfit_thumb(self, name: str):
        """The picture VRoid saves inside a model (its thumbnail), for the Closet. (bytes, type) or (None, None)."""
        import struct
        m = next((p for p in self.models() if p.name == name), None)
        if not m:
            return None, None
        key = (m.name, m.stat().st_mtime)
        if key in self._thumbs:
            return self._thumbs[key]
        found = (None, None)
        try:
            with open(m, "rb") as f:
                head = f.read(20)
                if head[:4] == b"glTF":
                    jl = struct.unpack("<I", head[12:16])[0]
                    js = json.loads(f.read(jl))
                    ext = js.get("extensions") or {}
                    img = None
                    if "VRMC_vrm" in ext:                                   # VRM 1.0
                        img = (ext["VRMC_vrm"].get("meta") or {}).get("thumbnailImage")
                    elif "VRM" in ext:                                      # VRM 0.x: a texture
                        tex = (ext["VRM"].get("meta") or {}).get("texture")
                        if isinstance(tex, int) and tex < len(js.get("textures", [])):
                            img = js["textures"][tex].get("source")
                    if isinstance(img, int) and img < len(js.get("images", [])) and "bufferView" in js["images"][img]:
                        bv = js["bufferViews"][js["images"][img]["bufferView"]]
                        f.seek(20 + jl + 8 + bv.get("byteOffset", 0))
                        data = f.read(bv["byteLength"])
                        found = (data, js["images"][img].get("mimeType") or "image/png")
        except (OSError, ValueError, KeyError, struct.error):
            pass
        self._thumbs = {k: v for k, v in self._thumbs.items() if k[0] != m.name}
        self._thumbs[key] = found
        return found

    # ------------------------------------------------------------ her motions (the Motions tab)

    def layout_now(self) -> str:
        l = str(self.dc.get("layout", "auto"))
        return l if l in ("auto", "trifold") else "auto"

    def motions_data(self) -> dict:
        from ..mind.motions import Motions
        return Motions().listing()

    def motions_action(self, data: dict) -> str:
        from ..mind.motions import Motions
        m = Motions()
        action = str(data.get("action", ""))
        if action == "upload":
            try:
                raw = base64.b64decode(str(data.get("data", "")), validate=True)
            except (ValueError, TypeError):
                return "That upload didn't come through whole."
            if len(raw) > 30 * 1024 * 1024:
                return "That motion is bigger than 30 MB."
            return m.add(str(data.get("name", "")), raw)
        if action == "delete":
            return m.remove(str(data.get("file", "")))
        if action == "thumb":
            try:
                raw = base64.b64decode(str(data.get("data", "")), validate=True)
            except (ValueError, TypeError):
                return "no"
            return m.save_thumb(str(data.get("file", "")), raw)
        return m.change(data)

    def motion_file(self, name: str, thumb: bool = False):
        from ..mind.motions import FOLDER, THUMBS, Motions
        files = {f.name for f in Motions().files()}
        if name not in files:
            return None
        p = (THUMBS / (name + ".jpg")) if thumb else (FOLDER / name)
        return p if p.exists() else None

    def body_url(self) -> str:
        model = self.body_model()
        if not model:
            return ""
        from urllib.parse import quote
        return f"/body/model.vrm?m={quote(model.name)}&v={int(model.stat().st_mtime)}"

    def body_model(self):
        """Her VRM model: display.body_model in config\\body, else the only (or first) .vrm there."""
        from ..paths import CONFIG_DIR
        if str(self.dc.get("body", "auto")).lower() == "off":
            return None
        folder = CONFIG_DIR / "body"
        named = str(self.dc.get("body_model") or "").strip()
        if named and (folder / named).is_file():
            return folder / named
        found = self.models()
        return found[0] if found else None

    def tag_defaults(self) -> dict:
        """Each feeling/sound tag's own face mix (its cue.json "emote", else the built-in one)."""
        cues = self.me.cues
        names = {n: (c.get("emote") or DEFAULT_EMOTES.get(n, None)) for n, c in cues.cues.items()
                 if c.get("kind") in ("feeling", "sound")}
        return {n: e for n, e in names.items() if e is not None}

    def emotes(self) -> dict:
        cues = self.me.cues
        names = self.tag_defaults()
        lab = self.faces_file()
        for tag, spec in lab["tags"].items():          # the face lab's choices win
            if tag in names or tag in cues.cues:
                names[tag] = spec
        syn = {s: n for s, n in (getattr(cues, "synonyms", {}) or {}).items() if n in names}
        return {"names": names, "synonyms": syn, "faces": lab["faces"], "resting": lab.get("resting", self.RESTING_DEFAULT),
                "parts": {"ears": str(self.dc.get("ears", "off")), "tail": str(self.dc.get("tail", "off")),
                          "tail_gravity": str(self.dc.get("tail_gravity", "0.45")),
                          "ear_physics": str(self.dc.get("ear_physics", "model"))}}

    # ------------------------------------------------------------ the face lab

    RESERVED_FACES = {"happy", "angry", "sad", "relaxed", "surprised", "neutral", "aa", "ih", "ou", "ee", "oh",
                      "blink", "blinkleft", "blinkright", "soft smile"}
    BUILTIN_FACES = ["soft smile"]                     # (body.js has their shapes)
    RESTING_DEFAULT = "soft smile"

    @staticmethod
    def faces_path():
        from ..paths import CONFIG_DIR
        return CONFIG_DIR / "body" / "faces.json"

    def faces_file(self) -> dict:
        """config\body\faces.json: {"faces": {name: {shape: weight}}, "tags": {tag: "face" or "face:0.8"}}.
        Shapes by their VRoid names (Fcl_...), so faces keep working when her model is re-exported."""
        from ..jsonio import read_json
        try:
            d = read_json(self.faces_path()) or {}
        except Exception:
            d = {}
        faces = {str(k): {str(n): float(v) for n, v in (f or {}).items()} for k, f in (d.get("faces") or {}).items()
                 if isinstance(f, dict)}
        tags = {str(k): str(v) for k, v in (d.get("tags") or {}).items() if isinstance(v, str)}
        out = {"faces": faces, "tags": tags}
        if isinstance(d.get("resting"), str):          # her resting face ("" = neutral); not set = the soft smile
            out["resting"] = d["resting"]
        return out

    def faces_data(self) -> dict:
        lab = self.faces_file()
        defaults = self.tag_defaults()
        tags = [{"tag": t, "kind": self.me.cues.cues.get(t, {}).get("kind", ""), "default": defaults[t],
                 "chosen": lab["tags"].get(t)} for t in sorted(defaults)]
        return {"faces": lab["faces"], "tags": tags, "emotes": self.emotes(), "builtin": self.BUILTIN_FACES,
                "resting": lab.get("resting", self.RESTING_DEFAULT)}

    def faces_action(self, data: dict) -> str:
        import re
        from ..jsonio import write_json
        lab = self.faces_file()
        action = str(data.get("action", ""))
        name = re.sub(r"\s+", " ", str(data.get("name", ""))).strip()
        if action == "save":
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 _-]{0,39}", name):
                return "Give the face a name: letters, numbers, spaces, - and _ (up to 40)."
            if name.lower() in self.RESERVED_FACES:
                return f"'{name}' is one of her built-in faces; pick another name."
            shapes = {}
            for sh, v in (data.get("shapes") or {}).items():
                try:
                    v = round(max(0.0, min(1.0, float(v))), 3)
                except (TypeError, ValueError):
                    continue
                if v > 0 and re.fullmatch(r"[A-Za-z0-9_.]{1,80}", str(sh)):
                    shapes[str(sh)] = v
            if not shapes:
                return "That face is all zeros: move a slider first."
            lab["faces"][name] = shapes
        elif action == "delete":
            if name not in lab["faces"]:
                return "no such face"
            del lab["faces"][name]
            lab["tags"] = {t: spec for t, spec in lab["tags"].items() if spec.split(":")[0].strip() != name}
            if str(lab.get("resting", "")).split(":")[0].strip() == name:
                lab.pop("resting", None)               # (its resting face is gone: back to the soft smile)
        elif action == "map":
            tag = str(data.get("tag", ""))
            if tag not in self.tag_defaults():
                return "no such tag"
            spec = data.get("spec")
            if spec is None:
                lab["tags"].pop(tag, None)             # back to the tag's own mix
            else:
                spec = str(spec).strip()
                face = spec.split(":")[0].strip()
                if spec and face not in lab["faces"]:
                    return "no such face"
                lab["tags"][tag] = spec[:120]
        elif action == "resting":                      # her resting face: a face (with strength), a feeling, or "" (neutral)
            spec = str(data.get("spec") or "").strip()[:120]
            face = spec.split(":")[0].strip()
            if spec and face not in lab["faces"] and face not in self.BUILTIN_FACES and face not in ("happy", "relaxed"):
                return "no such face"
            lab["resting"] = spec
        else:
            return "unknown action"
        try:
            write_json(self.faces_path(), lab)
        except OSError as e:
            return f"couldn't save: {e}"
        return ""

    # ------------------------------------------------------------ her space: backgrounds

    BG_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp",
                ".gif": "image/gif", ".avif": "image/avif"}

    @staticmethod
    def bg_dir() -> Path:
        from ..paths import CONFIG_DIR
        return CONFIG_DIR / "backgrounds"

    def backgrounds(self) -> dict:
        d = self.bg_dir()
        files = sorted(p.name for p in d.iterdir() if p.suffix.lower() in self.BG_TYPES) if d.is_dir() else []
        current = str(self.dc.get("background") or "")
        return {"files": files, "current": current if current in files else ""}

    def background_file(self, name: str):
        d = self.bg_dir().resolve()
        p = (d / name).resolve()
        if p.parent != d or not p.is_file() or p.suffix.lower() not in self.BG_TYPES:
            return None, None
        return p.read_bytes(), self.BG_TYPES[p.suffix.lower()]

    def background_action(self, data: dict) -> str:
        """Upload a picture into config\\backgrounds, pick one as her background, or delete one."""
        import base64
        import re as _re
        from .. import config
        action, name = data.get("action"), str(data.get("name") or "")
        safe = _re.sub(r"[^\w.\- ]+", "_", Path(name).name).strip()[:80]
        if action == "upload":
            if Path(safe).suffix.lower() not in self.BG_TYPES:
                return "that isn't a picture (png, jpg, webp, gif or avif)"
            try:
                raw = base64.b64decode(str(data.get("data") or ""), validate=False)
            except Exception:
                return "the picture didn't arrive whole"
            if not raw or len(raw) > 25 * 1024 * 1024:
                return "that picture is empty or bigger than 25 MB"
            d = self.bg_dir()
            d.mkdir(parents=True, exist_ok=True)
            target, n = d / safe, 2
            while target.exists():                                  # never overwrite one you already have
                target = d / f"{Path(safe).stem} ({n}){Path(safe).suffix}"
                n += 1
            target.write_bytes(raw)
            config.save_setting(self.cfg, ("display", "background"), target.name)
            return ""
        if action == "use":
            if name and name not in self.backgrounds()["files"]:
                return "no such background"
            config.save_setting(self.cfg, ("display", "background"), name)
            return ""
        if action == "delete":
            p = self.bg_dir() / name
            if name not in self.backgrounds()["files"]:
                return "no such background"
            p.unlink()
            if self.dc.get("background") == name:
                config.save_setting(self.cfg, ("display", "background"), "")
            return ""
        return "unknown action"

    # ------------------------------------------------------------ the camera preview

    def camera_action(self, action: str, data: dict | None = None) -> str:
        cam = self.me.camera
        data = data or {}
        pid = str(data.get("id", ""))
        # Her interface holding the camera (camera.source "interface"):
        if action == "claim":
            return cam.page_claim(pid)
        if action == "alive":
            return cam.page_alive(pid, str(data.get("problem", "")))
        if action == "release":
            cam.page_release(pid, str(data.get("problem", "")))
            return ""
        if action == "frame":
            jpeg = None
            try:
                raw = base64.b64decode(str(data.get("jpeg", "")), validate=True) if data.get("jpeg") else b""
                if raw[:2] == b"\xff\xd8" and len(raw) < 3_000_000:
                    jpeg = raw
            except (ValueError, TypeError):
                pass
            try:
                size = (max(1, int(data.get("w", 0))), max(1, int(data.get("h", 0))))
            except (TypeError, ValueError):
                size = (0, 0)
            cam.page_frame(data.get("rid"), jpeg, size, "" if jpeg else str(data.get("problem") or "no picture"))
            return ""
        if action == "discard":
            self.me.shown_picture = None
            return ""
        if action == "attach":                            # the + in the chat box: clipboard or a file, made a JPEG by the page
            try:
                raw = base64.b64decode(str(data.get("jpeg", "")), validate=True)
            except (ValueError, TypeError):
                raw = b""
            if raw[:2] != b"\xff\xd8" or len(raw) >= 3_000_000:
                return "That picture couldn't be read."
            self.me.shown_picture, self.me.shown_from = raw, "attached"   # kept in memory only: goes with your next message, then it's gone
            self.me.emit("state_changed", {})
            return ""
        if action == "typing":
            self.me.message_started()
            return ""
        if action == "reconnect":
            msg = cam.reconnect()
            return "" if msg.startswith("Camera reconnected") else msg
        if action != "show":
            return "unknown action"
        if cam.mode() == "private":
            return "The camera is private. Switch it to manual or auto (D-pad up) first."
        jpeg, info = cam.snapshot()
        if jpeg is None:
            return f"No picture: {info}."
        self.me.shown_picture, self.me.shown_from = jpeg, "camera"   # goes with your next message, then it's gone
        return ""

    def static(self, rel: str):
        root = STATIC_DIR.resolve()
        p = (STATIC_DIR / rel).resolve()
        if not p.is_file() or root not in p.parents:
            return None, None
        return p.read_bytes(), TYPES.get(p.suffix.lower(), "application/octet-stream")

    @property
    def windows(self) -> int:
        """How many of her interface's pages are open. A page that said goodbye stops counting at once,
        even if its connection hasn't dropped yet (a reload's new page connects within a second)."""
        with self.windows_lock:
            return sum(1 for p, n in self.pages.items() if n > 0 and p not in self.said_bye)

    def note(self, text: str) -> str:
        """A problem her page ran into (her body not loading, its graphics lost), shown in the console."""
        from ..term import warn
        text = " ".join(str(text or "").split())[:300]
        if text:
            warn("Her display: " + text)
        return ""

    def bye(self, page: str) -> str:
        if page:
            with self.windows_lock:
                self.said_bye.add(page)
        return ""

    def page(self) -> bytes:
        dc = self.dc
        html = PAGE_FILE.read_text(encoding="utf-8")
        body_url = self.body_url()
        for key, value in {"__BODY__": body_url, "__EMOTES__": json.dumps(self.emotes()),
                           "__NAME__": self.me.name, "__USER__": self.me.user, "__TOKEN__": self.token,
                           "__COLOR__": str(dc.get("pulse_color", "#9d3cff, #ff2a6a")),
                           "__FONT__": str(int(dc.get("face_font_px", 20))),
                           "__PAGE_SIZE__": str(int(dc.get("face_history_page", 80)))}.items():
            html = html.replace(key, value)
        return html.encode("utf-8")

    # ------------------------------------------------------------ her chat log

    @staticmethod
    def entry(ev: dict, i: int) -> dict:
        return {"i": i, "role": ev.get("role"), "speaker": ev.get("speaker"), "unnamed": bool(ev.get("unnamed")),
                "text": ev.get("text", ""),
                "ts": ev.get("ts"), "channel": ev.get("channel", "text"), "aside": bool(ev.get("aside")),
                "interrupted": bool(ev.get("interrupted")), "camera": ev.get("camera")}

    def all_entries(self) -> list:
        with self.entries_lock:
            if self.entries is None:
                log = self.me.log
                events = log.chat_events() if hasattr(log, "chat_events") else log.turns()
                self.entries = [self.entry(ev, i) for i, ev in enumerate(events)]
            return self.entries

    def history(self, before: int | None, n: int) -> dict:
        """Up to n turns before index `before` (None: the newest)."""
        entries = self.all_entries()
        end = len(entries) if before is None else max(0, min(before, len(entries)))
        start = max(0, end - max(1, min(n, 500)))
        return {"turns": entries[start:end], "start": start, "total": len(entries)}

    # ------------------------------------------------------------ live

    def subscribe(self) -> queue.Queue:
        q = queue.Queue(maxsize=2000)
        with self.subs_lock:
            self.subs.add(q)
        return q

    def unsubscribe(self, q) -> None:
        with self.subs_lock:
            self.subs.discard(q)

    def publish(self, msg: dict) -> None:
        with self.subs_lock:
            subs = list(self.subs)
        for q in subs:
            try:
                q.put_nowait(msg)
            except queue.Full:
                pass                        # a page that stopped reading; it reloads history on reconnect

    def on_companion_event(self, kind: str, data: dict) -> None:
        """From her side: a turn beginning, pieces of her reply as she writes it, the finished turn."""
        if kind == "turn":
            with self.entries_lock:
                if self.entries is not None:
                    for ev in (data.get("user"), data.get("companion")):
                        if ev:
                            self.entries.append(self.entry(ev, len(self.entries)))
                    added = self.entries[-2:]
                else:
                    added = None
            if added is None:
                entries = self.all_entries()
                added = entries[-2:]
            self.publish({"t": "turn", "turns": added})
        else:
            self.publish({"t": kind, **data})

    def state(self) -> dict:
        chat = self.get_chat()
        me = self.me
        from .battery import battery
        st = {"in_chat": bool(chat), "resting": bool(me.resting), "camera": me.camera.mode(), "battery": battery(),
              "shown_picture": bool(me.shown_picture), "background": self.backgrounds()["current"],
              "status": me.status or "", "name_gate": bool(me.cfg.get("attention", {}).get("name_gate")),
              "soundboard": bool((me.cfg.get("soundboard") or {}).get("enabled")),
              "cam": self.cam_state(),
              "layout": self.layout_now(),
              "game_on": False,
              "pronouns": pronoun_form(self.cfg),
              "theme": str(self.dc.get("theme", "aero")) if str(self.dc.get("theme", "aero")) in ("aero", "orange", "silver") else "aero",
              "names": str(self.cfg.get("conversation", {}).get("speaker", "me")) != "none",
              "bubbles": str(self.dc.get("bubbles", "moving")),
              "light": {"preset": str(self.dc.get("light", "studio")), "level": int(self.dc.get("light_level", 100))},
              "bgfx": {k: int(self.dc.get("bg_" + k, d)) for k, d in
                       (("brightness", 100), ("contrast", 100), ("saturation", 100), ("blur", 0))},
              "look": {"detail": str(self.dc.get("detail", "1.5")), "soften": int(self.dc.get("soften", 0)),
                       "lens": int(self.dc.get("lens", 15)),
                       "brows": int(self.dc.get("brows", 4)),
                       "outlines": float(self.dc.get("outlines", 2)),
                       "hair_outlines": float(self.dc.get("hair_outlines", 1.25)),
                       "eye_reach": float(self.dc.get("eye_reach", 2)),
                       "head_follow": str(self.dc.get("head_follow", "on")),
                       "shadows": str(self.dc.get("shadows", "on")),
                       "shadow_strength": int(self.dc.get("shadow_strength", 70)),
                       "shadow_soft": int(self.dc.get("shadow_soft", 7)),
                       "light_side": int(self.dc.get("light_side", 0)),
                       "light_height": int(self.dc.get("light_height", 50)),
                       "contour": int(self.dc.get("contour", 45)),
                       "contour_width": int(self.dc.get("contour_width", 5)),
                       "shading": int(self.dc.get("shading", 100)),
                       "hair_guard": str(self.dc.get("hair_guard", "on")),
                       "long_hair_arms": str(self.dc.get("long_hair_arms", "through")),
                       "eyes_through": str(self.dc.get("eyes_through", "on")),
                       "eyes_through_pct": int(self.dc.get("eyes_through_pct", 50)),
                       "nose": str(self.dc.get("nose", "original")),
                       "nose_strength": int(self.dc.get("nose_strength", 100)),
                       "nose_size": int(self.dc.get("nose_size", 100)),
                       "nose_y": int(self.dc.get("nose_y", 0)),
                       "rim": str(self.dc.get("rim", "on")),
                       "rim_strength": int(self.dc.get("rim_strength", 50)),
                       "rim_color": str(self.dc.get("rim_color", "lilac")),
                       "rim_width": int(self.dc.get("rim_width", 5))}}
        if me.epoch:
            st["context"] = int(me.epoch.context_used or 0)
            st["cap"] = int(me.context_cap() or 0)
        if chat:
            h, v = chat.hearing, chat.voice
            st.update(mic=chat.mic_state(), recording=bool(h and h.recording), semi=bool(h and h.semi),
                      lang=chat.lang(), hearing=(h.ready() if h else None),
                      voice=(bool(v.enabled) if v else None), speaking=bool(v and v.speaking),
                      busy=me.lock.locked())
        return st

    def cam_state(self) -> dict:
        """What the page needs to hold the camera itself (camera.source "interface")."""
        cam = self.me.camera
        cc = cam.cc
        return {"source": cam.source(), "awake": cam.awake(), "owner": cam.page_id,
                "device": str(cc.get("browser_device", "") or ""), "w": int(cc.get("width", 1280)),
                "h": int(cc.get("height", 720)), "fps": int(cc.get("fps", 30)),
                "side": int(cc.get("max_side", 768)), "q": int(cc.get("jpeg_quality", 85)),
                "rotate": int(cc.get("rotate", 0)) % 360, "mirror": bool(cc.get("mirror")),
                "warm_ms": 700}

    # ------------------------------------------------------------ the Info tab

    @staticmethod
    def media_kind(m: bytes) -> dict:
        if m[:2] == b"\xff\xd8":
            return {"kind": "image", "kb": len(m) // 1024}
        return {"kind": "audio", "kb": len(m) // 1024, "seconds": round(max(0, len(m) - 44) / 32000, 1)}

    def info(self) -> dict:
        """The last few turns in full, newest first (pictures and audio as links to /api/media)."""
        out = []
        for e in reversed(list(self.me.inspect)):
            item = {k: v for k, v in e.items() if k != "media"}
            item["media"] = [self.media_kind(m) for m in e.get("media") or []]
            out.append(item)
        return {"entries": out, "keep": self.me.inspect.maxlen}

    def media(self, n: int, i: int):
        for e in self.me.inspect:
            if e["n"] == n and 0 <= i < len(e.get("media") or []):
                m = e["media"][i]
                return m, ("image/jpeg" if m[:2] == b"\xff\xd8" else "audio/wav")
        return None, None

    # ------------------------------------------------------------ Summaries (read only: her history stays as written)

    def episodes(self) -> dict:
        from ..mind import framing
        eps = self.me.episodes.all()
        n_prompt = int(self.cfg["memory"].get("summary_episodes", 3))
        in_prompt = {e["id"] for e in self.me.prompt_episodes()}
        out = [{"id": e["id"], "ts": e.get("ts"), "when": framing.ago(e.get("ts")) if e.get("ts") else "undated",
                "date": (e.get("ts") or "")[:10], "text": e.get("text", ""), "source": e.get("source", ""),
                "version": e.get("version", 1), "in_prompt": e["id"] in in_prompt} for e in reversed(eps)]
        return {"episodes": out, "in_prompt": n_prompt}

    # ------------------------------------------------------------ Lorebook

    def lore(self) -> dict:
        from ..jsonio import read_json
        lb = self.me.lore
        try:
            entries = read_json(lb.path, []) or []
        except Exception as e:
            return {"entries": [], "error": f"lorebook.json can't be read: {e}"}
        return {"entries": entries if isinstance(entries, list) else [], "error": lb.error or ""}

    def save_lore(self, entries) -> str:
        """Writes the whole lorebook, after saving the version it replaces to data/backups/lorebook/."""
        from datetime import datetime
        from ..jsonio import write_json
        from ..paths import BACKUP_DIR
        if not isinstance(entries, list) or len(entries) > 5000:
            return "that isn't a lorebook"
        clean = []
        for item in entries:
            if not isinstance(item, dict):
                return "that isn't a lorebook"
            keys = item.get("keys") or []
            if isinstance(keys, str):
                keys = keys.split(",")
            entry = {k: v for k, v in item.items() if k not in ("name", "keys", "text")}   # anything else is kept
            entry = {"name": str(item.get("name") or "").strip()[:200],
                     "keys": [str(k).strip()[:100] for k in keys if str(k).strip()][:50],
                     "text": str(item.get("text") or "").strip()[:8000], **entry}
            clean.append(entry)
        path = self.me.lore.path
        try:
            if path.exists():
                folder = BACKUP_DIR / "lorebook"
                folder.mkdir(parents=True, exist_ok=True)
                stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
                shutil.copy2(path, folder / f"lorebook_{stamp}.json")
                for old in sorted(folder.glob("lorebook_*.json"))[:-LORE_BACKUPS_KEPT]:
                    old.unlink()
            write_json(path, clean)
        except OSError as e:
            return f"couldn't save: {e}"
        self.me.lore.reload_if_changed()
        return ""

    # ------------------------------------------------------------ Character card (config\persona.md)

    def persona_card(self) -> dict:
        """Her character card as written (comments and {user}/{companion} included), for the Card tab."""
        from ..paths import PERSONA_PATH
        try:
            text = PERSONA_PATH.read_text(encoding="utf-8") if PERSONA_PATH.exists() else ""
            stamp = PERSONA_PATH.stat().st_mtime_ns if PERSONA_PATH.exists() else 0
        except OSError as e:
            return {"text": "", "stamp": 0, "error": f"persona.md can't be read: {e}"}
        from ..pronouns import LABELS
        return {"text": text, "stamp": str(stamp), "user": self.me.user, "companion": self.me.name,
                "pronouns": LABELS[pronoun_form(self.cfg)],
                "path": "config\\persona.md", "error": ""}

    def save_persona_card(self, text, stamp) -> str:
        """Writes persona.md, after keeping the version it replaces in data/backups/persona/ (every one
        is kept: they're small). Refused if the file changed on disk since the tab loaded it."""
        import os
        from datetime import datetime
        from ..paths import BACKUP_DIR, PERSONA_PATH
        from ..term import info
        text = str(text if text is not None else "").replace("\r\n", "\n")
        if not text.strip():
            return "The card is empty. She needs at least a few lines."
        if len(text) > 200_000:
            return "That card is too long."
        try:
            now = str(PERSONA_PATH.stat().st_mtime_ns) if PERSONA_PATH.exists() else "0"
            if str(stamp) != now:
                return "persona.md was changed outside this tab since you opened it. Copy your edits, then reopen the Card tab."
            if PERSONA_PATH.exists():
                if PERSONA_PATH.read_text(encoding="utf-8") == text:
                    return ""
                folder = BACKUP_DIR / "persona"
                folder.mkdir(parents=True, exist_ok=True)
                stamp_name = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')
                dest, n = folder / f"persona_{stamp_name}.md", 1
                while dest.exists():                          # two saves in one second: keep both
                    n += 1
                    dest = folder / f"persona_{stamp_name}_{n}.md"
                shutil.copy2(PERSONA_PATH, dest)
            tmp = PERSONA_PATH.with_suffix(".md.tmp")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, PERSONA_PATH)
        except OSError as e:
            return f"couldn't save: {e}"
        info(f"{self.me.name}'s character card was saved (config\\persona.md); the old one is in data\\backups\\persona.")
        return ""

    # ------------------------------------------------------------ Settings

    def settings(self) -> dict:
        out = []
        for s in SETTINGS:
            spot = self.cfg
            for p in s["path"]:
                spot = spot.get(p, {}) if isinstance(spot, dict) else {}
            if s.get("dynamic") == "models" or s.get("closet"):
                continue                                   # (chosen in the Closet tab)
            if s.get("dynamic") == "brains":
                s, spot = self.brain_setting(s)
            if s.get("dynamic") == "speaker":
                s = {**s, "options": [["me", f"You ({self.me.user})"], *s["options"][1:]]}
            if s.get("bool"):
                spot = "on" if spot is True else "off"     # (stored as true/false, shown as a choice)
            if "{roam}" in s.get("help", ""):
                from ..mind import roam as _roam
                s = {**s, "help": s["help"].replace("{roam}", _roam.describe(self.cfg))}
            out.append({**s, "key": ".".join(s["path"]), "value": spot})
        return {"settings": out}

    def brain_setting(self, spec: dict):
        """Her brain: the choice saved in config.json (shown as chosen), with which one is running now
        and which aren't installed yet in the labels."""
        from .. import config
        from ..llm import brains
        from ..jsonio import read_json
        running = self.cfg.get("_brain_running") or brains.choice(self.cfg)
        saved = str((read_json(config.CONFIG_PATH) or {}).get("brain") or running)
        options = []
        for b, info in brains.BRAINS.items():
            label = info["short"]
            if b == running:
                label += " · running now"
            elif not brains.installed(self.cfg, b):
                label += " · not installed yet"
            options.append([b, label])
        return {**spec, "options": options}, saved

    def set_setting(self, key: str, value) -> str:
        from .. import config
        spec = next((s for s in SETTINGS if ".".join(s["path"]) == key), None)
        if not spec:
            return "no such setting"
        if spec.get("dynamic") == "models":
            options = [m.name for m in self.models()]
            spec = {**spec, "options": [[o, o] for o in options]}
        if spec.get("kind") == "text":
            value = " ".join(str(value or "").split())[: int(spec.get("max_len", 40))]
            if key == "user_name" and not value:
                return "your name can't be empty"
            try:
                config.save_setting(self.cfg, tuple(spec["path"]), value)
            except OSError as e:
                return f"couldn't save: {e}"
            if key == "user_name":
                self.me.user = value                 # her persona's {user} follows at her next fresh start
            return ""
        if spec.get("kind") == "choice":
            if value not in [o[0] for o in spec["options"]]:
                return "not one of the choices"
            if spec.get("bool"):
                value = value == "on"                       # (stored as true/false)
            running = self.cfg.get("_brain_running") or self.cfg.get("brain")
            try:
                config.save_setting(self.cfg, tuple(spec["path"]), value)
            except OSError as e:
                return f"couldn't save: {e}"
            if key == "brain":
                self.cfg["brain"] = running          # saved for next start; this run keeps the brain it loaded
            if key == "camera.keep_awake":
                self.me.camera.set_awake(value == "on")
            if key == "camera.source" and value == "python":
                cam = self.me.camera
                cam.page_id = ""                     # the page sees the switch and lets go
                if cam.wanted_open():
                    threading.Timer(1.5, cam.open_soon).start()
            return ""
        try:
            value = round(float(value) / spec["step"]) * spec["step"]
            value = int(value) if float(spec["step"]).is_integer() else round(value, 4)   # (0.25 steps stay 0.25)
        except (TypeError, ValueError):
            return "that isn't a number"
        value = max(spec["min"], min(spec["max"], value))
        try:
            config.save_setting(self.cfg, tuple(spec["path"]), value)
        except OSError as e:
            return f"couldn't save: {e}"
        return ""

    # ------------------------------------------------------------ from the page

    def say(self, text: str) -> str:
        chat = self.get_chat()
        if not chat:
            return f'Open "Talk to {self.me.name}" in Z-Arc first.'
        text = (text or "").strip()
        if text:
            chat.events.put(("web", text[:4000]))
        return ""

    def action(self, name: str) -> str:
        if name not in ACTIONS:
            return "unknown button"
        if name != "interrupt" and not self.get_chat():
            return f'Open "Talk to {self.me.name}" in Z-Arc first.'
        self.on_key(name, None)
        return ""

    # ------------------------------------------------------------ opening it

    def open(self, url: str) -> str:
        """display.face_open: "app" (its own window, no browser bars; Edge or Chrome), "browser", "off"."""
        how = str(self.dc.get("face_open", "app")).lower()
        if how == "off":
            return ""
        if how == "app":
            for exe in self.app_browsers():
                try:
                    subprocess.Popen([exe, f"--app={url}", "--start-maximized"],
                                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    return "app"
                except OSError:
                    continue
        import webbrowser
        return "browser" if webbrowser.open(url) else ""

    @staticmethod
    def app_browsers() -> list:
        found = []
        for name in ("msedge", "chrome"):
            hit = shutil.which(name)
            if hit:
                found.append(hit)
        import os
        for base in (os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                     os.environ.get("ProgramFiles", r"C:\Program Files"),
                     os.environ.get("LOCALAPPDATA", "")):
            if not base:
                continue
            for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
                p = Path(base) / rel
                if p.exists():
                    found.append(str(p))
        return found


def sse(handler, q, face, page: str = "") -> None:
    """The page's live stream: her words as she writes them, finished turns, and what's switched on.
    When it drops (the window closed, crashed, or the computer slept), a camera that page was holding
    goes straight back to Z-Arc's reader."""
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream")
    handler.send_header("Cache-Control", "no-cache")
    handler.end_headers()
    last_state = None
    key = page or f"anon-{id(q)}"
    with face.windows_lock:
        face.pages[key] = face.pages.get(key, 0) + 1
        face.windows_seen = True
    idle = 0
    try:
        while True:
            try:
                msg = q.get(timeout=0.25)
            except queue.Empty:
                msg = None
            if msg is not None:
                handler.wfile.write(("data: " + json.dumps(msg) + "\n\n").encode())
            state = face.state()
            if state != last_state:
                last_state = state
                handler.wfile.write(("data: " + json.dumps({"t": "state", **state}) + "\n\n").encode())
            elif msg is None:
                if key in face.said_bye:                  # that page closed: this stream is done
                    return
                idle += 1
                if idle % 8 == 0:                         # every ~2 s, so a closed window is noticed quickly
                    handler.wfile.write(b": keepalive\n\n")
            handler.wfile.flush()
    except (BrokenPipeError, ConnectionResetError, OSError):
        return
    finally:
        face.unsubscribe(q)
        with face.windows_lock:
            face.pages[key] = face.pages.get(key, 1) - 1
            if face.pages[key] <= 0:
                face.pages.pop(key, None)
        if page:
            face.me.camera.page_release(page, "her interface closed")
