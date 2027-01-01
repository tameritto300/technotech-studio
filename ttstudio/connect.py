"""فحص اتصال حسابات النشر: يوتيوب، تيك توك، صفحة فيسبوك.

كل فحص بيكلم المنصة نفسها بتوكن حقيقي ويرجّع اسم الحساب اللي اترجع من
المنصة — مش مجرد «الإعدادات موجودة». الفحص للقراءة بس: مفيش أي نشر هنا.
"""
from __future__ import annotations

import requests

TIMEOUT = 20
GRAPH = "https://graph.facebook.com/v21.0"
YT_TOKEN = "https://oauth2.googleapis.com/token"
YT_API = "https://www.googleapis.com/youtube/v3"
TIKTOK = "https://open.tiktokapis.com/v2"


def _res(**kw) -> dict:
    base = {"connected": False, "account": "", "can_read": False,
            "can_upload": False, "can_post": False, "error": ""}
    base.update(kw)
    return base


def check_facebook(cfg: dict) -> dict:
    fb = (cfg.get("publish") or {}).get("facebook") or {}
    token = (fb.get("page_access_token") or "").strip()
    if not token:
        return _res(error="مفيش توكن صفحة (TT_FB_TOKEN)")
    try:
        r = requests.get(f"{GRAPH}/me", params={"fields": "id,name", "access_token": token},
                         timeout=TIMEOUT)
        if r.status_code >= 400:
            return _res(error=f"فيسبوك رفض التوكن: {r.json().get('error', {}).get('message', r.status_code)}")
        me = r.json()
        page_id = (fb.get("page_id") or "").strip()
        name = me.get("name", "")
        can_post = False
        pages = []
        # توكن نظام (system user): الصفحات بتيجي من /me/accounts مش من /me
        try:
            acc = requests.get(f"{GRAPH}/me/accounts", timeout=TIMEOUT,
                               params={"fields": "id,name,fan_count", "access_token": token})
            if acc.status_code < 400:
                pages = (acc.json().get("data") or [])
        except requests.RequestException:
            pages = []
        if pages:
            page = pages[0]
            for cand in pages:
                if "تكنو" in (cand.get("name") or "") or "techno" in (cand.get("name") or "").lower():
                    page = cand
                    break
            page_id = page_id or str(page.get("id", ""))
            name = page.get("name", name)
            can_post = bool(page_id)
        elif not page_id:
            page_id = me.get("id", "")
            can_post = bool(page_id)
        return _res(connected=True, account=name, page_id=page_id,
                    pages=[{"id": p.get("id"), "name": p.get("name")} for p in pages][:5],
                    can_read=True, can_post=can_post, can_upload=can_post)
    except requests.RequestException as exc:
        return _res(error=f"مش قادر أوصل فيسبوك: {exc}")


def check_youtube(cfg: dict) -> dict:
    yt = (cfg.get("publish") or {}).get("youtube") or {}
    cid = (yt.get("client_id") or "").strip()
    secret = (yt.get("client_secret") or "").strip()
    refresh = (yt.get("refresh_token") or "").strip()
    missing = [n for n, v in (("client_id", cid), ("client_secret", secret),
                              ("refresh_token", refresh)) if not v]
    if missing:
        return _res(error="ناقص: " + ", ".join(missing))
    try:
        t = requests.post(YT_TOKEN, timeout=TIMEOUT, data={
            "client_id": cid, "client_secret": secret,
            "refresh_token": refresh, "grant_type": "refresh_token"})
        if t.status_code >= 400:
            return _res(error=f"جوجل رفض الـ refresh token: {t.json().get('error', t.status_code)}")
        access = t.json().get("access_token", "")
        ch = requests.get(f"{YT_API}/channels", timeout=TIMEOUT,
                          params={"part": "snippet,statistics", "mine": "true"},
                          headers={"Authorization": f"Bearer {access}"})
        if ch.status_code >= 400:
            return _res(error=f"YouTube رفض القراءة: {ch.status_code}")
        items = (ch.json().get("items") or [])
        if not items:
            return _res(error="التوكن شغال بس مفيش قناة على الحساب ده")
        it = items[0]
        stats = it.get("statistics") or {}
        return _res(connected=True, account=it["snippet"]["title"],
                    channel_id=it.get("id", ""),
                    subscribers=stats.get("subscriberCount"),
                    videos=stats.get("videoCount"),
                    can_read=True, can_upload=True)
    except requests.RequestException as exc:
        return _res(error=f"مش قادر أوصل يوتيوب: {exc}")


def check_tiktok(cfg: dict) -> dict:
    from . import tiktok_oauth
    tk = (cfg.get("publish") or {}).get("tiktok") or {}
    token, terr = tiktok_oauth.ensure_token(cfg)
    if not token:
        return _res(error="مفيش ربط لتيك توك — " + (terr or "اربط الحساب من زر «ربط تيك توك»"))
    try:
        r = requests.get(f"{TIKTOK}/user/info/", timeout=TIMEOUT,
                         params={"fields": "open_id,display_name,username,follower_count"},
                         headers={"Authorization": f"Bearer {token}"})
        if r.status_code < 400:
            data = r.json().get("data") or {}
            user = data.get("user") or {}
            name = user.get("display_name") or user.get("username") or ""
            if name:
                return _res(connected=True, account=name, followers=user.get("follower_count"),
                            can_read=True)
        # user.info.basic مش مضمون إنه ممنوح؛ نتحقق بصلاحية النشر (video.upload) كدليل على الربط
        c = requests.post(f"{TIKTOK}/post/publish/creator_info/query/", timeout=TIMEOUT,
                          headers={"Authorization": f"Bearer {token}",
                                   "Content-Type": "application/json"}, json={})
        if c.status_code < 400:
            cd = c.json().get("data") or {}
            name = (cd.get("creator_username") or cd.get("creator_nickname")
                    or tk.get("open_id") or "تيك توك")
            return _res(connected=True, account=name, can_upload=True)
        if r.status_code >= 400:
            return _res(error=f"تيك توك رفض التوكن: {r.status_code} | user/info: {r.text[:400]} | creator_info: {c.status_code} {c.text[:400]}")
        return _res(error=f"تيك توك رفض صلاحية النشر: {c.status_code} | {c.text[:400]}")
    except requests.RequestException as exc:
        return _res(error=f"مش قادر أوصل تيك توك: {exc}")


def check_all(cfg: dict) -> dict:
    out = {"youtube": check_youtube(cfg), "tiktok": check_tiktok(cfg),
           "facebook": check_facebook(cfg)}
    out["gate"] = "النشر لسه بيعدي على المراجعة والموافقة — الفحص ده للقراءة بس"
    return out
