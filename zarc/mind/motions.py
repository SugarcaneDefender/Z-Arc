"""Her motions: VRM Animation (.vrma) and MikuMikuDance (.vmd) files in config\\motions, played on her body.

    config\\motions\\*.vrma          one motion each (VRoid's free pack, BOOTH, bvh2vrma, Blender...)
    config\\motions\\*.vmd           MMD motions (dances, idle loops), translated onto her VRM bones
    config\\motions\\motions.json    what she calls each one, a short note, on/off, and the prompt switch
    config\\motions\\.thumbs\\       the preview pictures the Motions tab makes (her, mid-motion)

She moves with a tag: [dance: spin] plays the motion she calls "spin" (the word before the colon is
`tag`, "dance" by default). The Motions tab plays one when tapped, renames it, notes what it looks like,
and switches it (or all of them) on and off. While motions are on, a short how-to and the list of her
enabled motions join her system prompt (at her next tidy-up or /reload, like cues); all off = nothing.

Her idle can be one of them too: it loops under everything (the end blended into the start over
`loop` seconds, so an imperfect loop doesn't jump), and her tag motions play over it and hand back to it.
With `tidy` on, the loop is fitted to her body once when it's chosen: a loop leaning her back more than
5 degrees is stood up, and her arms are kept out of her torso, chest and skirt (static/tidy.js).

Like everything else of hers in config\\, none of this ships with Z-Arc.
"""

import re
import threading

from ..jsonio import read_json, write_json
from ..paths import CONFIG_DIR

FOLDER = CONFIG_DIR / "motions"
SETTINGS = FOLDER / "motions.json"
THUMBS = FOLDER / ".thumbs"
LOCK = threading.RLock()      # the tab can send several changes at once; one at a time
NAME_OK = re.compile(r"[a-z0-9][a-z0-9 _-]{0,23}")

KINDS = (".vrma", ".vmd")
DEFAULT_HOW = ("You can move your body with motion tags: write [{tag}: name] where it fits and your body does "
               "that motion. Use one only now and then, when it really suits the moment.")


def default_name(stem: str) -> str:
    """A first name from the file name: "VRMA_05_spin" -> "spin", "Happy Wave" -> "happy wave"."""
    s = re.sub(r"(?i)^vrma[_ -]*\d*[_ -]*", "", stem).replace("_", " ").strip().lower()
    s = re.sub(r"[^a-z0-9 _-]", "", s)[:24].strip()
    return s or re.sub(r"[^a-z0-9]", "", stem.lower())[:24] or "motion"


class Motions:
    def files(self) -> list:
        if not FOLDER.is_dir():
            return []
        return sorted((p for p in FOLDER.iterdir() if p.is_file() and p.suffix.lower() in KINDS),
                      key=lambda p: p.name.lower())

    def settings(self) -> dict:
        try:
            d = read_json(SETTINGS) or {}
        except Exception:
            d = {}
        d.setdefault("enabled", True)
        d.setdefault("tag", "dance")
        d.setdefault("how", DEFAULT_HOW)
        d.setdefault("motions", {})
        d.setdefault("idle", "")                     # her idle loop: a file here, or "" for the built-in one
        d.setdefault("tidy", True)                   # tidy the idle for her body: stand up, arms clear
        # every file gets an entry (a new file: on, named from its file name, unique)
        taken = {m.get("name") for m in d["motions"].values()}
        for f in self.files():
            if f.name not in d["motions"]:
                base, n, name = default_name(f.stem), 2, None
                name = base
                while name in taken:
                    name, n = f"{base} {n}", n + 1
                taken.add(name)
                d["motions"][f.name] = {"name": name, "on": True, "note": ""}
        for m in d["motions"].values():
            m.setdefault("loop", 0.5)                  # seconds of the end blended into the start, as an idle
        return d

    def save(self, d: dict) -> None:
        FOLDER.mkdir(parents=True, exist_ok=True)
        write_json(SETTINGS, d)

    def listing(self) -> dict:
        d = self.settings()
        present = {f.name for f in self.files()}
        return {"enabled": d["enabled"], "tag": d["tag"], "how": d["how"], "default_how": DEFAULT_HOW,
                "idle": d["idle"] if d["idle"] in present else "", "tidy": d["tidy"],
                "files": [{"file": f, **m, "kind": f.rsplit(".", 1)[-1].lower(), "thumb": (THUMBS / (f + ".jpg")).exists()}
                          for f, m in d["motions"].items() if f in present]}

    def by_name(self, name: str):
        """The file her tag means ("spin" -> "VRMA_05.vrma"), if it's on."""
        d = self.settings()
        name = (name or "").strip().lower()
        for f, m in d["motions"].items():
            if m.get("name") == name and m.get("on", True) and (FOLDER / f).exists():
                return f
        return None

    def system_note(self) -> str:
        d = self.settings()
        if not d["enabled"]:
            return ""
        on = [(m["name"], (m.get("note") or "").strip()) for f, m in d["motions"].items()
              if m.get("on", True) and (FOLDER / f).exists()]
        if not on:
            return ""
        listed = "; ".join(f"[{d['tag']}: {n}]" + (f" ({note})" if note else "") for n, note in on)
        how = (d.get("how") or DEFAULT_HOW).replace("{tag}", d["tag"])
        return "## Your motions\n" + how + " Your motions: " + listed + "."

    # ------------------------------------------------------------ changes from the Motions tab

    def change(self, data: dict) -> str:
        with LOCK:
            return self._change(data)

    def _change(self, data: dict) -> str:
        d = self.settings()
        action = str(data.get("action", ""))
        if action == "set":
            f = str(data.get("file", ""))
            m = d["motions"].get(f)
            if not m:
                return "no such motion"
            if "name" in data:
                name = re.sub(r"\s+", " ", str(data["name"]).strip().lower())
                if not NAME_OK.fullmatch(name):
                    return "A name: lowercase letters, numbers, spaces, - and _ (up to 24)."
                if any(o.get("name") == name for k, o in d["motions"].items() if k != f):
                    return f"Another motion is already called {name}."
                m["name"] = name
            if "on" in data:
                m["on"] = bool(data["on"])
            if "note" in data:
                m["note"] = re.sub(r"\s+", " ", str(data["note"])).strip()[:120]
            if "loop" in data:
                try:
                    m["loop"] = round(max(0.0, min(3.0, float(data["loop"]))), 2)
                except (TypeError, ValueError):
                    return "The loop smoothing is a number of seconds (0 to 3)."
        elif action == "tidy":
            d["tidy"] = bool(data.get("on"))
        elif action == "idle":
            f = str(data.get("file", ""))
            if f and f not in d["motions"]:
                return "no such motion"
            d["idle"] = f
        elif action == "all":
            d["enabled"] = bool(data.get("enabled"))
        elif action == "how":
            text = re.sub(r"\s+", " ", str(data.get("how", ""))).strip()[:600]
            d["how"] = text or DEFAULT_HOW
        elif action == "tag":
            tag = str(data.get("tag", "")).strip().lower()
            if not re.fullmatch(r"[a-z][a-z0-9_-]{0,15}", tag):
                return "The tag word: lowercase letters (and numbers), up to 16."
            d["tag"] = tag
        else:
            return "unknown action"
        self.save(d)
        return ""

    def add(self, filename: str, data: bytes) -> str:
        name = re.sub(r"[^A-Za-z0-9 ._()-]", "_", filename).strip() or "motion.vrma"
        if not name.lower().endswith(KINDS):
            return "That isn't a .vrma or .vmd file."
        if name.lower().endswith(".vrma") and data[:4] != b"glTF":
            return "That file isn't a VRM Animation (it should start like a .glb)."
        if name.lower().endswith(".vmd") and not data.startswith(b"Vocaloid Motion Data"):
            return "That file isn't an MMD motion (.vmd)."
        stem, ext = name.rsplit(".", 1)
        if not stem.strip("_ ."):                     # a name in Japanese (MMD motions often are)
            stem = "motion"
        FOLDER.mkdir(parents=True, exist_ok=True)
        with LOCK:
            name, n = f"{stem}.{ext}", 2
            while (FOLDER / name).exists():          # never write over one already there
                name, n = f"{stem} ({n}).{ext}", n + 1
            (FOLDER / name).write_bytes(data)
            self.save(self.settings())
        return ""

    def remove(self, file: str) -> str:
        p = FOLDER / file
        if not p.exists() or p.parent != FOLDER or p.suffix.lower() not in KINDS:
            return "no such motion"
        with LOCK:
            p.unlink()
            (THUMBS / (file + ".jpg")).unlink(missing_ok=True)
            d = self.settings()
            d["motions"].pop(file, None)
            if d.get("idle") == file:
                d["idle"] = ""
            self.save(d)
        return ""

    def save_thumb(self, file: str, jpeg: bytes) -> str:
        if not (FOLDER / file).exists() or jpeg[:2] != b"\xff\xd8" or len(jpeg) > 2_000_000:
            return "no"
        THUMBS.mkdir(parents=True, exist_ok=True)
        (THUMBS / (file + ".jpg")).write_bytes(jpeg)
        return ""
