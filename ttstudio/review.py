"""المراجعة قبل النشر: تفاصيل عنصر واحد (فيديو / كروت / بوست) + طابور النشر.

كل حاجة بتتراجع من هنا: الفيديو بيتشغّل، الكروت بتتعرض، الكابشن بيتعدّل،
وبعد «موافقة للنشر» العنصر بيدخل طابور النشر (store.queue) وبيفضل فيه
لحد ما يتنشر أو يترفض.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

from . import publish, rules as rules_mod, scheduler, social, store

CARD_EXT = (".png", ".jpg", ".jpeg", ".webp")
PLATFORM_LABELS = {"youtube": "يوتيوب", "facebook": "فيسبوك", "tiktok": "تيك توك"}


def _read(path: Path, default=None):
    try:
        return json.loads(path.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return {} if default is None else default


def _video(pd: Path, pid: str, name: str, meta: dict | None) -> dict | None:
    f = pd / "out" / name
    if not f.exists():
        return None
    prev = pd / "out" / name.replace(".mp4", "_preview.mp4")
    return {"name": name,
            "url": f"/files/{pid}/out/{name}",
            "preview": f"/files/{pid}/out/{prev.name}" if prev.exists() else None,
            "duration": (meta or {}).get("duration"),
            "size_kb": int(f.stat().st_size / 1024)}


def detail(projects: Path, pid: str, cfg: dict) -> dict:
    """كل اللي محتاجه شاشة المراجعة لعنصر واحد."""
    pd = projects / pid
    if not pd.is_dir():
        raise FileNotFoundError(pid)
    man = _read(pd / "manifest.json")
    spec = _read(pd / "spec.json")
    caps = man.get("captions") or _read(pd / "captions.json")

    cards = []
    cdir = pd / "cards"
    if cdir.is_dir():
        cards = [{"name": f.name, "url": f"/files/{pid}/cards/{f.name}"}
                 for f in sorted(cdir.iterdir()) if f.suffix.lower() in CARD_EXT]

    thumb = pd / "cards" / "thumbnail.jpg"
    long_v = _video(pd, pid, "long.mp4", man.get("long"))
    short_v = _video(pd, pid, "short.mp4", man.get("short"))
    images = []
    idir = pd / "images"
    if idir.is_dir():
        images = [{"name": f.name, "url": f"/files/{pid}/images/{f.name}"}
                  for f in sorted(idir.iterdir(), reverse=True)
                  if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")]
    pub = _read(pd / "publish_result.json")
    scheduled = [s for s in scheduler.list_all() if s.get("project") == pid]

    return {
        "id": pid,
        "title": man.get("title") or spec.get("title") or pid,
        "topic": spec.get("topic", ""),
        "points": spec.get("points", []),
        "kind": "video" if (long_v or short_v) else "post",
        "long": long_v,
        "short": short_v,
        "thumbnail": (f"/files/{pid}/cards/thumbnail.jpg" if thumb.exists()
                      else (cards[0]["url"] if cards else None)),
        "cards": cards,
        "images": images,
        "card_photo": man.get("card_photo"),
        "card_photo_url": (f"/files/{pid}/{man['card_photo']}" if man.get("card_photo") else None),
        "captions": caps,
        "review": store.review_of(pid),
        "queue": store.queue_entry(pid),
        "publish": pub,
        "scheduled": scheduled,
        "platforms_ready": {"youtube": publish.youtube_ready(cfg),
                            "facebook": publish.facebook_ready(cfg),
                            "tiktok": publish.tiktok_ready(cfg)},
        "cards_ok": store.cards_ok(pid),
        "explicit": store.explicit_of(pid),
        "rules_check": rules_mod.check(pd, cards_ok=store.cards_ok(pid),
                                       explicit=store.explicit_of(pid)),
    }


def approve(projects: Path, pid: str, platforms: list[str] | None) -> dict:
    """موافقة واحدة: تحدّث حالة المراجعة وتضيف العنصر لطابور النشر.

    قبل أي موافقة بيتمشي فحص القواعد؛ أي قاعدة فاشلة بتمنع النشر وترجّع
    رقم القاعدة وسببها بالعربي بدل رسالة عامة.
    """
    pd = projects / pid
    chk = rules_mod.check(pd, platforms, cards_ok=store.cards_ok(pid),
                          explicit=store.explicit_of(pid))
    if not chk["ok"]:
        store.notify(f"النشر موقوف — {rules_mod.summary(chk['failures'])}", "warn")
        return {"ok": False, "blocked": True, "rules_check": chk,
                "error": "النشر موقوف — فيه قواعد مش متحققة",
                "failures": chk["failures"]}
    man = _read(pd / "manifest.json")
    title = man.get("title") or pid
    store.set_review(pid, "تمت الموافقة")
    item = store.queue_add(project=pid, platforms=platforms or ["youtube", "facebook", "tiktok"],
                           kind="video" if (pd / "out" / "long.mp4").exists() else "post",
                           title=title)
    store.notify(f"اتوافق على {title} — دخل طابور النشر")
    return {"ok": True, "review": store.review_of(pid), "queue": item,
            "position": queue_position(item["id"])}


def reject(projects: Path, pid: str) -> dict:
    store.set_review(pid, "مرفوض")
    store.queue_remove(project=pid)
    store.notify(f"اترفض: {pid}", "warn")
    return {"ok": True, "review": store.review_of(pid)}


def queue_draft(title: str, text: str, channel: str = "page") -> dict:
    """بوست جاهز (صفحة أو جروبات) بيدخل الطابور بعد موافقة المستخدم."""
    item = store.queue_add(project="", kind="post", title=title, text=text, channel=channel)
    store.notify(f"بوست {PLATFORM_LABELS.get(channel, channel)} دخل طابور النشر: {title}")
    return {"ok": True, "queue": item, "position": queue_position(item["id"])}


def queue_position(item_id: str) -> int:
    items = [i for i in store.queue_items() if i.get("status") == "في طابور النشر"]
    for idx, it in enumerate(items, start=1):
        if it["id"] == item_id:
            return idx
    return 0


def queue_view(projects: Path, cfg: dict) -> dict:
    """طابور النشر كامل + عدّادات، مع عنوان كل عنصر وحالة منصاته."""
    items = []
    for it in reversed(store.queue_items()):
        row = dict(it)
        if it.get("project"):
            man = _read(projects / it["project"] / "manifest.json")
            row["title"] = row.get("title") or man.get("title") or it["project"]
            row["kind"] = row.get("kind") or ("video" if (projects / it["project"] / "out" / "long.mp4").exists()
                                              else "post")
            row["thumbnail"] = (f"/files/{it['project']}/cards/thumbnail.jpg"
                                if (projects / it["project"] / "cards" / "thumbnail.jpg").exists() else None)
            res = _read(projects / it["project"] / "publish_result.json")
            row["published_ok"] = sum(1 for v in res.values() if v.get("ok"))
        items.append(row)
    counts: dict[str, int] = {}
    for it in items:
        counts[it.get("status", "")] = counts.get(it.get("status", ""), 0) + 1
    return {"items": items, "counts": counts,
            "ready": {"youtube": publish.youtube_ready(cfg),
                      "facebook": publish.facebook_ready(cfg),
                      "tiktok": publish.tiktok_ready(cfg)}}


def publish_item(item_id: str, projects: Path, cfg: dict) -> dict:
    """نشر عنصر واحد من الطابور (فيديو أو بوست) وتحديث حالته."""
    item = next((x for x in store.queue_items() if x["id"] == item_id), None)
    if not item:
        return {"error": "العنصر مش موجود في طابور النشر"}
    if item.get("kind") == "video" and item.get("project"):
        chk = rules_mod.check(projects / item["project"], item.get("platforms"),
                              cards_ok=store.cards_ok(item["project"]),
                              explicit=store.explicit_of(item["project"]))
        if not chk["ok"]:
            store.queue_set(item_id, "موقوف — قواعد")
            return {"ok": False, "blocked": True, "rules_check": chk,
                    "error": "النشر موقوف — " + rules_mod.summary(chk["failures"]),
                    "failures": chk["failures"]}
    store.queue_set(item_id, "بيتنشر")
    try:
        if item.get("kind") == "video" and item.get("project"):
            res = social.publish_video_everywhere(projects / item["project"],
                                                  item.get("platforms") or ["youtube"], cfg)
            ok = any(v.get("ok") for v in res.values())
            status = "اتنشر" if ok else "محتاج تسجيل حساب"
        elif item.get("channel") == "groups":
            res = {"groups": social.publish_to_groups(item.get("text", ""), None, cfg)}
            ok = any(r.get("ok") for r in res["groups"])
            status = "اتنشر" if ok else "محتاج تسجيل حساب"
        else:
            res = social.publish_to_page(item.get("text", ""), cfg)
            ok = bool(res.get("ok"))
            status = "اتنشر" if ok else "محتاج تسجيل حساب"
    except Exception as exc:  # noqa: BLE001
        store.queue_set(item_id, "فشل")
        return {"error": f"النشر فشل: {exc}"}
    store.queue_set(item_id, status)
    return {"ok": ok, "status": status, "result": res, "queue": store.queue_entry(item.get("project") or "")}
