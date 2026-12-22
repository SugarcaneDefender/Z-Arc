"""Daily snapshot of everything irreplaceable: data/log, data/memory, data/state, config.

On startup, if there is no backup from today, one zip is made in data/backups/. Older
snapshots beyond keep_days are removed. Media files are not zipped (they are content-hashed
and never overwritten); copy data/ to another drive now and then for a full off-site copy.
"""

import zipfile
from datetime import date
from pathlib import Path

from ..paths import BACKUP_DIR, CONFIG_DIR, LOG_DIR, MEMORY_DIR, ROOT, STATE_DIR


def daily_backup(keep_days: int = 14) -> Path | None:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    target = BACKUP_DIR / f"zarc_{date.today().isoformat()}.zip"
    if target.exists():
        return None
    tmp = target.with_suffix(".zip.tmp")
    with zipfile.ZipFile(tmp, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for folder in (LOG_DIR, MEMORY_DIR, STATE_DIR, CONFIG_DIR):
            if not folder.exists():
                continue
            for f in folder.rglob("*"):
                if f.is_file() and not f.name.endswith(".tmp"):
                    z.write(f, f.relative_to(ROOT))
    tmp.replace(target)

    snapshots = sorted(BACKUP_DIR.glob("zarc_*.zip"))
    for old in snapshots[:-keep_days] if keep_days > 0 else []:
        old.unlink(missing_ok=True)
    return target
