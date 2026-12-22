"""Updates Z-Arc from a new zip (or folder), keeping everything of yours.

    update.bat <Z-Arc-Stage1.zip>        or drag the zip onto update.bat

Replaced: the program itself (main.py, zarc\\, the .bat files, README, VERSION).
Kept untouched: config\\ (persona, lorebook, settings), data\\ (her log and memories),
and the big folders bin\\, models\\, venv\\, downloads\\, tools\\.

New files that appear in config\\ in a later build are added; existing ones are never
overwritten. The code being replaced is zipped into data\\backups\\ first, so an update
can always be undone.
"""

import os
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

# Deliberately standalone: this must still run when the installed code is broken,
# which is exactly when an update is most needed. No imports from zarc.
ROOT = Path(__file__).resolve().parent
CONFIG_DIR = ROOT / "config"
BACKUP_DIR = ROOT / "data" / "backups"

if os.name == "nt":
    os.system("")


def c(text, *styles):
    codes = {"bold": "1", "gray": "90", "red": "91", "green": "92", "yellow": "93", "cyan": "96"}
    return "".join(f"\033[{codes[s]}m" for s in styles) + text + "\033[0m"


def header(t):
    print("\n" + c("=" * (len(t) + 4), "cyan"))
    print(c(f"  {t}", "cyan", "bold"))
    print(c("=" * (len(t) + 4), "cyan"))


def ok(m): print(c("[OK] ", "green") + m)
def info(m): print(c("[..] ", "cyan") + m)
def warn(m): print(c("[!!] ", "yellow") + m)
def err(m): print(c("[ERROR] ", "red") + m)
def ask(m): return input(c(m, "bold"))

# Yours. Never replaced by an update.
KEEP = {"config", "data", "venv", "venv-voice", "bin", "models", "downloads", "tools", "__pycache__", ".git"}


def version_of(folder: Path) -> str:
    f = folder / "VERSION"
    if not f.exists():
        return "unknown (an older build)"
    return f.read_text(encoding="utf-8").strip().splitlines()[0]


def find_root(folder: Path) -> Path | None:
    """The folder holding main.py, however deeply the zip nests it."""
    if (folder / "main.py").exists():
        return folder
    for hit in sorted(folder.rglob("main.py"), key=lambda p: len(p.parts)):
        if (hit.parent / "zarc").is_dir():
            return hit.parent
    return None


def back_up_code(label: str) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    target = BACKUP_DIR / f"code_before_{stamp}.zip"
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("replaced-version.txt", label)
        for item in ROOT.iterdir():
            if item.name in KEEP:
                continue
            if item.is_file():
                z.write(item, item.name)
            else:
                for f in item.rglob("*"):
                    if f.is_file() and "__pycache__" not in f.parts:
                        z.write(f, f.relative_to(ROOT))
    return target


def package_lists() -> dict:
    """The install's package lists, to notice when an update adds packages that need installing."""
    return {p.name: p.read_text(encoding="utf-8", errors="ignore") for p in ROOT.glob("requirements*.txt")}


def apply_update(src: Path) -> tuple:
    replaced, added_config = [], []
    for item in src.iterdir():
        if item.name in KEEP:
            continue
        dest = ROOT / item.name
        if item.is_dir():
            shutil.rmtree(dest, ignore_errors=True)
            shutil.copytree(item, dest)
        else:
            shutil.copy2(item, dest)
        replaced.append(item.name)

    # Config files are yours, but a new build may introduce one you don't have yet.
    new_config = src / "config"
    if new_config.is_dir():
        for item in new_config.rglob("*"):
            if not item.is_file():
                continue
            dest = CONFIG_DIR / item.relative_to(new_config)
            if not dest.exists():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dest)
                added_config.append(str(dest.relative_to(ROOT)))
    return replaced, added_config


def zarc_running() -> bool:
    """Whether Z-Arc (from this folder) is running: the lock it holds (zarc/store/single.py, copied here
    because this file imports nothing from zarc)."""
    if os.name != "nt":
        return False
    try:
        import ctypes
        import hashlib
        from ctypes import wintypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenMutexW.restype = wintypes.HANDLE
        k.OpenMutexW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        name = "Local\\Z-Arc-" + hashlib.sha1(str(ROOT).lower().encode("utf-8")).hexdigest()[:16]
        handle = k.OpenMutexW(0x00100000, False, name)
        if handle:
            k.CloseHandle(handle)
            return True
    except Exception:
        pass
    return False


def main() -> int:
    header("Z-Arc update")
    while zarc_running():
        print("  Z-Arc is running right now. Close it first (its window), so the update doesn't change the")
        input("  program underneath your companion. Then press Enter here (or close this window to cancel)... ")
    if len(sys.argv) < 2:
        err("Drag the new Z-Arc zip onto update.bat, or pass its path.")
        return 1

    given = Path(sys.argv[1].strip().strip('"'))
    if not given.exists():
        err(f"Not found: {given}")
        return 1

    with tempfile.TemporaryDirectory() as tmp:
        if given.is_file():
            try:
                with zipfile.ZipFile(given) as z:
                    if z.testzip():
                        err("That zip is damaged. Download it again.")
                        return 1
                    z.extractall(tmp)
            except zipfile.BadZipFile:
                err(f"{given.name} is not a readable zip.")
                return 1
            src = find_root(Path(tmp))
        else:
            src = find_root(given)

        if src is None:
            err("That doesn't look like a Z-Arc build (no main.py with a zarc folder next to it).")
            return 1
        if src.resolve() == ROOT.resolve():
            err("That's this same folder.")
            return 1

        # Two editions share this updater: Standard Edition and its parent, Maria Edition. One must never be
        # installed over the other (it would replace that companion's program with the other edition's).
        def edition(folder: Path) -> str:
            v = version_of(folder)
            return "standard" if v.startswith("Standard Edition") else ("" if v.startswith("unknown") else "other")
        if edition(ROOT) and edition(src) and edition(ROOT) != edition(src):
            err(f"That zip is a different edition of Z-Arc ({version_of(src)}),")
            print(f"  and this folder has {version_of(ROOT)}. Nothing was changed.")
            print("  Each edition updates only itself: keep them in separate folders.")
            return 1

        print(f"  now installed: {c(version_of(ROOT), 'bold')}")
        print(f"  updating to:   {c(version_of(src), 'green', 'bold')}")
        print(c("\n  Your config\\ and data\\ folders are left alone.", "gray"))
        if ask("\n  Go ahead? [Y/n] ").strip().lower() not in ("", "y", "yes"):
            info("Cancelled. Nothing was changed.")
            return 0

        packages_before = package_lists()
        saved = back_up_code(version_of(ROOT))
        info(f"Previous code saved to data\\backups\\{saved.name}")
        try:
            replaced, added_config = apply_update(src)
        except OSError as e:
            err(f"Update failed partway: {e}")
            print(f"  Restore the previous code from data\\backups\\{saved.name} and try again.")
            return 1

    ok(f"Updated to {version_of(ROOT)}")
    print(c(f"  replaced: {', '.join(sorted(replaced))}", "gray"))
    for f in added_config:
        ok(f"new config file added: {f}")
    for old in ():                          # files earlier builds had and this one doesn't
        if (ROOT / old).exists():
            try:
                (ROOT / old).unlink()
                print(c(f"  removed: {old}", "gray"))
            except OSError:
                pass
    if package_lists() != packages_before:
        print()
        warn(c("This build needs new packages or models: run install.bat once now.", "bold"))
        print(c("  It reuses everything already installed and only adds what's new.", "gray"))
    print("\n  Next: run launch.bat and start with the self-check.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
