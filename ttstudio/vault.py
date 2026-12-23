"""أرشيف المشاريع: الفيديوهات بتفضل موجودة بعد أي إعادة تشغيل للسيرفر.

المشكلة: على الاستضافة المجانية القرص مؤقت — أي restart أو rebuild بيمسح
`projects/`. الحل: بعد كل رندر بنرفع ملفات المشروع على مخزن دائم، ولو الملف
مش موجود محليًا بننزّله من المخزن وقت الطلب.

المخزن بيتحدد من متغيرات البيئة:

  TT_ARCHIVE=hf       مستودع بيانات خاص على Hugging Face (مجاني، من غير كارت)
  TT_ARCHIVE=disk     مجلد على قرص دائم (للاختبار أو لسيرفر عنده قرص)
  (فاضي)              الأرشيف مقفول — التطبيق شغال زي الأول

  TT_ARCHIVE_REPO=<user>/<dataset>   اسم المستودع على HF (خاص)
  TT_ARCHIVE_DIR=/data/archive       مسار مجلد الـ disk
  HF_TOKEN أو TT_HF_TOKEN            توكن Hugging Face (Secret على الـ Space)

ملفات المشروع اللي بتترفع: الفيديوهات (لونج/شورت + المعاينات)، الكروت،
المانيفست، الكابشن، السكربت، ونتيجة النشر. مش بنرفع الصور الخام ولا ملفات
العمل المؤقتة.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
from pathlib import Path

STATE_FILE = "archive.json"
LOCK = threading.Lock()

KEEP_DIRS = ("out", "cards")
KEEP_ROOT = ("manifest.json", "captions.json", "spec.json", "script.json", "prep.json",
             "status.json", "publish_result.json")


# --------------------------------------------------------------------- الواجهة
class Backend:
    name = "none"

    def put(self, key: str, path: Path) -> None:
        raise NotImplementedError

    def get(self, key: str, dest: Path) -> bool:
        raise NotImplementedError

    def listing(self) -> list[dict]:
        raise NotImplementedError

    def describe(self) -> dict:
        return {"backend": self.name}


class DiskBackend(Backend):
    """مجلد على قرص دائم — نفس فكرة السحابة لكن محلي (بيستخدم في الاختبار)."""

    name = "disk"

    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def put(self, key: str, path: Path) -> None:
        dest = self.root / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dest)

    def get(self, key: str, dest: Path) -> bool:
        src = self.root / key
        if not src.exists():
            return False
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dest)
        return True

    def listing(self) -> list[dict]:
        out = []
        for f in self.root.rglob("*"):
            if f.is_file():
                out.append({"key": str(f.relative_to(self.root)), "bytes": f.stat().st_size})
        return out

    def describe(self) -> dict:
        total = sum(i["bytes"] for i in self.listing())
        return {"backend": self.name, "path": str(self.root), "files": len(self.listing()),
                "bytes": total}


class HFBackend(Backend):
    """مستودع بيانات خاص على Hugging Face — مجاني ومن غير كارت."""

    name = "hf"

    def __init__(self, repo: str, token: str, revision: str = "main"):
        from huggingface_hub import HfApi  # استيراد مؤجل عشان التطبيق يشتغل من غيره
        self.repo = repo
        self.token = token
        self.revision = revision
        self.api = HfApi(token=token)

    def put(self, key: str, path: Path) -> None:
        self.api.upload_file(path_or_fileobj=str(path), path_in_repo=key, repo_id=self.repo,
                             repo_type="dataset", revision=self.revision,
                             commit_message=f"archive: {key}")

    def get(self, key: str, dest: Path) -> bool:
        from huggingface_hub import hf_hub_download
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            p = hf_hub_download(repo_id=self.repo, filename=key, repo_type="dataset",
                                revision=self.revision, token=self.token, local_dir=str(dest.parent))
        except Exception:  # noqa: BLE001
            return False
        got = Path(p)
        if got != dest and got.exists():
            shutil.move(str(got), str(dest))
        return dest.exists()

    def listing(self) -> list[dict]:
        files = self.api.list_repo_files(repo_id=self.repo, repo_type="dataset",
                                         revision=self.revision)
        return [{"key": f} for f in files]

    def describe(self) -> dict:
        return {"backend": self.name, "repo": self.repo, "private": True}


def backend() -> Backend | None:
    kind = os.environ.get("TT_ARCHIVE", "").strip().lower()
    if not kind:
        return None
    try:
        if kind == "disk":
            d = os.environ.get("TT_ARCHIVE_DIR", "").strip()
            if not d:
                return None
            return DiskBackend(Path(d))
        if kind == "hf":
            repo = os.environ.get("TT_ARCHIVE_REPO", "").strip()
            token = (os.environ.get("HF_TOKEN") or os.environ.get("TT_HF_TOKEN") or "").strip()
            if not repo or not token:
                return None
            return HFBackend(repo, token)
    except Exception:  # noqa: BLE001
        return None
    return None


def enabled() -> bool:
    return backend() is not None


# --------------------------------------------------------------------- الملفات
def project_files(pd: Path) -> list[Path]:
    files: list[Path] = []
    for name in KEEP_ROOT:
        f = pd / name
        if f.exists() and f.is_file():
            files.append(f)
    for d in KEEP_DIRS:
        base = pd / d
        if base.exists():
            files.extend(sorted(f for f in base.iterdir() if f.is_file()))
    return files


def _state_path(pd: Path) -> Path:
    return pd / STATE_FILE


def local_state(pid: str, projects: Path) -> dict:
    """حالة المشروع محليًا: موجود ولا ناقص، وإيه اللي على السحابة."""
    pd = projects / pid
    st = {"id": pid, "local": pd.is_dir(), "files": 0, "bytes": 0, "archived": False,
          "archived_at": "", "missing": []}
    if pd.is_dir():
        files = project_files(pd)
        st["files"] = len(files)
        st["bytes"] = sum(f.stat().st_size for f in files)
        for name in ("out/long.mp4", "out/short.mp4"):
            if not (pd / name).exists():
                st["missing"].append(name)
        meta = _state_path(pd)
        if meta.exists():
            try:
                m = json.loads(meta.read_text("utf-8"))
                st["archived"] = bool(m.get("archived"))
                st["archived_at"] = m.get("at", "")
                st["remote_files"] = m.get("files", 0)
                st["remote_bytes"] = m.get("bytes", 0)
            except Exception:  # noqa: BLE001
                pass
    st["state"] = ("محلي وسحابي" if st["archived"] and st["files"] else
                   "سحابي بس" if st["archived"] else
                   "محلي بس" if st["files"] else "ناقص")
    return st


def push(projects: Path, pid: str, only: list[str] | None = None) -> dict:
    """رفع ملفات المشروع للمخزن الدائم.

    only: مسارات نسبية محددة (زي ملفات المعاينة اللي بتتعمل بعد الرندر).
    """
    b = backend()
    if b is None:
        return {"ok": False, "error": "الأرشيف مش متظبط",
                "fix": "ظبط TT_ARCHIVE و TT_ARCHIVE_REPO و HF_TOKEN"}
    pd = projects / pid
    if not pd.is_dir():
        return {"ok": False, "error": "المشروع مش موجود محليًا"}
    files = project_files(pd)
    if only:
        files = [pd / rel for rel in only if (pd / rel).exists()]
    if not files:
        return {"ok": False, "error": "مفيش ملفات تترفع"}
    uploaded, total, failed = [], 0, []
    for f in files:
        key = f"{pid}/{f.relative_to(pd).as_posix()}"
        try:
            b.put(key, f)
            uploaded.append(key)
            total += f.stat().st_size
        except Exception as exc:  # noqa: BLE001
            failed.append({"key": key, "error": str(exc)[:200]})
    prev = {}
    if only and _state_path(pd).exists():
        try:
            prev = json.loads(_state_path(pd).read_text("utf-8"))
        except Exception:  # noqa: BLE001
            prev = {}
    meta = {"archived": bool(uploaded) or bool(prev.get("archived")),
            "at": time.strftime("%Y-%m-%d %H:%M"), "backend": b.name,
            "files": len(uploaded) + int(prev.get("files", 0) if only else 0),
            "bytes": total + int(prev.get("bytes", 0) if only else 0)}
    if failed:
        meta["failed"] = len(failed)
    with LOCK:
        _state_path(pd).write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
    return {"ok": bool(uploaded) and not failed, "uploaded": len(uploaded),
            "bytes": total, "failed": failed, "meta": meta}


def pull(projects: Path, pid: str, force: bool = False) -> dict:
    """تنزيل ملفات المشروع من المخزن (بعد ما القرص المحلي ضاع)."""
    b = backend()
    if b is None:
        return {"ok": False, "error": "الأرشيف مش متظبط"}
    pd = projects / pid
    wanted = [f"{pid}/{name}" for name in KEEP_ROOT]
    keys = [f"{pid}/out/long.mp4", f"{pid}/out/short.mp4",
            f"{pid}/out/long_preview.mp4", f"{pid}/out/short_preview.mp4",
            f"{pid}/cards/thumbnail.jpg"]
    try:
        remote = {i["key"] for i in b.listing()}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"مش قادر أقرا قائمة الأرشيف: {exc}"}
    if not any(k.startswith(f"{pid}/") for k in remote):
        return {"ok": False, "restored": 0, "missing": [],
                "error": "المشروع ده مش موجود في الأرشيف"}
    pd.mkdir(parents=True, exist_ok=True)
    # نزّل كل حاجة تحت المشروع في الأرشيف (مش قائمة ثابتة) عشان الاسترجاع ما ينقصش ملف
    keys += sorted(k for k in remote if k.startswith(f"{pid}/"))
    got, missing = [], []
    for key in dict.fromkeys(keys):
        if key not in remote:
            if key in wanted or "preview" not in key:
                missing.append(key)
            continue
        dest = pd / key.split("/", 1)[1]
        if dest.exists() and not force:
            got.append(key)
            continue
        try:
            if b.get(key, dest):
                got.append(key)
            else:
                missing.append(key)
        except Exception:  # noqa: BLE001
            missing.append(key)
    if got:
        meta = {"archived": True, "at": time.strftime("%Y-%m-%d %H:%M"),
                "backend": b.name, "files": len(got),
                "bytes": sum((pd / k.split("/", 1)[1]).stat().st_size
                             for k in got if (pd / k.split("/", 1)[1]).exists())}
        with LOCK:
            _state_path(pd).write_text(json.dumps(meta, ensure_ascii=False, indent=2), "utf-8")
    return {"ok": bool(got), "restored": len(got), "missing": missing}


def remote_projects(b: "Backend") -> dict:
    """المشاريع اللي في الأرشيف بس (بعد ما القرص المحلي ضاع)."""
    out: dict = {}
    try:
        for item in b.listing():
            key = item.get("key", "")
            if "/" not in key:
                continue
            pid, _, rest = key.partition("/")
            if not pid or pid.startswith("_"):
                continue
            rec = out.setdefault(pid, {"files": 0, "bytes": 0})
            rec["files"] += 1
            rec["bytes"] += int(item.get("bytes") or 0)
    except Exception:  # noqa: BLE001
        return {}
    return out


def overview(projects: Path) -> dict:
    b = backend()
    items = []
    seen = set()
    for d in sorted(projects.iterdir(), reverse=True):
        if not d.is_dir() or d.name.startswith("_"):
            continue
        seen.add(d.name)
        st = local_state(d.name, projects)
        man = {}
        if (d / "manifest.json").exists():
            try:
                man = json.loads((d / "manifest.json").read_text("utf-8"))
            except Exception:  # noqa: BLE001
                man = {}
        st["title"] = man.get("title") or d.name
        items.append(st)
    if b is not None:
        for pid, rec in sorted(remote_projects(b).items(), reverse=True):
            if pid in seen:
                continue
            items.append({"id": pid, "title": pid, "local": False, "files": 0,
                          "bytes": 0, "archived": True, "archived_at": "",
                          "remote_files": rec["files"], "remote_bytes": rec["bytes"],
                          "missing": ["out/long.mp4", "out/short.mp4"],
                          "state": "سحابي بس"})
    return {"enabled": b is not None, "backend": b.describe() if b else None, "items": items}


def ensure_local(projects: Path, pid: str, sub: str) -> dict:
    """لو الملف مطلوب ومش موجود، نجيبه من الأرشيف قبل ما نخدمه."""
    target = projects / pid / sub
    if target.exists():
        return {"ok": True, "restored": False}
    if backend() is None:
        return {"ok": False, "error": "الملف مش موجود على السيرفر والأرشيف مش متظبط",
                "fix": "ظبط الأرشيف من الإعدادات"}
    res = pull(projects, pid)
    return {"ok": target.exists(), "restored": res.get("restored", 0),
            "missing": res.get("missing", [])}
