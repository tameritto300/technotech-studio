"""إعدادات تطبيق تكنو تك ستوديو."""
from __future__ import annotations

import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = Path(os.environ.get("TT_CONFIG", ROOT / "config.json"))

DEFAULTS = {
    "channel": {
        "name": "تكنو تك",
        "tagline": "أحدث أخبار التقنية",
        "youtube": "@mobitechphon",
        "tiktok": "@technotech.eg",
        "facebook": "technotech.eg",
    },
    "voice": {
        "provider": "edge",          # edge | gtts
        "name": "ar-EG-ShakirNeural",
        "rate": "+8%",
        "volume": "+0%",
    },
    "llm": {
        "enabled": False,
        "base_url": "https://api.openai.com/v1",
        "api_key": "",
        "model": "gpt-4o-mini",
    },
    "search": {
        "provider": "google_news_rss",  # google_news_rss | tavily
        "api_key": "",
    },
    "render": {
        "fps": 25,
        "long_size": [1920, 1080],
        "short_size": [1080, 1920],
        "pad_seconds": 0.35,
        "kenburns_zoom": 0.10,
        "whoosh_volume": 0.35,
    },
    "publish": {
        "youtube": {
            "client_id": "",
            "client_secret": "",
            "refresh_token": "",
            "privacy": "public",
            "category_id": "28",
            "made_for_kids": False,
        },
        "tiktok": {
            "access_token": "",
            "refresh_token": "",
            "expires_at": 0,
            "open_id": "",
            "client_key": "",
            "client_secret": "",
            "privacy_level": "PUBLIC_TO_EVERYONE",
        },
        "facebook": {
            "page_id": "",
            "page_access_token": "",
        },
    },
    "ui": {
        "theme": "dark",       # dark | light | system
        "accent": "#00e2ff",
        "font": "Cairo",       # Cairo | Tajawal | Almarai | NotoKufi
        "size": "medium",      # small | medium | large | xlarge
    },
    "security": {
        "pin_enabled": False,
        "pin_hash": "",
        "backup_daily": True,
        "retry_attempts": 3,
    },
    "paths": {
        "photos": "assets/photos",
        "logo": "assets/logo.png",
    },
}


def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in (over or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def load_config() -> dict:
    cfg = json.loads(json.dumps(DEFAULTS))
    if CONFIG_PATH.exists():
        try:
            cfg = _merge(cfg, json.loads(CONFIG_PATH.read_text("utf-8")))
        except Exception as exc:  # ملف إعدادات تالف لا يوقف التطبيق
            print(f"[config] تعذر قراءة {CONFIG_PATH}: {exc}")
    # فك تشفير التوكنز (الملف بيتخزن مشفر)
    from . import secure as _secure
    cfg = _secure.decrypt_config(cfg)

    # متغيرات بيئة تتفوق على الملف (مفيدة لويندوز)
    env_map = {
        "TT_LLM_KEY": ("llm", "api_key"),
        "TT_LLM_MODEL": ("llm", "model"),
        "TT_LLM_BASE": ("llm", "base_url"),
        "TT_YT_CLIENT_ID": ("publish", "youtube", "client_id"),
        "TT_YT_CLIENT_SECRET": ("publish", "youtube", "client_secret"),
        "TT_YT_REFRESH": ("publish", "youtube", "refresh_token"),
        "TT_FB_PAGE_ID": ("publish", "facebook", "page_id"),
        "TT_FB_TOKEN": ("publish", "facebook", "page_access_token"),
        "TT_TIKTOK_TOKEN": ("publish", "tiktok", "access_token"),
        "TT_TIKTOK_CLIENT_KEY": ("publish", "tiktok", "client_key"),
        "TT_TIKTOK_CLIENT_SECRET": ("publish", "tiktok", "client_secret"),
        "TT_TIKTOK_REFRESH": ("publish", "tiktok", "refresh_token"),
    }
    for env, path in env_map.items():
        val = os.environ.get(env)
        if not val:
            continue
        node = cfg
        for key in path[:-1]:
            node = node[key]
        # القيمة اللي اتكتبت في الإعدادات من الواجهة تتقدّم على متغير البيئة
        if str(node.get(path[-1]) or "").strip():
            continue
        node[path[-1]] = val
    if cfg["llm"].get("api_key"):
        cfg["llm"]["enabled"] = True
    return cfg


def save_config(cfg: dict) -> None:
    from . import secure as _secure
    safe = _secure.encrypt_config(json.loads(json.dumps(cfg)))
    CONFIG_PATH.write_text(json.dumps(safe, ensure_ascii=False, indent=2), "utf-8")


def project_root() -> Path:
    p = ROOT / "projects"
    p.mkdir(parents=True, exist_ok=True)
    return p


def asset(path_key: str, cfg: dict) -> Path:
    p = Path(cfg["paths"][path_key])
    return p if p.is_absolute() else ROOT / p
