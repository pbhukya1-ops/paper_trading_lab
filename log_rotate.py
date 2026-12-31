import shutil
from datetime import datetime
from pathlib import Path

LOGS_DIR = Path("logs")
ARCHIVE_DIR = LOGS_DIR / "archive"
MAX_BYTES = 5 * 1024 * 1024  # 5 MB

def rotate_logs():
    if not LOGS_DIR.exists():
        return
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    rotated = 0
    for f in LOGS_DIR.iterdir():
        if f.is_file() and f.name != "instruments_cache.csv" and f.suffix in (".log", ".csv") and f.stat().st_size >= MAX_BYTES:
            dest = ARCHIVE_DIR / f"{f.stem}_{ts}{f.suffix}"
            shutil.move(str(f), str(dest))
            print(f"[ROTATE] Moved {f.name} -> {dest}")
            rotated += 1
    if rotated == 0:
        print("[ROTATE] All logs < 5MB, nothing to rotate.")

if __name__ == "__main__":
    rotate_logs()
