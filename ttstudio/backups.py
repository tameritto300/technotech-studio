"""نسخة احتياطية تلقائية يومية (بدون توكنز)."""
from __future__ import annotations

import json
import threading
import time
from datetime import date
from pathlib import Path

from . import logs, store

ROOT = Path(__file__).resolve().parent.parent
BACKUP_DIR = ROOT / "backups"
KEEP = 14


def make(project_root: Path, cfg: dict) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    data = store.load()
    projects = []
    for d in sorted(project_root.iterdir(), reverse=True):
        if d.is_dir() and not d.name.startswith("_") and (d / "manifest.json").exists():
            try:
                man = json.loads((d / "manifest.json").read_text("utf-8"))
            except Exception:  # noqa: BLE001
                man = {}
            projects.append({"id": d.name, "title": man.get("title"),
                             "long": (man.get("long") or {}).get("duration"),
                             "short": (man.get("short") or {}).get("duration"),
                             "review": store.review_of(d.name).get("status")})
    bundle = {
        "exported_at": time.strftime("%Y-%m-%d %H:%M"),
        "kind": "auto",
        "settings": cfg.get("ui", {}),
        "channel": cfg.get("channel", {}),
        "groups": data.get("groups", []),
        "log": data.get("log", [])[:200],
        "notes": data.get("notes", [])[:50],
        "projects": projects,
    }
    path = BACKUP_DIR / f"backup-{date.today().isoformat()}.json"
    path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), "utf-8")
    _prune()
    return path


def _prune() -> None:
    files = sorted(BACKUP_DIR.glob("backup-*.json"))
    for f in files[:-KEEP]:
        try:
            f.unlink()
        except OSError:
            pass


def listing() -> list[dict]:
    if not BACKUP_DIR.exists():
        return []
    out = []
    for f in sorted(BACKUP_DIR.glob("backup-*.json"), reverse=True):
        out.append({"name": f.name, "kb": round(f.stat().st_size / 1024, 1),
                    "at": time.strftime("%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))})
    return out[:KEEP]


def start_worker(project_root: Path, cfg_getter, interval: int = 1800) -> threading.Thread:
    def loop():
        while True:
            try:
                today = BACKUP_DIR / f"backup-{date.today().isoformat()}.json"
                if not today.exists():
                    make(project_root, cfg_getter())
            except Exception as exc:  # noqa: BLE001
                logs.log_error("backups.worker", exc)
            time.sleep(interval)

    t = threading.Thread(target=loop, daemon=True, name="backup-worker")
    t.start()
    return t
