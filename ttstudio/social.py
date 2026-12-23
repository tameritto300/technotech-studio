"""بوستات الصفحة والجروبات: تجهيز النص + النشر لو الحساب مسجل."""
from __future__ import annotations

import random
import re

import requests

from . import publish, store


def _group_id(url: str) -> str | None:
    m = re.search(r"/groups/([^/?#]+)", url or "")
    return m.group(1) if m else None


def trend_post(trend: dict, cfg: dict) -> str:
    """بوست صفحة/جروب عن ترند: عنوان الترند + سؤال تفاعلي + هاشتاجات."""
    title = trend.get("title", "").strip()
    source = trend.get("source", "")
    link = trend.get("link", "")
    tags = "#تكنو_تك #تقنية #تكنولوجيا #أخبار_التقنية #موبايلات"
    parts = [f"🔹 {title}"]
    if source:
        parts.append(f"المصدر: {source}")
    parts.append("رأيك إيه في الخبر ده؟ اكتبه في كومنت 👇")
    if link:
        parts.append(link)
    parts.append(tags)
    return "\n\n".join(parts)


def niche_post(cfg: dict, angle: str | None = None) -> str:
    """بوست في مجال القناة (نصيحة/مقارنة/سؤال) — مش مرتبط بترند اليوم."""
    angles = [
        ("نصيحة سريعة", "قبل ما تشتري موبايل جديد، بص على عمر البطارية وسرعة الشاحن مش الكاميرا بس."),
        ("سؤال للجمهور", "إيه أكتر حاجة بتضايقك في تحديثات أندرويد الجديدة؟"),
        ("مقارنة", "بطارية أكبر ولا شاحن أسرع؟ اختار واحد وقولي ليه."),
        ("تحذير", "متحملش تطبيقات من برّه المتجر — دي أكتر طريقة بيضيع بيها حسابك."),
    ]
    title, body = random.choice(angles) if not angle else (angle, angle)
    return f"🔸 {title}\n\n{body}\n\n#تكنو_تك #تقنية #موبايلات #نصايح_تقنية"


def post_to_page(message: str, cfg: dict) -> dict:
    f = cfg["publish"]["facebook"]
    if not (f.get("page_id") and f.get("page_access_token")):
        return {"ok": False, "error": "توكن صفحة فيسبوك غير مسجل — البوست اتجهز ومستني التسجيل"}
    try:
        r = requests.post(f"https://graph.facebook.com/v21.0/{f['page_id']}/feed",
                          data={"message": message, "access_token": f["page_access_token"]},
                          timeout=60)
        r.raise_for_status()
        pid = r.json().get("id", "")
        return {"ok": True, "url": f"https://www.facebook.com/{pid}" if pid else None, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def post_to_group(group: dict, message: str, cfg: dict) -> dict:
    """النشر في جروب محتاج توكن مستخدم بصلاحية groups_access_member_info + موافقة الأدمن.
    في وضع التجهيز بيرجّع النص جاهز والحالة «مستني النشر»."""
    gid = _group_id(group.get("url", ""))
    token = cfg["publish"]["facebook"].get("user_access_token") or ""
    if not (gid and token):
        return {"ok": False, "prepared": True,
                "error": "النشر في الجروبات محتاج تسجيل حساب فيسبوك بصلاحية النشر في الجروبات — النص جاهز"}
    try:
        r = requests.post(f"https://graph.facebook.com/v21.0/{gid}/feed",
                          data={"message": message, "access_token": token}, timeout=60)
        r.raise_for_status()
        pid = r.json().get("id", "")
        return {"ok": True, "url": f"https://www.facebook.com/{pid}" if pid else None, "error": None}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def publish_to_groups(message: str, group_ids: list[str] | None, cfg: dict) -> list[dict]:
    results = []
    for g in store.groups():
        if group_ids and g.get("id") not in group_ids:
            continue
        res = post_to_group(g, message, cfg)
        status = "منشور" if res.get("ok") else ("جاهز للنشر" if res.get("prepared") else "مرفوض")
        store.update_group(g["id"], status=status)
        store.add_log("جروب", g["name"], "فيسبوك", status, res.get("url") or "", "")
        results.append({"group": g["name"], **res, "status": status})
    if results:
        ok = sum(1 for r in results if r["ok"])
        store.notify(f"بوست الجروبات: {ok} منشور من {len(results)}", "info")
    return results


def publish_to_page(message: str, cfg: dict, kind: str = "ترند") -> dict:
    res = post_to_page(message, cfg)
    status = "منشور" if res.get("ok") else "جاهز للنشر"
    store.add_log("صفحة", message.splitlines()[0][:80], "فيسبوك", status, res.get("url") or "", "")
    store.notify(f"بوست صفحة ({kind}): {status}", "info" if res.get("ok") else "warn")
    return {"status": status, **res}


def publish_video_everywhere(project_dir, platforms: list[str], cfg: dict) -> dict:
    res = publish.publish_all(project_dir, platforms, cfg)
    for k, v in res.items():
        store.add_log("فيديو", k, k.split("_")[0], "منشور" if v.get("ok") else "فشل",
                      v.get("url") or "", project_dir.name)
    return res
