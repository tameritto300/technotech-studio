"""جدول النشر اليومي: قائمة مواعيد + ثريد بيتابع ويبعت في وقتها."""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path

from . import publish

SCHEDULE = Path(__file__).resolve().parent.parent / "projects" / "schedule.json"


def _load() -> list[dict]:
    if SCHEDULE.exists():
        try:
            return json.loads(SCHEDULE.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            return []
    return []


def _save(items: list[dict]) -> None:
    SCHEDULE.parent.mkdir(parents=True, exist_ok=True)
    SCHEDULE.write_text(json.dumps(items, ensure_ascii=False, indent=2), "utf-8")


def add(project_id: str, platforms: list[str], when: str) -> dict:
    items = _load()
    item = {"id": uuid.uuid4().hex[:10], "project": project_id, "platforms": platforms,
            "when": when, "status": "pending", "result": None}
    items.append(item)
    _save(items)
    return item


def remove(sid: str) -> bool:
    items = [i for i in _load() if i["id"] != sid]
    _save(items)
    return True


def list_all() -> list[dict]:
    return _load()


def _due(when: str) -> bool:
    try:
        return datetime.fromisoformat(when) <= datetime.now()
    except Exception:  # noqa: BLE001
        return False


def start_worker(cfg_getter, project_root: Path, interval: int = 30) -> threading.Thread:
    def loop():
        while True:
            try:
                items = _load()
                changed = False
                for it in items:
                    if it["status"] == "pending" and _due(it["when"]):
                        pd = project_root / it["project"]
                        if (pd / "manifest.json").exists():
                            it["result"] = publish.publish_all(pd, it["platforms"], cfg_getter())
                            it["status"] = "done" if any(
                                r.get("ok") for r in it["result"].values()) else "failed"
                        else:
                            it["status"] = "failed"
                            it["result"] = {"error": "المشروع مش جاهز"}
                        changed = True
                if changed:
                    _save(items)
            except Exception as exc:  # noqa: BLE001
                print(f"[schedule] {exc}")
            time.sleep(interval)

    t = threading.Thread(target=loop, daemon=True, name="schedule-worker")
    t.start()
    return t
