"""بوابة دخول للسيرفر العام.

لو المتغير TT_ACCESS_KEY متظبط، كل حاجة على السيرفر بقت مقفولة بمفتاح واحد:
الصفحة، الـ API، والملفات. مفيش أي حساب، مفيش مستخدمين — مفتاح واحد طويل
بيتحفظ كـ hash مش بيتخزن خام، والكوكي موقّع بـ HMAC ومحدود بمدة.

ده اللي بيمنع أي غريب يدخل لو التطبيق اتحط على استضافة عامة (زي Spaces أو Render).
"""
from __future__ import annotations

import hashlib
import hmac
import html
import os
import time

COOKIE = "tt_gate"
COOKIE_DAYS = 30
WHITELIST_PREFIX = ("/__gate", "/tiktokXESCdheMvIvGCSMxDTBfNPtBGMudGGUK.txt", "/oauth/youtube/callback", "/tiktok/callback", "/tiktok/start", "/terms", "/privacy", "/favicon.ico", "/icons/", "/manifest.webmanifest", "/sw.js", "/offline.html")

_tries: dict[str, list[float]] = {}


def access_key() -> str:
    return os.environ.get("TT_ACCESS_KEY", "").strip()


def enabled() -> bool:
    return bool(access_key())


def _sig(key: str, exp: str) -> str:
    return hmac.new(key.encode(), exp.encode(), hashlib.sha256).hexdigest()[:40]


def make_cookie(key: str, days: int = COOKIE_DAYS) -> str:
    exp = str(int(time.time() + days * 86400))
    return exp + "." + _sig(key, exp)


def cookie_ok(value: str | None, key: str) -> bool:
    if not value or "." not in value:
        return False
    exp, sig = value.split(".", 1)
    try:
        if int(exp) < time.time():
            return False
    except ValueError:
        return False
    return hmac.compare_digest(sig, _sig(key, exp))


def whitelisted(path: str) -> bool:
    return any(path == w or path.startswith(w) for w in WHITELIST_PREFIX)


def rate_limited(ip: str, limit: int = 12, window: int = 60) -> bool:
    now = time.time()
    hits = [t for t in _tries.get(ip, []) if now - t < window]
    hits.append(now)
    _tries[ip] = hits
    return len(hits) > limit


def key_matches(given: str, key: str) -> bool:
    return bool(given) and hmac.compare_digest(given.strip(), key)


PAGE = """<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Techno Tech Studio — تكنو تك ستوديو</title>
<link rel="icon" href="/icons/favicon-32.png" sizes="32x32">
<link rel="icon" href="/icons/favicon-16.png" sizes="16x16">
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="application-name" content="Techno Tech Studio">
<meta property="og:image" content="https://technotech-wu4m.onrender.com/icons/icon-1024.png">
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{background:#0B1220;color:#E8EEF9;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
       min-height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:22px}
  .card{width:100%;max-width:360px;background:#141D2E;border:1px solid #243149;border-radius:18px;padding:22px}
  .brand{display:flex;flex-direction:column;align-items:center;gap:8px;margin-bottom:14px}
  .brand img{width:76px;height:76px;border-radius:20px;display:block}
  .brand b{font-size:16px;text-align:center}
  .brand span{font-size:11px;color:#7F8FA9;letter-spacing:.6px}
  h1{font-size:14px;text-align:center;margin-bottom:6px;color:#CBD8EC}
  p{font-size:12.5px;color:#93A2BC;line-height:1.9;text-align:center;margin-bottom:16px}
  input{width:100%;background:#1B263B;border:1px solid #243149;border-radius:12px;padding:13px;
        color:#E8EEF9;font-size:15px;font-family:inherit;direction:ltr;text-align:left;margin-bottom:10px}
  button{width:100%;height:46px;border:0;border-radius:14px;font-family:inherit;font-size:15px;font-weight:700;
         color:#04121F;background:linear-gradient(135deg,#38BDF8,#8B5CF6)}
  .err{color:#EF4444;font-size:12px;text-align:center;margin-bottom:10px;min-height:16px}
  .about{max-width:360px;margin-top:16px;font-size:11.5px;color:#7F8FA9;line-height:1.85;text-align:center}
  .links{display:flex;justify-content:center;gap:14px;margin-top:12px;font-size:11.5px;flex-wrap:wrap}
  .links a{color:#7DD3FC;text-decoration:none}
</style></head><body>
<form class="card" method="post" action="/__gate">
  <div class="brand">
    <img src="/icons/icon-1024.png" alt="Techno Tech Studio">
    <b>تكنو تك ستوديو</b>
    <span>Techno Tech Studio</span>
  </div>
  <h1>أداة نشر القناة على تيك توك ويوتيوب</h1>
  <p>السيرفر ده محمي. اكتب مفتاح الدخول اللي ظبطته.</p>
  <div class="err">{error}</div>
  <input name="key" type="password" autocomplete="current-password" placeholder="مفتاح الدخول" autofocus>
  <button type="submit">دخول</button>
</form>
<div class="about">Internal publishing tool for the Techno Tech channel.<br>
Techno Tech Studio turns one tech story into a vertical video and uploads it to the channel's own TikTok account with TikTok Login Kit and the Content Posting API.</div>
<div class="links">
  <a href="/">الرئيسية</a>
  <a href="/privacy">سياسة الخصوصية</a>
  <a href="/terms">شروط الخدمة</a>
</div>
</body></html>"""


def page(error: str = "") -> str:
    return PAGE.replace("{error}", html.escape(error))
