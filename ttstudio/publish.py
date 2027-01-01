"""النشر على يوتيوب / تيك توك / فيسبوك بالـAPI الرسمي.

كل دالة بترجّع {"ok": bool, "url": str|None, "error": str|None}.
لو التوكنز مش متسجلة، بترجّع رسالة واضحة بدل ما تفشل بصمت.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

import requests


# ------------------------------------------------------------------ يوتيوب
def youtube_ready(cfg: dict) -> bool:
    y = cfg["publish"]["youtube"]
    return bool(y.get("client_id") and y.get("client_secret") and y.get("refresh_token"))


def _yt_token(cfg: dict) -> str:
    y = cfg["publish"]["youtube"]
    r = requests.post("https://oauth2.googleapis.com/token", data={
        "client_id": y["client_id"], "client_secret": y["client_secret"],
        "refresh_token": y["refresh_token"], "grant_type": "refresh_token",
    }, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def upload_youtube(video: Path, title: str, description: str, tags: list[str], cfg: dict,
                   thumbnail: Path | None = None, privacy: str = "public") -> dict:
    if not youtube_ready(cfg):
        return {"ok": False, "url": None, "error": "توكنز يوتيوب غير مسجلة"}
    try:
        token = _yt_token(cfg)
        size = os.path.getsize(video)
        meta = {"snippet": {"title": title[:100], "description": description[:4900],
                            "tags": tags[:15], "categoryId": cfg["publish"]["youtube"].get("category_id", "28")},
                "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False}}
        init = requests.post(
            "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json",
                     "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": "video/mp4"},
            data=json.dumps(meta), timeout=60)
        init.raise_for_status()
        session = init.headers["Location"]
        with open(video, "rb") as fh:
            up = requests.put(session, data=fh, headers={"Content-Type": "video/mp4",
                                                         "Content-Length": str(size)}, timeout=1800)
        up.raise_for_status()
        vid = up.json()["id"]
        if thumbnail and thumbnail.exists():
            requests.post("https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                          params={"videoId": vid}, headers={"Authorization": f"Bearer {token}"},
                          files={"thumbnail": (thumbnail.name, open(thumbnail, "rb"), "image/jpeg")},
                          timeout=120)
        return {"ok": True, "url": f"https://www.youtube.com/watch?v={vid}", "error": None, "id": vid}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "url": None, "error": str(exc)[:400]}


# ------------------------------------------------------------------ فيسبوك
def facebook_ready(cfg: dict) -> bool:
    f = cfg["publish"]["facebook"]
    return bool(f.get("page_id") and f.get("page_access_token"))


def _page_token(f: dict) -> str:
    """توكن مستخدم نظام مش توكن صفحة. بنحوّله لتوكن الصفحة الأول."""
    token = f.get("page_access_token", "")
    page_id = f.get("page_id", "")
    try:
        r = requests.get(f"https://graph.facebook.com/v21.0/{page_id}",
                         params={"fields": "access_token", "access_token": token}, timeout=30)
        if r.status_code == 200:
            pt = (r.json() or {}).get("access_token")
            if pt:
                return pt
    except requests.RequestException:
        pass
    return token


def upload_facebook(video: Path, caption: str, cfg: dict) -> dict:
    if not facebook_ready(cfg):
        return {"ok": False, "url": None, "error": "توكن صفحة فيسبوك غير مسجل"}
    f = cfg["publish"]["facebook"]
    token = _page_token(f)
    try:
        with open(video, "rb") as fh:
            r = requests.post(f"https://graph-video.facebook.com/v21.0/{f['page_id']}/videos",
                              data={"description": caption, "access_token": token},
                              files={"source": (video.name, fh, "video/mp4")}, timeout=1800)
        if r.status_code != 200:
            # نسجّل رد ميتا بالحرف: الرسالة + الكود + السبب الفرعي
            detail = ""
            try:
                ej = r.json()
                err = (ej.get("error") or {})
                detail = (f"HTTP {r.status_code} | code={err.get('code')} subcode={err.get('error_subcode')} "
                          f"type={err.get('type')} | {err.get('message')} "
                          f"| user_msg={err.get('error_user_msg')} | trace={err.get('fbtrace_id')}")
            except Exception:  # noqa: BLE001
                detail = f"HTTP {r.status_code} | {r.text[:600]}"
            return {"ok": False, "url": None, "error": detail[:900]}
        data = r.json()
        vid = data.get("id")
        return {"ok": True, "url": f"https://www.facebook.com/{f['page_id']}/videos/{vid}",
                "error": None, "id": vid}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "url": None, "error": str(exc)[:400]}


# ------------------------------------------------------------------ تيك توك
def tiktok_ready(cfg: dict) -> bool:
    from . import tiktok_oauth
    token, _ = tiktok_oauth.ensure_token(cfg)
    return bool(token)


def upload_tiktok(video: Path, caption: str, cfg: dict) -> dict:
    """Content Posting API (direct upload). التطبيق لازم يكون متعاد تدقيقه من تيك توك."""
    from . import tiktok_oauth
    t = cfg["publish"]["tiktok"]
    token, terr = tiktok_oauth.ensure_token(cfg)
    if not token:
        return {"ok": False, "url": None, "error": "تيك توك مش مربوط: " + (terr or "اربط الحساب")}
    size = os.path.getsize(video)
    # في وضع الساندبوكس (قبل اعتماد التطبيق) مفيش سكوب video.publish — بنرفع كمسودة
    draft = os.environ.get("TT_TIKTOK_DRAFT", "").strip().lower() in ("1", "true", "yes")
    endpoint = ("inbox/video/init/" if draft else "video/init/")
    body = {"source_info": {"source": "FILE_UPLOAD", "video_size": size,
                            "chunk_size": size, "total_chunk_count": 1}}
    if not draft:
        body["post_info"] = {"title": caption[:2200],
                             "privacy_level": t.get("privacy_level", "PUBLIC_TO_EVERYONE"),
                             "disable_comment": False, "disable_duet": False, "disable_stitch": False}
    try:
        init = requests.post(
            "https://open.tiktokapis.com/v2/post/publish/" + endpoint,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
            json=body,
            timeout=60)
        init.raise_for_status()
        data = init.json().get("data", {})
        url, pid = data.get("upload_url"), data.get("publish_id")
        if not url:
            return {"ok": False, "url": None, "error": f"رد تيك توك غير متوقع: {init.text[:300]}"}
        with open(video, "rb") as fh:
            up = requests.put(url, data=fh, headers={"Content-Type": "video/mp4",
                                                     "Content-Range": f"bytes 0-{size - 1}/{size}"},
                              timeout=1800)
        up.raise_for_status()
        note = ("اترفع كمسودة (Draft) في حساب تيك توك — تظهر في صندوق المسودات"
                if draft else "تيك توك بيعالج الفيديو، الحالة بتظهر في حسابك بعد دقائق")
        return {"ok": True, "url": None, "error": None, "publish_id": pid,
                "draft": draft, "note": note}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "url": None, "error": str(exc)[:400]}


def publish_all(project_dir: Path, platforms: list[str], cfg: dict) -> dict:
    pd = Path(project_dir)
    man = json.loads((pd / "manifest.json").read_text("utf-8"))
    caps = man["captions"]
    long_v = pd / "out" / "long.mp4"
    short_v = pd / "out" / "short.mp4"
    thumb = pd / "cards" / "thumbnail.jpg"
    results = {}
    if "youtube" in platforms:
        r = upload_youtube(long_v, caps["youtube"]["title"], caps["youtube"]["description"],
                           caps["youtube"]["tags"], cfg, thumb)
        results["youtube_long"] = r
        r2 = upload_youtube(short_v, f"{man['title']} #Shorts", caps["youtube"]["description"],
                            caps["youtube"]["tags"], cfg)
        results["youtube_short"] = r2
    if "facebook" in platforms:
        # لو المشروع شورت بس: ننشر ملف فيسبوك بتاع الشورت، مش اللونج
        fb_v = pd / "out" / "short_facebook.mp4"
        if not long_v.exists() and fb_v.exists():
            fb_v = fb_v
        else:
            fb_v = long_v
        results["facebook"] = upload_facebook(fb_v, caps["facebook"]["caption"], cfg)
    if "tiktok" in platforms:
        results["tiktok"] = upload_tiktok(short_v, caps["tiktok"]["caption"], cfg)
    (pd / "publish_result.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), "utf-8")
    return results


# ------------------------------------------------------------------ فحص حقيقي ليوتيوب
def youtube_selftest(cfg: dict, seconds: int = 2) -> dict:
    """يرفع فيديو تجريبي صغير (private) على القناة ويورجّع رقمه — للتحقق من الرفع فعليًا."""
    import subprocess
    import tempfile
    if not youtube_ready(cfg):
        return {"ok": False, "error": "توكنز يوتيوب غير مسجلة"}
    tmp = Path(tempfile.mkdtemp(prefix="yttest-"))
    video = tmp / "selftest.mp4"
    cmd = ["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=0x0B1220:s=640x360:d={seconds}",
           "-vf", "drawtext=text='technotech selftest':fontcolor=white:fontsize=28:x=(w-text_w)/2:y=(h-text_h)/2",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-t", str(seconds), str(video)]
    try:
        subprocess.run(cmd, check=True, capture_output=True, timeout=120)
    except Exception:
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=0x0B1220:s=640x360:d={seconds}",
                        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-t", str(seconds), str(video)],
                       check=True, capture_output=True, timeout=120)
    res = upload_youtube(video, "technotech selftest", "upload test from the deployed app",
                         ["selftest"], cfg, privacy="private")
    res["bytes"] = os.path.getsize(video) if video.exists() else 0
    return res


def youtube_delete(video_id: str, cfg: dict) -> dict:
    if not youtube_ready(cfg):
        return {"ok": False, "error": "توكنز يوتيوب غير مسجلة"}
    try:
        token = _yt_token(cfg)
        r = requests.delete("https://www.googleapis.com/youtube/v3/videos",
                            params={"id": video_id}, headers={"Authorization": f"Bearer {token}"},
                            timeout=60)
        if r.status_code >= 400:
            return {"ok": False, "status": r.status_code, "error": r.text[:300]}
        return {"ok": True, "deleted": video_id, "status": r.status_code}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}


def youtube_verify(video_id: str, cfg: dict) -> dict:
    """يقرأ الفيديو من YouTube API نفسه: العنوان، حالة الخصوصية، والقناة."""
    if not youtube_ready(cfg):
        return {"ok": False, "error": "توكنز يوتيوب غير مسجلة"}
    try:
        token = _yt_token(cfg)
        r = requests.get("https://www.googleapis.com/youtube/v3/videos",
                         params={"part": "snippet,status", "id": video_id},
                         headers={"Authorization": f"Bearer {token}"}, timeout=60)
        if r.status_code >= 400:
            return {"ok": False, "status": r.status_code, "error": r.text[:300]}
        items = r.json().get("items") or []
        if not items:
            return {"ok": True, "exists": False, "id": video_id}
        it = items[0]
        return {"ok": True, "exists": True, "id": it.get("id"),
                "title": it["snippet"].get("title"),
                "channel": it["snippet"].get("channelTitle"),
                "channel_id": it["snippet"].get("channelId"),
                "privacy": (it.get("status") or {}).get("privacyStatus"),
                "upload_status": (it.get("status") or {}).get("uploadStatus")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc)[:300]}
