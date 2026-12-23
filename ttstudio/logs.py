"""سجل أخطاء داخلي على القرص + قراءة آخر السطور."""
from __future__ import annotations

import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LOG_DIR = ROOT / "logs"
LOG_FILE = LOG_DIR / "app.log"
MAX_BYTES = 500_000


def log_error(where: str, exc: BaseException | None = None, note: str = "") -> str:
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    tb = traceback.format_exc() if exc is not None else ""
    line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {where}: {exc!r} {note}\n{tb}\n"
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as fh:
            fh.write(line)
        if LOG_FILE.stat().st_size > MAX_BYTES:
            LOG_FILE.replace(LOG_DIR / "app.log.1")
    except OSError:
        pass
    return line


def tail(n: int = 200) -> list[str]:
    if not LOG_FILE.exists():
        return []
    try:
        lines = LOG_FILE.read_text("utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return lines[-n:]


def size_kb() -> float:
    try:
        return round(LOG_FILE.stat().st_size / 1024, 1)
    except OSError:
        return 0.0
