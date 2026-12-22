"""Finds or downloads the llama.cpp server build and the model files.

Safe to run again: anything already present and working is skipped.
    python setup_assets.py            normal run
    python setup_assets.py --repair   re-install llama.cpp (use if its DLLs are damaged)
    python setup_assets.py --update   fetch the newest llama.cpp build
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import requests

from zarc import config
from zarc.paths import BIN_DIR, MODELS_DIR, ROOT
from zarc.term import ask, c, err, header, info, ok, warn

DL_DIR = ROOT / "downloads"

# Hearing (Stage 2). Silero VAD v5.1.2, the version Z-Waif used; its 16 kHz model is the one
# OpenVINO can run. The checksum makes sure the download is exactly that file.
SILERO_URL = "https://github.com/snakers4/silero-vad/raw/v5.1.2/src/silero_vad/data/silero_vad_half.onnx"
SILERO_FILE = "silero_vad_half.onnx"
SILERO_SHA256 = "1e0b195ad4806595ef4466f419d16fca7e4afcfc6669b8c0b5f76ea87547c769"
WHISPER_REPO = "OpenVINO/whisper-large-v3-turbo-int8-ov"      # Intel's own conversion, MIT
WHISPER_DIR = "whisper-large-v3-turbo-int8-ov"
# What openvino-genai's WhisperPipeline needs in a model folder.
WHISPER_NEEDS = ["openvino_encoder_model.xml", "openvino_decoder_model.xml",
                 "openvino_tokenizer.xml", "openvino_detokenizer.xml"]

# Nothing in the install reports usage anywhere.
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["DO_NOT_TRACK"] = "1"
RELEASE_API = "https://api.github.com/repos/ggml-org/llama.cpp/releases/latest"

# Keep Windows from popping up a blocking "Bad Image" dialog when a DLL is damaged:
# we want the error back as an exit code so we can report it and re-install.
if os.name == "nt":
    import ctypes

    try:
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)
    except Exception:
        pass


# ---------------------------------------------------------------- looking around

SKIP_DIRS = {"venv", ".git", "__pycache__", "data", "node_modules", "downloads", "AppData",
             "Windows", "Program Files", "Program Files (x86)", "$Recycle.Bin", "System Volume Information"}


def nearby_roots(levels_up: int = 3) -> list:
    """Folders around Z-Arc to look in: its parent, grandparent, and so on (never a drive root)."""
    return [p for p in list(ROOT.resolve().parents)[:levels_up] if p != p.parent]


def scan_near(wanted_name: str, max_depth: int = 4, budget: int = 6000) -> list:
    """Finds files called wanted_name in nearby folders, closest first. Bounded so it stays quick."""
    hits, seen, visited = [], set(), 0
    for root in nearby_roots():
        stack = [(root, 0)]
        while stack and visited < budget:
            folder, depth = stack.pop()
            visited += 1
            try:
                entries = list(folder.iterdir())
            except OSError:
                continue
            for e in entries:
                try:
                    if e.name == wanted_name and e.is_file():
                        key = e.resolve()
                        if key not in seen:
                            seen.add(key)
                            hits.append(e)
                    elif (e.is_dir() and depth < max_depth and e.name not in SKIP_DIRS
                          and not e.name.startswith(".")):
                        stack.append((e, depth + 1))
                except OSError:
                    continue
    return hits


# ---------------------------------------------------------------- llama.cpp

def server_exe(backend: str) -> Path:
    return BIN_DIR / f"llama-{backend}" / "llama-server.exe"


def smoke_test(exe: Path) -> tuple:
    """Runs llama-server --version: it loads every DLL and exits, so a damaged build fails here.
    Returns (ok, message)."""
    if not exe.exists():
        return False, "llama-server.exe is missing"
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        p = subprocess.run([str(exe), "--version"], capture_output=True, text=True,
                           timeout=180, cwd=str(exe.parent), creationflags=flags)
    except subprocess.TimeoutExpired:
        return False, "llama-server did not respond"
    except OSError as e:
        return False, str(e)
    output = ((p.stderr or "") + (p.stdout or "")).strip().splitlines()
    if p.returncode == 0:
        line = next((l for l in output if "version" in l.lower()), output[-1] if output else "")
        return True, line.strip()
    status = p.returncode & 0xFFFFFFFF
    if status >= 0xC0000000:
        return False, (f"Windows could not load its DLLs (status 0x{status:08X}). "
                       "The files are damaged or incomplete.")
    return False, (output[-1] if output else f"exited with code {p.returncode}")


# ---------------------------------------------------------------- which llama.cpp build for this computer
#
# Every Windows build of llama.cpp is the same program with one backend library added. Which one:
#   NVIDIA  "cuda": the CUDA build, plus NVIDIA's runtime DLLs (the separate cudart zip, unpacked into the
#           same folder). CUDA 13 needs driver 580 or newer and an RTX 20-series or newer; otherwise CUDA 12.
#           Vulkan is installed beside it as a fallback.
#   AMD     "vulkan". It needs nothing but the normal Adrenalin driver and is about as fast as ROCm/HIP for
#           this on Windows. (The ROCm build also wants parts of AMD's ROCm installed: add "rocm" to
#           install_backends in config.json to try it; Z-Arc uses it if it finds the card through it.)
#   Intel   "vulkan" (what Z-Arc grew up on).
#   none    "vulkan" still runs, on the CPU.
# Each build is tested after installing: it has to start, and its backend has to see the card.

def nvidia_info() -> dict | None:
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,driver_version,compute_cap", "--format=csv,noheader"],
                             capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) >= 2 and parts[0]:
            try:
                driver = float(parts[1].split(".")[0])
            except ValueError:
                driver = 0.0
            try:
                cap = float(parts[2]) if len(parts) > 2 else 0.0
            except ValueError:
                cap = 0.0
            return {"name": parts[0], "driver": driver, "cap": cap}
    return None


_NV = {}


def cuda_major() -> int:
    if "info" not in _NV:
        _NV["info"] = nvidia_info()
    nv = _NV["info"] or {}
    return 13 if nv.get("driver", 0) >= 580 and nv.get("cap", 0) >= 7.5 else 12


def plan_backends(cfg: dict) -> list:
    wanted = cfg.get("install_backends", "auto")
    if wanted not in ("auto", ["auto"]) and isinstance(wanted, list):
        return wanted
    if nvidia_info():
        return ["cuda", "vulkan"]
    return ["vulkan"]


def asset_pattern(backend: str, runtime: bool = False):
    # e.g. llama-b9000-bin-win-vulkan-x64.zip, llama-b9000-bin-win-cuda-13.5-x64.zip (+ cudart-llama-bin-win-
    # cuda-13.5-x64.zip, its runtime), llama-b9000-bin-win-rocm-10.0-x64.zip
    if backend == "cuda":
        major = cuda_major()
        if runtime:
            return re.compile(rf"^cudart-llama-bin-win-cuda-{major}\.[0-9.]+-x64\.zip$")
        return re.compile(rf"^llama-[^-]+-bin-win-cuda-{major}\.[0-9.]+-x64\.zip$")   # (not the cudart zip)
    return re.compile(rf"^llama-[^-]+-bin-win-{re.escape(backend)}(?:-[0-9.]+)?-x64\.zip$")


def find_asset(release: dict, backend: str, runtime: bool = False):
    pattern = asset_pattern(backend, runtime)
    for asset in release.get("assets", []):
        if pattern.search(asset["name"]):
            return asset
    return None


def sees_card(backend: str) -> str:
    """The card this build's own backend finds ("" if none): llama-server --list-devices."""
    exe = server_exe(backend)
    prefix = {"cuda": "CUDA", "rocm": "ROCm", "vulkan": "Vulkan"}.get(backend, backend)
    try:
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        out = subprocess.run([str(exe), "--list-devices"], capture_output=True, text=True, timeout=120,
                             cwd=str(exe.parent), creationflags=flags)
        text = (out.stdout or "") + (out.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.search(rf"^\s*{prefix}\d+:\s*(.+?)\s*\(\d+\s*MiB", text, re.M | re.I)
    return m.group(1) if m else ""


def fetch_build_release(backends: list, pin: str = "") -> dict:
    """Finds the newest release that actually has Windows builds attached.

    llama.cpp publishes two kinds of releases: build releases (b9000, with binaries, marked
    pre-release) and versioned releases (v0.7.0, notes only). GitHub's "latest" points at the
    versioned one, so we scan recent releases instead.
    """
    headers = {"Accept": "application/vnd.github+json"}
    if pin:
        info(f"Fetching pinned llama.cpp release {pin}...")
        r = requests.get(RELEASE_API.replace("/latest", f"/tags/{pin}"), headers=headers, timeout=30)
        r.raise_for_status()
        return r.json()

    info("Asking GitHub for the newest llama.cpp build...")
    r = requests.get(RELEASE_API.replace("/latest", ""), params={"per_page": 30}, headers=headers, timeout=30)
    r.raise_for_status()
    releases = [rel for rel in r.json() if not rel.get("draft")]
    # Prefer a build that has every backend we want; otherwise any build with at least one.
    for wanted_all in (True, False):
        for rel in releases:
            hits = [find_asset(rel, b) is not None for b in backends]
            if (all(hits) if wanted_all else any(hits)):
                return rel
    raise RuntimeError("no recent llama.cpp release has Windows builds attached")


def download(url: str, dest: Path, label: str) -> None:
    """Downloads to a .part file and only accepts it once the whole thing has arrived."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    part.unlink(missing_ok=True)
    with requests.get(url, stream=True, timeout=(15, 120)) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length", 0))
        done = 0
        with open(part, "wb") as f:
            for chunk in r.iter_content(chunk_size=1 << 20):
                f.write(chunk)
                done += len(chunk)
                if total:
                    print(f"\r    {label}: {done / 1e6:7.1f} / {total / 1e6:.1f} MB "
                          f"({done * 100 // total}%)", end="", flush=True)
        print()
    if total and done != total:
        part.unlink(missing_ok=True)
        raise RuntimeError(f"download stopped early ({done / 1e6:.1f} of {total / 1e6:.1f} MB)")
    part.replace(dest)


def extract_build(zip_path: Path, backend: str, version: str) -> bool:
    target = BIN_DIR / f"llama-{backend}"
    info("Checking the download...")
    try:
        with zipfile.ZipFile(zip_path) as z:
            broken = z.testzip()
            if broken:
                raise zipfile.BadZipFile(f"{broken} is damaged")
            info(f"Extracting to bin\\llama-{backend}\\")
            if target.exists():
                shutil.rmtree(target)
            target.mkdir(parents=True)
            z.extractall(target)
    except (zipfile.BadZipFile, OSError) as e:
        err(f"The downloaded file is damaged ({e}).")
        zip_path.unlink(missing_ok=True)
        return False

    # Some archives nest everything in one folder; flatten so llama-server.exe sits at the top.
    if not server_exe(backend).exists():
        found = list(target.rglob("llama-server.exe"))
        if found:
            for item in list(found[0].parent.iterdir()):
                shutil.move(str(item), target / item.name)
    if not server_exe(backend).exists():
        err(f"llama-server.exe was not in {zip_path.name}")
        return False
    (target / "release.txt").write_text(version)
    return True


def add_cuda_runtime(release: dict, version: str) -> bool:
    """NVIDIA's CUDA runtime DLLs (cudart, cuBLAS): a separate zip in each release, unpacked next to
    llama-server. Without them the CUDA backend can't load."""
    asset = find_asset(release, "cuda", runtime=True)
    if asset is None:
        err(f"No CUDA runtime zip in release {version}.")
        return False
    zip_path = DL_DIR / asset["name"]
    try:
        if not zip_path.exists():
            info(f"Downloading {asset['name']} (NVIDIA's CUDA runtime)")
            download(asset["browser_download_url"], zip_path, "cuda runtime")
        with zipfile.ZipFile(zip_path) as z:
            if z.testzip():
                raise zipfile.BadZipFile("damaged")
            target = BIN_DIR / "llama-cuda"
            for member in z.infolist():
                if member.is_dir():
                    continue
                (target / Path(member.filename).name).write_bytes(z.read(member))   # flat, next to llama-server
        zip_path.unlink(missing_ok=True)
        return True
    except (zipfile.BadZipFile, OSError, RuntimeError, requests.RequestException) as e:
        err(f"The CUDA runtime didn't install ({e}).")
        zip_path.unlink(missing_ok=True)
        return False


def copy_nearby_build(source_exe: Path, backend: str) -> bool:
    target = BIN_DIR / f"llama-{backend}"
    info(f"Copying the working build from {source_exe.parent}...")
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(source_exe.parent, target)
    return server_exe(backend).exists()


def install_backend(release_for, backend: str, force: bool) -> bool:
    """Installs llama.cpp for one backend and proves it actually runs."""
    target = BIN_DIR / f"llama-{backend}"

    if server_exe(backend).exists() and not force:
        good, msg = smoke_test(server_exe(backend))
        version = (target / "release.txt").read_text().strip() if (target / "release.txt").exists() else "?"
        if good:
            ok(f"llama.cpp ({backend}) already installed and working, release {version}")
            return True
        warn(f"The installed llama.cpp ({backend}) is broken: {msg}")
        info("Re-installing it.")

    # A known-good build sitting in a nearby project folder beats a fresh download.
    for exe in scan_near("llama-server.exe"):
        if exe.parent.name != f"llama-{backend}" or exe.parent == target:
            continue
        good, msg = smoke_test(exe)
        if not good:
            continue
        print(f"\n  Found a working llama.cpp ({backend}) build already on this computer:")
        print(f"    {c(str(exe.parent), 'bold')}")
        if ask("  Copy it instead of downloading? [Y/n] ").strip().lower() in ("", "y", "yes"):
            if copy_nearby_build(exe, backend) and smoke_test(server_exe(backend))[0]:
                ok(f"llama.cpp ({backend}) ready (copied, {msg})")
                return True
            warn("The copy did not work; downloading instead.")
        break

    release = release_for(backend)
    asset = find_asset(release, backend) if release else None
    if asset is None:
        err(f"No Windows x64 build for '{backend}' in release {release.get('tag_name') if release else '?'}.")
        return False

    version = release.get("tag_name", "?")
    zip_path = DL_DIR / asset["name"]
    for attempt in (1, 2):
        if not zip_path.exists():
            info(f"Downloading {asset['name']}" + (" (second try)" if attempt == 2 else ""))
            try:
                download(asset["browser_download_url"], zip_path, backend)
            except Exception as e:
                err(f"Download failed: {e}")
                if attempt == 2:
                    return False
                continue
        if not extract_build(zip_path, backend, version):
            if attempt == 2:
                return False
            continue
        if backend == "cuda" and not add_cuda_runtime(release, version):
            if attempt == 2:
                return False
            continue
        good, msg = smoke_test(server_exe(backend))
        if good:
            zip_path.unlink(missing_ok=True)
            ok(f"llama.cpp ({backend}) ready, release {version} ({msg})")
            return True
        err(f"The build does not run: {msg}")
        zip_path.unlink(missing_ok=True)
        shutil.rmtree(target, ignore_errors=True)
        if attempt == 1:
            info("Downloading it again from scratch.")

    print()
    err(f"llama.cpp ({backend}) could not be installed. Things to try:")
    print("    - run install.bat again (downloads sometimes arrive damaged)")
    print("    - check that antivirus isn't removing files from bin\\")
    print("    - make sure there is enough free disk space")
    print(f"    - copy a working bin\\llama-{backend}\\ folder from another Z-Arc install")
    return False


# ---------------------------------------------------------------- model

def search_dirs() -> list:
    home = Path.home()
    return [
        MODELS_DIR,
        home / ".lmstudio" / "models",
        home / ".cache" / "lm-studio" / "models",
        home / "AppData" / "Local" / "LM Studio" / "models",
    ]


def find_file(name: str, folders: list):
    for folder in folders:
        if not folder.exists():
            continue
        try:
            for hit in folder.rglob(name):
                if hit.is_file():
                    return hit
        except OSError:
            continue
    return None


def find_near(name: str):
    """Looks in folders around Z-Arc, e.g. a Z-Arc-ModelTest folder a couple of levels up."""
    hits = scan_near(name)
    return hits[0] if hits else None


def setup_model(cfg: dict, brain: str | None = None, interactive: bool = True) -> bool:
    """Finds or downloads the model files for her brain, as picked in Z-Arc's first-run setup.
    interactive=False (setup's Download button): files found nearby are used, the rest downloaded."""
    from zarc.llm import brains
    m = brains.model(cfg)
    for key in ("path", "mmproj_path"):
        m.setdefault(key, "")
    if not m.get("file"):
        info("The brain is picked in setup, the first time you start Z-Arc (launch.bat): it suggests one")
        info("for your graphics card, and downloads it from there.")
        return True
    e = brains.entry(str(m.get("choice") or ""))
    sizes = f"about {e['gb'] + e['enc'][2]:.1f} GB" if e else "several GB"
    have_model = bool(m["path"]) and Path(m["path"]).is_file()
    have_mmproj = bool(m["mmproj_path"]) and Path(m["mmproj_path"]).is_file()
    if have_model and have_mmproj:
        ok(f"Model found: {Path(m['path']).name}")
        ok(f"Vision/audio encoder found: {Path(m['mmproj_path']).name}")
        return True

    info("Looking for the model files (nearby folders like Z-Arc-ModelTest, and LM Studio's folder)...")
    folders = search_dirs()
    model = Path(m["path"]) if have_model else (find_file(m["file"], folders) or find_near(m["file"]))
    mmproj = Path(m["mmproj_path"]) if have_mmproj else (find_file(m["mmproj_file"], folders)
                                                         or find_near(m["mmproj_file"]))

    if model and mmproj:
        ok(f"Found {model}")
        ok(f"Found {mmproj}")
        answer = ask("Use these existing files? [Y/n] ").strip().lower() if interactive else "y"
        if answer in ("", "y", "yes"):
            m["path"], m["mmproj_path"] = str(model), str(mmproj)
            config.save(cfg)
            return True

    folder = ""
    if interactive:
        print()
        print(f"  Needed: {c(m['file'], 'bold')}")
        print(f"     and: {c(m['mmproj_file'], 'bold')}")
        print("  Paste a folder that already contains them, or press Enter to download")
        print(f"  whatever is missing into models\\ ({sizes}).")
        folder = ask("  Folder (or Enter to download): ").strip().strip('"')

    if folder:
        folder_path = Path(folder)
        model = model or find_file(m["file"], [folder_path])
        mmproj = mmproj or find_file(m["mmproj_file"], [folder_path])
        if not (model and mmproj):
            err("Could not find both files in that folder. Run install.bat again to retry.")
            return False
    else:
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        os.environ.setdefault("DO_NOT_TRACK", "1")
        from huggingface_hub import hf_hub_download

        MODELS_DIR.mkdir(exist_ok=True)
        if not model:
            info(f"Downloading {m['file']} (resumes if interrupted)...")
            model = Path(hf_hub_download(m["repo"], m["file"], local_dir=MODELS_DIR))
        if not mmproj:
            info(f"Downloading {m['mmproj_file']}...")
            mmproj = Path(hf_hub_download(m["mmproj_repo"], m["mmproj_file"], local_dir=MODELS_DIR))

    m["path"], m["mmproj_path"] = str(model), str(mmproj)
    config.save(cfg)
    ok("Model files ready")
    return True


# ---------------------------------------------------------------- hearing

def sha256(path: Path) -> str:
    import hashlib
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def whisper_folder_ok(folder: Path) -> bool:
    if not all((folder / n).is_file() for n in WHISPER_NEEDS):
        return False
    try:
        cfg_text = (folder / "config.json").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        cfg_text = ""
    return "large-v3-turbo" in cfg_text or "turbo" in folder.name.lower()


def setup_hearing(cfg: dict) -> bool:
    """Silero VAD and Whisper large-v3-turbo for OpenVINO. Reuses copies found nearby."""
    vc = cfg["voice"]
    from zarc.hearing import privacy    # blocks OpenVINO's usage reporting before it can load
    privacy.lock_down()
    try:
        import openvino_genai  # noqa: F401
    except Exception:
        warn("The voice packages aren't installed (see the messages above), so hearing is skipped. "
             "Typing works as before; run install.bat again later to add hearing.")
        return True

    # Silero VAD
    vad = Path(vc.get("vad_model") or "")
    if not (vad.is_file() and sha256(vad) == SILERO_SHA256):
        vad = MODELS_DIR / SILERO_FILE
        if not (vad.is_file() and sha256(vad) == SILERO_SHA256):
            near = next((p for p in scan_near(SILERO_FILE) if sha256(p) == SILERO_SHA256), None)
            if near:
                shutil.copy2(near, vad)
                ok(f"Silero VAD found nearby: {near}")
            else:
                info("Downloading Silero VAD (2 MB)...")
                download(SILERO_URL, vad, "silero_vad_half.onnx")
                if sha256(vad) != SILERO_SHA256:
                    vad.unlink(missing_ok=True)
                    raise RuntimeError("the Silero VAD download didn't match the expected file")
    vc["vad_model"] = str(vad)
    ok("Silero VAD ready")

    # Whisper large-v3-turbo (OpenVINO, int8)
    wdir = Path(vc.get("whisper_model") or "")
    if not whisper_folder_ok(wdir):
        wdir = MODELS_DIR / WHISPER_DIR
        if not whisper_folder_ok(wdir):
            near = next((p.parent for p in scan_near("openvino_encoder_model.xml") if whisper_folder_ok(p.parent)), None)
            if near:
                wdir = near
                ok(f"Whisper large-v3-turbo found nearby: {near}")
            else:
                info(f"Downloading Whisper large-v3-turbo for OpenVINO (about 0.8 GB) from {WHISPER_REPO}...")
                from huggingface_hub import snapshot_download
                snapshot_download(WHISPER_REPO, local_dir=str(wdir))
                if not whisper_folder_ok(wdir):
                    raise RuntimeError(f"the Whisper download in {wdir} is incomplete; run install.bat again")
    vc["whisper_model"] = str(wdir)
    config.save(cfg)
    ok("Whisper large-v3-turbo ready")
    return True


# ---------------------------------------------------------------- main

def setup_speech(cfg: dict) -> bool:
    """Downloads Kokoro and its preset voices into models\\hf (the only time her voice uses the network)."""
    from zarc.voice.out import HF_HOME, VOICES_DIR, worker_python
    py = worker_python(cfg)
    if not py:
        warn("The voice environment isn't installed (it needs Python 3.10-3.12); skipping. Typing and hearing still work.")
        return False
    VOICES_DIR.mkdir(parents=True, exist_ok=True)
    conf = MODELS_DIR / "voice_prefetch.json"
    conf.parent.mkdir(parents=True, exist_ok=True)
    conf.write_text('{"voices_dir": "%s"}' % str(VOICES_DIR).replace("\\", "/"), encoding="utf-8")
    env = dict(os.environ, HF_HOME=str(HF_HOME), HF_HUB_DISABLE_TELEMETRY="1", DO_NOT_TRACK="1", PYTHONIOENCODING="utf-8")
    info("Fetching Kokoro (about 330 MB, once) and its preset voices...")
    r = subprocess.run([str(py), "-m", "zarc.voice.worker", "--config", str(conf), "--prefetch"], cwd=str(ROOT), env=env)
    if r.returncode != 0:
        warn("Kokoro didn't download completely. Run install.bat again to retry.")
        return False
    ok(f"The voice is ready. Custom voices (.pt from the voice forge) go in {VOICES_DIR.relative_to(ROOT)}\\")
    return True


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repair", action="store_true", help="re-install llama.cpp (damaged DLLs)")
    parser.add_argument("--update", action="store_true", help="fetch the newest llama.cpp build")
    parser.add_argument("--model-only", dest="model_only", action="store_true",
                        help="only find or download the brain's files (Z-Arc's setup runs this)")
    args = parser.parse_args()
    force = args.repair or args.update

    cfg = config.load()
    if args.model_only:
        try:
            return 0 if setup_model(cfg, interactive=False) else 1
        except KeyboardInterrupt:
            return 1
        except Exception as e:
            err(f"Download failed: {e}")
            return 1
    header("Step 1/4: the llama.cpp server")

    # Only asked for when something actually needs downloading, so reusing a nearby
    # build (or an already-working one) costs no network at all.
    cached = {}

    wanted = plan_backends(cfg)
    nv = nvidia_info()
    if nv:
        info(f"NVIDIA graphics: {nv['name']} (driver {nv['driver']:.0f}): the CUDA {cuda_major()} build, "
             "with Vulkan beside it as a fallback.")
    else:
        info("Using the Vulkan build (it runs on AMD, Intel and NVIDIA graphics alike, and on the CPU).")

    def release_for(backend: str):
        if "release" not in cached:
            try:
                cached["release"] = fetch_build_release(wanted, cfg.get("llama_cpp_release", ""))
                ok(f"Newest llama.cpp build: {cached['release'].get('tag_name')}")
            except Exception as e:
                err(f"Could not reach GitHub for the llama.cpp build: {e}")
                cached["release"] = None
        return cached["release"]

    installed = []
    for backend in wanted:
        try:
            if install_backend(release_for, backend, force):
                installed.append(backend)
        except KeyboardInterrupt:
            print()
            err("Cancelled.")
            return 1
        except Exception as e:
            err(f"Installing {backend} failed: {e}")

    if not installed:
        err("No llama.cpp build could be installed.")
        return 1
    # The build that runs her brain: the first one (best first) whose backend actually sees the card.
    chosen = ""
    for backend in [b for b in ("cuda", "rocm", "vulkan") if b in installed] + \
                   [b for b in installed if b not in ("cuda", "rocm", "vulkan")]:
        card = sees_card(backend) if backend != "cpu" else ""
        if card:
            ok(f"llama.cpp ({backend}) sees {card}.")
            chosen = backend
            break
        if backend in ("cuda", "rocm"):
            warn(f"The {backend} build doesn't see a graphics card here (driver too old?); not using it.")
    if not chosen:
        chosen = "vulkan" if "vulkan" in installed else installed[0]
        warn(f"No build found a graphics card: the brain will run on the CPU ({chosen} build). It works, slowly.")
    if cfg.get("backend") != chosen:
        cfg["backend"] = chosen
        config.save(cfg)
    ok(f"The brain will run on the {chosen} build of llama.cpp.")

    from zarc.llm import brains
    header("Step 2/4: the brain (the model your companion thinks with)")
    try:
        if not setup_model(cfg):
            return 1
    except KeyboardInterrupt:
        print()
        err("Cancelled.")
        return 1
    except Exception as e:
        err(f"Model setup failed: {e}")
        return 1

    header("Step 3/4: hearing (Silero VAD, Whisper large-v3-turbo)")
    try:
        setup_hearing(cfg)
    except KeyboardInterrupt:
        print()
        err("Cancelled.")
        return 1
    except Exception as e:
        # Hearing is optional: a problem here never blocks typing to her.
        warn(f"Hearing setup didn't finish: {e}. Typing still works; run install.bat again to retry.")

    header("Step 4/4: the voice (Kokoro)")
    try:
        setup_speech(cfg)
    except KeyboardInterrupt:
        print()
        err("Cancelled.")
        return 1
    except Exception as e:
        warn(f"Voice setup didn't finish: {e}. Typing and reading still work; run install.bat again to retry.")


    return 0


if __name__ == "__main__":
    sys.exit(main())
