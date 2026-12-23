"""لوحة المعلومات: ملخص النهاردة، كروت المنصات، آخر ٧ أيام، آخر النشاط."""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from . import store

AR_DAYS = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]
AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
             "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]

PLATFORM_NAMES = {"youtube": "يوتيوب", "facebook": "فيسبوك", "tiktok": "تيك توك", "groups": "جروبات"}


def arabic_date(d: date) -> str:
    return f"{AR_DAYS[d.weekday()]} {d.day} {AR_MONTHS[d.month - 1]} {d.year}"


def norm_platform(raw: str, kind: str = "") -> str | None:
    """توحيد أسماء المنصات في السجل (عربي/إنجليزي)."""
    r = (raw or "").strip()
    rl = r.lower()
    if kind == "جروب" or "جروب" in r:
        return "groups"
    if rl.startswith("youtube") or "يوتيوب" in r:
        return "youtube"
    if rl.startswith("facebook") or "فيسبوك" in r or "فيس" in r:
        return "facebook"
    if rl.startswith("tiktok") or "تيك" in r:
        return "tiktok"
    return None


def _projects(projects_dir: Path) -> list[dict]:
    out = []
    if not projects_dir.exists():
        return out
    for d in sorted(projects_dir.iterdir(), reverse=True):
        if not d.is_dir() or d.name.startswith("_"):
            continue
        man_p = d / "manifest.json"
        man = {}
        if man_p.exists():
            try:
                man = json.loads(man_p.read_text("utf-8"))
            except Exception:  # noqa: BLE001
                man = {}
        if not man.get("title") and (d / "spec.json").exists():
            try:
                man["title"] = json.loads((d / "spec.json").read_text("utf-8")).get("title", "")
            except Exception:  # noqa: BLE001
                pass
        if not man.get("title") and (d / "status.json").exists():
            try:
                man["title"] = json.loads((d / "status.json").read_text("utf-8")).get("message", "")
            except Exception:  # noqa: BLE001
                pass
        has_long = (d / "out" / "long.mp4").exists()
        mtime = man_p.stat().st_mtime if man_p.exists() else d.stat().st_mtime
        out.append({
            "id": d.name,
            "title": man.get("title") or "",
            "created": time.strftime("%Y-%m-%d", time.localtime(mtime)),
            "mtime": mtime,
            "long": (man.get("long") or {}).get("duration"),
            "short": (man.get("short") or {}).get("duration"),
            "has_video": has_long,
            "captions_only": bool(man.get("captions_only")),
            "review": store.review_of(d.name).get("status", "بانتظار المراجعة"),
        })
    return out


def _published(pd: Path) -> dict:
    f = pd / "publish_result.json"
    if not f.exists():
        return {}
    try:
        return json.loads(f.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def series(projects_dir: Path, days: int = 7) -> list[dict]:
    """فيديوهات + بوستات لكل يوم من آخر N يوم."""
    log = store.log_items(400)
    projs = _projects(projects_dir)
    out = []
    today = date.today()
    for i in range(days - 1, -1, -1):
        d = today - timedelta(days=i)
        key = d.isoformat()
        videos = sum(1 for p in projs if p["created"] == key and p["has_video"])
        posts = sum(1 for item in log if (item.get("at") or "").startswith(key))
        published = sum(1 for item in log
                        if (item.get("at") or "").startswith(key) and item.get("status") == "منشور")
        out.append({"date": key, "day": AR_DAYS[d.weekday()][:3] if False else AR_DAYS[d.weekday()],
                    "short": f"{d.day}/{d.month}", "videos": videos, "posts": posts,
                    "published": published})
    return out


def week_totals(projects_dir: Path) -> dict:
    s = series(projects_dir, 7)
    log = store.log_items(400)
    cutoff = (date.today() - timedelta(days=6)).isoformat()
    per_platform: dict[str, int] = {}
    for item in log:
        if (item.get("at") or "")[:10] >= cutoff and item.get("status") == "منشور":
            k = norm_platform(item.get("platform", ""), item.get("kind", ""))
            if k:
                per_platform[k] = per_platform.get(k, 0) + 1
    return {
        "days": s,
        "videos": sum(x["videos"] for x in s),
        "posts": sum(x["posts"] for x in s),
        "published": sum(x["published"] for x in s),
        "by_platform": per_platform,
        "best_day": max(s, key=lambda x: x["videos"] + x["posts"])["day"] if s else "",
    }


def dashboard(projects_dir: Path, cfg: dict) -> dict:
    projs = _projects(projects_dir)
    log = store.log_items(400)
    today = date.today().isoformat()
    data = store.load()

    today_log = [i for i in log if (i.get("at") or "").startswith(today)]
    videos_today = sum(1 for p in projs if p["created"] == today and p["has_video"])
    published_today = sum(1 for i in today_log if i.get("status") == "منشور")
    pending = [p for p in projs if p["review"] not in ("تمت الموافقة", "مرفوض")]
    approved_unpublished = [p for p in projs if p["review"] == "تمت الموافقة"
                            and not any(v.get("ok") for v in _published(projects_dir / p["id"]).values())]

    per_pub: dict[str, int] = {}
    for i in today_log:
        if i.get("status") == "منشور":
            k = norm_platform(i.get("platform", ""), i.get("kind", ""))
            if k:
                per_pub[k] = per_pub.get(k, 0) + 1

    yt = cfg["publish"]["youtube"]
    fb = cfg["publish"]["facebook"]
    tt = cfg["publish"]["tiktok"]
    tokens = {"youtube": bool(yt.get("refresh_token") and yt.get("client_id")),
              "facebook": bool(fb.get("page_id") and fb.get("page_access_token")),
              "tiktok": bool(tt.get("access_token"))}

    groups = data.get("groups", [])
    groups_ok = sum(1 for g in groups if g.get("status") == "منشور")

    platforms = [
        {"key": "youtube", "name": "يوتيوب", "published": per_pub.get("youtube", 0),
         "ready": len(approved_unpublished), "ok": tokens["youtube"],
         "state": "متصل" if tokens["youtube"] else "محتاج توكنز",
         "extra": "لونج + شورت"},
        {"key": "tiktok", "name": "تيك توك", "published": per_pub.get("tiktok", 0),
         "ready": len(approved_unpublished), "ok": tokens["tiktok"],
         "state": "متصل" if tokens["tiktok"] else "محتاج توكنز",
         "extra": "شورت ٤٠ ثانية"},
        {"key": "facebook", "name": "فيسبوك", "published": per_pub.get("facebook", 0),
         "ready": len(approved_unpublished), "ok": tokens["facebook"],
         "state": "متصل" if tokens["facebook"] else "محتاج توكنز",
         "extra": "صفحة تكنو تك"},
        {"key": "groups", "name": "جروبات", "published": per_pub.get("groups", 0),
         "ready": len(groups), "ok": bool(fb.get("user_access_token")),
         "state": f"{len(groups)} جروب", "extra": f"{groups_ok} منشور قبل كده"},
    ]

    last_video = next((p for p in projs if p["has_video"]), None)
    if last_video:
        base = projects_dir / last_video["id"] / "out"
        last_video = dict(last_video, long_url=f"/files/{last_video['id']}/out/long.mp4",
                          short_url=f"/files/{last_video['id']}/out/short.mp4",
                          long_preview=(f"/files/{last_video['id']}/out/long_preview.mp4"
                                        if (base / "long_preview.mp4").exists() else ""),
                          short_preview=(f"/files/{last_video['id']}/out/short_preview.mp4"
                                         if (base / "short_preview.mp4").exists() else ""),
                          thumb_url=f"/files/{last_video['id']}/cards/thumbnail.jpg")

    return {
        "date": arabic_date(date.today()),
        "today": {"videos": videos_today, "posts": len(today_log), "published": published_today,
                  "pending": len(pending), "approved_ready": len(approved_unpublished),
                  "groups": len(groups)},
        "platforms": platforms,
        "waiting": [{"id": p["id"], "title": p["title"], "long": p["long"], "short": p["short"],
                     "review": p["review"]} for p in pending[:6]],
        "activity": log[:5],
        "series": series(projects_dir, 7),
        "last_video": last_video,
        "tokens": tokens,
    }
