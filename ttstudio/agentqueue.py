"""طلبات السكربت اللي بيكتبها الأجنت (وضع «انستنكت»).

التطبيق في الوضع ده مش بيكلم أي موديل: بيسجّل الطلب هنا بحيث الأجنت يقدر
يقراه من `/api/agent/requests` ويرجّع السكربت من `/api/agent/script`.
"""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

from . import rules as rules_mod

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
FILE = DATA / "agent_requests.json"
LOCK = threading.Lock()


def _load() -> list[dict]:
    DATA.mkdir(parents=True, exist_ok=True)
    if not FILE.exists():
        return []
    try:
        data = json.loads(FILE.read_text("utf-8"))
        return data if isinstance(data, list) else []
    except Exception:  # noqa: BLE001
        return []


def _save(items: list[dict]) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), "utf-8")
    tmp.replace(FILE)


def add(project_id: str, spec: dict, *, platform: str = "all", fmt: str = "long+short",
        cards: list[str] | None = None, angle: str = "", note: str = "") -> dict:
    """يسجّل طلب جديد. لو المشروع عنده طلب معلّق بالفعل بيرجّعه زي ما هو."""
    with LOCK:
        items = _load()
        for it in items:
            if it["project"] == project_id and it["status"] == "pending":
                return it
        item = {
            "id": "req-" + uuid.uuid4().hex[:10],
            "project": project_id,
            "status": "pending",
            "created": time.strftime("%Y-%m-%d %H:%M"),
            "topic": spec.get("topic", ""),
            "title": spec.get("title", ""),
            "angle": angle or spec.get("angle", ""),
            "points": spec.get("points", []),
            "sources": spec.get("sources", []),
            "platform": platform,
            "format": fmt,
            "cards": cards or [],
            "note": note,
            "images": spec.get("images", []),
            "rules": rules_mod.payload(),
        }
        items.append(item)
        _save(items)
        return item


def pending() -> list[dict]:
    return [it for it in _load() if it["status"] == "pending"]


def get(req_id: str) -> dict | None:
    for it in _load():
        if it["id"] == req_id:
            return it
    return None


def by_project(project_id: str) -> dict | None:
    for it in _load():
        if it["project"] == project_id and it["status"] == "pending":
            return it
    return None


def complete(req_id: str, result: dict) -> dict | None:
    with LOCK:
        items = _load()
        for it in items:
            if it["id"] == req_id:
                it["status"] = "done"
                it["answered"] = time.strftime("%Y-%m-%d %H:%M")
                it["result"] = {"title": result.get("title", ""),
                                "by": result.get("by", "instinct")}
                _save(items)
                return it
    return None
