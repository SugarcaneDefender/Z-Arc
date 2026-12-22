"""Z-Arc: launch menu.

    launch.bat                         open the menu
    launch.bat --import PATH [PATH]    import Z-Waif history (files or the Z-Waif folder), then the menu
    launch.bat --selfcheck             run the self-check and exit
"""

import argparse
import shlex
import sys
from pathlib import Path

from zarc import config
from zarc.importers import zwaif
from zarc.llm.client import LlamaClient
from zarc.llm.server import LlamaServer, installed_backends
from zarc.memory.episodes import Episodes
from zarc.mind.companion import Companion
from zarc.paths import CONFIG_DIR, PERSONA_PATH, ROOT
from zarc.selfcheck import run_selfcheck
from zarc.store.backup import daily_backup
from zarc.term import ask, c, err, header, info, ok, warn
from zarc.ui.chat import Chat


def check_install(cfg) -> bool:
    good = True
    if not installed_backends():
        err("No llama.cpp build in bin\\. Run install.bat.")
        good = False
    from zarc.llm import brains
    chosen = brains.choice(cfg)
    if not brains.installed(cfg, chosen):
        # Setup picks and downloads her brain (through the installer: Z-Arc itself never goes online).
        for key, label in (("path", "model"), ("mmproj_path", "vision/audio encoder (mmproj)")):
            p = brains.model(cfg).get(key)
            if not p or not Path(p).is_file():
                err(f"Her brain's {label} file is missing. Start Z-Arc again and setup will fetch it "
                    f"(or set model.{key} in config\\config.json).")
        good = False
    if not PERSONA_PATH.exists():
        err(f"No persona found at {PERSONA_PATH}")
        good = False
    return good


def run_imports(inputs: list, cfg: dict) -> bool:
    """Imports Z-Waif history without needing the model. Returns True if anything was added."""
    header("Importing from Z-Waif")
    chats, summaries, problems = zwaif.collect(inputs)
    for p in problems:
        warn(p)
    if not chats and not summaries:
        err("Nothing to import.")
        return False

    if chats:
        print("  Chat logs, oldest to newest (the order Z-Waif read them in):")
        for i, p in enumerate(chats, 1):
            print(f"    {i}. {p.name}")
    if summaries:
        print("  Summaries: " + ", ".join(p.name for p in summaries))
    print(c("  Entries already imported before are skipped automatically.", "gray"))
    if ask("\n  Import these? [Y/n] ").strip().lower() not in ("", "y", "yes"):
        info("Cancelled. Tip: rename ChatLog files so they sort oldest first, or import them one at a time.")
        return False

    reports = zwaif.import_all(chats, summaries, cfg, Episodes())
    added = False
    for r in reports:
        extra = []
        if r["duplicates"]:
            extra.append(f"{r['duplicates']} already imported")
        if r["kind"] == "chat":
            if r["soft_resets"]:
                extra.append(f"{r['soft_resets']} soft resets skipped")
            if r["unreadable"]:
                extra.append(f"{r['unreadable']} unreadable entries skipped")
            if r["added"]:
                extra.append(f"{r['dated']} with timestamps" if r["dated"] else "no timestamps")
            noun = "exchange" if r["added"] == 1 else "exchanges"
            ok(f"{r['file']}: {r['added']} {noun}" + (f" ({', '.join(extra)})" if extra else ""))
        else:
            noun = "memory" if r["added"] == 1 else "memories"
            ok(f"{r['file']}: {r['added']} {noun}" + (f" ({', '.join(extra)})" if extra else ""))
        added = added or r["added"] > 0
    if added:
        print(c("\n  " + IMPORT_NOTE.replace("\n", "\n  "), "yellow"))
    return added


IMPORT_NOTE = ("NOTE: Due to having a different language model, new program, ect. it may take a while for both you\n"
               "and your companion to adapt to Z-Arc. This is a very normal process, and one that you can fine tune\n"
               "as you go. So, if you notice something off, don't just be an observer - slowly make the changes you\n"
               "want to see! Learn and adapt!\n"
               "(Other apps, like Character.AI, SillyTavern and Kindroid: menu [4] Setup, step 4.)")


def start_server(server) -> bool:
    info(f"Starting llama-server ({server.backend})...")
    try:
        server.start()
    except RuntimeError as e:
        err(str(e))
        return False
    if server.wait_ready():
        return True
    hint = server.failure_hint()
    if hint:
        err(hint)
    else:
        err("The server did not start. Last lines of its log:")
        print(c(server.log_tail(30), "gray"))
        print(f"\n  Full log: {server.log_path}")
    server.stop()
    return False


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--import", dest="imports", nargs="*", default=[], help="Z-Waif files or folder to import")
    parser.add_argument("--selfcheck", action="store_true")
    parser.add_argument("--check-log", dest="check_log", nargs="?", const="today", default=None,
                        help="read-only report on one day of her log (YYYY-MM-DD; default today)")
    args = parser.parse_args()


    if args.check_log:                       # reading only: fine even while Z-Arc runs
        from zarc.store.logcheck import check
        print(check(None if args.check_log == "today" else args.check_log))
        return 0

    # Only one Z-Arc at a time: two would both hear you, both answer, and both write to her log.
    from zarc.store.single import hold
    if not hold():
        header("Z-Arc")
        err("Z-Arc is already running (look for its other window, or her interface).")
        print(_term._w("  This copy won't start, so she stays one conversation and her log stays one log."))
        print("  If you can't find the other one: Task Manager -> Python, or restart the computer.")
        return 1

    cfg = config.load()
    from zarc import term as _term
    from zarc.pronouns import form as _pronoun
    _term.PRONOUN[0] = _pronoun(cfg)            # her, him or them in Z-Arc's own wording
    header(f"Z-Arc  ({cfg['companion_name'] or 'Standard Edition'})")
    version = ROOT / "VERSION"
    if version.exists():
        print(c("  " + version.read_text(encoding="utf-8").strip().splitlines()[0], "gray"))

    # First run (or anything missing): setup, in its own window: names, her brain, her card.
    from zarc.ui import setup as first_setup
    if first_setup.needed(cfg):
        if not installed_backends():
            err("No llama.cpp build in bin\\. Run install.bat first.")
            return 1
        header("Setup")
        if not first_setup.run(cfg, first_run=not cfg.get("first_run_done")):
            return 1
        cfg = config.load()
        _term.PRONOUN[0] = _pronoun(cfg)
        header(f"Z-Arc  ({cfg['companion_name']})")
    if not check_install(cfg):
        return 1
    from zarc.llm import brains
    cfg["_brain_running"] = brains.choice(cfg)   # the brain this run loads (Settings can choose another for next time)
    info(f"Her brain: {brains.label(cfg)}")

    for gone in cfg.pop("_settings_removed", None) or []:
        info(f"Removed the setting {gone} from config\\config.json; it turned out to do nothing.")
    for moved in cfg.pop("_settings_retuned", None) or []:
        info(f"Updated a default you hadn't changed: {moved}")
    added = cfg.pop("_settings_added", None)
    if added:
        shown = ", ".join(added[:6]) + (f", and {len(added) - 6} more" if len(added) > 6 else "")
        ok(f"{len(added)} new setting(s) written into config\\config.json: {shown}")

    snapshot = daily_backup(cfg["backups"]["keep_days"])
    if snapshot:
        ok(f"Daily backup saved: data\\backups\\{snapshot.name}")

    if args.imports:
        run_imports(args.imports, cfg)

    server = LlamaServer(cfg)
    if not start_server(server):
        return 1
    try:
        client = LlamaClient(server.base_url, cfg["sampling"])
        if args.selfcheck:
            run_selfcheck(client, cfg)
            return 0

        n_ctx = server.n_ctx()
        me = Companion(cfg, client, n_ctx)
        ok(me.start())
        me.run_background("waking up", me.warm_up)

        # Hearing loads in the background (Whisper takes a moment), and the hotkeys are global,
        # so both live for the whole session and are handed to each chat.
        chat_ref = {"chat": None}
        hearing = hotkeys = voice = None
        if cfg["speech"].get("enabled", True):
            from zarc.voice.out import VoiceOut
            voice = VoiceOut(cfg)
            usable, why = voice.available()
            if usable:
                voice.start()
                info("Her voice is loading in the background.")
            else:
                warn(f"Her voice is off: {why}")
                voice = None
        if cfg["voice"].get("enabled", True):
            from zarc.hearing.listener import Hearing
            hearing = Hearing(cfg, me, get_thinking=lambda: bool(chat_ref["chat"] and chat_ref["chat"].thinking))
            usable, why = hearing.available()
            if usable:
                hearing.load_async()
                info("Hearing is loading in the background.")
            else:
                warn(f"Hearing is off: {why}")
                hearing = None
        if hearing and voice and cfg["speech"].get("pause_mic_while_speaking", True):
            hearing.is_speaking = lambda: voice.speaking
        pulse = None
        if cfg["display"].get("pulse", True) or cfg["display"].get("face", True):
            from zarc.ui.pulse import Pulse

            def pulse_state():
                if me.resting:
                    s = "resting"
                elif voice and voice.speaking:
                    s = "speaking"
                elif hearing and hearing.recording:
                    s = "listening"
                else:
                    s = "idle"
                return {"v": round(voice.level, 4) if voice else 0.0, "s": s}

            face = None
            if cfg["display"].get("face", True):
                from zarc.ui.face import Face
                face = Face(cfg, me, lambda: chat_ref["chat"], lambda a, v: on_key(a, v))
            pulse = Pulse(cfg, me.name, pulse_state, face)
            if pulse.start():
                moved = "" if pulse.port == int(cfg["display"].get("pulse_port", 8079)) else (
                    f" (port {cfg['display'].get('pulse_port', 8079)} was taken by something else)")
                info(f"Her pulse wave: open {pulse.pulse_url()} in a browser (click it for full screen){moved}.")
                if face:
                    opened = face.open(pulse.face_url())
                    info(f"Her interface: {pulse.face_url()}"
                         + {"app": " (opened in its own window)", "browser": " (opened in your browser)"}.get(opened, "")
                         + f". Chat with her there once you pick Talk to {me.name}.")
            else:
                warn(f"The pulse display is off: {pulse.problem}")
                pulse = None

        def on_key(action, value):
            """A hotkey or a controller button."""
            chat = chat_ref["chat"]
            if action == "interrupt":
                # Handled right here on the key's own thread: the chat may be busy streaming her
                # reply, and this has to cut in now, not after she's finished.
                if chat:
                    chat.interrupt()
                elif voice:
                    voice.stop()
                return
            if chat:
                chat.events.put(("key", (action, value)))

        controller = None
        if cfg["controller"].get("enabled", True):
            from zarc.ui.controller import Controller
            controller = Controller(cfg, on_key)
            if controller.start():
                info(f"Controller buttons: {controller.describe()}.")
            else:
                warn("Controller buttons are off: " + "; ".join(controller.problems))
                controller = None

        if cfg["hotkeys"].get("enabled", True):
            from zarc.ui.hotkeys import Hotkeys

            hotkeys = Hotkeys(CONFIG_DIR / "keybinds.json", on_key, cfg["hotkeys"].get("locked_at_start", True))
            if not hotkeys.start():
                warn("Hotkeys are off: " + ("; ".join(hotkeys.problems) or "nothing in config\\keybinds.json"))
            elif hotkeys.skipped:
                print(c("  (keybinds Z-Arc doesn't have yet, skipped: " + ", ".join(hotkeys.skipped) + ")", "gray"))

        game = None                                 # activities: none in Standard Edition (zarc/game)

        discord_link = None
        if cfg.get("discord", {}).get("enabled"):
            from zarc.social.discord_bot import DiscordLink
            discord_link = DiscordLink(cfg, lambda: chat_ref["chat"])
            usable, why = discord_link.available()
            if usable:
                discord_link.start()
                info("Discord: connecting her bot. She answers DMs, and server chats when she's @mentioned, "
                     "while Talk to her is open.")
            else:
                warn(f"Discord is off: {why}")
                discord_link = None

        face_ = locals().get("face")
        if face_ and pulse and str(cfg["display"].get("close_with_window", "on")).lower() == "on":
            import threading as _threading

            def watch_window():
                """Her window closed (not reloaded: gone for 8 seconds the computer was awake): Z-Arc closes
                too, cleanly. Her voice stops, a reply in progress stops where it is, and anything she's
                saving (a memory, a tidy-up) is finished first."""
                import os
                import time as _t
                from zarc.paths import RUN_DIR
                note_path = RUN_DIR / "closing.txt"

                def step(text):
                    """What closing is doing, kept in data\\run\\closing.txt, so a close that sticks shows where."""
                    try:
                        with open(note_path, "a", encoding="utf-8") as f:
                            f.write(_t.strftime("%H:%M:%S ") + text + "\n")
                    except OSError:
                        pass

                from zarc.ui.winwin import window_open
                gone, last, waiting_note = 0, _t.time(), False
                while True:
                    _t.sleep(1)                     # counts awake seconds: sleeping the computer doesn't count
                    now = _t.time()
                    if now - last > 5:              # the computer just woke: give her page time to reconnect
                        gone = -30
                    last = now
                    if str(cfg["display"].get("close_with_window", "on")).lower() != "on":
                        gone = 0
                        continue
                    gone = gone + 1 if face_.windows_seen and face_.windows <= 0 else min(gone, 0)
                    # A window that said goodbye closes Z-Arc after 4 s; one that just vanished, after 8.
                    if gone < (4 if face_.said_bye else 8):
                        continue
                    # Vanished without a goodbye: on a handheld's standby (the MSI Claw Z-Arc grew up on) Edge freezes her page and drops its
                    # connection while the window stays. Only close if Windows says the window is really gone.
                    if not face_.said_bye and window_open(me.name):
                        if not waiting_note:
                            step("her window is still open but not connected (standby?); waiting")
                            waiting_note = True
                        gone = 0
                        continue
                    try:
                        note_path.write_text(_t.strftime("%Y-%m-%d %H:%M:%S ") + "her window closed\n", encoding="utf-8")
                    except OSError:
                        pass
                    try:
                        face_.publish({"t": "closing"})   # a window left behind closes itself
                        _t.sleep(0.6)
                    except Exception:
                        pass
                    print()
                    info(f"Her window closed, so Z-Arc is closing too. (Settings in her interface: Closing this window.)")
                    if voice:
                        voice.stop()
                    me.interrupt.set()
                    if me.lock.locked():
                        info("She's finishing what she's saving first...")
                        step("waiting for her to finish saving")
                    if not me.lock.acquire(timeout=300):
                        warn("She's still busy after 5 minutes; closing anyway.")
                        step("still busy after 5 minutes")
                    # From here nothing may hold the window open: whatever happens, gone in 20 seconds.
                    _threading.Timer(20, lambda: (step("a step hung; closed anyway"), os._exit(3))).start()
                    for name, thing in (("game", game), ("hearing", hearing), ("hotkeys", hotkeys), ("voice", voice),
                                        ("controller", controller), ("interface server", pulse),
                                        ("discord", discord_link)):
                        try:
                            if thing:
                                step("stopping " + name)
                                (thing.shutdown if hasattr(thing, "shutdown") else thing.stop)()
                        except Exception as e:
                            step(f"{name}: {e}")
                    info("Letting her rest (stopping llama-server)...")
                    step("stopping llama-server")
                    try:
                        server.stop()
                    except Exception as e:
                        step(f"llama-server: {e}")
                    finally:
                        step("closed")
                        os._exit(3)                 # launch.bat closes its window on this code
            _threading.Thread(target=watch_window, daemon=True).start()

        # Straight into Talk to her at start (display.start_talking); /back there brings up this menu.
        straight_in = str(cfg["display"].get("start_talking", "on")).lower() == "on"
        while True:
            if straight_in:
                straight_in = False
                choice = "1"
            else:
                header(f"Menu  ({me.name})")
                print("  [1] Talk to " + me.name)
                print("  [2] Import Z-Waif history")
                print("  [3] Self-check (prompt format, cache, hearing, voice)")
                print(_term._w("  [4] Setup (names, her brain, her card)"))
                print("  [Q] Quit")
                choice = ask("\n  > ").strip().lower()
            if choice == "1":
                chat_ref["chat"] = Chat(me, hearing, hotkeys, voice)
                chat_ref["chat"].controller = controller
                chat_ref["chat"].discord = discord_link
                chat_ref["chat"].game = game
                try:
                    chat_ref["chat"].run()
                finally:
                    chat_ref["chat"] = None
            elif choice == "2":
                print("  Paste paths to Z-Waif files, or to the Z-Waif folder itself (you can drag them into")
                print("  this window), then press Enter. The whole folder at once keeps everything in order.")
                raw = ask("  Paths: ").strip()
                paths = [p.strip('"') for p in shlex.split(raw, posix=False)] if raw else []
                if paths and run_imports(paths, cfg):
                    with me.lock:
                        me.episodes = Episodes()
                        me.rebuild_recall()
                        refreshed = me.refresh_if_untouched()
                    if refreshed:
                        info("Imported history is part of her memory and her current conversation now.")
                        me.run_background("waking up", me.warm_up)
                    else:
                        info("Imported history is now part of her memory. It enters the conversation at her next "
                             "rebake (or use /reload in chat to start fresh with it now).")
            elif choice == "3":
                with me.lock:
                    run_selfcheck(client, cfg, hearing, voice)
                me.run_background("waking up", me.warm_up)
            elif choice == "4":
                from zarc.ui import setup as first_setup
                before = (cfg.get("companion_name"), cfg.get("user_name"), (cfg.get("model") or {}).get("file"),
                          (cfg.get("model") or {}).get("ctx_size"))
                imported_before = len(list((ROOT / "data" / "log" / "imported").glob("*")))
                first_setup.run(config.load(), first_run=False)
                after = config.load()
                if before != (after.get("companion_name"), after.get("user_name"),
                              (after.get("model") or {}).get("file"), (after.get("model") or {}).get("ctx_size")):
                    info("Saved. Names and her brain take effect the next time Z-Arc starts ([Q], then launch.bat).")
                elif any((ROOT / "data" / "log" / "imported").glob("*")) and imported_before != \
                        len(list((ROOT / "data" / "log" / "imported").glob("*"))):
                    info("Saved. Imported history joins her memory the next time Z-Arc starts ([Q], then launch.bat).")
                else:
                    info("Saved. A changed card takes effect at her next fresh start (Card tab: Fresh start).")
            elif choice in ("q", "quit", "exit"):
                return 0
    except (KeyboardInterrupt, EOFError):
        print()
        return 0
    finally:
        try:
            if locals().get("face_"):
                locals()["face_"].publish({"t": "closing"})    # her window closes with Z-Arc
                import time as _tc
                _tc.sleep(0.6)
        except Exception:
            pass
        for thing in (locals().get("game"), locals().get("hearing"), locals().get("hotkeys"), locals().get("voice"),
                      locals().get("controller"), locals().get("pulse"), locals().get("discord_link")):
            try:
                if thing:
                    (thing.shutdown if hasattr(thing, "shutdown") else thing.stop)()
            except Exception:
                pass
        info("Letting her rest (stopping llama-server)...")
        server.stop()


if __name__ == "__main__":
    sys.exit(main())
