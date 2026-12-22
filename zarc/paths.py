"""Where everything lives.

config/  her persona, lorebook and settings (one companion per Z-Arc folder)
data/    everything irreplaceable (conversation log, memories); back it up
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BIN_DIR = ROOT / "bin"
MODELS_DIR = ROOT / "models"

CONFIG_DIR = ROOT / "config"
CONFIG_PATH = CONFIG_DIR / "config.json"
PERSONA_PATH = CONFIG_DIR / "persona.md"
LOREBOOK_PATH = CONFIG_DIR / "lorebook.json"

DATA = ROOT / "data"
LOG_DIR = DATA / "log"              # the event log: source of truth, append-only
IMPORT_DIR = LOG_DIR / "imported"   # history imported from Z-Waif, one file per source file
MEDIA_DIR = DATA / "media"          # audio/images by content hash (later stages)
MEMORY_DIR = DATA / "memory"        # episodes and other memory stores
STATE_DIR = DATA / "state"          # current epoch, import index, etc.
BACKUP_DIR = DATA / "backups"
RUN_DIR = DATA / "run"              # server logs and self-check results (disposable)
