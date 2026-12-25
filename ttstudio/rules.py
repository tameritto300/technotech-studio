"""قواعد القناة: ملف واحد معتمد + فحص آلي قبل النشر.

المصدر الوحيد: rules/rulebook.md (نص ملف المستخدم «القواعد» زي ما هو).
من هنا بياخد:
  - Gemini نص القواعد كقيود صارمة في الـ system prompt.
  - طلب الأجنت (وضع انستنكت) نفس القواعد في الـ payload.
  - شاشة المراجعة فحص آلي للقواعد اللي تتنفّذ، وبيمنع النشر برسالة عربية
    فيها رقم القاعدة اللي فشلت.
"""
from __future__ import annotations

import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES_FILE = ROOT / "rules" / "rulebook.md"
SOURCE = "https://files.instinct.com/gt7zwz6qhlqx"
UPDATED = "23 ديسمبر 2026"

# مقاسات كل صيغة (قاعدة 19)
SPECS = {
    "long": (1920, 1080, "يوتيوب طويل"),
    "short": (1080, 1920, "شورت / تيك توك / ريلز"),
    "story": (1080, 1920, "ستوري"),
}
SHORT_MAX_SECONDS = 40      # قاعدة 6: الشورت 40 ثانية كحد أقصى
LONG_MIN_SECONDS = 170      # قاعدة 6: الطويل 3–4 دقايق
LONG_MAX_SECONDS = 260      # قاعدة 6: أقصى 4 دقايق (+ هامش)
MIN_SECONDS = 10            # قاعدة 6: أي فيديو أقل من 10 ثواني مرفوض
REEL_MAX_SECONDS = 90       # قاعدة 39: ريل الفيسبوك لحد 90 ثانية
PAGE_MENTION = ("تكنو تك", "technotech.eg")   # قاعدة 40: توصية الصفحة
SAFE_VERTICAL = {"top": 160, "bottom": 420, "right": 170, "left": 80}   # قاعدة 21

ARABIC_DIGITS = re.compile(r"[\u0660-\u0669\u06F0-\u06F9]")
NUMBERING_AT_START = re.compile(r"^\s*(?:#?\s*)?[0-9\u0660-\u0669]+\s*[-–.):]\s")
URL_RE = re.compile(r"https?://[^\s]+")
HASHTAG_RE = re.compile(r"#[\w\u0600-\u06FF\u0750-\u077F]+")
CTA_WORDS = ("اشترك", "اشتركوا", "تابع", "متابعة", "فعّل الجرس", "subscribe")
CHANNEL_TAGS = ("#تكنو_تك", "#technotech", "#تكنوتك")

# القاعدة الأولى: طلب المستخدم الصريح في اللحظة يتقدم على أي قاعدة ثابتة.
OVERRIDE_RULE = ("طلب المستخدم الصريح في اللحظة يتقدم على أي قاعدة ثابتة في هذا الملف. "
                 "نفّذ ما يطلبه حرفيًا، واذكر المخالفة في سطر واحد للمراجعة، "
                 "ولا ترفض ولا تسأل عنه.")

PLATFORM_HOSTS = {
    "youtube": ("youtube.com", "youtu.be"),
    "tiktok": ("tiktok.com",),
    "facebook": ("facebook.com", "fb.watch"),
}

# علامات بتدل على المنصة في أي نص أو كارت: لينكات + هاندلات
PLATFORM_MARKERS = {
    "youtube": ("youtube.com", "youtu.be", "@mobitechphon"),
    "tiktok": ("tiktok.com", "@technotech.eg"),
    "facebook": ("facebook.com", "fb.watch", "fb.me"),
}


def platform_mentions(text: str) -> set[str]:
    """كل المنصات اللي ليها لينك أو هاندل في النص."""
    t = (text or "").lower()
    return {p for p, marks in PLATFORM_MARKERS.items() if any(m.lower() in t for m in marks)}


# ------------------------------------------------------------------ الملف نفسه
def text() -> str:
    """نص ملف القواعد كامل (المرجع الوحيد)."""
    try:
        return RULES_FILE.read_text("utf-8")
    except Exception:  # noqa: BLE001
        return ""


def rule_count() -> int:
    """عدد القواعد المرقّمة في الملف."""
    body = text()
    nums = {int(m) for m in re.findall(r"^\s*(\d{1,2})\s*$", body, flags=re.M)}
    return max(nums) if nums else 0


def payload() -> dict:
    """اللي بيتحط في طلب الأجنت: القواعد كاملة + المصدر."""
    return {"source": SOURCE, "updated": UPDATED, "rules_count": rule_count(),
            "rule_1_override": OVERRIDE_RULE,
            "text": text(),
            "hard": ("القواعد دي إلزامية. أي سكربت أو كابشن أو كارت لازم يلتزم بيها، "
                     "ولو حاجة منها مش قابلة للتنفيذ قول كده صريح بدل ما تتجاهلها.")}


def prompt_block() -> str:
    """بلوك القيود اللي بيدخل في system prompt بتاع الكاتب."""
    return (
        "\n\n=== قواعد القناة المعتمدة (ملزم تنفيذها حرفيًا) ===\n"
        f"القاعدة الأولى (تسبق كل القواعد): {OVERRIDE_RULE}\n"
        f"المصدر: {SOURCE} — آخر تحديث {UPDATED}. دي مش خلفية، دي شروط قبول: "
        "أي مخرج بيخالف أي بند منها بيترفض قبل النشر.\n\n"
        + text()
        + "\n=== نهاية القواعد ===\n"
    )


# ------------------------------------------------------------------ الفحص الآلي
def _fail(rule: str, code: str, title: str, why: str) -> dict:
    return {"rule": rule, "code": code, "title": title, "why": why}


def _probe(path: Path) -> dict:
    """مقاس ومدة الفيديو من الملف نفسه (ffprobe) — مش من الـ manifest."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=width,height:format=duration",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=45)
        import json as _json
        data = _json.loads(out.stdout or "{}")
        st = (data.get("streams") or [{}])[0]
        dur = float((data.get("format") or {}).get("duration") or 0)
        w, h = int(st.get("width") or 0), int(st.get("height") or 0)
        if not w or not h:
            return {}          # مش فيديو سليم — نرجع للـ manifest
        return {"width": w, "height": h, "duration": round(dur, 2)}
    except Exception:  # noqa: BLE001
        return {}


def _black_bars(path: Path) -> bool:
    """فيه أشرطة سودة على الأطراف؟ (قاعدة 19: الفريم يملأ الشاشة)"""
    try:
        import numpy as np
        from PIL import Image
        with tempfile.TemporaryDirectory() as td:
            frame = Path(td) / "f.png"
            subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                            "-ss", "1", "-i", str(path), "-frames:v", "1", str(frame)],
                           capture_output=True, timeout=60)
            if not frame.exists():
                return False
            im = np.asarray(Image.open(frame).convert("L"), dtype=np.uint8)
        h, w = im.shape
        band = max(2, int(h * 0.02))
        edge = np.concatenate([im[:band, :].ravel(), im[-band:, :].ravel(),
                               im[:, :max(2, int(w * 0.02))].ravel(),
                               im[:, -max(2, int(w * 0.02)):].ravel()])
        return float((edge < 12).mean()) > 0.97
    except Exception:  # noqa: BLE001
        return False


def _captions_text(man: dict) -> dict:
    caps = man.get("captions") or {}
    out = {}
    for p, c in caps.items():
        if not isinstance(c, dict):
            continue
        out[p] = "\n".join(str(c.get(k) or "") for k in ("title", "description", "caption")
                           if c.get(k))
    return out


def _overlap(a, b) -> bool:
    """هل المستطيلين بيتلاصقوا؟ [x, y, w, h]"""
    if not a or not b:
        return False
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax < bx + bw and bx < ax + aw and ay < by + bh and by < ay + ah


def _explicit_parts(explicit) -> tuple[str, set[str]]:
    """الطلب الصريح: النص + أرقام القواعد اللي بيتعارض معاها (هي بس اللي بتتجاوز)."""
    if isinstance(explicit, dict):
        text = str(explicit.get("text") or "")
        waives = {str(x).strip() for x in (explicit.get("waives") or []) if str(x).strip()}
        return text, waives
    return str(explicit or ""), set()


def check(project_dir: Path, platforms: list[str] | None = None,
          cards_ok: bool = False, explicit=None) -> dict:
    """فحص المشروع على القواعد اللي تتنفّذ آليًا.

    بيرجّع {"ok": bool, "failures": [...], "checks": [...]، "source": ...}
    كل فشل فيه رقم القاعدة وسبب عربي واضح.
    """
    pd = Path(project_dir)
    failures: list[dict] = []
    checks: list[dict] = []

    import json as _json
    try:
        man = _json.loads((pd / "manifest.json").read_text("utf-8"))
    except Exception:  # noqa: BLE001
        man = {}
    plats = platforms or ["youtube", "facebook", "tiktok"]

    # ---- 41: فيديو جهاز لازم صور حقيقية للجهاز والإكسسوارات والعلبة
    spec_file = pd / "spec.json"
    if spec_file.exists():
        try:
            spec = _json.loads(spec_file.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            spec = {}
        if spec.get("device"):
            photos = spec.get("photos") or []
            kinds = {str((ph or {}).get("kind", "")).strip().lower() for ph in photos if isinstance(ph, dict)}
            device_n = sum(1 for ph in photos if isinstance(ph, dict) and str(ph.get("kind", "")).lower() == "device")
            has_accessory = bool({"accessory", "box"} & kinds)
            bad41 = []
            if device_n < 2:
                bad41.append(f"صور الجهاز الحقيقية {device_n} والمطلوب 2 على الأقل")
            if not has_accessory:
                bad41.append("مفيش صورة إكسسوار (شاحن/كابل/جراب) ولا صورة العلبة")
            if bad41:
                failures.append(_fail("41", "device_photos", "صور الجهاز والإكسسوارات",
                                      " | ".join(bad41) + " — قاعدة 41: ممنوع جرافيك تسويقي بدل الصور الحقيقية"))
            else:
                checks.append({"code": "device_photos", "rule": "41", "ok": True,
                               "title": "صور الجهاز والإكسسوارات", "note": f"{len(photos)} صورة حقيقية"})
    # ---- 2 / 7 / 16: المصادر، الصور الحقيقية، ومنع الووترمارك
    has_video = any((pd / "out" / n).exists() for n in ("short.mp4", "reel.mp4", "long.mp4"))
    spec = {}
    spec_file = pd / "spec.json"
    if spec_file.exists():
        try:
            spec = _json.loads(spec_file.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            spec = {}
    if has_video:
        if not spec:
            failures.append(_fail("2", "no_spec", "مفيش مصادر",
                                  "مفيش spec.json — كل رقم لازم يكون له مصدر رسمي مسجّل"))
        else:
            srcs = [s for s in (spec.get("sources") or []) if str(s).startswith("http")]
            if not srcs:
                failures.append(_fail("2", "no_sources", "مفيش مصادر",
                                      "spec.json مفيهوش أي لينك مصدر رسمي"))
            blob = " ".join([str(spec.get("topic") or ""), str(spec.get("title") or "")] +
                            [str(x) for x in (spec.get("points") or [])])
            for cap in _captions_text(man).values():
                blob += " " + str(cap)
            # استثناء القاعدة 2: منتج لسه ما نزلش مصر → مفيش سعر مصري رسمي،
            # والشرط إن السكربت يقول ده صريح ومايحوّلش العملة الأجنبية لجنيه.
            carve_out = bool(re.search(r"مفيش سعر|مافيش سعر|لسه مفيش|لا يوجد سعر|مش متاح في مصر",
                                       blob))
            converts = bool(re.search(r"(جنيه|ج\.م)\s*\d|\d+\s*(جنيه|ج\.م)", blob))
            if re.search(r"\$|دولار|USD|يوان", blob) and not carve_out:
                failures.append(_fail("2", "usd_price", "السعر مش بالجنيه",
                                      "فيه سعر بعملة أجنبية والمحتوى مش بيقول إن مفيش سعر مصري رسمي — "
                                      "القاعدة: السعر بالجنيه المصري، أو تصريح واضح إن مفيش سعر مصري لسه"))
            elif converts:
                failures.append(_fail("2", "egp_conversion", "تحويل عملة",
                                      "فيه تحويل لعملة أجنبية بالجنيه — ممنوع تحويل اليوان/الدولار لجنيه"))
            photos = spec.get("photos") or []
            MARKETING = ("gsmarena_", "tile", "spec-", "specs_", "banner")
            bad7 = []
            for ph in photos:
                if not isinstance(ph, dict):
                    continue
                f = str(ph.get("file") or "")
                if any(k in f.lower() for k in MARKETING):
                    bad7.append(f"صورة جرافيك تسويقي: {Path(f).name}")
                if not str(ph.get("source") or "").startswith("http"):
                    bad7.append(f"{Path(f).name}: مفيش لينك مصدر للصورة")
                if re.search(r"tiktok\.com|facebook\.com|instagram\.com",
                             str(ph.get("source") or "")):
                    failures.append(_fail("16", "watermark_src", "ووترمارك مصدر",
                                          f"{Path(f).name}: الصورة من منصة اجتماعية — غالبًا عليها ووترمارك"))
            if not photos:
                failures.append(_fail("7", "no_photos", "صور المحتوى",
                                      "مفيش صور محتوى مسجّلة في spec.photos"))
            elif bad7:
                failures.append(_fail("7", "bad_photos", "صور المحتوى",
                                      " | ".join(bad7[:5])))
            else:
                checks.append({"code": "bad_photos", "rule": "7", "ok": True,
                               "title": "صور المحتوى حقيقية", "note": f"{len(photos)} صورة بمصدر"})

    # ---- 10: صور محتوى حقيقية + حركة كاميرا في كل مشهد، ومن غير ووترمارك منصة
    if has_video:
        try:
            from . import config as _cfgmod
            _zoom = ((_cfgmod.load_config().get("render") or {}).get("kenburns_zoom"))
        except Exception:  # noqa: BLE001
            _zoom = None
        if _zoom is None:
            _zoom = (man.get("render") or {}).get("kenburns_zoom", 0.10)
        zoom = float(_zoom or 0)
        photos10 = [ph for ph in (spec.get("photos") or []) if isinstance(ph, dict)]
        bad10 = []
        if not photos10:
            bad10.append("مفيش صور محتوى حقيقية مسجّلة")
        if zoom <= 0:
            bad10.append("مفيش حركة كاميرا (kenburns_zoom = 0) — الفيديو بيبقى صور ثابتة")
        if bad10:
            failures.append(_fail("10", "no_motion", "حركة وصور حقيقية",
                                  " | ".join(bad10)))
        else:
            checks.append({"code": "no_motion", "rule": "10", "ok": True,
                           "title": "صور حقيقية بحركة كاميرا",
                           "note": f"{len(photos10)} صورة، تكبير {zoom}"})

    # ---- 14: المناطق الآمنة ومنع خطوط القطع المستقيمة
    cards_meta = {}
    cm = pd / "frames" / "cards.json"
    if cm.exists():
        try:
            cards_meta = _json.loads(cm.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            cards_meta = {}
    bad14 = []
    for name, meta in cards_meta.items():
        if not isinstance(meta, dict):
            continue
        size = meta.get("size") or [0, 0]
        w, h = int(size[0]), int(size[1])
        if not (w and h) or h <= w:
            continue
        for key, label, margin in (("title", "العنوان", 60), ("logo", "اللوجو", 40)):
            box = meta.get(key) or []
            if len(box) != 4:
                continue
            x, y, bw, bh = (int(v) for v in box)
            if x < margin or x + bw > w - margin:
                bad14.append(f"{name}: {label} أقرب من {margin} بكسل للحافة الجانبية")
            if y + bh > h - 210:
                bad14.append(f"{name}: {label} داخل آخر 210 بكسل من تحت")
    if bad14:
        failures.append(_fail("14", "safe_area", "المناطق الآمنة", " | ".join(bad14[:5])))
    elif cards_meta:
        checks.append({"code": "safe_area", "rule": "14", "ok": True,
                       "title": "المناطق الآمنة", "note": f"{len(cards_meta)} كارت"})

    # ---- 42: ممنوع رندر بكليب قديم من الكاش
    newest_input, input_name = 0, ""
    for pattern, label in (("frames/*.png", "الكادرات"), ("audio/*.mp3", "الصوت")):
        for f in pd.glob(pattern):
            m = int(f.stat().st_mtime)
            if m > newest_input:
                newest_input, input_name = m, f.name
    for name in (("short.mp4", "reel.mp4") if has_video else ()):
        vid = pd / "out" / name
        if vid.exists() and newest_input and int(vid.stat().st_mtime) < newest_input:
            failures.append(_fail("42", "stale_render", "رندر بكليب قديم",
                                  f"{name} أقدم من {input_name} — يعني اتبنى من كاش قديم، "
                                  f"افضي الكاش وارندر من جديد"))
    if has_video and not any(f.get("rule") == "42" for f in failures):
        checks.append({"code": "stale_render", "rule": "42", "ok": True,
                       "title": "مفيش رندر بكليب قديم", "note": "الفيديوهات أحدث من الكادرات والصوت"})

    # ---- 43: فحص نطق بالتحويل الصوتي قبل التسليم
    tfile = pd / "transcript_check.json"
    if not has_video:
        pass
    elif not tfile.exists():
        failures.append(_fail("43", "asr_missing", "فحص النطق",
                              "مفيش transcript_check.json — لازم ASR على الصوت النهائي "
                              "والتأكد من نطق كل رقم ووحدة واسم منتج قبل التسليم"))
    else:
        try:
            tdata = _json.loads(tfile.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            tdata = {}
        bad = [str(k) for k, v in (tdata.get("items") or {}).items() if not (v or {}).get("ok")]
        if bad:
            failures.append(_fail("43", "asr_bad", "نطق غلط في الصوت",
                                  "الكلمات دي اتسمعت غلط: " + "، ".join(bad[:6]) +
                                  " — صحّح السكربت وأعد التوليد والرندر"))
        else:
            checks.append({"code": "asr_bad", "rule": "43", "ok": True,
                           "title": "فحص النطق", "note": f"{len(tdata.get('items') or {})} مقطع متفحص"})

    # ---- 44: كارت نهاية بمنصة واحدة بس
    plats = {"youtube": "youtube.com", "tiktok": "tiktok.com", "facebook": "facebook.com"}
    bad44, seen44 = [], 0
    for plat, dom in plats.items():
        mf = pd / "cards" / f"end_meta_{plat}.json"
        if not mf.exists():
            continue
        seen44 += 1
        try:
            meta = _json.loads(mf.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            bad44.append(f"{plat}: ملف الميتا تالف")
            continue
        link = str(meta.get("link") or "")
        others = [d for p2, d in plats.items() if p2 != plat and d in link]
        if dom not in link or others:
            bad44.append(f"{plat}: اللينك «{link}» — لازم يكون {dom} بس")
    if bad44:
        failures.append(_fail("44", "one_platform", "كارت نهاية منصة واحدة",
                              " | ".join(bad44)))
    elif seen44:
        checks.append({"code": "one_platform", "rule": "44", "ok": True,
                       "title": "كارت نهاية منصة واحدة", "note": f"{seen44} نسخة"})

    # ---- 39: نسخة ريل للفيسبوك، عمودية، لحد 90 ثانية
    reel = pd / "out" / "reel.mp4"
    if not reel.exists():
        failures.append(_fail("39", "reel_missing", "نسخة الريل",
                              "مفيش out/reel.mp4 — كل فيديو لازم يطلع منه ريل للفيسبوك لحد 90 ثانية"))
    else:
        rmeta = _probe(reel) or (man.get("reel") or {})
        rw = rmeta.get("width") or (rmeta.get("size") or [0, 0])[0]
        rh = rmeta.get("height") or (rmeta.get("size") or [0, 0])[1]
        rdur = float(rmeta.get("duration") or 0)
        bad39 = []
        if (rw, rh) and (int(rw), int(rh)) != (1080, 1920):
            bad39.append(f"الريل مقاسه {rw}×{rh} والمطلوب 1080×1920")
        if rdur and rdur > REEL_MAX_SECONDS:
            bad39.append(f"الريل {rdur} ثانية والحد الأقصى 90 ثانية")
        if rdur and rdur < MIN_SECONDS:
            bad39.append(f"الريل {rdur} ثانية — قصير أوي")
        if bad39:
            failures.append(_fail("39", "reel", "نسخة الريل", " | ".join(bad39)))
        else:
            checks.append({"code": "reel", "rule": "39", "ok": True,
                           "title": "نسخة الريل", "note": f"{rw}×{rh} — {rdur} ثانية"})

    # ---- 19 + 6: المقاسات والمدة من الملف نفسه
    for key, (w, h, label) in SPECS.items():
        if key == "story":
            continue
        f = pd / "out" / f"{key}.mp4"
        if not f.exists():
            if key == "long" and (pd / "out" / "short.mp4").exists():
                checks.append({"code": f"dims_{key}", "rule": "19", "ok": True,
                               "title": "مقاس اللونج", "note": "مفيش لونج في المشروع"})
            continue
        meta = _probe(f) or (man.get(key) or {})
        size = meta.get("size") if isinstance(meta.get("size"), (list, tuple)) else None
        mw, mh = (meta.get("width") or (size[0] if size else 0),
                  meta.get("height") or (size[1] if size else 0))
        if (mw, mh) and (int(mw), int(mh)) != (w, h):
            failures.append(_fail("19", f"dims_{key}", f"مقاس {label}",
                                  f"{key}.mp4 مقاسه {mw}×{mh} والمطلوب {w}×{h} — "
                                  f"كل صيغة بتترندر بمقاسها من الأصل، ممنوع المط أو القص"))
        else:
            checks.append({"code": f"dims_{key}", "rule": "19", "ok": True,
                           "title": f"مقاس {label}", "note": f"{mw}×{mh}"})

        dur = float(meta.get("duration") or 0)
        if dur:
            if key == "short" and dur > SHORT_MAX_SECONDS:
                failures.append(_fail("6", "short_long", "مدة الشورت",
                                      f"الشورت {dur} ثانية والمطلوب 40 ثانية كحد أقصى"))
            elif key == "short" and dur < MIN_SECONDS:
                failures.append(_fail("6", "short_short", "مدة الشورت",
                                      f"الشورت {dur} ثانية — أي فيديو أقل من 10 ثواني مرفوض"))
            elif key == "long" and dur > LONG_MAX_SECONDS:
                failures.append(_fail("6", "long_too_long", "مدة اللونج",
                                      f"اللونج {dur} ثانية والقاعدة 3–4 دقايق "
                                      f"(أقصى {LONG_MAX_SECONDS} ثانية) — لو المستخدم طلب أطول، "
                                      f"سجّل الطلب الصريح وهيتمشي مع سطر مخالفة"))
            elif key == "long" and dur < LONG_MIN_SECONDS:
                failures.append(_fail("6", "long_short", "مدة اللونج",
                                      f"اللونج {dur} ثانية والمطلوب 3–4 دقايق "
                                      f"(أقل من {LONG_MIN_SECONDS} ثانية مرفوض)"))
            else:
                checks.append({"code": f"dur_{key}", "rule": "6", "ok": True,
                               "title": f"مدة {label}", "note": f"{dur} ثانية"})

        if _black_bars(f):
            failures.append(_fail("19", f"bars_{key}", f"أشرطة سودة في {label}",
                                  "الفريم فيه أشرطة سودة على الأطراف — لازم يملأ الشاشة "
                                  "من غير أشرطة ومن غير بلور"))

    # ---- 13 + 17: الكروت موجودة ومتراجعة
    cards = man.get("cards") or {}
    need = [("opening", "كارت البداية"), ("end", "كارت النهاية")]
    missing = [label for k, label in need if not cards.get(k)]
    if (pd / "out" / "long.mp4").exists() or (pd / "out" / "short.mp4").exists():
        if missing:
            failures.append(_fail("13", "cards_missing", "كروت ناقصة",
                                  "مفيش " + " و".join(missing) + " — الكارت جزء إلزامي من الدفعة"))
        elif not cards_ok:
            failures.append(_fail("17", "cards_reviewed", "الكروت ما اتراجعتش",
                                  "الكارت لازم يتعرض على المستخدم ويتوافق عليه قبل الرندر والنشر"))
        else:
            checks.append({"code": "cards_reviewed", "rule": "17", "ok": True,
                           "title": "الكروت اتراجعت", "note": "متوافق عليها"})

    # ---- 12: أرقام لاتينية
    texts = {"العنوان": man.get("title") or ""}
    texts.update({f"كابشن {p}": t for p, t in _captions_text(man).items()})
    bad = {k: ARABIC_DIGITS.search(v).group(0) for k, v in texts.items()
           if v and ARABIC_DIGITS.search(v)}
    if bad:
        k, d = next(iter(bad.items()))
        failures.append(_fail("12", "arabic_digits", "أرقام عربية-هندية",
                              f"في {k} رقم عربي-هندي «{d}» — الأرقام لازم لاتينية (35، 171)"))
    else:
        checks.append({"code": "arabic_digits", "rule": "12", "ok": True,
                       "title": "أرقام لاتينية", "note": "مفيش أرقام عربية-هندية"})

    # ---- 24 + 25: الكابشن والهاشتاجات والـ CTA واللينكات
    caps = _captions_text(man)
    if not caps:
        try:
            caps = _captions_text({"captions": _json.loads((pd / "captions.json").read_text("utf-8"))})
        except Exception:  # noqa: BLE001
            caps = {}
    for p in plats:
        if p not in caps:
            continue
        body = caps[p]
        tags = HASHTAG_RE.findall(body)
        if len(tags) < 3 or not any(t.lower() in [c.lower() for c in CHANNEL_TAGS] for t in tags):
            failures.append(_fail("24", f"tags_{p}", f"هاشتاجات {p}",
                                  f"كابشن {p} فيه {len(tags)} هاشتاج — لازم هاشتاجات المنصة "
                                  f"واسم القناة #تكنو_تك في كل كابشن"))
        else:
            checks.append({"code": f"tags_{p}", "rule": "24", "ok": True,
                           "title": f"هاشتاجات {p}", "note": f"{len(tags)} هاشتاج"})

        if NUMBERING_AT_START.match(body):
            failures.append(_fail("24", f"numbering_{p}", f"ترقيم في {p}",
                                  f"كابشن {p} بيبدأ برقم — ممنوع ترقيم المنشور على أي منصة"))

        if not any(w in body for w in CTA_WORDS):
            failures.append(_fail("24", f"cta_{p}", f"CTA في {p}",
                                  f"كابشن {p} مفيهوش دعوة اشتراك/متابعة — "
                                  f"كل كابشن لازم فيه CTA واضح"))

        # قاعدة 24: كل لينك في سطر لوحده، وبتاع نفس المنصة بس — في الكابشن وفي أي كارت
        bad = []
        for url in URL_RE.findall(body):
            host_ok = any(h in url for h in PLATFORM_HOSTS.get(p, ()))
            line = next((ln for ln in body.splitlines() if url in ln), "")
            if line.strip() != url.strip():
                bad.append(f"لينك ملزوق في سطر فيه كلام عربي: {url}")
            if not host_ok:
                bad.append(f"لينك منصة تانية: {url}")
        end_cards = (man.get("end_cards") or {})
        screen = " ".join(str(x) for x in (end_cards.get(p) or []))
        for label, txt in (("الكابشن", body), ("كارت النهاية", screen)):
            others = platform_mentions(txt) - {p}
            if others:
                bad.append(f"{label} فيه لينك/هاندل منصة تانية ({'، '.join(sorted(others))})")
        if bad:
            failures.append(_fail("24", f"links_{p}", f"لينكات {p}",
                                  f"في {p}: " + " | ".join(bad) +
                                  " — القاعدة 24: لينك واحد بس بتاع نفس المنصة، وفي سطر لوحده، "
                                  "ومن غير أي لينك أو هاندل لمنصة تانية على الشاشة"))
        else:
            checks.append({"code": f"links_{p}", "rule": "24", "ok": True,
                           "title": f"لينكات {p}", "note": "منصة واحدة بس"})

        # قاعدة 38: لينك كامل بنص عادي (https) — ممنوع youtu.be والهاندل لوحده
        short_links = re.findall(r"youtu\.be/\S+", body)
        body_no_urls = re.sub(r"https?://\S+", " ", body)
        bare = re.findall(r"\b(?:www\.)?(?:youtube|tiktok|facebook)\.com/\S+", body_no_urls)
        if short_links or bare:
            parts = []
            if short_links:
                parts.append("لينك مختصر youtu.be: " + "، ".join(short_links))
            if bare:
                parts.append("لينك/هاندل من غير https: " + "، ".join(bare[:3]))
            failures.append(_fail("38", "full_links", "اللينكات كاملة",
                                  f"كابشن {p}: " + " | ".join(parts) +
                                  " — القاعدة 38: ابعت اللينك كامل بنص عادي بيبدأ بـ https"))
        else:
            checks.append({"code": "full_links", "rule": "38", "ok": True,
                           "title": "اللينكات كاملة", "note": f"{p}: https كامل"})

        # قاعدة 40: توصية بصفحة تكنو تك على فيسبوك (اسم الصفحة في الكل، ولينكها في نسخة فيسبوك بس)
        if p == "facebook":
            approved = pd / "caption_facebook.txt"
            if approved.exists():
                try:
                    body = approved.read_text("utf-8")
                except Exception:  # noqa: BLE001
                    pass
        if "صفحة" not in body and "فيسبوك" not in body:
            failures.append(_fail("40", "page_reco", "توصية الصفحة",
                                  f"كابشن {p} مفيهوش توصية بصفحة تكنو تك على فيسبوك"))
        elif p == "facebook" and "facebook.com/" not in body and "technotech.eg" not in body:
            failures.append(_fail("40", "page_link", "لينك الصفحة",
                                  "كابشن فيسبوك لازم فيه لينك الصفحة — قاعدة 40"))
        else:
            checks.append({"code": "page_reco", "rule": "40", "ok": True,
                           "title": "توصية الصفحة", "note": f"{p}: موجودة"})

    # ---- 34/35/36: صورته على كل كارت، اللوجو فوق شمال، وكارت النهاية بصورته خلفية
    try:
        cm = _json.loads((pd / "frames" / "cards.json").read_text("utf-8"))
    except Exception:  # noqa: BLE001
        cm = {}
    if not cm:
        failures.append(_fail("34", "cards_meta", "بيانات الكروت",
                              "مفيش frames/cards.json — مفيش إثبات إن الكروت فيها صورته واللوجو"))
    else:
        bad34, bad36, bad35 = [], [], []
        for name, m in sorted(cm.items()):
            W, H = (m.get("size") or [0, 0])[:2]
            photo, logo, title = m.get("photo"), m.get("logo"), m.get("title")
            if not photo:
                bad34.append(f"{name}: مفيش صورته")
            elif W and photo[2] * photo[3] < 0.15 * W * H:
                bad34.append(f"{name}: صورته صغيرة")
            if not logo:
                bad36.append(f"{name}: مفيش لوجو")
            else:
                cx, cy = logo[0] + logo[2] / 2, logo[1] + logo[3] / 2
                if not (W and cx < W * 0.35 and cy < H * 0.22):
                    bad36.append(f"{name}: اللوجو مش فوق على الشمال")
                if m.get("kind") == "scene" and _overlap(logo, photo):
                    bad36.append(f"{name}: اللوجو على صورته")
                if _overlap(logo, title):
                    bad36.append(f"{name}: اللوجو على العنوان")
            if m.get("kind") == "scene" and _overlap(title, photo):
                bad34.append(f"{name}: العنوان فوق صورته")
            if m.get("kind") == "end":
                luma = m.get("text_band_luma")
                if luma is None:
                    bad35.append(f"{name}: مفيش قياس إضاءة ورا النص")
                elif luma > 110:
                    bad35.append(f"{name}: النص فوق صورته مش مقروء (إضاءة {luma})")
        for rule, code, title, items in (
                ("34", "photo_every_card", "صورته على كل كارت", bad34),
                ("36", "logo_every_card", "اللوجو فوق شمال على كل كارت", bad36),
                ("35", "end_card_photo", "كارت النهاية بصورته خلفية والنص مقروء", bad35)):
            if items:
                failures.append(_fail(rule, code, title, " | ".join(items)))
            else:
                checks.append({"code": code, "rule": rule, "ok": True, "title": title,
                               "note": f"{len(cm)} كارت"})

    # ---- 18: مفيش موسيقى
    rnd = man.get("render") or {}
    music = rnd.get("music") or man.get("music") or (man.get("audio") or {}).get("music")
    if music:
        failures.append(_fail("18", "music", "موسيقى في الفيديو",
                              "الفيديو فيه موسيقى — ممنوع موسيقى خالص، مؤثرات بس"))
    else:
        checks.append({"code": "music", "rule": "18", "ok": True,
                       "title": "مفيش موسيقى", "note": "مؤثرات بس"})

    # ---- 45: الستينج في الأول وكارت النهاية في الآخر
    for name in ("short.mp4", "reel.mp4", "long.mp4"):
        vp = pd / "out" / name
        if not vp.exists():
            continue
        try:
            from . import sting as _sting
            ok45, why45 = _sting.check(vp)
        except Exception as exc:  # noqa: BLE001
            ok45, why45 = False, f"مش قادر أفحص الستينج: {exc}"
        if ok45:
            checks.append({"code": "sting", "rule": "45", "ok": True,
                           "title": "الستينج وكارت النهاية", "note": name})
        else:
            failures.append(_fail("45", "sting_missing", "الستينج وكارت النهاية",
                                  f"{name}: {why45} — قاعدة 45: ممنوع أي فيديو يتسلّم من غير "
                                  "ستينج الشعار في الأول وكارت النهاية في الآخر"))

    explicit_text, waives = _explicit_parts(explicit)
    deviations = []
    if explicit_text and waives:
        # القاعدة الأولى: نتجاوز بس القواعد اللي الطلب الصريح بيتعارض معاها.
        deviations = [dict(f, deviation=True) for f in failures if str(f["rule"]) in waives]
        failures = [f for f in failures if str(f["rule"]) not in waives]
        if deviations:
            checks.append({"code": "explicit_override", "rule": "1", "ok": True,
                           "title": "قاعدة اتجاوزها طلب صريح",
                           "note": deviation_note(explicit_text, deviations)})

    return {"ok": not failures, "failures": failures, "deviations": deviations,
            "explicit": explicit_text, "waives": sorted(waives, key=lambda x: int(x) if x.isdigit() else 99),
            "checks": checks,
            "source": SOURCE, "updated": UPDATED, "rules_count": rule_count()}


def deviation_note(explicit: str, deviations: list[dict]) -> str:
    """سطر واحد للمراجعة: إيه اللي المستخدم طلبه وإيه القواعد اللي اتعارضت معاه."""
    rules_hit = sorted({f["rule"] for f in deviations}, key=lambda x: int(x) if x.isdigit() else 99)
    return (f"طلب صريح: {explicit.strip()} — القاعدة {' و'.join(rules_hit)} اتجاوزت بناءً على الطلب، "
            f"وباقي القواعد كلها اتطبقت عادي")


def summary(failures: list[dict]) -> str:
    """سطر عربي واحد يتعرض للمستخدم."""
    if not failures:
        return "كل القواعد اللي بتتفحص آليًا عدّت"
    return " | ".join(f"قاعدة {f['rule']}: {f['why']}" for f in failures[:4])
