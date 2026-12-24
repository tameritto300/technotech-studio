"""حالة التطبيق (المراجعة، موافقة الكروت، الطابور، الجروبات) بتتحفظ في الأرشيف.

نفس مشكلة التوكنز: ريندر بيمسح القرص مع كل تشغيل، فـ data/state.json بيضيع،
والمستخدم يلاقي نفسه لازم يوافق على الفيديو ويراجع الكروت تاني. هنا بنرفع
نسخة من الحالة المهمة على الأرشيف، ووقت التشغيل بنكمّل أي حاجة ناقصة محليًا.
"""
from __future__ import annotations

import json
import tempfile
import threading
import time
from pathlib import Path

KEY = "auth/state.json"

DICTS = ("review", "cards_ok", "explicit")
LISTS = ("queue", "groups", "posts")

_lock = threading.Lock()
_restoring = False
_last_push = 0.0
_push_thread: threading.Thread | None = None


def snapshot(data: dict) -> dict:
    out: dict = {}
    for k in DICTS:
        out[k] = dict(data.get(k) or {})
    for k in LISTS:
        out[k] = list(data.get(k) or [])
    return out


def _merge(local: dict, arch: dict) -> list[str]:
    """بنكمّل الناقص محليًا من الأرشيف من غير ما نلمس اللي موجود."""
    changed = []
    for k in DICTS:
        cur = local.setdefault(k, {})
        for pid, val in (arch.get(k) or {}).items():
            if pid not in cur:
                cur[pid] = val
                changed.append(f"{k}/{pid}")
    for k in LISTS:
        cur = local.setdefault(k, [])
        have = {i.get("id") for i in cur if isinstance(i, dict)}
        for item in arch.get(k) or []:
            if isinstance(item, dict) and item.get("id") not in have:
                cur.append(item)
                changed.append(f"{k}/{item.get('id')}")
    return changed


def restore() -> list[str]:
    """بنرجّع الحالة الناقصة من الأرشيف. يرجّع قائمة اللي اترجع."""
    global _restoring
    try:
        from . import vault as vaultmod
        b = vaultmod.backend()
        if b is None:
            return []
        tmp = Path(tempfile.gettempdir()) / "tt_state_pull.json"
        if not b.get(KEY, tmp):
            return []
        arch = json.loads(tmp.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        return []
    from . import store
    with store.LOCK:
        data = store.load()
        changed = _merge(data, arch)
        if not changed:
            return []
        _restoring = True
        try:
            store.save(data)
        finally:
            _restoring = False
    return changed


def save(data: dict, force: bool = False) -> bool:
    """بنرفع نسخة من الحالة على الأرشيف (في الخلفية، مرة كل شوية)."""
    global _last_push, _push_thread
    if _restoring:
        return False
    now = time.time()
    with _lock:
        if not force and now - _last_push < 5:
            return False
        _last_push = now
    payload = snapshot(data)
    payload["at"] = time.strftime("%Y-%m-%d %H:%M")
    try:
        from . import vault as vaultmod
        if vaultmod.backend() is None:
            return False
    except Exception:  # noqa: BLE001
        return False

    def _work() -> None:
        try:
            from . import vault as vaultmod
            b = vaultmod.backend()
            if b is None:
                return
            tmp = Path(tempfile.gettempdir()) / "tt_state_push.json"
            tmp.write_text(json.dumps(payload, ensure_ascii=False), "utf-8")
            b.put(KEY, tmp)
        except Exception:  # noqa: BLE001
            pass

    _push_thread = threading.Thread(target=_work, daemon=True, name="state-archive")
    _push_thread.start()
    return True
