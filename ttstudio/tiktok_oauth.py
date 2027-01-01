"""ربط تيك توك الرسمي: authorize → callback → token، وتجديد تلقائي.

التوكن بيعيش ٢٤ ساعة والـ refresh بيعيش سنة. بنحفظ الاتنين في config.json
(مشفّرين) وبنعمل نسخة في الأرشيف كمان، عشان تعيش بعد أي نشر — ريندر
بيمسح القرص مع كل ديبلوي.
"""
from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from urllib.parse import urlencode

import requests

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
SCOPES = os.environ.get("TT_TIKTOK_SCOPES", "user.info.basic,video.upload")
ARCHIVE_KEY = "auth/tiktok.json"
TIMEOUT = 30
# نجدّد قبل الانتهاء بـ ١٠ دقايق
SAFETY = 600


def _tk(cfg: dict) -> dict:
    return ((cfg.get("publish") or {}).get("tiktok") or {})


def creds(cfg: dict) -> tuple[str, str]:
    tk = _tk(cfg)
    return (tk.get("client_key") or "").strip(), (tk.get("client_secret") or "").strip()


def redirect_uri(host: str) -> str:
    return f"https://{host}/tiktok/callback"


def authorize_url(cfg: dict, host: str) -> str:
    key, _ = creds(cfg)
    if not key:
        return ""
    q = {
        "client_key": key,
        "scope": SCOPES,
        "response_type": "code",
        "redirect_uri": redirect_uri(host),
        "state": str(int(time.time())),
    }
    return AUTH_URL + "?" + urlencode(q)


def _archive_put(cfg: dict, payload: dict) -> None:
    """نسخة في الأرشيف عشان التوكن يعيش بعد النشر."""
    try:
        from . import vault as vaultmod
        b = vaultmod.backend()
        if b is None:
            return
        tmp = Path(tempfile.gettempdir()) / "tt_tiktok_auth.json"
        tmp.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
        b.put(ARCHIVE_KEY, tmp)
    except Exception:  # noqa: BLE001
        pass


def _archive_get(cfg: dict) -> dict:
    try:
        from . import vault as vaultmod
        b = vaultmod.backend()
        if b is None:
            return {}
        tmp = Path(tempfile.gettempdir()) / "tt_tiktok_auth_pull.json"
        if not b.get(ARCHIVE_KEY, tmp):
            return {}
        return json.loads(tmp.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return {}


def _save(cfg: dict, j: dict) -> None:
    from . import config as cfgmod
    tk = cfg.setdefault("publish", {}).setdefault("tiktok", {})
    access = j.get("access_token") or ""
    refresh = j.get("refresh_token") or tk.get("refresh_token") or ""
    expires_in = int(j.get("expires_in") or 0)
    if access:
        tk["access_token"] = access
    if refresh:
        tk["refresh_token"] = refresh
    if expires_in:
        tk["expires_at"] = int(time.time()) + expires_in
    if j.get("open_id"):
        tk["open_id"] = j["open_id"]
    # ختم زمني: بيمنع رجوع توكن أقدم من الأرشيف بعد أي نشر
    tk["token_saved_at"] = int(time.time())
    cfgmod.save_config(cfg)
    _archive_put(cfg, {"client_key": tk.get("client_key", ""),
                       "client_secret": tk.get("client_secret", ""),
                       "access_token": tk.get("access_token", ""),
                       "refresh_token": tk.get("refresh_token", ""),
                       "expires_at": tk.get("expires_at", 0),
                       "open_id": tk.get("open_id", ""),
                       "saved_ts": tk["token_saved_at"],
                       "at": time.strftime("%Y-%m-%d %H:%M")})


def clear(cfg: dict) -> None:
    """يمسح توكن تيك توك من الإعدادات ومن الأرشيف (بعد revoke)."""
    from . import config as cfgmod
    tk = cfg.setdefault("publish", {}).setdefault("tiktok", {})
    tk["access_token"] = ""
    tk["refresh_token"] = ""
    tk["expires_at"] = 0
    tk["token_saved_at"] = int(time.time())
    cfgmod.save_config(cfg)
    _archive_put(cfg, {"client_key": tk.get("client_key", ""),
                       "client_secret": tk.get("client_secret", ""),
                       "access_token": "",
                       "refresh_token": "",
                       "expires_at": 0,
                       "open_id": "",
                       "saved_ts": tk["token_saved_at"],
                       "at": time.strftime("%Y-%m-%d %H:%M")})


def exchange(cfg: dict, code: str, host: str) -> dict:
    key, secret = creds(cfg)
    if not (key and secret):
        return {"ok": False, "error": "مفيش client_key/client_secret لتيك توك"}
    data = {"client_key": key, "client_secret": secret, "code": code,
            "grant_type": "authorization_code", "redirect_uri": redirect_uri(host)}
    try:
        r = requests.post(TOKEN_URL, data=data, timeout=TIMEOUT)
    except requests.RequestException as exc:
        return {"ok": False, "error": f"مش قادر أوصل تيك توك: {exc}"}
    try:
        j = r.json()
    except ValueError:
        return {"ok": False, "error": f"رد غير متوقع: {r.text[:200]}"}
    if r.status_code >= 400 or not j.get("access_token"):
        return {"ok": False, "error": j.get("error_description") or j.get("error") or r.text[:200]}
    _save(cfg, j)
    return {"ok": True, "error": None}


def refresh(cfg: dict) -> dict:
    tk = _tk(cfg)
    key, secret = creds(cfg)
    rt = (tk.get("refresh_token") or "").strip()
    if not (key and secret and rt):
        return {"ok": False, "error": "مفيش refresh token — محتاج ربط الحساب تاني"}
    data = {"client_key": key, "client_secret": secret,
            "grant_type": "refresh_token", "refresh_token": rt}
    try:
        r = requests.post(TOKEN_URL, data=data, timeout=TIMEOUT)
    except requests.RequestException as exc:
        return {"ok": False, "error": f"مش قادر أوصل تيك توك: {exc}"}
    try:
        j = r.json()
    except ValueError:
        return {"ok": False, "error": f"رد غير متوقع: {r.text[:200]}"}
    if r.status_code >= 400 or not j.get("access_token"):
        return {"ok": False, "error": j.get("error_description") or j.get("error") or r.text[:200]}
    _save(cfg, j)
    return {"ok": True, "error": None}


def ensure_token(cfg: dict) -> tuple[str, str]:
    """يرجّع (token, error). بيجدّد لوحده لو قرب ينتهي."""
    tk = _tk(cfg)
    token = (tk.get("access_token") or "").strip()
    exp = int(tk.get("expires_at") or 0)
    if token and (not exp or exp - time.time() > SAFETY):
        return token, ""
    res = refresh(cfg)
    if res.get("ok"):
        return (_tk(cfg).get("access_token") or "").strip(), ""
    if token:
        return token, res.get("error", "")
    return "", res.get("error", "مفيش توكن تيك توك")


def restore(cfg: dict) -> bool:
    """بعد أي ديبلوي: نرجّع التوكن من الأرشيف لو الملف ضاع."""
    tk = _tk(cfg)
    if (tk.get("refresh_token") or "").strip():
        return False
    j = _archive_get(cfg)
    if not j.get("refresh_token"):
        return False
    # ممنوع نرجّع توكن أقدم من اللي في الإعدادات (ده كان بيحوّل الربط الجديد لتوكن ملغي)
    if int(j.get("saved_ts") or 0) <= int(tk.get("token_saved_at") or 0):
        return False
    from . import config as cfgmod
    if not (tk.get("client_key") or "").strip() and j.get("client_key"):
        tk["client_key"] = j["client_key"]
    if not (tk.get("client_secret") or "").strip() and j.get("client_secret"):
        tk["client_secret"] = j["client_secret"]
    tk["access_token"] = j.get("access_token", "")
    tk["refresh_token"] = j.get("refresh_token", "")
    tk["expires_at"] = int(j.get("expires_at") or 0)
    tk["open_id"] = j.get("open_id", "")
    tk["token_saved_at"] = int(j.get("saved_ts") or 0)
    cfgmod.save_config(cfg)
    return True
