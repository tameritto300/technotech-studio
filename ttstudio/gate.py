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
<title>تكنو تك — دخول</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{background:#0B1220;color:#E8EEF9;font-family:system-ui,-apple-system,"Segoe UI",sans-serif;
       min-height:100vh;display:grid;place-items:center;padding:22px}
  .card{width:100%;max-width:330px;background:#141D2E;border:1px solid #243149;border-radius:18px;padding:22px}
  .logo{width:56px;height:56px;border-radius:16px;display:grid;place-items:center;font-weight:800;
        font-size:20px;color:#04121F;background:linear-gradient(135deg,#38BDF8,#8B5CF6);margin:0 auto 14px}
  h1{font-size:16px;text-align:center;margin-bottom:6px}
  p{font-size:12.5px;color:#93A2BC;line-height:1.9;text-align:center;margin-bottom:16px}
  input{width:100%;background:#1B263B;border:1px solid #243149;border-radius:12px;padding:13px;
        color:#E8EEF9;font-size:15px;font-family:inherit;direction:ltr;text-align:left;margin-bottom:10px}
  button{width:100%;height:46px;border:0;border-radius:14px;font-family:inherit;font-size:15px;font-weight:700;
         color:#04121F;background:linear-gradient(135deg,#38BDF8,#8B5CF6)}
  .err{color:#EF4444;font-size:12px;text-align:center;margin-bottom:10px;min-height:16px}
</style></head><body>
<form class="card" method="post" action="/__gate">
  <div class="logo">TT</div>
  <h1>تكنو تك ستوديو</h1>
  <p>السيرفر ده محمي. اكتب مفتاح الدخول اللي ظبطته.</p>
  <div class="err">{error}</div>
  <input name="key" type="password" autocomplete="current-password" placeholder="مفتاح الدخول" autofocus>
  <button type="submit">دخول</button>
</form>
</body></html>"""


def page(error: str = "") -> str:
    return PAGE.replace("{error}", html.escape(error))
