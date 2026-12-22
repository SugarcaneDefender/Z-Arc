"""Self-check: proves our hand-rendered prompts match the real model and server.

C1  Format     our rendering matches the model's own chat template, character for character
C2  Tokens     <bos> appears once, and the turn markers are single special tokens
C3  Cache      a follow-up turn reuses everything before it (only new words are read)
C4  Thinking   her reasoning is separated from her reply, and the answer is right
C5  No break   the turn after a thinking turn still reuses the cache
C6  Thinking   what the careful-mode note changes: reasoning, time, and accuracy

Hearing (Stage 2, when installed):
H1  Hearing    audio sent through our raw prompts reaches her: she repeats a word she only heard
H2  Whisper    Whisper large-v3-turbo transcribes the clip, and on which device, how fast
H3  Gather     audio read in early is reused: only the newest piece is read when you stop talking
H4  Privacy    loading OpenVINO with Z-Arc's guard makes no network attempt at all

Her voice (Stage 3, when installed):
S1  Voice      Kokoro (with her designer effects) speaks a line: how fast, and that the worker's
               network block caught nothing
"""

import json
import os
import time
from datetime import datetime

from .llm import gemma
from .paths import RUN_DIR
from .term import c, header, info, ok, warn

SYSTEM = "You are a friendly assistant named Test. Keep replies to one short sentence."


def run_selfcheck(client, cfg: dict | None = None, hearing=None, voice=None) -> list:
    header("Self-check")
    results = []
    fmt = gemma.Format.learn(client)
    print(c(f"  model turn opens: {fmt.describe()}", "gray"))

    def record(cid, status, msg, **data):
        color = {"PASS": "green", "FAIL": "red", "WARN": "yellow", "ERROR": "red", "INFO": "cyan"}[status]
        print(f"  {c(cid, 'bold')} {c(status, color, 'bold')}  {msg}")
        results.append({"id": cid, "status": status, "summary": msg, **data})

    # C1 -------------------------------------------------------------- format
    try:
        msgs = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": "Hello! How are you?"}]
        theirs = client.apply_template(msgs)
        if theirs.startswith("<bos>"):
            theirs = theirs[len("<bos>"):]
        ours = gemma.system_turn(SYSTEM) + gemma.user_turn("Hello! How are you?") + fmt.open(False)
        if ours == theirs:
            record("C1", "PASS", "our prompt format matches the model's own template exactly")
        else:
            i = next((k for k in range(min(len(ours), len(theirs))) if ours[k] != theirs[k]),
                     min(len(ours), len(theirs)))
            record("C1", "FAIL", f"formats differ at character {i}: ours {ours[i:i+40]!r} vs "
                                 f"template {theirs[i:i+40]!r}", ours=ours, theirs=theirs)
    except Exception as e:
        record("C1", "ERROR", str(e))

    # C2 -------------------------------------------------------------- tokens
    try:
        pieces = [t.get("piece") for t in client.tokenize(gemma.user_turn("hi"), add_special=True)]
        marks = {m: [t.get("piece") for t in client.tokenize(m, add_special=False)]
                 for m in gemma.PRESERVED_TOKENS}
        bos_ok = pieces[:1] == ["<bos>"] and pieces[1:2] != ["<bos>"]
        turn_ok = "<|turn>" in pieces and "<turn|>" in pieces
        close_ok = marks.get(gemma.CLOSERS[0]) == [gemma.CLOSERS[0]]
        status = "PASS" if bos_ok and turn_ok and close_ok else "FAIL"
        whole = [m for m, p in marks.items() if p == [m]]
        record("C2", status, f"turn start {pieces[:4]}; thinking markers that are single tokens: {whole}",
               pieces=pieces, markers=marks)
    except Exception as e:
        record("C2", "ERROR", str(e))

    # C3 -------------------------------------------------------------- cache
    prefix = gemma.system_turn(SYSTEM)
    try:
        u1 = gemma.user_turn("Name a fruit.")
        r1 = client.complete(prefix + u1 + fmt.open(False), 400)
        prefix += u1 + fmt.completed(False, r1.text)
        u2 = gemma.user_turn("And a vegetable?")
        r2 = client.complete(prefix + u2 + fmt.open(False), 400)
        prefix += u2 + fmt.completed(False, r2.text)
        status = "PASS" if r2.prompt_n <= 30 else "FAIL"
        _, said1 = gemma.split_thought(r1.text)
        _, said2 = gemma.split_thought(r2.text)
        record("C3", status, f"follow-up read {r2.prompt_n} new tokens, reused {r2.cache_n} "
                             f"(she said: {said1[:40]!r} / {said2[:40]!r})",
               first=r1.timings, second=r2.timings)
    except Exception as e:
        record("C3", "ERROR", str(e))

    # C4 -------------------------------------------------------------- thinking
    try:
        u3 = gemma.user_turn("What is 17 times 3? Think it through, then answer in one sentence.")
        r3 = client.complete(prefix + u3 + fmt.open(True), 1200)
        thought, reply = gemma.split_thought(r3.text)
        prefix += u3 + fmt.completed(True, r3.text)
        if not reply:
            record("C4", "FAIL", f"nothing separated out as speech: {r3.text[:120]!r}", raw=r3.text)
        elif not any(w in reply.lower() for w in ("51", "fifty-one", "fifty one")):
            record("C4", "WARN", f"thought {len(thought)} chars, but the answer looks wrong: {reply[:80]!r}",
                   thought=thought, reply=reply)
        else:
            record("C4", "PASS", f"thought {len(thought)} chars, then said {reply[:70]!r}",
                   thought=thought, reply=reply)
    except Exception as e:
        record("C4", "ERROR", str(e))

    # C5 -------------------------------------------------------------- back to normal
    try:
        u4 = gemma.user_turn("Thanks! Say goodbye in three words.")
        r4 = client.complete(prefix + u4 + fmt.open(False), 400)
        _, said = gemma.split_thought(r4.text)
        status = "PASS" if r4.prompt_n <= 30 else "FAIL"
        record("C5", status, f"after a thinking turn, the next turn read {r4.prompt_n} new tokens "
                             f"(she said: {said[:50]!r})", timings=r4.timings)
    except Exception as e:
        record("C5", "ERROR", str(e))

    # C6 ------------------------------------------ does the careful-mode note change her?
    try:
        note = (cfg or {}).get("conversation", {}).get("think_harder_note") or ""
        question = "A farmer has 17 sheep. All but 9 run away. How many are left? Answer in one sentence."
        tries = {"normally": question}
        if note:
            tries["with the careful-mode note"] = note + "\n\n" + question
        measured = {}
        for label, asked in tries.items():
            r = client.complete(gemma.system_turn(SYSTEM) + gemma.user_turn(asked) + fmt.open(bool(note and label != "normally")), 1200)
            thinking, said = gemma.split_thought(r.text)
            right = "9" in said or "nine" in said.lower()
            measured[label] = {"thinking_chars": len(thinking), "tokens": r.predicted_n,
                               "correct": right, "thinking": thinking[:400], "said": said[:120]}
            mark = c("right", "green") if right else c("wrong", "yellow")
            print(c(f"    {label}: {len(thinking)} chars of thinking, {r.predicted_n} tokens, ", "gray")
                  + mark + c(f" - {said[:55]!r}", "gray"))

        plain = measured.get("normally", {})
        deep = measured.get("with the careful-mode note")
        if not deep:
            record("C6", "INFO", "conversation.think_harder_note is empty, so /think only shows or hides "
                                 "whatever reasoning she does on her own", variants=measured)
        else:
            extra = deep["tokens"] - plain.get("tokens", 0)
            bits = [f"the note adds about {extra} tokens ({max(0, extra) / 19:.1f}s)"]
            if deep["thinking_chars"] > plain.get("thinking_chars", 0) + 40:
                bits.append(f"and {deep['thinking_chars']} characters of reasoning instead of "
                            f"{plain.get('thinking_chars', 0)}")
            if deep["correct"] and not plain.get("correct", False):
                bits.append("and it got this trick question right where answering normally did not")
            elif deep["correct"] == plain.get("correct"):
                bits.append("and both got this question " + ("right" if deep["correct"] else "wrong"))
            record("C6", "INFO", "/think: " + ", ".join(bits), variants=measured)
    except Exception as e:
        record("C6", "ERROR", str(e))

    hearing_checks(client, cfg or {}, fmt, record, hearing)
    speech_check(voice, record)

    RUN_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = RUN_DIR / f"selfcheck_{stamp}.json"
    path.write_text(json.dumps({"format": {"quiet": fmt.quiet, "deep": fmt.deep},
                                "chat_template": client.chat_template()[:4000],
                                "checks": results}, indent=2), encoding="utf-8")
    print()
    passed = sum(r["status"] == "PASS" for r in results)
    graded = sum(r["status"] in ("PASS", "FAIL") for r in results)
    (ok if passed == graded else warn)(f"{passed}/{graded} passed. Saved to data\\run\\{path.name}")
    return results


# ---------------------------------------------------------------- her voice (Stage 3)

def speech_check(voice, record) -> None:
    if voice is None:
        record("S1", "INFO", "her voice is off or not installed (run install.bat to add it); S1 skipped")
        return
    for _ in range(600):                     # it may still be loading from startup
        if voice.state != "starting":
            break
        time.sleep(0.1)
    if not voice.ready():
        record("S1", "FAIL", f"her voice didn't start: {voice.problem or voice.state}")
        return
    t = voice.test("Hello! This is a check of how quickly my voice comes together.")
    if t.get("error") or not t.get("audio_s"):
        record("S1", "ERROR", t.get("error") or "the voice worker returned no audio")
        return
    rtf = t["make_s"] / t["audio_s"]
    attempts = t.get("net_attempts", 0) + voice.info.get("net_attempts", 0)
    msg = (f"{t['audio_s']:.1f}s of speech in {t['make_s']:.2f}s (RTF {rtf:.2f}) with "
           f"{', '.join(voice.info.get('effects') or []) or 'no effects'}; {attempts} network attempt(s) blocked")
    if attempts:
        record("S1", "FAIL", msg + f": {t.get('attempts')}", rtf=rtf)
    else:
        record("S1", "PASS" if rtf < 1.0 else "WARN", msg + ("" if rtf < 1.0 else " - slower than she talks"), rtf=rtf)


# ---------------------------------------------------------------- hearing (Stage 2)

# Runs in a fresh Python. Every network attempt, from this process or any child it starts, is
# written to a file (sys.argv[1]); it also reports whether OpenVINO's telemetry module loaded at all.
PRIVACY_PROBE = r"""
import os, socket, sys, time
LOG = sys.argv[1]
def note(what):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(what.replace("\n", " ") + "\n")
def trap(what):
    note(what); raise OSError("blocked by Z-Arc self-check")
socket.socket.connect = lambda self, addr: trap(f"connect {addr!r}")
socket.socket.connect_ex = lambda self, addr: (note(f"connect_ex {addr!r}"), 111)[1]
socket.getaddrinfo = lambda host, *a, **k: trap(f"lookup {host!r}")
from zarc.hearing import privacy
privacy.lock_down()
import openvino, openvino_genai
time.sleep(3)
loaded = sys.modules.get("openvino_telemetry") is not None
print("TELEMETRY_LOADED", loaded)
"""


def hearing_checks(client, cfg: dict, fmt, record, hearing=None) -> None:
    vc = cfg.get("voice", {})
    from .hearing import privacy        # blocks OpenVINO's usage reporting before it can load
    privacy.lock_down()
    try:
        import openvino_genai  # noqa: F401
    except Exception:
        record("H1", "INFO", "hearing isn't installed (run install.bat to add it); H1-H4 skipped")
        return
    import subprocess
    import sys

    from .hearing.audio import read_wav, wav_bytes
    from .hearing.testclip import SECRET, spoken_clip
    from .paths import ROOT

    # H4 first: it runs in a fresh process, before this one has loaded anything.
    try:
        import tempfile
        from pathlib import Path
        log = Path(tempfile.gettempdir()) / f"zarc_privacy_probe_{os.getpid()}.txt"
        log.unlink(missing_ok=True)
        r = subprocess.run([sys.executable, "-c", PRIVACY_PROBE, str(log)], cwd=str(ROOT),
                           capture_output=True, text=True, timeout=120)
        time.sleep(0.5)                       # let any straggler child finish writing
        attempts = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
        log.unlink(missing_ok=True)
        line = next((l for l in r.stdout.splitlines() if l.startswith("TELEMETRY_LOADED")), "")
        if not line:
            record("H4", "ERROR", "the privacy probe didn't finish: " + (r.stderr.strip().splitlines() or ["?"])[-1][:200])
        else:
            loaded = line.split()[1] == "True"
            from .hearing.privacy import consent_file
            cf = consent_file()
            opted = cf is not None and cf.exists() and cf.read_text(encoding="utf-8").strip() == "0"
            if not attempts and not loaded:
                record("H4", "PASS", "OpenVINO loaded with no network attempt, and its telemetry module never loaded"
                       + (f"; its opt-out file is set ({cf})" if opted else ""))
            else:
                record("H4", "FAIL", f"{len(attempts)} network attempt(s) while loading OpenVINO"
                       + (", and its telemetry module loaded" if loaded else "") + ": " + " | ".join(attempts[:3])[:200])
    except Exception as e:
        record("H4", "ERROR", str(e))

    wav = spoken_clip()
    if not wav:
        record("H1", "INFO", "couldn't make a test clip (it uses the built-in Windows voice); H1-H3 skipped")
        return
    samples = read_wav(wav)
    print(c(f"    test clip: the Windows voice saying a secret word ({len(samples) / 16000:.1f}s)", "gray"))

    # H1 ---------------------------------------------------------------- hearing
    try:
        ask = gemma.user_turn(gemma.MEDIA + "\nWhat is the secret word in that recording? Answer with just the word.")
        r = client.complete(gemma.system_turn(SYSTEM) + ask + fmt.open(False), 60, media=[wav])
        _, said = gemma.split_thought(r.text)
        if SECRET in said.lower():
            record("H1", "PASS", f"she heard the recording and repeated the word ({said.strip()[:40]!r}); "
                                 f"{r.prompt_n} tokens read, about {r.prompt_n / max(1, len(samples) / 16000):.0f} per second of audio")
        else:
            record("H1", "FAIL", f"she answered {said.strip()[:80]!r} instead of {SECRET!r}: audio may not be reaching her",
                   raw=r.text)
    except Exception as e:
        record("H1", "ERROR", str(e))

    # H2 ---------------------------------------------------------------- whisper
    try:
        whisper = hearing.whisper if hearing is not None and hearing.ready() else None
        if whisper is None:
            from .hearing.whisper import Transcriber
            from .paths import MODELS_DIR
            print(c("    loading Whisper (the first time on the NPU can take a minute)...", "gray"))
            whisper = Transcriber(vc.get("whisper_model", ""), vc.get("whisper_device", "auto"),
                                  str(MODELS_DIR / "ov_cache"), vc.get("language", "en"))
            whisper.load()
        text, secs = whisper.transcribe(samples)
        note = f" (fell back: {'; '.join(whisper.problems)[:160]})" if whisper.problems else ""
        status = "PASS" if SECRET in text.lower() else "FAIL"
        record("H2", status, f"Whisper on the {whisper.device}: {secs:.2f}s for {len(samples) / 16000:.1f}s of audio, "
                             f"heard {text[:70]!r}{note}", device=whisper.device, seconds=secs)
    except Exception as e:
        record("H2", "ERROR", str(e))

    # H3 ---------------------------------------------------------------- gather
    try:
        half = len(samples) // 2
        first, second = wav_bytes(samples[:half]), wav_bytes(samples[half:])
        head = gemma.system_turn(SYSTEM) + gemma.TURN_START + "user\nYou say: " + gemma.MEDIA
        g = client.gather(head, media=[first])
        full = head + gemma.MEDIA + "\nRepeat the secret word.<turn|>\n" + fmt.open(False)
        r = client.complete(full, 20, media=[first, second])
        reused = r.cache_n >= g.cache_n + g.prompt_n - 48
        record("H3", "PASS" if reused and r.prompt_n < g.cache_n + g.prompt_n else "FAIL",
               f"read early: {g.prompt_n} tokens while 'talking'; after: {r.prompt_n} new + {r.cache_n} cached"
               + ("" if reused else ". The early audio wasn't reused, so voice replies won't get the gather speed-up"))
    except Exception as e:
        record("H3", "ERROR", str(e))
