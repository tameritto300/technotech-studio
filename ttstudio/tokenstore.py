"""توكنز النشر بتتحفظ في الأرشيف عشان تعيش بعد أي restart أو ديبلوي.

ريندر (الخطة المجانية) بيمسح القرص مع كل تشغيل، فـ config.json بيضيع.
هنا بناخد نسخة من توكنز النشر ونرفعها على الأرشيف، وبنرجّعها وقت التشغيل
لو الملف ضاع.
"""
from __future__ import annotations

import json
import tempfile
import time
from pathlib import Path

KEY = "auth/publish.json"

PATHS = [
    ("publish", "facebook", "page_id"),
    ("publish", "facebook", "page_access_token"),
    ("publish", "youtube", "client_id"),
    ("publish", "youtube", "client_secret"),
    ("publish", "youtube", "refresh_token"),
    ("publish", "tiktok", "client_key"),
    ("publish", "tiktok", "client_secret"),
    ("publish", "tiktok", "access_token"),
    ("publish", "tiktok", "refresh_token"),
    ("publish", "tiktok", "expires_at"),
    ("publish", "tiktok", "open_id"),
]


def _get(cfg: dict, path: tuple) -> object:
    node = cfg
    for k in path[:-1]:
        if not isinstance(node.get(k), dict):
            return ""
        node = node[k]
    return node.get(path[-1], "")


def _set(cfg: dict, path: tuple, value) -> None:
    node = cfg
    for k in path[:-1]:
        node = node.setdefault(k, {})
        if not isinstance(node, dict):
            return
    node[path[-1]] = value


def snapshot(cfg: dict) -> dict:
    return {"/".join(p): _get(cfg, p) for p in PATHS}


def save(cfg: dict) -> bool:
    """نرفع نسخة من التوكنز على الأرشيف."""
    data = {k: v for k, v in snapshot(cfg).items() if v}
    if not data:
        return False
    data["at"] = time.strftime("%Y-%m-%d %H:%M")
    try:
        from . import vault as vaultmod
        b = vaultmod.backend()
        if b is None:
            return False
        tmp = Path(tempfile.gettempdir()) / "tt_publish_tokens.json"
        tmp.write_text(json.dumps(data, ensure_ascii=False), "utf-8")
        b.put(KEY, tmp)
        return True
    except Exception:  # noqa: BLE001
        return False


def restore(cfg: dict) -> list[str]:
    """نرجّع أي توكن ناقص من الأرشيف. يرجّع المسارات اللي اترجعت."""
    try:
        from . import vault as vaultmod
        b = vaultmod.backend()
        if b is None:
            return []
        tmp = Path(tempfile.gettempdir()) / "tt_publish_tokens_pull.json"
        if not b.get(KEY, tmp):
            return []
        data = json.loads(tmp.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return []
    fixed = []
    for p in PATHS:
        key = "/".join(p)
        val = data.get(key)
        if not val:
            continue
        if str(_get(cfg, p) or "").strip():
            continue
        _set(cfg, p, val)
        fixed.append(key)
    if fixed:
        from . import config as cfgmod
        cfgmod.save_config(cfg)
    return fixed
