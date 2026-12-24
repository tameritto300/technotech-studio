"""مخزن حالة التطبيق: الجروبات، السجل، المراجعة، التنبيهات، الأصول."""
from __future__ import annotations

import json
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
STATE_FILE = DATA / "state.json"
LOCK = threading.Lock()

DEFAULT_GROUPS = [
    {"name": "تي اندرويد T-Android", "url": "https://www.facebook.com/groups/t.android", "status": "منشور"},
    {"name": "تجمع عشاق التقنية", "url": "https://www.facebook.com/groups/161706389338474", "status": "منشور"},
    {"name": "كل ما يخص التكنولوجيا", "url": "https://www.facebook.com/groups/1279816725781419", "status": "منشور"},
    {"name": "Technology News", "url": "https://www.facebook.com/groups/mobilenewswithjoe", "status": "منشور"},
    {"name": "عالم التقنية والتكنولوجيا", "url": "https://www.facebook.com/groups/609450413326092", "status": "منشور"},
    {"name": "اخبار التقنية وحلول مشاكل الكمبيوتر", "url": "https://www.facebook.com/groups/mks1info", "status": "منشور"},
    {"name": "تكنولوجيا", "url": "https://www.facebook.com/groups/500208480319437", "status": "منشور"},
    {"name": "تكنولوجيا المعلومات ICT", "url": "https://www.facebook.com/groups/490654856278397", "status": "منشور"},
    {"name": "تعلم تقنيه المعلومات", "url": "https://www.facebook.com/groups/388808584649345", "status": "منشور"},
    {"name": "عالم الاندرويد", "url": "https://www.facebook.com/groups/alandroidworld", "status": "معلق"},
    {"name": "yasser1987", "url": "", "status": "معلق"},
    {"name": "Phone For You", "url": "", "status": "معلق"},
]


def _blank() -> dict:
    return {"groups": DEFAULT_GROUPS, "log": [], "notes": [], "review": {}, "assets": [],
            "posts": [], "queue": [], "cards_ok": {}, "explicit": {}}


def load() -> dict:
    DATA.mkdir(parents=True, exist_ok=True)
    if not STATE_FILE.exists():
        save(_blank())
    try:
        data = json.loads(STATE_FILE.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        data = _blank()
    for k, v in _blank().items():
        data.setdefault(k, v)
    changed = False
    for g in data["groups"]:
        if not g.get("id"):
            g["id"] = uuid.uuid4().hex[:8]
            changed = True
    if changed:
        save(data)
    return data


def save(data: dict) -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    try:
        from . import statestore
        statestore.save(data)
    except Exception:  # noqa: BLE001
        pass


# ------------------------------------------------------------------ جروبات
def groups() -> list[dict]:
    return load()["groups"]


def add_group(name: str, url: str = "", status: str = "جديد") -> dict:
    with LOCK:
        data = load()
        g = {"id": uuid.uuid4().hex[:8], "name": name.strip(), "url": url.strip(), "status": status,
             "added": time.strftime("%Y-%m-%d %H:%M")}
        data["groups"].append(g)
        save(data)
        return g


def update_group(gid: str, **fields) -> dict | None:
    with LOCK:
        data = load()
        for g in data["groups"]:
            if g.get("id") == gid:
                g.update({k: v for k, v in fields.items() if v is not None})
                save(data)
                return g
        return None


def delete_group(gid: str) -> bool:
    with LOCK:
        data = load()
        before = len(data["groups"])
        data["groups"] = [g for g in data["groups"] if g.get("id") != gid]
        save(data)
        return len(data["groups"]) < before


# ------------------------------------------------------------------ سجل وتنبيهات
def add_log(kind: str, title: str, platform: str, status: str, url: str = "", project: str = "") -> dict:
    with LOCK:
        data = load()
        item = {"id": uuid.uuid4().hex[:8], "kind": kind, "title": title, "platform": platform,
                "status": status, "url": url, "project": project,
                "at": time.strftime("%Y-%m-%d %H:%M")}
        data["log"].insert(0, item)
        data["log"] = data["log"][:400]
        save(data)
        return item


def log_items(limit: int = 100) -> list[dict]:
    return load()["log"][:limit]


def notify(text: str, level: str = "info") -> dict:
    with LOCK:
        data = load()
        n = {"id": uuid.uuid4().hex[:8], "text": text, "level": level,
             "at": time.strftime("%H:%M"), "read": False}
        data["notes"].insert(0, n)
        data["notes"] = data["notes"][:100]
        save(data)
        return n


def notes(limit: int = 50) -> list[dict]:
    return load()["notes"][:limit]


def mark_notes_read() -> None:
    with LOCK:
        data = load()
        for n in data["notes"]:
            n["read"] = True
        save(data)


# ------------------------------------------------------------------ مراجعة
def set_review(project: str, status: str) -> dict:
    with LOCK:
        data = load()
        data["review"][project] = {"status": status, "at": time.strftime("%Y-%m-%d %H:%M")}
        save(data)
        return data["review"][project]


def review_of(project: str) -> dict:
    return load()["review"].get(project, {"status": "بانتظار المراجعة"})


def review_all() -> dict:
    return load()["review"]


def set_cards_ok(project: str, ok: bool = True) -> dict:
    """الكروت اتراجعت واتوافق عليها (قاعدة 17) — شرط قبل النشر."""
    with LOCK:
        data = load()
        data.setdefault("cards_ok", {})[project] = (
            {"ok": True, "at": time.strftime("%Y-%m-%d %H:%M")} if ok else {"ok": False})
        save(data)
        return data["cards_ok"][project]


def set_explicit(project: str, text: str, waives: list[str] | None = None) -> dict:
    """طلب المستخدم الصريح في اللحظة (القاعدة الأولى).

    waives = أرقام القواعد اللي الطلب بيتعارض معاها، وهي بس اللي بتتجاوز.
    """
    with LOCK:
        data = load()
        data.setdefault("explicit", {})[project] = {
            "text": (text or "").strip(),
            "waives": [str(x) for x in (waives or []) if str(x).strip()],
            "at": time.strftime("%Y-%m-%d %H:%M")}
        save(data)
        return data["explicit"][project]


def explicit_of(project: str) -> dict:
    rec = (load().get("explicit") or {}).get(project) or {}
    return {"text": rec.get("text", ""), "waives": rec.get("waives") or []}


def cards_ok(project: str) -> bool:
    return bool((load().get("cards_ok") or {}).get(project, {}).get("ok"))


# ------------------------------------------------------------------ طابور النشر
def queue_items() -> list[dict]:
    return load()["queue"]


def queue_entry(project: str) -> dict | None:
    if not project:
        return None
    for it in load()["queue"]:
        if it.get("project") == project:
            return it
    return None


def queue_add(project: str = "", platforms: list[str] | None = None, kind: str = "video",
              title: str = "", text: str = "", channel: str = "") -> dict:
    with LOCK:
        data = load()
        now = time.strftime("%Y-%m-%d %H:%M")
        for it in data["queue"]:
            if project and it.get("project") == project:
                it.update({"platforms": platforms or it.get("platforms") or [],
                           "status": "في طابور النشر", "updated": now})
                if title:
                    it["title"] = title
                save(data)
                return it
        it = {"id": uuid.uuid4().hex[:8], "project": project, "kind": kind, "title": title,
              "text": text, "channel": channel, "platforms": platforms or [],
              "status": "في طابور النشر", "at": now, "updated": now}
        data["queue"].append(it)
        data["queue"] = data["queue"][:60]
        save(data)
        return it


def queue_set(item_id: str, status: str) -> dict | None:
    with LOCK:
        data = load()
        for it in data["queue"]:
            if it["id"] == item_id:
                it["status"] = status
                it["updated"] = time.strftime("%Y-%m-%d %H:%M")
                save(data)
                return it
        return None


def queue_remove(project: str = "", item_id: str = "") -> bool:
    with LOCK:
        data = load()
        before = len(data["queue"])
        data["queue"] = [i for i in data["queue"]
                         if not ((project and i.get("project") == project)
                                 or (item_id and i["id"] == item_id))]
        save(data)
        return len(data["queue"]) < before


# ------------------------------------------------------------------ عدادات
def stats_today(projects_dir: Path) -> dict:
    data = load()
    today = time.strftime("%Y-%m-%d")
    videos = sum(1 for p in projects_dir.iterdir()
                 if p.is_dir() and (p / "manifest.json").exists()
                 and (p / "out" / "long.mp4").exists()
                 and time.strftime("%Y-%m-%d", time.localtime((p / "manifest.json").stat().st_mtime)) == today)
    posts = sum(1 for i in data["log"] if i["at"].startswith(today))
    pending = 0
    for p in projects_dir.iterdir():
        if p.is_dir() and (p / "manifest.json").exists():
            if data["review"].get(p.name, {}).get("status") != "تمت الموافقة":
                pending += 1
    return {"videos": videos, "posts": posts, "groups": len(data["groups"]),
            "pending_review": pending}

def clear_pending_group_drafts() -> int:
    """يشيل أي مسودة جروب لسه «جاهز للنشر» عشان مايتنشرش بالغلط."""
    data = load()
    before = len(data.get("log") or [])
    data["log"] = [i for i in (data.get("log") or [])
                   if not (i.get("kind") == "جروب" and i.get("status") == "جاهز للنشر")]
    removed = before - len(data["log"])
    if removed:
        save(data)
    return removed
