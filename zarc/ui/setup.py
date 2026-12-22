"""First-run setup, in its own window: her name and yours, her brain (picked for your graphics card, with
a bar showing how much of it each choice takes), and her character card. Also the menu's [4] Setup,
to change any of them later.

It runs before her brain is loaded, on its own little server (this computer only, a random port, a key in
the address, like her interface). Z-Arc itself still never goes online: the brain's download is done by
setup_assets.py (the installer), started from here as its own process, and the page only watches the
files arrive in models\\.
"""

import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import config
from ..llm import brains, hardware
from ..paths import MODELS_DIR, PERSONA_PATH, ROOT
from ..term import info, ok, warn

PAGE = Path(__file__).with_name("setup.html")
STATIC = Path(__file__).with_name("static")
# Kokoro's preset voices, by how they sound (its best-rated first in each group). A custom voice can be set
# later in config.json (speech.voice). The Japanese and Mandarin voices speak English with their accent.
VOICES = [
    ["American, female", [["af_heart", "Heart: warm"], ["af_bella", "Bella: bright"], ["af_nicole", "Nicole: soft, close"],
                          ["af_aoede", "Aoede"], ["af_kore", "Kore"], ["af_sarah", "Sarah"], ["af_nova", "Nova"],
                          ["af_sky", "Sky"], ["af_alloy", "Alloy"], ["af_jessica", "Jessica"], ["af_river", "River"]]],
    ["American, male", [["am_michael", "Michael: calm"], ["am_fenrir", "Fenrir: deep"], ["am_puck", "Puck: lively"],
                        ["am_echo", "Echo"], ["am_eric", "Eric"], ["am_liam", "Liam"], ["am_onyx", "Onyx"],
                        ["am_adam", "Adam"], ["am_santa", "Santa"]]],
    ["British, female", [["bf_emma", "Emma"], ["bf_isabella", "Isabella"], ["bf_alice", "Alice"], ["bf_lily", "Lily"]]],
    ["British, male", [["bm_george", "George"], ["bm_fable", "Fable"], ["bm_lewis", "Lewis"], ["bm_daniel", "Daniel"]]],
    ["Japanese (speaking English)", [["jf_alpha", "Alpha (female)"], ["jf_gongitsune", "Gongitsune (female)"],
                                     ["jf_nezumi", "Nezumi (female)"], ["jf_tebukuro", "Tebukuro (female)"],
                                     ["jm_kumo", "Kumo (male)"]]],
    ["Mandarin (speaking English)", [["zf_xiaobei", "Xiaobei (female)"], ["zf_xiaoni", "Xiaoni (female)"],
                                     ["zf_xiaoxiao", "Xiaoxiao (female)"], ["zf_xiaoyi", "Xiaoyi (female)"],
                                     ["zm_yunjian", "Yunjian (male)"], ["zm_yunxi", "Yunxi (male)"],
                                     ["zm_yunxia", "Yunxia (male)"], ["zm_yunyang", "Yunyang (male)"]]],
]
ALL_VOICES = {v for _, group in VOICES for v, _ in group}
# The acknowledgement shown before setup (and again whenever this changes, or it's never been accepted).
TERMS_VERSION = "1"

DEFAULT_VOICE = {"she": "af_heart", "he": "am_michael"}
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


class Setup:
    def __init__(self, cfg: dict, first_run: bool):
        self.cfg = cfg
        self.first_run = first_run
        self.token = secrets.token_urlsafe(18)
        self.hw = None
        self.done = threading.Event()
        self.dl = {"proc": None, "started": 0.0, "error": "", "log": []}
        self.lock = threading.Lock()
        self.pv_lock = threading.Lock()
        self.declined = False
        self.seen = 0.0                          # the page's last request (it asks every few seconds)

    # ---------------------------------------------------------------- what the page shows

    def hardware(self) -> dict:
        if self.hw is None:
            self.hw = hardware.detect(str(self.cfg.get("backend", "")))
        return self.hw

    def state(self) -> dict:
        hw = self.hardware()
        budget = hw["budget_gb"] or 8.0
        m = brains.model(self.cfg)
        picked = str(m.get("choice") or "")
        options = []
        for e in brains.CATALOG:
            ctx = brains.best_context(e, budget)
            options.append({"id": e["id"], "family": e["family"], "label": e["label"], "blurb": e["blurb"],
                            "uncensored": e["uncensored"], "download_gb": round(e["gb"] + e["enc"][2], 1),
                            "ram_gb": e["ram_gb"], "ctx": ctx,
                            "parts": {n: brains.estimate(e, n) for n in brains.CONTEXTS}})
        try:
            card = PERSONA_PATH.read_text(encoding="utf-8")
        except OSError:
            card = ""
        from ..pronouns import LABELS, form
        return {"first_run": self.first_run,
                "terms": str(self.cfg.get("terms_accepted", "")).startswith(TERMS_VERSION + " "),
                "companion": self.cfg.get("companion_name", ""), "user": self.cfg.get("user_name", ""),
                "pronouns": form(self.cfg), "pronoun_labels": LABELS,
                "voice": (self.cfg.get("speech") or {}).get("voice", "af_heart"), "voices": VOICES,
                "default_voice": DEFAULT_VOICE,
                "hardware": {"how": hw["how"], "budget_gb": hw["budget_gb"], "gpu": hw["gpu"],
                             "ram_gb": round(hw["ram_mb"] / 1024, 1)},
                "target": brains.TARGET_SHARE, "suggested": brains.suggest(budget),
                "options": options, "contexts": brains.CONTEXTS,
                "picked": picked, "picked_ctx": int(m.get("ctx_size") or 0),
                "installed": brains.installed(self.cfg), "card": card, "download": self.progress()}

    def progress(self) -> dict:
        """The brain's download, measured by watching the files arrive (Hugging Face's own download
        writes .incomplete files under models\\.cache until each is finished)."""
        with self.lock:
            p = self.dl["proc"]
            running = bool(p and p.poll() is None)
            code = None if (p is None or running) else p.returncode
            err = self.dl["error"]
        m = brains.model(self.cfg)
        e = brains.entry(str(m.get("choice") or ""))
        total = int((e["gb"] + e["enc"][2]) * 1e9) if e else 0
        have = 0
        if e:
            for name in (e["file"], e["enc"][1]):
                f = MODELS_DIR / name
                if f.is_file():
                    have += f.stat().st_size
            if running:
                for f in (MODELS_DIR / ".cache").rglob("*.incomplete") if (MODELS_DIR / ".cache").exists() else []:
                    try:
                        have += f.stat().st_size
                    except OSError:
                        pass
        return {"running": running, "code": code, "error": err, "have": have, "total": total,
                "log": self.dl["log"][-4:]}

    # ---------------------------------------------------------------- what the page asks for

    def act(self, data: dict) -> str:
        a = str(data.get("action", ""))
        if a == "terms":
            from datetime import datetime
            stamp = f"{TERMS_VERSION} {datetime.now().isoformat(timespec='seconds')}"
            self.cfg["terms_accepted"] = stamp
            config.save_setting(self.cfg, ("terms_accepted",), stamp)
            info("Terms accepted.")
            return ""
        if a == "decline":
            self.declined = True
            self.done.set()
            return ""
        if a == "names":
            her = " ".join(str(data.get("companion", "")).split())[:40]
            you = " ".join(str(data.get("user", "")).split())[:40]
            if not her or not you:
                return "Both names, please."
            from ..pronouns import form
            pron = form(str(data.get("pronouns", "she")))
            self.cfg["companion_name"], self.cfg["user_name"] = her, you
            config.save_setting(self.cfg, ("companion_name",), her)
            config.save_setting(self.cfg, ("user_name",), you)
            config.save_setting(self.cfg, ("companion_pronouns",), pron)
            voice = str(data.get("voice") or "")
            if voice and (voice in ALL_VOICES or voice == (self.cfg.get("speech") or {}).get("voice")):
                config.save_setting(self.cfg, ("speech", "voice"), voice)
            # how Whisper (or you) might write her name: the name itself, for a start
            config.save_setting(self.cfg, ("attention", "name_spellings"), [her.lower()])
            return ""
        if a == "brain":
            with self.lock:
                if self.dl["proc"] and self.dl["proc"].poll() is None:
                    return "A download is still running: let it finish (or close setup) first."
            try:
                ctx = int(data.get("ctx") or 0)
                if ctx not in brains.CONTEXTS:
                    ctx = brains.best_context(brains.entry(str(data.get("id"))), self.hardware()["budget_gb"] or 8)
                brains.apply(self.cfg, str(data.get("id", "")), ctx)
            except ValueError as e:
                return str(e)
            config.save_setting(self.cfg, ("model",), brains.model(self.cfg))
            if not brains.installed(self.cfg):
                return self.download()
            return ""
        if a == "download":
            return self.download()
        if a == "card":
            text = str(data.get("text") or "").replace("\r\n", "\n")
            if not text.strip():
                return "The card is empty: it needs at least a few lines."
            try:
                if PERSONA_PATH.exists() and PERSONA_PATH.read_text(encoding="utf-8") != text:
                    from datetime import datetime
                    from ..paths import BACKUP_DIR
                    folder = BACKUP_DIR / "persona"
                    folder.mkdir(parents=True, exist_ok=True)
                    (folder / f"persona_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.md").write_text(
                        PERSONA_PATH.read_text(encoding="utf-8"), encoding="utf-8")
                PERSONA_PATH.write_text(text, encoding="utf-8")
            except OSError as e:
                return f"couldn't save: {e}"
            return ""
        if a == "import_remove":
            return self.import_remove(str(data.get("name", "")))
        if a == "finish" and not str(self.cfg.get("terms_accepted", "")).startswith(TERMS_VERSION + " "):
            return "Please accept the terms first."
        if a == "finish":
            if not (self.cfg.get("companion_name") and self.cfg.get("user_name")):
                return "Names first."
            if not brains.installed(self.cfg):
                return "The brain isn't downloaded yet."
            config.save_setting(self.cfg, ("first_run_done",), True)
            self.done.set()
            return ""
        return "unknown action"

    def download(self) -> str:
        """The installer, as its own process: setup_assets.py --model-only (finds copies you already have
        nearby, downloads the rest into models\\)."""
        with self.lock:
            if self.dl["proc"] and self.dl["proc"].poll() is None:
                return ""
            env = dict(os.environ, PYTHONIOENCODING="utf-8", HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1",
                       HF_HUB_DISABLE_PROGRESS_BARS="1", NO_COLOR="1")
            try:
                proc = subprocess.Popen([sys.executable, str(ROOT / "setup_assets.py"), "--model-only"], cwd=str(ROOT),
                                        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                        encoding="utf-8", errors="replace", creationflags=NO_WINDOW)
            except OSError as e:
                self.dl["error"] = str(e)
                return f"couldn't start the download: {e}"
            self.dl.update(proc=proc, started=time.time(), error="", log=[])
        info(f"Downloading the brain ({brains.label(self.cfg)}) into models\\ ...")
        threading.Thread(target=self._watch, args=(proc,), daemon=True).start()
        return ""

    def _watch(self, proc) -> None:
        for line in proc.stdout:
            line = re.sub(r"\x1b\[[0-9;]*m", "", line).rstrip()          # (the installer's colours)
            if line:
                with self.lock:
                    self.dl["log"].append(line[-200:])
                    self.dl["log"] = self.dl["log"][-40:]
        proc.wait()
        fresh = config.load()                    # the installer wrote where the files are
        self.cfg["model"] = fresh.get("model", self.cfg.get("model"))
        if proc.returncode == 0 and brains.installed(self.cfg):
            ok(f"The brain is ready: {brains.label(self.cfg)}")
        else:
            with self.lock:
                self.dl["error"] = (self.dl["log"][-1] if self.dl["log"] else "the download stopped") + \
                                   " (try again; it picks up where it left off)"
            warn("The brain's download didn't finish: " + self.dl["error"])

    # ---------------------------------------------------------------- bringing history from Z-Waif

    def inbox(self) -> Path:
        from ..paths import DATA
        return DATA / "import_inbox"

    def _scan(self):
        """Everything in the list, read: Z-Waif logs (by Z-Waif's importer), and everything else (by
        zarc/importers/others.py). Character.AI's character.json greetings name the chats they open."""
        from ..importers import others, zwaif
        files = sorted(self.inbox().glob("*")) if self.inbox().exists() else []
        zw, rest, problems = [], [], []
        for f in files:
            kind = "unknown"
            if f.suffix.lower() == ".json":
                try:
                    kind = zwaif.detect(zwaif.load_json(f))
                except Exception:
                    kind = "unknown"
            (zw if kind in ("chatlog", "summaries") else rest).append(f)
        chats, summaries, zprob = zwaif.collect([str(f) for f in zw]) if zw else ([], [], [])
        problems += zprob
        reads = {f.name: others.read(f) for f in rest}
        greetings = {c["greeting"].strip(): c["name"] for r in reads.values() for c in r["cards"] if c.get("greeting")}
        if greetings:
            reads = {f.name: (others.read(f, greetings) if reads[f.name]["kind"] == "characterai" else reads[f.name]) for f in rest}
        return chats, summaries, reads, problems

    def import_list(self) -> dict:
        """What's in the list, for the page: Z-Waif logs in Z-Waif's order, conversations from other apps
        (with a preview and what needs choosing), and characters (cards) that can join her system prompt."""
        from ..importers.others import macros
        chats, summaries, reads, problems = self._scan()
        convs, cards = [], []
        her, you = self.cfg.get("companion_name") or "{{char}}", self.cfg.get("user_name") or "{{user}}"
        for fname, r in reads.items():
            if r["problem"]:
                problems.append(r["problem"])
            for c in r["conversations"]:
                ms = c["messages"]
                days = [m["ts"][:10] for m in ms if m["ts"]]
                convs.append({"key": c["key"], "file": fname, "title": c["title"], "source": c["source"], "who": c["who"],
                              "speakers": c["speakers"], "count": len(ms), "from": days[0] if days else "",
                              "to": days[-1] if days else "",
                              "preview": [{"user": m["user"], "speaker": m["speaker"],
                                           "text": macros(m["text"], her, you)[:160]} for m in ms[:4]],
                              "pick": c["source"] != "characterai" or bool(c.get("character")) or c["who"] == "known"})
            if r["cards"] and not r["conversations"]:
                # Character cards aren't brought over: Z-Arc's own system prompt (step 3) says who she is.
                # (Character.AI's character.json still helps here: its greetings name the chats they open.)
                cards.append(f"{fname}: " + ", ".join(c["name"] for c in r["cards"][:5])
                             + " (character" + ("s" if len(r["cards"]) > 1 else "") + "): not imported; "
                             + "your system prompt is where your companion's personality goes")
        return {"chats": [p.name for p in chats], "summaries": [p.name for p in summaries], "convs": convs,
                "cards": cards, "problems": problems}

    def import_add(self, name: str, data: bytes) -> str:
        name = Path(str(name)).name.strip()
        if not name.lower().endswith((".json", ".jsonl", ".png")):
            return f"{name}: Z-Arc reads .json, .jsonl and character card .png files"
        folder = self.inbox()
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)          # the same name again replaces it (picked twice)
        return ""

    def import_remove(self, name: str) -> str:
        f = self.inbox() / Path(str(name)).name
        if f.is_file():
            f.unlink()
        return ""

    def import_run(self, picks: dict | None = None) -> dict:
        """Imports the Z-Waif logs and the chosen conversations (entries imported before are skipped), then
        empties the list: the history itself now lives in data\\log\\imported and her memories."""
        from ..importers import others, zwaif
        from ..memory.episodes import Episodes
        if not (self.cfg.get("companion_name") and self.cfg.get("user_name")):
            return {"problem": "Names first (step 1)."}
        picks = picks or {}
        chats, summaries, reads, problems = self._scan()
        todo = [(c, picks.get(c["key"]) or {}) for r in reads.values() for c in r["conversations"]]
        todo = [(c, p) for c, p in todo if p.get("include")]
        if not chats and not summaries and not todo:
            return {"problem": "Nothing chosen to import yet."}
        lines = []
        for r in (zwaif.import_all(chats, summaries, self.cfg, Episodes()) if (chats or summaries) else []):
            extra = f" ({r['duplicates']} already there)" if r.get("duplicates") else ""
            noun = ("exchange" if r["added"] == 1 else "exchanges") if r["kind"] == "chat" else \
                ("memory" if r["added"] == 1 else "memories")
            lines.append(f"{r['file']}: {r['added']} {noun}" + extra)
        for c, p in todo:
            r = others.import_conversation(c, self.cfg, str(p.get("companion") or ""), str(p.get("first") or "companion"))
            lines.append(f"{r['file']}: {r['added']} message{'s' if r['added'] != 1 else ''}"
                         + (f" ({r['duplicates']} already there)" if r["duplicates"] else ""))
        for f in (sorted(self.inbox().glob("*")) if self.inbox().exists() else []):
            f.unlink(missing_ok=True)
        ok("Imported: " + "; ".join(lines))
        return {"done": lines, "problems": problems}

    # ---------------------------------------------------------------- voice previews

    def preview(self, voice: str):
        """A WAV of "Hello there! How are you today?" in that voice, from zarc/voice/preview.py running in
        venv-voice (started on the first preview, kept open while setup is). (None, why) if it can't."""
        from ..voice.out import HF_HOME, VOICES_DIR, worker_python
        if voice not in ALL_VOICES:
            return None, "unknown voice"
        with self.pv_lock:                           # (its own lock: the download's progress keeps flowing)
            p = self.dl.get("preview")
            if p is None or p.poll() is not None:
                py = worker_python(self.cfg)
                if not py:
                    return None, "the voice isn't installed (run install.bat)"
                env = dict(os.environ, HF_HOME=str(HF_HOME), HF_HUB_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1",
                           PYTHONIOENCODING="utf-8", PYTHONUNBUFFERED="1", ZARC_VOICES_DIR=str(VOICES_DIR))
                p = subprocess.Popen([str(py), "-m", "zarc.voice.preview"], cwd=str(ROOT), env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, encoding="utf-8", creationflags=NO_WINDOW)
                self.dl["preview"] = p
            try:
                p.stdin.write(json.dumps({"voice": voice}) + "\n")
                p.stdin.flush()
                for line in p.stdout:                    # (the first one waits for Kokoro to load: a few seconds)
                    try:
                        msg = json.loads(line)
                    except ValueError:
                        continue
                    if "wav" in msg:
                        import base64
                        return base64.b64decode(msg["wav"]), ""
                    if "error" in msg:
                        if "local cache" in msg["error"]:
                            return None, "that voice isn't downloaded yet: run install.bat once more"
                        return None, msg["error"]
            except (OSError, ValueError) as e:
                return None, str(e)
        return None, "the voice preview stopped"

    # ---------------------------------------------------------------- the server

    def serve(self) -> None:
        me = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body, kind="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def allowed(self) -> bool:
                me.seen = time.monotonic()
                host = (self.headers.get("Host") or "").split(":")[0].strip("[]").lower()
                key = parse_qs(urlparse(self.path).query).get("k", [""])[0]
                return host in ("127.0.0.1", "localhost") and secrets.compare_digest(key, me.token)

            def do_GET(self):
                if not self.allowed():
                    return self.reply(403, b'{"error": "not allowed"}')
                path = urlparse(self.path).path
                if path == "/":
                    page = PAGE.read_text(encoding="utf-8").replace("__TOKEN__", me.token)
                    return self.reply(200, page.encode("utf-8"), "text/html; charset=utf-8")
                if path == "/api/setup":
                    return self.reply(200, json.dumps(me.state(), ensure_ascii=False).encode("utf-8"))
                if path == "/api/progress":
                    return self.reply(200, json.dumps(me.progress()).encode("utf-8"))
                if path == "/api/imports":
                    return self.reply(200, json.dumps(me.import_list(), ensure_ascii=False).encode("utf-8"))
                if path == "/api/preview":
                    wav, why = me.preview(parse_qs(urlparse(self.path).query).get("voice", [""])[0])
                    if wav:
                        return self.reply(200, wav, "audio/wav")
                    return self.reply(500, json.dumps({"error": why}).encode("utf-8"))
                if path == "/pronouns.js":
                    return self.reply(200, (STATIC / "pronouns.js").read_bytes(), "text/javascript; charset=utf-8")
                self.reply(404, b'{"error": "no such thing"}')

            def do_POST(self):
                if not self.allowed():
                    return self.reply(403, b'{"error": "not allowed"}')
                n = int(self.headers.get("Content-Length") or 0)
                path = urlparse(self.path).path
                if path == "/api/import-file":                 # one Z-Waif log, as is (up to 500 MB)
                    if n > 500_000_000:
                        return self.reply(413, b'{"error": "too big"}')
                    name = parse_qs(urlparse(self.path).query).get("name", [""])[0]
                    problem = me.import_add(name, self.rfile.read(n))
                    return self.reply(200, json.dumps({"ok": not problem, "problem": problem, **me.import_list()},
                                                      ensure_ascii=False).encode("utf-8"))
                if n > 1_000_000:
                    return self.reply(413, b'{"error": "too big"}')
                try:
                    data = json.loads(self.rfile.read(n) or b"{}")
                except ValueError:
                    return self.reply(400, b'{"error": "bad json"}')
                if isinstance(data, dict) and data.get("action") == "import_run":
                    return self.reply(200, json.dumps(me.import_run(data.get("picks")), ensure_ascii=False).encode("utf-8"))
                problem = me.act(data if isinstance(data, dict) else {})
                self.reply(200, json.dumps({"ok": not problem, "problem": problem}).encode("utf-8"))

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)       # any free port
        url = f"http://127.0.0.1:{server.server_address[1]}/?k={self.token}"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        print()
        info("Setup is open in its own window. (If it didn't open, paste this into a browser:)")
        print("  " + url)
        open_window(url)
        try:
            while not self.done.wait(0.5):
                # The window was closed without Start: nothing has asked for a while (90 s: a minimised
                # window slows its timers down, so this waits long enough not to mistake that for closing).
                if self.seen and time.monotonic() - self.seen > 90:
                    warn("Setup's window was closed before Start. Start Z-Arc again to pick up where you left off.")
                    break
        finally:
            server.shutdown()
            with self.lock:
                p = self.dl["proc"]
            if p and p.poll() is None:
                p.terminate()                    # closing setup mid-download: it picks up where it left off next time
            pv = self.dl.get("preview")
            if pv and pv.poll() is None:
                pv.terminate()


def open_window(url: str) -> None:
    from .face import Face
    for exe in Face.app_browsers():
        try:
            subprocess.Popen([exe, f"--app={url}", "--window-size=1180,860"],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        except OSError:
            continue
    import webbrowser
    webbrowser.open(url)


def needed(cfg: dict) -> bool:
    return not (cfg.get("first_run_done") and cfg.get("companion_name") and cfg.get("user_name")
                and brains.installed(cfg) and str(cfg.get("terms_accepted", "")).startswith(TERMS_VERSION + " "))


def run(cfg: dict, first_run: bool = True) -> bool:
    """Opens setup and waits for Start. Returns True when everything is set (names, brain, card)."""
    s = Setup(cfg, first_run)
    try:
        s.serve()
    except KeyboardInterrupt:
        print()
        warn("Setup closed before it finished. Start Z-Arc again to pick up where you left off.")
        return False
    if s.declined:
        warn("The terms weren't accepted, so Z-Arc won't start. Start it again whenever you're ready.")
        return False
    return s.done.is_set()
