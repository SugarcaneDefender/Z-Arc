"""Starts, watches and stops llama-server as a background process."""

import os
import socket
import subprocess
import time
from pathlib import Path

import requests

from ..paths import BIN_DIR, RUN_DIR
from ..term import c, info, warn
from . import winjob

PID_FILE = RUN_DIR / "server.pid"
MEDIA_MARKER = "<__media__>"  # fixed, so prompts with images/audio stay identical between runs

# Stop Windows popping up a blocking "Bad Image" box if a DLL is damaged; we report it instead.
if os.name == "nt":
    import ctypes

    try:
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)
    except Exception:
        pass


def exe_name() -> str:
    return "llama-server.exe" if os.name == "nt" else "llama-server"


def installed_backends() -> list:
    if not BIN_DIR.exists():
        return []
    return sorted(p.name[len("llama-"):] for p in BIN_DIR.glob("llama-*") if (p / exe_name()).exists())


class LlamaServer:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.proc = None
        self._log = None

    @property
    def backend(self) -> str:
        return self.cfg["backend"]

    @property
    def base_url(self) -> str:
        s = self.cfg["server"]
        return f"http://{s['host']}:{s['port']}"

    @property
    def bin_dir(self) -> Path:
        return BIN_DIR / f"llama-{self.backend}"

    @property
    def exe(self) -> Path:
        return self.bin_dir / exe_name()

    @property
    def log_path(self) -> Path:
        return RUN_DIR / f"server_{self.backend}.log"

    def build_args(self) -> list:
        from . import brains
        s, m = self.cfg["server"], brains.model(self.cfg)
        ctx, slots = brains.ctx_size(self.cfg), ["-np", "1"]   # one slot: all requests share one KV cache
        args = [str(self.exe), "-m", m["path"],
                "--host", s["host"], "--port", str(s["port"]),
                "-c", str(ctx), "-ngl", str(s["gpu_layers"])] + slots
        if m.get("mmproj_path"):
            args += ["--mmproj", m["mmproj_path"]]
        args += brains.extra_args(self.cfg)     # server.extra_args, then the brain's own
        return args

    def is_up(self) -> bool:
        try:
            return requests.get(self.base_url + "/health", timeout=2).status_code == 200
        except requests.RequestException:
            return False

    def _port_busy(self) -> bool:
        s = self.cfg["server"]
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.settimeout(1)
            return sock.connect_ex((s["host"], int(s["port"]))) == 0

    @staticmethod
    def pid_on_port(port: int) -> int | None:
        """Which process is holding the port, according to Windows."""
        if os.name != "nt":
            return None
        try:
            out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True,
                                 timeout=15).stdout
        except (OSError, subprocess.SubprocessError):
            return None
        for line in out.splitlines():
            bits = line.split()
            if len(bits) >= 5 and bits[0] == "TCP" and bits[1].endswith(f":{port}") and bits[3] == "LISTENING":
                return int(bits[4])
        return None

    @staticmethod
    def kill(pid: int) -> tuple:
        """Stops a process by id. Returns (stopped, why not)."""
        if os.name != "nt":
            return False, "not Windows"
        listed = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"],
                                capture_output=True, text=True).stdout
        if str(pid) not in listed:
            return True, ""                      # already gone
        name = listed.split()[0] if listed.split() else "that process"
        done = subprocess.run(["taskkill", "/F", "/PID", str(pid)], capture_output=True, text=True)
        if done.returncode == 0:
            time.sleep(1.5)
            return True, ""
        reason = (done.stderr or done.stdout).strip().splitlines()
        detail = reason[-1] if reason else f"exit code {done.returncode}"
        if "denied" in detail.lower():
            detail = (f"{name} (id {pid}) was started with administrator rights, so this run cannot "
                      "stop it. Either run Z-Arc as administrator once, or end llama-server.exe "
                      "in Task Manager.")
        return False, detail

    def _clear_old_server(self) -> None:
        """Stops a llama-server left behind by a previous run, by pid file or by port."""
        port = int(self.cfg["server"]["port"])
        candidates = []
        if PID_FILE.exists():
            try:
                candidates.append(int(PID_FILE.read_text().strip()))
            except ValueError:
                pass
        holder = self.pid_on_port(port)
        if holder and holder not in candidates:
            candidates.append(holder)

        for pid in candidates:
            stopped, why = self.kill(pid)
            if not stopped:
                warn(why)
            elif pid == holder:
                info(f"Stopped a llama-server left over from a previous run (id {pid}).")
        PID_FILE.unlink(missing_ok=True)

    def start(self) -> None:
        if not self.exe.exists():
            raise RuntimeError(f"{self.exe} is missing. Run install.bat.")
        RUN_DIR.mkdir(parents=True, exist_ok=True)
        self._clear_old_server()
        if self._port_busy():
            port = self.cfg["server"]["port"]
            holder = self.pid_on_port(port)
            who = f" It is being held by process id {holder}." if holder else ""
            raise RuntimeError(
                f"Port {port} is still in use.{who}\n"
                "  If that is an old llama-server, end llama-server.exe in Task Manager, or run\n"
                "  Z-Arc as administrator once if the leftover was started that way.\n"
                f"  You can also set server.port to something else (e.g. {int(port) + 1}) in "
                "config\\config.json.")
        self._log = open(self.log_path, "wb")
        env = dict(os.environ, LLAMA_MEDIA_MARKER=MEDIA_MARKER)
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.proc = subprocess.Popen(self.build_args(), stdout=self._log, stderr=subprocess.STDOUT,
                                     cwd=str(self.bin_dir), env=env, creationflags=flags)
        PID_FILE.write_text(str(self.proc.pid))
        # Tie it to this process, so closing the window can no longer leave it running.
        self.tied = winjob.adopt(self.proc)

    def wait_ready(self) -> bool:
        timeout = self.cfg["server"].get("load_timeout_s", 900)
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.proc is not None and self.proc.poll() is not None:
                print()
                return False
            if self.is_up():
                print(f"\r  Model loaded in {time.time() - t0:.1f}s{' ' * 20}")
                return True
            print(f"\r  {c('Waking her up', 'cyan')} ({self.backend})... {time.time() - t0:5.0f}s", end="", flush=True)
            time.sleep(0.5)
        print()
        return False

    def stop(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc = None
        if self._log:
            self._log.close()
            self._log = None
        PID_FILE.unlink(missing_ok=True)

    def props(self) -> dict:
        r = requests.get(self.base_url + "/props", timeout=10)
        r.raise_for_status()
        return r.json()

    def n_ctx(self) -> int:
        try:
            return int(self.props()["default_generation_settings"]["n_ctx"])
        except Exception:
            from . import brains
            return brains.ctx_size(self.cfg)

    def log_tail(self, n: int = 30) -> str:
        if not self.log_path.exists():
            return "(no server log yet)"
        return "\n".join(self.log_path.read_text(encoding="utf-8", errors="replace").splitlines()[-n:])

    def failure_hint(self) -> str | None:
        """Explains a start-up failure when llama-server never even got going."""
        code = self.proc.poll() if self.proc else None
        wrote_nothing = not self.log_path.exists() or self.log_path.stat().st_size == 0
        if code is not None and (code & 0xFFFFFFFF) >= 0xC0000000:
            return (f"Windows could not load llama-server's DLLs (status 0x{code & 0xFFFFFFFF:08X}): "
                    f"the files in bin\\llama-{self.backend}\\ are damaged.\n"
                    "  Fix it by running repair.bat (re-installs llama.cpp; nothing else is touched).")
        tail = "" if wrote_nothing else self.log_tail(60).lower()
        if "unknown projector type" in tail or "unknown model architecture" in tail:
            from . import brains
            return (f"This llama.cpp build is too old for {brains.label(self.cfg)} (it doesn't know the model's "
                    "vision/audio projector).\n"
                    "  Run repair.bat to fetch the newest llama.cpp (nothing else is touched), or pick another brain "
                    "with the menu's Setup.")
        if "quantized v cache" in tail and "flash attention" in tail:
            return ("This llama.cpp build can't use flash attention on this GPU, which the 8-bit context cache "
                    "(-ctv q8_0) needs.\n"
                    "  Run repair.bat to fetch the newest llama.cpp. If it still happens, keep only the 8-bit K cache: "
                    "in config\\config.json set model.extra_args to [\"-ctk\", \"q8_0\"] (a bit more memory).")
        if code is not None and wrote_nothing:
            return ("llama-server stopped straight away without writing anything, which usually means its "
                    f"files in bin\\llama-{self.backend}\\ are damaged or blocked by antivirus.\n"
                    "  Try repair.bat (re-installs llama.cpp; nothing else is touched).")
        return None
