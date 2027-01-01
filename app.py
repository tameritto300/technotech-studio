"""تكنو تك ستوديو — سيرفر التطبيق (ويب آب للموبايل).

تشغيل:  python3 app.py            →  http://0.0.0.0:8756
"""
from __future__ import annotations

import json

import requests
import mimetypes
import os
import re
import threading
import time
import traceback
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from datetime import date, timedelta

from ttstudio import backups, logs, secure
from ttstudio import captions as captions_mod
from ttstudio import cards as cards_mod
from ttstudio import config as cfgmod
from ttstudio import dash, gate
from ttstudio import pipeline, publish, review as review_mod, rules as rules_mod, scheduler, social, store, trends, vault
from ttstudio import script as script_mod
from ttstudio import agentqueue
from ttstudio import connect as connect_mod

ROOT = Path(__file__).resolve().parent
UI = ROOT / "ui"
PROJECTS = ROOT / "projects"
PROJECTS.mkdir(exist_ok=True)

APP_VERSION = "1.3.0"
STARTED = time.time()

JOBS: dict[str, threading.Thread] = {}
LOCK = threading.Lock()
PLAYPROBE: dict = {}


def new_project_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4]


def queue_agent_request(pid: str, spec: dict, cfg: dict) -> dict:
    """وضع «انستنكت»: مفيش أي نداء للموديل — الطلب بيتسجل والواجهة تقول مستني انستنكت."""
    pd = PROJECTS / pid
    pd.mkdir(parents=True, exist_ok=True)
    (pd / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), "utf-8")
    cards = []
    cdir = pd / "cards"
    if cdir.is_dir():
        cards = sorted(f"/files/{pid}/cards/{f.name}" for f in cdir.iterdir())
    req = agentqueue.add(pid, spec, platform=spec.get("platform", "all"),
                         fmt=spec.get("format", "long+short"), cards=cards,
                         angle=spec.get("angle", ""))
    (pd / "status.json").write_text(json.dumps(
        {"stage": "waiting_agent", "percent": 5, "message": "مستني انستنكت يكتب السكربت",
         "request": req["id"]}, ensure_ascii=False), "utf-8")
    store.set_review(pid, "مستني انستنكت")
    store.notify(f"طلب سكربت مستني انستنكت: {spec.get('title') or spec.get('topic')}", "info")
    return req


def run_project(pid: str, spec: dict) -> None:
    pd = PROJECTS / pid
    try:
        cfg = cfgmod.load_config()
        if script_mod.mode(cfg) == "instinct":
            queue_agent_request(pid, spec, cfg)
            return
        pipeline.prepare(pd, spec, cfg)
        pipeline.render_all(pd, cfgmod.load_config())
        try:
            if vault.enabled():
                vault.push(PROJECTS, pid)
        except Exception as exc:  # noqa: BLE001
            logs.log_error("archive push بعد الرندر", exc, note=pid)
        store.set_review(pid, "بانتظار المراجعة")
        store.notify(f"فيديو جاهز للمراجعة: {spec.get('title') or spec.get('topic')}")
    except script_mod.LLMFailed as exc:
        (pd / "status.json").write_text(json.dumps(
            {"stage": "llm_failed", "percent": 0, "message": "Gemini ماردش — مفيش سكربت",
             "error": str(exc)}, ensure_ascii=False), "utf-8")
        store.set_review(pid, "فشل السكربت")
        store.notify("السكربت فشل (Gemini ماردش) — مفيش قالب بديل", "error")
    except Exception:  # noqa: BLE001
        err = traceback.format_exc()[-1500:]
        (pd / "status.json").write_text(json.dumps(
            {"stage": "error", "percent": 100, "message": "حصل خطأ أثناء الإنتاج", "error": err},
            ensure_ascii=False), "utf-8")
        store.notify("فشل إنتاج فيديو — افتح المشروع وشوف الخطأ", "error")
    finally:
        with LOCK:
            JOBS.pop(pid, None)


def restore_projects_from_archive() -> dict:
    """Render بيمسح القرص مع كل نشر — نرجّع المشاريع من الأرشيف لوحده."""
    restored = []
    try:
        ov = vault.overview(PROJECTS)
        for it in ov.get("items", []):
            pid = it.get("id")
            if not pid or it.get("local") or not it.get("archived"):
                continue
            try:
                res = vault.pull(PROJECTS, pid, True)
                if res.get("ok"):
                    restored.append(pid)
            except Exception as exc:  # noqa: BLE001
                logs.log_error(f"restore:{pid}", exc)
        if restored:
            store.notify(f"اترجعت {len(restored)} مشروع من الأرشيف")
    except Exception as exc:  # noqa: BLE001
        logs.log_error("restore", exc)
    return {"restored": restored}


def cfg_with_project_photo(cfg: dict, pd: Path) -> dict:
    """لو المشروع عنده صورة مختارة، الكروت تستخدمها هي مش الصورة العامة."""
    ph = pd / "photo"
    if (ph / "me.jpg").exists():
        c = json.loads(json.dumps(cfg))
        c["paths"] = dict(c.get("paths") or {}, photos=str(ph))
        return c
    return cfg


def regenerate_cards(pid: str) -> dict:
    pd = PROJECTS / pid
    prep_path = pd / "prep.json"
    if not prep_path.exists():
        return {"error": "المشروع لسه ما اتجهزش"}
    cfg = cfg_with_project_photo(cfgmod.load_config(), pd)
    prep = json.loads(prep_path.read_text("utf-8"))
    scr = prep["script"]
    long_size = tuple(cfg["render"]["long_size"])
    short_size = tuple(cfg["render"]["short_size"])
    kicker = f"{cfg['channel']['name']} • {cfg['channel'].get('tagline', '')}"
    cards_mod.opening_card(cfg, scr["title"], kicker, long_size).save(pd / "cards" / "opening_long.png")
    cards_mod.opening_card(cfg, scr["title"], kicker, short_size).save(pd / "cards" / "opening_short.png")
    cards_mod.thumbnail(cfg, scr["title"]).save(pd / "cards" / "thumbnail.jpg", quality=92)
    cards_mod.end_card(cfg, long_size).save(pd / "cards" / "end_long.png")
    cards_mod.end_card(cfg, short_size).save(pd / "cards" / "end_short.png")
    for i, seg in enumerate(prep["segments"]):
        if seg["kind"] == "scene" and seg.get("image"):
            cards_mod.scene_frame(seg["image"], long_size, cfg, headline=seg.get("headline"),
                                  seed=i).save(pd / "frames" / f"long_{i:02d}.png")
            cards_mod.scene_frame(seg["image"], short_size, cfg, headline=seg.get("headline"),
                                  seed=i).save(pd / "frames" / f"short_{i:02d}.png")
    return {"ok": True, "cards": {
        "opening": f"/files/{pid}/cards/opening_long.png",
        "opening_short": f"/files/{pid}/cards/opening_short.png",
        "thumbnail": f"/files/{pid}/cards/thumbnail.jpg",
        "end": f"/files/{pid}/cards/end_long.png"}}


def retry_stage(pid: str, step: str) -> None:
    pd = PROJECTS / pid
    spec = json.loads((pd / "spec.json").read_text("utf-8")) if (pd / "spec.json").exists() else {}
    try:
        if step in ("voice", "prepare"):
            if step == "voice":
                for f in (pd / "audio").glob("*.mp3"):
                    f.unlink()
            (pd / "status.json").write_text(json.dumps(
                {"stage": "prepare", "percent": 5, "message": "بيعيد التجهيز..."}, ensure_ascii=False), "utf-8")
            pipeline.prepare(pd, spec, cfgmod.load_config())
            pipeline.render_all(pd, cfgmod.load_config())
        elif step == "cards":
            (pd / "status.json").write_text(json.dumps(
                {"stage": "cards", "percent": 20, "message": "بيعيد الكروت..."}, ensure_ascii=False), "utf-8")
            regenerate_cards(pid)
        elif step == "render":
            (pd / "status.json").write_text(json.dumps(
                {"stage": "render", "percent": 30, "message": "بيعيد الرندر..."}, ensure_ascii=False), "utf-8")
            pipeline.render_all(pd, cfgmod.load_config())
        store.notify(f"إعادة المحاولة ({step}) خلصت: {pid}")
    except Exception:  # noqa: BLE001
        (pd / "status.json").write_text(json.dumps(
            {"stage": "error", "percent": 100, "message": "فشلت إعادة المحاولة",
             "error": traceback.format_exc()[-1200:]}, ensure_ascii=False), "utf-8")
        store.notify(f"فشلت إعادة المحاولة ({step})", "error")


def parse_multipart(body: bytes, boundary: bytes):
    fields, files = {}, []
    for part in body.split(b"--" + boundary):
        if b"Content-Disposition" not in part:
            continue
        head, _, data = part.partition(b"\r\n\r\n")
        head_s = head.decode("utf-8", "replace")
        name = re.search(r'name="([^"]*)"', head_s)
        fname = re.search(r'filename="([^"]*)"', head_s)
        data = data.rstrip(b"\r\n")
        if fname and fname.group(1):
            files.append((fname.group(1), data))
        elif name:
            fields[name.group(1)] = data.decode("utf-8", "replace")
    return fields, files


class Handler(BaseHTTPRequestHandler):
    server_version = "TechnoStudio/1.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    # ------------------------------------------------------------ helpers
    def _json(self, obj, code=200, headers: dict | None = None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    # ------------------------------------------------------------ قفل PIN
    def _session_token(self) -> str | None:
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "tt_sess":
                return v
        return None

    def _locked(self) -> bool:
        cfg = cfgmod.load_config()
        sec = cfg.get("security", {})
        if not sec.get("pin_enabled") or not sec.get("pin_hash"):
            return False
        return not secure.session_ok(self._session_token())

    OPEN_PREFIXES = ("/", "/index.html", "/manifest.webmanifest", "/sw.js", "/offline.html",
                     "/icons/", "/assets/", "/api/lock/status", "/api/unlock")

    # ---------------------------------------------------------- بوابة الدخول العامة
    def _client_ip(self) -> str:
        for h in ("cf-connecting-ip", "x-forwarded-for", "x-real-ip"):
            v = self.headers.get(h)
            if v:
                return v.split(",")[0].strip()
        return self.client_address[0]

    def _gate_cookie(self) -> str | None:
        raw = self.headers.get("Cookie") or ""
        for part in raw.split(";"):
            if "=" in part:
                k, v = part.split("=", 1)
                if k.strip() == gate.COOKIE:
                    return v.strip()
        return None

    def _gate_ok(self) -> bool:
        if not gate.enabled():
            return True
        key = gate.access_key()
        return gate.cookie_ok(self._gate_cookie(), key)

    def _blocked_by_gate(self) -> bool:
        if self._gate_ok():
            return False
        path = urlparse(self.path).path
        if gate.whitelisted(path):
            return False
        if path.startswith("/api/"):
            self._json({"error": "السيرفر محمي — ادخل بمفتاح الدخول الأول",
                        "gate": True,
                        "fix": "افتح /__gate في المتصفح واكتب مفتاح الدخول"}, 401)
            return True
        body = gate.page().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)
        return True

    def _handle_gate_post(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length).decode("utf-8", "replace") if length else ""
        from urllib.parse import parse_qs
        given = (parse_qs(raw).get("key") or [""])[0]
        ip = self._client_ip()
        if gate.rate_limited(ip):
            body = gate.page("محاولات كتير — استنى دقيقة وجرّب تاني").encode("utf-8")
            self.send_response(429)
        elif gate.key_matches(given, gate.access_key()):
            body = b"ok"
            self.send_response(303)
            self.send_header("Location", "/")
            secure = ("; Secure" if (self.headers.get("X-Forwarded-Proto") == "https"
                                     or self.headers.get("cf-connecting-ip")) else "")
            self.send_header("Set-Cookie",
                             f"{gate.COOKIE}={gate.make_cookie(gate.access_key())}; "
                             f"Path=/; Max-Age={gate.COOKIE_DAYS * 86400}; HttpOnly; SameSite=Lax{secure}")
        else:
            logs.log_error("gate: محاولة دخول بمفتاح غلط", None, note="ip=" + ip)
            body = gate.page("المفتاح غلط").encode("utf-8")
            self.send_response(403)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _blocked_when_locked(self) -> bool:
        path = urlparse(self.path).path
        if path == "/" or path.startswith(self.OPEN_PREFIXES[1:]):
            return False
        if not self._locked():
            return False
        self._json({"error": "التطبيق مقفول", "locked": True}, 401)
        return True

    def _file(self, path: Path, ctype: str | None = None, download: bool = False):
        if not path.exists() or path.is_dir():
            self.send_error(404)
            return
        size = path.stat().st_size
        ctype = ctype or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        rng = self.headers.get("Range")
        start, end, code = 0, size - 1, 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng.strip())
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                elif m.group(2):                      # bytes=-500 (آخر 500 بايت)
                    start = max(0, size - int(m.group(2)))
                if start >= size or start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                code = 206
        length = end - start + 1
        if self.command == "HEAD":
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            return
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        if code == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        if path.suffix.lower() in (".html", ".webmanifest") or path.name == "sw.js":
            self.send_header("Cache-Control", "no-cache, must-revalidate")
        else:
            self.send_header("Cache-Control", "public, max-age=3600")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{path.name}"')
        self.end_headers()
        with open(path, "rb") as fh:
            fh.seek(start)
            remaining = length
            while remaining > 0:
                chunk = fh.read(min(262144, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def do_HEAD(self):
        self.do_GET()

    # ------------------------------------------------------------ GET
    def _html(self, code: int, html_text: str) -> None:
        body = html_text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _tiktok_start(self) -> None:
        from ttstudio import tiktok_oauth
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        cfg = cfgmod.load_config()
        url = tiktok_oauth.authorize_url(cfg, host)
        if not url:
            return self._html(400, "<h3>مفيش client_key لتيك توك في الإعدادات</h3>")
        self.send_response(302)
        self.send_header("Location", url)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def _tiktok_callback(self, qs: dict) -> None:
        from ttstudio import tiktok_oauth
        code = (qs.get("code") or [""])[0]
        err = (qs.get("error") or [""])[0]
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        if err or not code:
            return self._html(400, f"<h3>الربط ماتمش: {err or 'مفيش كود'}</h3>")
        res = tiktok_oauth.exchange(cfgmod.load_config(), code, host)
        if res.get("ok"):
            return self._html(200, "<h3>تم ربط تيك توك ✓</h3><p>ارجع للتطبيق — التوكن بيتجدد لوحده.</p>")
        return self._html(400, f"<h3>تيك توك رفض الربط</h3><pre>{res.get('error','')}</pre>")

    def _tiktok_revoke(self) -> None:
        """TEMP: revoke the stored TikTok grant, then wipe the token from config and archive."""
        import requests as _rq
        from ttstudio import tiktok_oauth
        cfg = cfgmod.load_config()
        tk = ((cfg.get("publish") or {}).get("tiktok") or {})
        key = (tk.get("client_key") or "").strip()
        secret = (tk.get("client_secret") or "").strip()
        token = (tk.get("access_token") or "").strip()
        out = {"had_token": bool(token), "revoke": None}
        if key and secret and token:
            try:
                r = _rq.post("https://open.tiktokapis.com/v2/oauth/revoke/",
                             data={"client_key": key, "client_secret": secret, "token": token},
                             timeout=30)
                out["revoke"] = {"status": r.status_code, "body": r.text[:400]}
            except Exception as exc:  # noqa: BLE001
                out["revoke"] = {"error": str(exc)[:300]}
        tiktok_oauth.clear(cfg)
        out["cleared_config_and_archive"] = True
        return self._json(out)

    def _tiktok_debug(self) -> None:
        """TEMP: show the stored token state and TikTok's raw answer for it."""
        import requests as _rq
        cfg = cfgmod.load_config()
        tk = ((cfg.get("publish") or {}).get("tiktok") or {})
        token = (tk.get("access_token") or "").strip()
        out = {"has_token": bool(token),
               "token_tail": token[-6:] if token else "",
               "saved_at": tk.get("token_saved_at") or 0,
               "expires_at": tk.get("expires_at") or 0,
               "now": int(__import__("time").time()),
               "user_info": None}
        if token:
            try:
                r = _rq.get("https://open.tiktokapis.com/v2/user/info/",
                            params={"fields": "open_id,display_name,username"},
                            headers={"Authorization": "Bearer " + token}, timeout=30)
                out["user_info"] = {"status": r.status_code, "body": r.text[:600]}
            except Exception as exc:  # noqa: BLE001
                out["user_info"] = {"error": str(exc)[:300]}
        return self._json(out)

    def _youtube_callback(self, qs: dict) -> None:
        """يرجّع كود جوجل بـ refresh token ويحفظه في الإعدادات."""
        import urllib.parse as _up
        code = (qs.get("code") or [""])[0]
        err = (qs.get("error") or [""])[0]
        cfg = cfgmod.load_config()
        yt = cfg.setdefault("publish", {}).setdefault("youtube", {})
        if err or not code:
            body = f"<h3>الربط ماتمش: {err or 'مفيش كود'}</h3>".encode()
            self.send_response(400)
        else:
            host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
            redirect = f"https://{host}/oauth/youtube/callback"
            data = {"code": code, "client_id": yt.get("client_id", ""),
                    "client_secret": yt.get("client_secret", ""),
                    "redirect_uri": redirect, "grant_type": "authorization_code"}
            try:
                r = requests.post("https://oauth2.googleapis.com/token", data=data, timeout=30)
                j = r.json()
            except Exception as exc:  # noqa: BLE001
                j = {"error": str(exc)}
            if j.get("refresh_token"):
                yt["refresh_token"] = j["refresh_token"]
                cfgmod.save_config(cfg)
                body = "<h3>تم ربط يوتيوب ✓</h3><p>ارجع للتطبيق.</p>".encode()
                self.send_response(200)
            else:
                body = f"<h3>جوجل مردّش refresh token</h3><pre>{json.dumps(j, ensure_ascii=False)[:400]}</pre>".encode()
                self.send_response(400)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        try:
            if self._blocked_by_gate():
                return
            if self._blocked_when_locked():
                return
            return self._route_get()
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:  # noqa: BLE001
            logs.log_error(f"GET {self.path}", exc)
            try:
                self._json({"error": "حصل خطأ في السيرفر", "detail": str(exc)[:300],
                            "fix": "جرّب تاني، ولو اتكرر افتح سجل الأخطاء من الإعدادات"}, 500)
            except Exception:  # noqa: BLE001
                pass

    def _route_get(self):
        u = urlparse(self.path)
        p = u.path
        if p in ("/", "/index.html"):
            return self._file(UI / "index.html", "text/html; charset=utf-8")
        if p == "/offline.html":
            return self._file(UI / "offline.html", "text/html; charset=utf-8")
        if p == "/manifest.webmanifest":
            return self._file(UI / "manifest.webmanifest", "application/manifest+json")
        if p == "/sw.js":
            return self._file(UI / "sw.js", "text/javascript")
        if p.startswith("/icons/"):
            return self._file(UI / p.lstrip("/"))
        if p == "/api/state":
            cfg = cfgmod.load_config()
            return self._json({
                "channel": cfg["channel"], "voice": cfg["voice"]["name"],
                "llm": bool(cfg["llm"].get("api_key")),
                "youtube": publish.youtube_ready(cfg),
                "facebook": publish.facebook_ready(cfg),
                "tiktok": publish.tiktok_ready(cfg),
                "stats": store.stats_today(PROJECTS),
                "notes": store.notes(8),
            })
        if p == "/api/connect/check":
            cfg = cfgmod.load_config()
            return self._json(connect_mod.check_all(cfg))
        if p == "/oauth/youtube/callback":
            return self._youtube_callback(parse_qs(u.query))
        if p == "/tiktok/start":
            return self._tiktok_start()
        if p == "/tiktok/callback":
            return self._tiktok_callback(parse_qs(u.query))
        if p == "/tiktok/revoke":
            return self._tiktok_revoke()
        if p == "/tiktok/debug":
            return self._tiktok_debug()
        if p == "/api/youtube/token":
            cfg = cfgmod.load_config()
            yt = (cfg.get("publish") or {}).get("youtube") or {}
            rt = str(yt.get("refresh_token") or "")
            # الأمان: التوكن الخام ممنوع يطلع للمتصفح — بس وجوده وآخره ٤ حروف
            return self._json({"has_refresh_token": bool(rt),
                               "refresh_token": ("…" + rt[-4:]) if rt else "",
                               "client_id": yt.get("client_id", "")})
        if p == "/api/writer":
            cfg = cfgmod.load_config()
            return self._json({"mode": script_mod.mode(cfg),
                               "gemini_ready": bool((cfg.get("llm") or {}).get("api_key")),
                               "model": (cfg.get("llm") or {}).get("model", "")})
        if p == "/api/agent/requests":
            cfg = cfgmod.load_config()
            return self._json({"mode": script_mod.mode(cfg),
                               "count": len(agentqueue.pending()),
                               "requests": agentqueue.pending()})
        if p == "/api/trends":
            qs = parse_qs(u.query)
            region = (qs.get("region") or ["all"])[0]
            if region == "all":
                return self._json(trends.all_regions())
            return self._json({region: trends.fetch_trends(region)})
        if p == "/api/status":
            pid = (parse_qs(u.query).get("id") or [""])[0]
            pd = PROJECTS / pid
            st = {"stage": "unknown", "percent": 0, "message": ""}
            if (pd / "status.json").exists():
                st = json.loads((pd / "status.json").read_text("utf-8"))
            if (pd / "manifest.json").exists():
                st["manifest"] = json.loads((pd / "manifest.json").read_text("utf-8"))
                st["review"] = store.review_of(pid)
            if (pd / "publish_result.json").exists():
                st["publish"] = json.loads((pd / "publish_result.json").read_text("utf-8"))
            return self._json(st)
        if p == "/api/projects":
            items = []
            for d in sorted(PROJECTS.iterdir(), reverse=True):
                if not d.is_dir():
                    continue
                st, man = {}, {}
                if (d / "status.json").exists():
                    st = json.loads((d / "status.json").read_text("utf-8"))
                if (d / "manifest.json").exists():
                    man = json.loads((d / "manifest.json").read_text("utf-8"))
                items.append({"id": d.name, "title": man.get("title") or st.get("message", ""),
                              "stage": st.get("stage"), "percent": st.get("percent", 0),
                              "long": (man.get("long") or {}).get("duration"),
                              "short": (man.get("short") or {}).get("duration"),
                              "review": store.review_of(d.name)["status"]})
            return self._json({"projects": items})
        if p == "/api/review":
            if not any(d.is_dir() for d in PROJECTS.iterdir()):
                restore_projects_from_archive()
            items = []
            for d in sorted(PROJECTS.iterdir(), reverse=True):
                if not d.is_dir() or not any((d / n).exists() for n in
                                             ("manifest.json", "spec.json", "script.json", "captions.json")):
                    continue
                man = {}
                if (d / "manifest.json").exists():
                    try:
                        man = json.loads((d / "manifest.json").read_text("utf-8"))
                    except Exception:  # noqa: BLE001
                        man = {}
                items.append({"id": d.name, "title": man.get("title"), "long": man.get("long"),
                              "short": man.get("short"), "cards": man.get("cards"),
                              "review": store.review_of(d.name), "captions": man.get("captions")})
            return self._json({"items": items})
        if p == "/api/archive":
            return self._json(vault.overview(PROJECTS))
        if p == "/api/page/videos":
            f = ((cfgmod.load_config().get("publish") or {}).get("facebook") or {})
            page_id = str(f.get("page_id") or "").strip()
            tok = str(f.get("page_access_token") or "").strip()
            if not page_id or not tok:
                return self._json({"error": "مفيش توكن فيسبوك", "videos": []}, 400)
            try:
                lim = int((parse_qs(u.query).get("limit") or ["15"])[0])
            except ValueError:
                lim = 15
            try:
                r = requests.get(f"https://graph.facebook.com/v21.0/{page_id}/videos",
                                 params={"fields": "id,title,description,created_time,permalink_url",
                                         "limit": lim, "access_token": tok}, timeout=30)
                data = r.json()
            except Exception as exc:  # noqa: BLE001
                return self._json({"error": f"فشل الاتصال بفيسبوك: {exc}", "videos": []}, 502)
            if "error" in data:
                e = data["error"]
                return self._json({"error": f"code={e.get('code')} {e.get('message')}", "videos": []}, 400)
            vids = [{"id": v.get("id"), "title": v.get("title") or "",
                     "description": (v.get("description") or "")[:200],
                     "created_time": v.get("created_time"),
                     "url": v.get("permalink_url")} for v in data.get("data", [])]
            return self._json({"page_id": page_id, "count": len(vids), "videos": vids})
        if p == "/api/review/item":
            pid = (parse_qs(u.query).get("id") or [""])[0]
            try:
                return self._json(review_mod.detail(PROJECTS, pid, cfgmod.load_config()))
            except FileNotFoundError:
                return self._json({"error": "المشروع مش موجود", "detail": pid,
                                   "fix": "ارجع لتاب المراجعة واختار فيديو موجود"}, 404)
        if p == "/api/rules":
            return self._json({"source": rules_mod.SOURCE, "updated": rules_mod.UPDATED,
                               "rules_count": rules_mod.rule_count(),
                               "text": rules_mod.text(),
                               "checks": ["المقاسات والمدة (19، 6)", "المناطق الآمنة والأشرطة (21، 19)",
                                          "الكروت موجودة ومتراجعة (13، 17)", "أرقام لاتينية (12)",
                                          "الهاشتاجات والـ CTA واللينكات (24)", "مفيش موسيقى (18)"]})
        if p == "/tiktokXESCdheMvIvGCSMxDTBfNPtBGMudGGUK.txt":
            body = b"tiktok-developers-site-verification=XESCdheMvIvGCSMxDTBfNPtBGMudGGUK"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
            return
        if p == "/terms":
            return self._html(200, _legal_page("terms"))
        if p == "/privacy":
            return self._html(200, _legal_page("privacy"))
        if p == "/api/queue":
            return self._json(review_mod.queue_view(PROJECTS, cfgmod.load_config()))
        if p == "/api/settings":
            return self._json({"ui": cfgmod.load_config().get("ui", {})})
        if p == "/api/export":
            data = store.load()
            projects = []
            for d in sorted(PROJECTS.iterdir(), reverse=True):
                if d.is_dir():
                    man = {}
                    if (d / "manifest.json").exists():
                        man = json.loads((d / "manifest.json").read_text("utf-8"))
                    projects.append({"id": d.name, "title": man.get("title"),
                                     "review": store.review_of(d.name)["status"],
                                     "long": (man.get("long") or {}).get("duration"),
                                     "short": (man.get("short") or {}).get("duration")})
            bundle = {"exported_at": time.strftime("%Y-%m-%d %H:%M"), "settings": cfgmod.load_config().get("ui", {}),
                      "groups": data["groups"], "log": data["log"], "notes": data["notes"],
                      "projects": projects}
            body = json.dumps(bundle, ensure_ascii=False, indent=2).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Disposition", 'attachment; filename="technotech-backup.json"')
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        if p == "/api/stats/platforms":
            items = store.log_items(400)
            agg: dict[str, dict] = {}
            for i in items:
                a = agg.setdefault(i["platform"], {"منشور": 0, "جاهز للنشر": 0, "مرفوض": 0, "فشل": 0})
                a[i["status"]] = a.get(i["status"], 0) + 1
            cfg = cfgmod.load_config()
            return self._json({"by_platform": agg,
                               "tokens": {"youtube": publish.youtube_ready(cfg),
                                          "facebook": publish.facebook_ready(cfg),
                                          "tiktok": publish.tiktok_ready(cfg)}})
        if p == "/api/lock/status":
            cfg = cfgmod.load_config()
            sec = cfg.get("security", {})
            return self._json({"has_pin": bool(sec.get("pin_hash")),
                               "locked": self._locked()})
        if p == "/api/logs":
            return self._json({"lines": logs.tail(200), "kb": logs.size_kb()})
        if p == "/app.apk":
            apk = ROOT / "android-app" / "build" / "technotech-1.3.0.apk"
            if not apk.exists():
                return self._json({"error": "ملف الـ APK مش موجود على السيرفر",
                                   "fix": "ابنيه من مجلد android-app بالأمر ./build_apk.sh"}, 404)
            return self._file(apk, "application/vnd.android.package-archive", download=True)
        if p == "/api/backups":
            return self._json({"items": backups.listing()})
        if p == "/api/health":
            return self._json({"ok": True, "version": APP_VERSION,
                               "uptime_s": int(time.time() - STARTED),
                               "projects": sum(1 for d in PROJECTS.iterdir()
                                               if d.is_dir() and not d.name.startswith("_")),
                               "errors_logged_kb": logs.size_kb()})
        if p == "/api/playprobe":
            return self._json(PLAYPROBE)
        if p == "/api/dashboard":
            return self._json(dash.dashboard(PROJECTS, cfgmod.load_config()))
        if p == "/api/stats/week":
            return self._json(dash.week_totals(PROJECTS))
        if p == "/api/last-video":
            d = dash.dashboard(PROJECTS, cfgmod.load_config())
            return self._json({"video": d.get("last_video")})
        if p == "/api/groups":
            return self._json({"groups": store.groups()})
        if p == "/api/log":
            return self._json({"items": store.log_items()})
        if p == "/api/notes":
            return self._json({"items": store.notes()})
        if p == "/api/schedule":
            return self._json({"items": scheduler.list_all()})
        if p == "/api/assets":
            d = ROOT / "assets"
            out = []
            for sub in ("photos", "fonts", ""):
                base = d / sub if sub else d
                if base.exists():
                    for f in base.glob("*"):
                        if f.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                            out.append({"path": str(f.relative_to(ROOT)), "name": f.name})
            return self._json({"assets": out})
        if p.startswith("/assets/"):
            return self._file(ROOT / p.lstrip("/"))
        if p.startswith("/files/"):
            rest = p[len("/files/"):]
            pid, _, sub = rest.partition("/")
            target = (PROJECTS / pid / sub).resolve()
            if not str(target).startswith(str(PROJECTS.resolve())):
                return self.send_error(403)
            if not target.exists() and vault.enabled():
                vault.ensure_local(PROJECTS, pid, sub)
                if not target.exists():
                    return self._json({"error": "الملف مش موجود — لا محليًا ولا في الأرشيف",
                                       "file": f"{pid}/{sub}",
                                       "fix": "افتح تاب المراجعة واضغط «نزّل من الأرشيف»"}, 404)
            return self._file(target, download="download" in (u.query or ""))
        self.send_error(404)

    # ------------------------------------------------------------ POST
    def do_POST(self):
        try:
            if urlparse(self.path).path == "/__gate":
                return self._handle_gate_post()
            if self._blocked_by_gate():
                return
            if self._blocked_when_locked():
                return
            return self._route_post()
        except (BrokenPipeError, ConnectionResetError):
            return
        except Exception as exc:  # noqa: BLE001
            logs.log_error(f"POST {self.path}", exc)
            try:
                self._json({"error": "حصل خطأ في السيرفر", "detail": str(exc)[:300],
                            "fix": "جرّب تاني، ولو اتكرر افتح سجل الأخطاء من الإعدادات"}, 500)
            except Exception:  # noqa: BLE001
                pass

    def _route_post(self):
        u = urlparse(self.path)
        p = u.path
        length = int(self.headers.get("Content-Length") or 0)
        ctype = self.headers.get("Content-Type", "")

        if p == "/api/upload":
            m = re.search(r"boundary=(.+)", ctype)
            if not m:
                return self._json({"error": "no boundary"}, 400)
            body = self.rfile.read(length)
            fields, files = parse_multipart(body, m.group(1).strip().strip('"').encode())
            pid = fields.get("project") or "uploads"
            out_dir = PROJECTS / pid / "images"
            out_dir.mkdir(parents=True, exist_ok=True)
            saved = []
            for i, (name, data) in enumerate(files):
                ext = Path(name).suffix.lower() or ".jpg"
                dest = out_dir / f"{int(time.time())}_{i}{ext}"
                dest.write_bytes(data)
                saved.append(str(dest))
            return self._json({"images": saved})

        if p == "/api/assets/upload":
            m = re.search(r"boundary=(.+)", ctype)
            body = self.rfile.read(length)
            fields, files = parse_multipart(body, m.group(1).strip().strip('"').encode())
            kind = fields.get("kind", "photo")
            dest_dir = ROOT / "assets" / ("photos" if kind == "photo" else "")
            dest_dir.mkdir(parents=True, exist_ok=True)
            saved = []
            for name, data in files:
                ext = Path(name).suffix.lower() or ".png"
                fname = "me" + ext if kind == "photo" else Path(name).name
                (dest_dir / fname).write_bytes(data)
                saved.append(str((dest_dir / fname).relative_to(ROOT)))
            return self._json({"saved": saved})

        body = self.rfile.read(length) if length else b"{}"
        try:
            payload = json.loads(body or b"{}")
        except Exception:  # noqa: BLE001
            return self._json({"error": "bad json"}, 400)

        if p == "/api/project":
            pid = payload.get("id") or new_project_id()
            pd = PROJECTS / pid
            (pd / "images").mkdir(parents=True, exist_ok=True)
            spec = {"topic": payload.get("topic", ""), "title": payload.get("title", ""),
                    "points": payload.get("points", []), "sources": payload.get("sources", []),
                    "images": payload.get("images", []),
                    "target_seconds": int(payload.get("target_seconds") or 0)}
            (pd / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), "utf-8")
            (pd / "status.json").write_text(json.dumps(
                {"stage": "queued", "percent": 2, "message": "في الطابور..."}, ensure_ascii=False), "utf-8")
            store.set_review(pid, "بانتظار المراجعة")
            t = threading.Thread(target=run_project, args=(pid, spec), daemon=True)
            with LOCK:
                JOBS[pid] = t
            t.start()
            return self._json({"id": pid})

        if p == "/api/trends/produce":
            region = payload.get("region", "مصر")
            count = int(payload.get("count", 3))
            picked = payload.get("items")
            if not picked:
                picked = trends.fetch_trends(region, count)
            created = []
            for tr in picked[:count]:
                pid = new_project_id()
                pd = PROJECTS / pid
                (pd / "images").mkdir(parents=True, exist_ok=True)
                title = tr.get("title", "").split(" - ")[0][:80]
                spec = {"topic": title, "title": title,
                        "points": [f"الخبر: {title}", f"المصدر: {tr.get('source', '')}".strip(),
                                   "ليه الخبر ده مهم للمستخدم المصري؟"],
                        "sources": [f"{tr.get('source', '')} {tr.get('published', '')}".strip(),
                                    tr.get("link", "")],
                        "images": []}
                (pd / "spec.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2), "utf-8")
                (pd / "status.json").write_text(json.dumps(
                    {"stage": "queued", "percent": 2, "message": "في الطابور..."}, ensure_ascii=False), "utf-8")
                store.set_review(pid, "بانتظار المراجعة")
                t = threading.Thread(target=run_project, args=(pid, spec), daemon=True)
                with LOCK:
                    JOBS[pid] = t
                t.start()
                created.append({"id": pid, "title": title})
            return self._json({"created": created})

        if p == "/api/cards":
            pid = payload.get("id")
            res = regenerate_cards(pid)
            if res.get("ok"):
                store.notify(f"الكروت اتعملت من جديد: {pid}")
            return self._json(res, 200 if res.get("ok") else 400)

        if p == "/api/cards/photo":
            pid = payload.get("id")
            image = str(payload.get("image") or "")
            pd = PROJECTS / pid
            src = Path(image) if image else None
            if src is None or not src.exists():
                cand = pd / "images" / Path(image).name
                src = cand if cand.exists() else None
            if src is None:
                return self._json({"error": "مش لاقي الصورة دي — ارفعها الأول"}, 404)
            (pd / "photo").mkdir(parents=True, exist_ok=True)
            from PIL import Image as _Img
            im = _Img.open(src).convert("RGB")
            if max(im.size) > 2000:
                r = 2000 / max(im.size)
                im = im.resize((int(im.width * r), int(im.height * r)), _Img.LANCZOS)
            im.save(pd / "photo" / "me.jpg", quality=94)
            man_p = pd / "manifest.json"
            man = {}
            if man_p.exists():
                try:
                    man = json.loads(man_p.read_text("utf-8"))
                except Exception:  # noqa: BLE001
                    man = {}
            man["card_photo"] = "photo/me.jpg"
            man_p.write_text(json.dumps(man, ensure_ascii=False, indent=2), "utf-8")
            res = regenerate_cards(pid)
            res["photo"] = f"/files/{pid}/photo/me.jpg"
            store.notify(f"الكروت اتعملت من جديد بصورة المستخدم: {pid}")
            return self._json(res, 200 if res.get("ok") else 400)

        if p == "/api/retry":
            pid = payload.get("id")
            step = payload.get("step", "prepare")
            threading.Thread(target=retry_stage, args=(pid, step), daemon=True).start()
            return self._json({"started": True, "step": step})

        if p == "/api/settings":
            cfg = cfgmod.load_config()
            cfg.setdefault("ui", {})
            for k, v in (payload or {}).items():
                if k in cfg["ui"] and v:
                    cfg["ui"][k] = v
            cfgmod.save_config(cfg)
            return self._json({"saved": True, "ui": cfg["ui"]})

        if p == "/api/captions":
            pid = payload.get("id")
            pd = PROJECTS / pid
            man_path = pd / "manifest.json"
            if not man_path.exists():
                return self._json({"error": "مفيش manifest للمشروع"}, 400)
            man = json.loads(man_path.read_text("utf-8"))
            for platform, fields in (payload.get("captions") or {}).items():
                man.setdefault("captions", {}).setdefault(platform, {}).update(fields)
            man_path.write_text(json.dumps(man, ensure_ascii=False, indent=2), "utf-8")
            (pd / "captions.json").write_text(json.dumps(man["captions"], ensure_ascii=False, indent=2), "utf-8")
            return self._json({"ok": True, "captions": man["captions"]})

        if p == "/api/review":
            pid = payload.get("id")
            status = payload.get("status", "تمت الموافقة")
            if status == "تمت الموافقة":
                res = review_mod.approve(PROJECTS, pid, payload.get("platforms"))
                return self._json(res, 409 if res.get("blocked") else 200)
            if status == "مرفوض":
                return self._json(review_mod.reject(PROJECTS, pid))
            res = store.set_review(pid, status)
            store.notify(f"مراجعة: {pid} → {status}")
            return self._json(res)

        if p == "/api/archive/push":
            return self._json(vault.push(PROJECTS, payload.get("id")))

        if p == "/api/archive/pull":
            return self._json(vault.pull(PROJECTS, payload.get("id"), bool(payload.get("force"))))

        if p == "/api/review/approve":
            res = review_mod.approve(PROJECTS, payload.get("id"), payload.get("platforms"))
            return self._json(res, 409 if res.get("blocked") else 200)

        if p == "/api/review/explicit":
            pid = payload.get("id")
            res = store.set_explicit(pid, str(payload.get("text") or ""),
                                     payload.get("waives") or [])
            store.notify(f"طلب صريح مسجّل: {res['text'][:60]}")
            return self._json({"ok": True, "explicit": res,
                               "rules_check": rules_mod.check(
                                   PROJECTS / pid, cards_ok=store.cards_ok(pid),
                                   explicit=store.explicit_of(pid))})

        if p == "/api/review/cards-ok":
            pid = payload.get("id")
            res = store.set_cards_ok(pid, bool(payload.get("ok", True)))
            store.notify(f"الكروت اتراجعت: {pid}")
            return self._json({"ok": True, "cards_ok": res,
                               "rules_check": rules_mod.check(PROJECTS / pid,
                                                              cards_ok=store.cards_ok(pid))})

        if p == "/api/review/reject":
            return self._json(review_mod.reject(PROJECTS, payload.get("id")))

        if p == "/api/review/draft":
            return self._json(review_mod.queue_draft(payload.get("title", "بوست"),
                                                     payload.get("text", ""),
                                                     payload.get("channel", "page")))

        if p == "/api/queue/publish":
            return self._json(review_mod.publish_item(payload.get("id"), PROJECTS,
                                                      cfgmod.load_config()))

        if p == "/api/queue/remove":
            return self._json({"removed": store.queue_remove(item_id=payload.get("id"))})

        if p == "/api/publish":
            pid = payload.get("id")
            platforms = payload.get("platforms", [])
            chk = rules_mod.check(PROJECTS / pid, platforms, cards_ok=store.cards_ok(pid))
            if not chk["ok"]:
                return self._json({"error": "النشر موقوف — " + rules_mod.summary(chk["failures"]),
                                   "blocked": True, "rules_check": chk}, 409)
            if store.review_of(pid)["status"] != "تمت الموافقة":
                return self._json({"error": "الفيديو لسه ما اتراجعش — وافق عليه الأول من تبويب المراجعة"}, 403)
            q = store.queue_entry(pid)
            if q:
                store.queue_set(q["id"], "بيتنشر")
            threading.Thread(target=social.publish_video_everywhere,
                             args=(PROJECTS / pid, platforms, cfgmod.load_config()), daemon=True).start()
            return self._json({"started": True})

        if p == "/api/groups":
            return self._json(store.add_group(payload.get("name", ""), payload.get("url", ""),
                                              payload.get("status", "جديد")))
        if p == "/api/groups/update":
            gid = payload.pop("id", None)
            return self._json(store.update_group(gid, **payload) or {"error": "not found"})
        if p == "/api/groups/delete":
            return self._json({"deleted": store.delete_group(payload.get("id"))})
        if p == "/api/groups/post":
            cfg = cfgmod.load_config()
            msg = (payload.get("message") or "").strip()
            if not msg:
                tr = payload.get("trend") or (trends.fetch_trends("مصر", 1) or [{}])[0]
                msg = social.trend_post(tr, cfg)
            if payload.get("prepare"):
                return self._json({"message": msg, "prepared": True})
            res = social.publish_to_groups(msg, payload.get("ids"), cfg)
            return self._json({"message": msg, "results": res})
        if p == "/api/page/post":
            cfg = cfgmod.load_config()
            mode = payload.get("mode", "trend")
            if mode == "niche":
                msg = payload.get("message") or social.niche_post(cfg)
            else:
                tr = payload.get("trend") or (trends.fetch_trends("مصر", 1) or [{}])[0]
                msg = payload.get("message") or social.trend_post(tr, cfg)
            if payload.get("prepare"):
                return self._json({"message": msg, "prepared": True})
            return self._json({"message": msg, **social.publish_to_page(msg, cfg, mode)})

        if p == "/api/schedule":
            return self._json(scheduler.add(payload["id"], payload.get("platforms", []), payload["when"]))

        if p == "/api/publish/all":
            cfg = cfgmod.load_config()
            started, skipped = [], []
            for d in sorted(PROJECTS.iterdir(), reverse=True):
                if not d.is_dir() or d.name.startswith("_") or not (d / "manifest.json").exists():
                    continue
                if store.review_of(d.name).get("status") != "تمت الموافقة":
                    continue
                prev = {}
                f = d / "publish_result.json"
                if f.exists():
                    try:
                        prev = json.loads(f.read_text("utf-8"))
                    except Exception:  # noqa: BLE001
                        prev = {}
                if any(v.get("ok") for v in prev.values()):
                    skipped.append(d.name)
                    continue
                threading.Thread(target=social.publish_video_everywhere,
                                 args=(d, ["youtube", "facebook", "tiktok"], cfg), daemon=True).start()
                started.append(d.name)
            store.notify(f"نشر على كل المنصات: بدأ {len(started)} فيديو")
            return self._json({"started": started, "skipped": skipped,
                               "message": ("مفيش فيديوهات موافق عليها" if not started else
                                           f"بدأ النشر لـ {len(started)} فيديو")})

        if p == "/api/schedule/tomorrow":
            platforms = payload.get("platforms") or ["youtube", "facebook", "tiktok"]
            times = payload.get("times") or ["12:00", "16:00", "20:00"]
            tomorrow = date.today() + timedelta(days=1)
            created, used = [], 0
            for d in sorted(PROJECTS.iterdir()):
                if not d.is_dir() or d.name.startswith("_") or not (d / "manifest.json").exists():
                    continue
                if store.review_of(d.name).get("status") != "تمت الموافقة":
                    continue
                prev = {}
                f = d / "publish_result.json"
                if f.exists():
                    try:
                        prev = json.loads(f.read_text("utf-8"))
                    except Exception:  # noqa: BLE001
                        prev = {}
                if any(v.get("ok") for v in prev.values()):
                    continue
                hh, mm = times[used % len(times)].split(":")
                when = f"{tomorrow.isoformat()}T{hh}:{mm}:00"
                it = scheduler.add(d.name, platforms, when)
                created.append({"id": it["id"], "project": d.name, "when": when})
                used += 1
            store.notify(f"جدول بكرة: {len(created)} فيديو")
            return self._json({"created": created, "date": tomorrow.isoformat(),
                               "message": (f"اتجدول {len(created)} فيديو لبكرة" if created
                                           else "مفيش فيديوهات موافق عليها عشان تتجدول")})

        if p == "/api/youtube/selftest":
            action = str(payload.get("action") or "upload")
            cfg = cfgmod.load_config()
            result_file = ROOT / "data" / "yt_selftest.json"
            result_file.parent.mkdir(parents=True, exist_ok=True)
            if action == "delete":
                vid = str(payload.get("id") or "").strip()
                if not vid:
                    return self._json({"error": "محتاج id الفيديو"}, 400)
                return self._json(publish.youtube_delete(vid, cfg))
            if action == "verify":
                vid = str(payload.get("id") or "").strip()
                if not vid:
                    return self._json({"error": "محتاج id الفيديو"}, 400)
                return self._json(publish.youtube_verify(vid, cfg))
            if action == "status":
                try:
                    return self._json(json.loads(result_file.read_text("utf-8")))
                except Exception:  # noqa: BLE001
                    return self._json({"state": "none"})
            # upload: في الخلفية عشان الرفع ممكن ياخد دقايق
            result_file.write_text(json.dumps({"state": "running"}, ensure_ascii=False), "utf-8")

            def _run():
                try:
                    res = publish.youtube_selftest(cfgmod.load_config())
                except Exception as exc:  # noqa: BLE001
                    res = {"ok": False, "error": str(exc)[:300]}
                res["state"] = "done"
                result_file.write_text(json.dumps(res, ensure_ascii=False), "utf-8")

            threading.Thread(target=_run, daemon=True).start()
            return self._json({"started": True, "poll": "/api/youtube/selftest status"})

        if p == "/api/writer":
            mode = str(payload.get("mode") or "").strip()
            if mode not in ("gemini", "instinct"):
                return self._json({"error": "الوضع لازم يكون gemini أو instinct"}, 400)
            cfg = cfgmod.load_config()
            cfg.setdefault("llm", {})["mode"] = mode
            cfgmod.save_config(cfg)
            store.notify("وضع كتابة السكربت: " + ("انستنكت" if mode == "instinct" else "Gemini"))
            return self._json({"ok": True, "mode": mode})

        if p == "/api/agent/script":
            req_id = str(payload.get("id") or "").strip()
            req = agentqueue.get(req_id)
            if not req:
                return self._json({"error": "مفيش طلب بالرقم ده", "id": req_id}, 404)
            if req["status"] != "pending":
                return self._json({"error": "الطلب ده اتجاوب قبل كده", "id": req_id}, 409)
            pid = req["project"]
            pd = PROJECTS / pid
            if not pd.is_dir():
                return self._json({"error": "المشروع مش موجود", "project": pid}, 404)
            cfg = cfgmod.load_config()
            scr = payload.get("script") or {}
            title = (payload.get("title") or scr.get("title") or req.get("title") or req["topic"]).strip()
            scr["title"] = title
            scr.setdefault("topic", req.get("topic", ""))
            scr.setdefault("sources", req.get("sources", []))
            scr.setdefault("hashtags", ["#تكنو_تك", "#تقنية"])
            scr.setdefault("scenes", [])
            if not scr["scenes"]:
                return self._json({"error": "السكربت لازم يكون فيه مشاهد (scenes)"}, 400)
            scr.setdefault("short_scenes", list(range(min(3, len(scr["scenes"])))))
            scr.setdefault("cta", "لو الفيديو فادك، اشترك في قناة تكنو تك وفعّل الجرس.")
            caps = payload.get("captions") or captions_mod.build(scr, cfg)
            if payload.get("description"):
                caps.setdefault("youtube", {})["description"] = payload["description"]
            (pd / "script.json").write_text(json.dumps(scr, ensure_ascii=False, indent=2), "utf-8")
            (pd / "captions.json").write_text(json.dumps(caps, ensure_ascii=False, indent=2), "utf-8")
            man_p = pd / "manifest.json"
            man = {}
            if man_p.exists():
                try:
                    man = json.loads(man_p.read_text("utf-8"))
                except Exception:  # noqa: BLE001
                    man = {}
            man.update({"title": title, "captions": caps, "script": scr,
                        "written_by": "instinct"})
            man_p.write_text(json.dumps(man, ensure_ascii=False, indent=2), "utf-8")
            (pd / "status.json").write_text(json.dumps(
                {"stage": "script_ready", "percent": 20, "message": "السكربت جاهز — كمّل الإنتاج"},
                ensure_ascii=False), "utf-8")
            store.set_review(pid, "بانتظار المراجعة")
            agentqueue.complete(req_id, {"title": title, "by": "instinct"})
            store.notify(f"انستنكت كتب السكربت: {title}")
            return self._json({"ok": True, "id": req_id, "project": pid, "title": title,
                               "next": "شغّل الإنتاج من التطبيق (صوت + كروت + رندر)"})

        if p == "/api/captions/only":
            cfg = cfgmod.load_config()
            topic = (payload.get("topic") or "").strip()
            tr = None
            if not topic:
                tr = (trends.fetch_trends(payload.get("region", "مصر"), 1) or [{}])[0]
                topic = (tr.get("title") or "").split(" - ")[0][:80]
            if not topic:
                return self._json({"error": "اكتب الموضوع الأول"}, 400)
            spec = {"topic": topic, "title": payload.get("title") or topic,
                    "points": payload.get("points") or [f"الخبر: {topic}",
                                                        "ليه الخبر ده مهم للمستخدم المصري؟"],
                    "sources": [x for x in [tr.get("link", "") if tr else ""] if x]}
            if script_mod.mode(cfg) == "instinct":
                pid = "cap-" + new_project_id()
                req = queue_agent_request(pid, spec, cfg)
                return self._json({"id": pid, "pending_agent": True, "request": req,
                                   "message": "مستني انستنكت يكتب السكربت"}, 202)
            try:
                scr = script_mod.build(spec, cfg)
            except script_mod.LLMFailed as exc:
                return self._json({"error": "Gemini ماردش — مفيش سكربت، ومفيش قالب بديل",
                                   "detail": str(exc)}, 502)
            caps = captions_mod.build(scr, cfg)
            pid = "cap-" + new_project_id()
            pd = PROJECTS / pid
            pd.mkdir(parents=True, exist_ok=True)
            man = {"title": scr["title"], "captions": caps, "captions_only": True,
                   "long": None, "short": None, "cards": None,
                   "created": time.strftime("%Y-%m-%d %H:%M")}
            (pd / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=2), "utf-8")
            (pd / "status.json").write_text(json.dumps(
                {"stage": "captions_only", "percent": 100, "message": "كابشن جاهز"},
                ensure_ascii=False), "utf-8")
            store.set_review(pid, "كابشن جاهز")
            store.notify(f"كابشن جاهز: {scr['title']}")
            return self._json({"id": pid, "title": scr["title"], "captions": caps})

        if p == "/api/playprobe":
            if payload:
                PLAYPROBE.clear()
                PLAYPROBE.update(payload)
                return self._json({"saved": True})
            return self._json(PLAYPROBE)

        if p == "/api/unlock":
            cfg = cfgmod.load_config()
            sec = cfg.get("security", {})
            if not sec.get("pin_hash"):
                return self._json({"ok": True})
            if not secure.verify_pin(str(payload.get("pin", "")), sec["pin_hash"]):
                logs.log_error("unlock", None, "محاولة PIN غلط")
                return self._json({"error": "الرقم غلط", "locked": True}, 403)
            tok = secure.new_session()
            return self._json({"ok": True}, 200, {"Set-Cookie": f"tt_sess={tok}; Path=/; HttpOnly; "
                                                                  f"SameSite=Lax; Max-Age={secure.SESSION_TTL}"})
        if p == "/api/lock/set":
            pin = str(payload.get("pin", "")).strip()
            if len(pin) < 4:
                return self._json({"error": "الرقم لازم ٤ أرقام على الأقل"}, 400)
            cfg = cfgmod.load_config()
            cfg.setdefault("security", {})
            cfg["security"]["pin_hash"] = secure.hash_pin(pin)
            cfg["security"]["pin_enabled"] = True
            cfgmod.save_config(cfg)
            tok = secure.new_session()
            return self._json({"ok": True}, 200, {"Set-Cookie": f"tt_sess={tok}; Path=/; HttpOnly; "
                                                                  f"SameSite=Lax; Max-Age={secure.SESSION_TTL}"})
        if p == "/api/lock/remove":
            cfg = cfgmod.load_config()
            sec = cfg.setdefault("security", {})
            if sec.get("pin_hash") and not secure.verify_pin(str(payload.get("pin", "")), sec["pin_hash"]):
                return self._json({"error": "الرقم غلط"}, 403)
            sec["pin_hash"] = ""
            sec["pin_enabled"] = False
            cfgmod.save_config(cfg)
            return self._json({"ok": True})
        if p == "/api/lock/now":
            secure.drop_session(self._session_token())
            return self._json({"ok": True, "locked": True}, 200,
                              {"Set-Cookie": "tt_sess=; Path=/; Max-Age=0"})
        if p == "/api/backup/now":
            path = backups.make(PROJECTS, cfgmod.load_config())
            store.notify(f"نسخة احتياطية: {path.name}")
            return self._json({"ok": True, "file": path.name, "kb": round(path.stat().st_size / 1024, 1)})
        if p == "/api/reset":
            scope = payload.get("scope", "all")
            data = store.load()
            n_log, n_notes = len(data["log"]), len(data["notes"])
            data["log"] = []
            data["notes"] = []
            if scope == "all":
                data["review"] = {}
            store.save(data)
            moved = []
            if scope == "all":
                trash = PROJECTS / "_trash"
                for d in list(PROJECTS.iterdir()):
                    if d.is_dir() and not d.name.startswith("_"):
                        trash.mkdir(exist_ok=True)
                        try:
                            d.rename(trash / d.name)
                            moved.append(d.name)
                        except Exception:  # noqa: BLE001
                            pass
                (PROJECTS / "schedule.json").write_text("[]", "utf-8")
            return self._json({"scope": scope, "log": n_log, "notes": n_notes, "projects": moved})

        if p == "/api/log/clear":
            n = store.clear_pending_group_drafts()
            store.notify(f"اتشال {n} مسودة جروب معلّقة")
            return self._json({"removed": n})

        if p == "/api/cleanup":
            trash = PROJECTS / "_trash"
            moved = []
            for d in list(PROJECTS.iterdir()):
                if d.is_dir() and not d.name.startswith("_") and \
                        store.review_of(d.name).get("status") == "مرفوض":
                    trash.mkdir(exist_ok=True)
                    try:
                        d.rename(trash / d.name)
                        moved.append(d.name)
                    except Exception:  # noqa: BLE001
                        pass
            if moved:
                data = store.load()
                for m in moved:
                    data["review"].pop(m, None)
                store.save(data)
            store.notify(f"اتشال {len(moved)} مشروع مرفوض")
            return self._json({"moved": moved, "count": len(moved)})

        if p == "/api/config":
            cfg = cfgmod.load_config()
            payload = payload or {}
            # الواجهة بتبعت {"youtube": {...}, "tiktok": {...}} — نحولها لشكل publish
            for platform in ("youtube", "tiktok", "facebook"):
                if isinstance(payload.get(platform), dict):
                    payload.setdefault("publish", {}).setdefault(platform, {}).update(payload[platform])
            for section, keys in payload.items():
                if section in cfg and isinstance(keys, dict):
                    for k, v in keys.items():
                        if k in cfg[section] and v:
                            cfg[section][k] = v
            cfgmod.save_config(cfg)
            try:
                from ttstudio import tokenstore
                tokenstore.save(cfg)
            except Exception:  # noqa: BLE001
                pass
            return self._json({"saved": True})

        if p == "/api/notes/read":
            store.mark_notes_read()
            return self._json({"ok": True})

        self.send_error(404)

    def do_DELETE(self):
        u = urlparse(self.path)
        if u.path.startswith("/api/schedule/"):
            scheduler.remove(u.path.rsplit("/", 1)[-1])
            return self._json({"deleted": True})
        self.send_error(404)


def _legal_page(kind: str) -> str:
    """صفحات حقيقية لشروط الخدمة وسياسة الخصوصية (مطلوبة لتيك توك للمطورين)."""
    channel = "https://www.youtube.com/@mobitechphon"
    if kind == "terms":
        title = "شروط الخدمة — تكنو تك ستوديو"
        body = """
        <h1>شروط الخدمة — تكنو تك ستوديو</h1>
        <p>آخر تحديث: 24 ديسمبر 2026</p>
        <h2>1. إيه هي الأداة</h2>
        <p>تكنو تك ستوديو أداة داخلية لقناة <b>تكنو تك</b> (قناة أخبار تقنية بالعامية المصرية).
        الأداة بتجهّز سكربت الفيديو والصوت والكروت، وبتنشر الفيديو على حسابات القناة الرسمية
        على يوتيوب وتيك توك وفيسبوك بعد مراجعة بشرية لكل فيديو قبل النشر.</p>
        <h2>2. مين بيستخدمها</h2>
        <p>الأداة بتتستخدم بمعرفة فريق القناة فقط، على حسابات القناة الرسمية. مفيش حسابات
        لمستخدمين تانيين، ومفيش تسجيل عام.</p>
        <h2>3. المحتوى</h2>
        <p>كل الفيديوهات من إنتاج القناة، والمصادر بتتذكر في وصف كل فيديو. ممنوع استخدام
        الأداة لنشر محتوى مخالف للقانون أو لسياسات المنصات أو لحقوق حد تاني.</p>
        <h2>4. المسؤولية</h2>
        <p>الأداة بتتقدّم «زي ما هي». كل فيديو بيتعرض على صاحب القناة ويتوافق عليه قبل النشر،
        والقرار النهائي في النشر دايمًا بشري.</p>
        <h2>5. تغييرات</h2>
        <p>لو الشروط اتغيرت، هنحدّث الصفحة دي ونغيّر تاريخ آخر تحديث فوق.</p>
        <h2>6. التواصل</h2>
        <p>أي استفسار عن الشروط: من خلال صفحة القناة <a href="%s">%s</a>.</p>
        """ % (channel, channel)
    else:
        title = "سياسة الخصوصية — تكنو تك ستوديو"
        body = """
        <h1>سياسة الخصوصية — تكنو تك ستوديو</h1>
        <p>آخر تحديث: 24 ديسمبر 2026</p>
        <h2>1. إيه البيانات اللي بنوصلها</h2>
        <p>لما نربط حساب تيك توك، بنطلب صلاحيتين بس:</p>
        <ul>
          <li><b>user.info.basic</b>: معلومات الحساب الأساسية (الاسم المعروض، الصورة، معرّف الحساب) عشان نعرف ننشر على الحساب الصح.</li>
          <li><b>video.publish</b>: نشر فيديو على الحساب اللي وافق صاحبه.</li>
        </ul>
        <p>الربط بيحصل بموافقة صاحب الحساب من صفحة تيك توك الرسمية، وتقدر تلغيها في أي وقت من
        إعدادات تيك توك ← الأمان والصلاحيات ← التطبيقات المتصلة.</p>
        <h2>2. إيه اللي مش بنعمله</h2>
        <ul>
          <li>مش بنجمع بيانات المتابعين ولا التعليقات ولا الرسائل.</li>
          <li>مش بنبيع أو نأجّر أي بيانات لأي حد.</li>
          <li>مش بنشارك البيانات مع أطراف تالتة، ومفيش إعلانات ولا تتبّع إعلاني.</li>
        </ul>
        <h2>3. التخزين والحماية</h2>
        <p>توكنات الوصول بتتخزن في مخزن خاص تابع للقناة، وبتتجدد تلقائيًا، وبيتم الوصول ليها
        على السيرفر بس. مش بتظهر في أي صفحة ولا بتتبعت لأي حد.</p>
        <h2>4. حذف البيانات</h2>
        <p>لو عايز نمسح البيانات المرتبطة بحسابك: الغي صلاحية التطبيق من إعدادات تيك توك،
        أو كلّمنا من صفحة القناة <a href="%s">%s</a>، وهنمسح التوكن وأي بيانات مرتبطة
        في خلال 7 أيام.</p>
        <h2>5. الأطفال</h2>
        <p>الأداة مش موجّهة للأطفال تحت 13 سنة ومش بتجمع بياناتهم.</p>
        <h2>6. التواصل</h2>
        <p>أي سؤال عن الخصوصية: من خلال صفحة القناة <a href="%s">%s</a>.</p>
        """ % (channel, channel, channel, channel)
    home = "https://technotech-wu4m.onrender.com"
    return f"""<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title>
<link rel="icon" href="/icons/favicon-32.png" sizes="32x32">
<link rel="icon" href="/icons/favicon-16.png" sizes="16x16">
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
<link rel="manifest" href="/manifest.webmanifest">
<meta name="application-name" content="Techno Tech Studio">
<meta property="og:image" content="{home}/icons/icon-1024.png">
<style>body{{font-family:system-ui,-apple-system,"Segoe UI",Tahoma,sans-serif;max-width:760px;
margin:0 auto;padding:28px 20px 60px;line-height:1.9;color:#111;background:#fff}}
h1{{font-size:26px;margin:0 0 6px}}h2{{font-size:19px;margin:26px 0 8px;color:#0b5}}
p,li{{font-size:16px}}a{{color:#06c}}ul{{padding-inline-start:22px}}
.meta{{color:#666;font-size:14px}}
.hdr{{display:flex;align-items:center;gap:12px;padding-bottom:14px;margin-bottom:18px;
border-bottom:1px solid #e6e6e6}}
.hdr img{{width:56px;height:56px;border-radius:14px;display:block}}
.hdr b{{font-size:18px;display:block}}.hdr span{{font-size:13px;color:#666}}
.hdr a{{margin-inline-start:auto;font-size:14px}}
</style></head><body>
<div class="hdr">
  <a href="{home}"><img src="/icons/icon-1024.png" alt="Techno Tech Studio"></a>
  <div><b>Techno Tech Studio — تكنو تك ستوديو</b>
  <span>الموقع الرسمي: <a href="{home}">{home}</a></span></div>
  <a href="{home}">الصفحة الرئيسية</a>
</div>
{body}
<p class="meta">الموقع الرسمي: <a href="{home}">{home}</a> · قناة تكنو تك — <a href="{channel}">{channel}</a></p>
<p class="meta"><a href="{home}/privacy">سياسة الخصوصية</a> · <a href="{home}/terms">شروط الخدمة</a> · <a href="{home}">الرئيسية</a></p>
</body></html>"""


def lan_urls(port: int) -> list[str]:
    """عناوين السيرفر على الشبكة المحلية — بتظهر على الشاشة عشان تتكتب في تطبيق الأندرويد."""
    import socket
    ips = set()
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.add(s.getsockname()[0])
        s.close()
    except Exception:  # noqa: BLE001
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except Exception:  # noqa: BLE001
        pass
    return [f"http://{ip}:{port}" for ip in sorted(ips)
            if not ip.startswith("127.") and not ip.startswith("169.254.")]


def main():
    port = int(os.environ.get("PORT", "8756"))
    scheduler.start_worker(cfgmod.load_config, PROJECTS)
    backups.start_worker(PROJECTS, cfgmod.load_config)
    threading.Thread(target=restore_projects_from_archive, daemon=True,
                     name="restore-archive").start()
    try:
        from ttstudio import statestore
        back = statestore.restore()
        if back:
            print("[state] رجّعت من الأرشيف:", ", ".join(back[:12]))
    except Exception as exc:  # noqa: BLE001
        print("[state] تعذر استرجاع حالة المراجعة:", exc)
    try:
        from ttstudio import tiktok_oauth, tokenstore
        _cfg = cfgmod.load_config()
        fixed = tokenstore.restore(_cfg)
        if fixed:
            print("[tokens] رجّعت من الأرشيف:", ", ".join(fixed))
            _cfg = cfgmod.load_config()
        if tiktok_oauth.restore(_cfg):
            print("[tiktok] رجّعت توكن تيك توك من الأرشيف")
    except Exception as exc:  # noqa: BLE001
        print("[tokens] تعذر استرجاع التوكنز:", exc)
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"تكنو تك ستوديو شغال على http://0.0.0.0:{port}")
    for u in lan_urls(port):
        print(f"  • على الموبايل (نفس الواي فاي) اكتب في تطبيق الأندرويد: {u}")
    srv.serve_forever()


if __name__ == "__main__":
    main()
