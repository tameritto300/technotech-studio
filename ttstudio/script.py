"""بناء سكربت الفيديو: LLM اختياري، أو قالب منظم من غير أي مفتاح."""
from __future__ import annotations

import json
import re
import time

import requests

from . import rules as rules_mod

GEMINI_FALLBACK_MODELS = ("gemini-flash-latest", "gemini-3.5-flash")
GEMINI_RETRY_CODES = (429, 500, 502, 503, 504)

SYSTEM_PROMPT = """انت كاتب سكربتات عربي مصري لقناة «تكنو تك» التقنية.
اكتب سكربت فيديو يوتيوب طويل (3–4 دقايق) + نسخة شورت (40 ثانية) عن الموضوع المطلوب.

قواعد صارمة:
- مصري عامي بسيط وسريع، من غير مبالغة أو كلام فاضي.
- أول 3 ثواني لازم يكون فيها هوك قوي يوقف السكرول.
- ممنوع أي رقم أو ادعاء مش موجود في المصادر أو النقاط اللي جاتلك. لو مش متأكد، متقولش رقم.
- كل جملة لازم يكون ليها صورة معاها (المشاهد قصيرة، 8–14 مشهد للفيديو الطويل).
- في الآخر: دعوة صريحة للاشتراك في قناة تكنو تك.
- ممنوع موسيقى أو كلام عن موسيقى.

رجّع JSON فقط بالشكل ده:
{
 "title": "عنوان قوي أقل من 60 حرف",
 "hook": "جملة الهوك",
 "scenes": [{"text": "جملة أو جملتين للتعليق الصوتي", "headline": "3-6 كلمات تظهر على الشاشة"}],
 "short_scenes": [0,1,2,3],
 "cta": "جملة الاشتراك",
 "hashtags": ["#تكنو_تك", "..."],
 "sources": ["..."]
}"""


def system_prompt() -> str:
    """البرومبت النهائي: قواعد الكاتب + قواعد القناة المعتمدة كقيود إلزامية."""
    return SYSTEM_PROMPT + rules_mod.prompt_block()


def _is_gemini(llm: dict) -> bool:
    return "generativelanguage.googleapis.com" in (llm.get("base_url") or "")


def _parse_json(txt: str) -> dict:
    txt = re.sub(r"^```(?:json)?|```$", "", (txt or "").strip(), flags=re.M).strip()
    return json.loads(txt)


def _llm_gemini(payload: dict, llm: dict) -> dict:
    """نداء Gemini الأصلي (generateContent) برد JSON، مع إعادة محاولة وبدائل للموديل."""
    base = (llm.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    if base.endswith("/openai"):
        base = base[: -len("/openai")]
    model = (llm.get("model") or "gemini-3.5-flash-lite").strip()
    if model.startswith("models/"):
        model = model[len("models/"):]
    body = {
        "systemInstruction": {"parts": [{"text": system_prompt()}]},
        "contents": [{"role": "user",
                      "parts": [{"text": json.dumps(_with_rules(payload), ensure_ascii=False)}]}],
        "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json"},
    }
    models = [model] + [m for m in GEMINI_FALLBACK_MODELS if m != model]
    last: Exception | None = None
    for name in models:
        for attempt in (0, 1):
            try:
                return _gemini_once(base, name, llm, body)
            except requests.HTTPError as exc:
                code = getattr(getattr(exc, "response", None), "status_code", 0)
                last = exc
                if code in GEMINI_RETRY_CODES:
                    if attempt == 0:
                        time.sleep(1.5)
                        continue
                    break          # الموديل ده مشغول — جرّب اللي بعده
                raise
    raise last if last else RuntimeError("Gemini: مفيش موديل رد")


def _gemini_once(base: str, model: str, llm: dict, body: dict) -> dict:
    r = requests.post(f"{base}/models/{model}:generateContent",
                      headers={"x-goog-api-key": llm["api_key"]}, json=body, timeout=120)
    r.raise_for_status()
    parts = (r.json()["candidates"][0]["content"].get("parts") or [])
    return _parse_json("".join(p.get("text", "") for p in parts))


def _with_rules(payload: dict) -> dict:
    """الطلب + إشارة للقواعد. النص الكامل في الـ system prompt (قيود إلزامية)."""
    out = dict(payload)
    out["rules"] = {"source": rules_mod.SOURCE, "rules_count": rules_mod.rule_count(),
                    "binding": "القواعد المعتمدة في تعليمات النظام إلزامية — أي بند مخالف يترفض قبل النشر"}
    return out


def _llm(payload: dict, cfg: dict) -> dict | None:
    llm = cfg["llm"]
    if not llm.get("enabled") or not llm.get("api_key"):
        return None
    try:
        if _is_gemini(llm):
            return _llm_gemini(payload, llm)
        body = {
            "model": llm["model"],
            "messages": [
                {"role": "system", "content": system_prompt()},
                {"role": "user", "content": json.dumps(_with_rules(payload), ensure_ascii=False)},
            ],
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
        }
        r = requests.post(f"{llm['base_url'].rstrip('/')}/chat/completions",
                          headers={"Authorization": f"Bearer {llm['api_key']}"},
                          json=body, timeout=120)
        r.raise_for_status()
        return _parse_json(r.json()["choices"][0]["message"]["content"])
    except Exception as exc:  # noqa: BLE001
        print(f"[script] LLM فشل: {exc}")
        return None


LONG_PROMPT = """انت كاتب سكربتات عربي مصري لقناة «تكنو تك» التقنية.
المطلوب: سكربت فيديو طويل جدًا (حوالي {minutes} دقيقة) عن الموضوع، مقسّم أقسام.
اكتب القسم المطلوب فقط، وبعدد المشاهد المطلوب بالظبط.
كل مشهد: جملة أو جملتين للتعليق الصوتي (10–16 كلمة)، وheadline قصير يظهر على الشاشة.
ممنوع تكرار نفس المعلومة، وممنوع أي رقم مش موجود في الحقائق اللي جاتلك.
رجّع JSON فقط: {{"scenes": [{{"text": "...", "headline": "..."}}], "next": "عنوان القسم اللي بعده"}}"""

SECTIONS = [
    ("البداية والهوك", "افتح بسؤال مباشر عن الهاتف الغريب ده، وقول للمشاهد ليه الفيديو ده مهم، من غير حرق النتيجة."),
    ("إيه الحكاية بالظبط", "اشرح الشركة والمنتج والسعر والنظام، وإيه المختلف عن أندرويد وآيفون."),
    ("الجهاز نفسه", "المواصفات الحقيقية والهاردوير، وإيه اللي جاي من موتورولا وإيه اللي جديد."),
    ("نظام التشغيل والأمان", "شرح فيوليت أو إس، seL4، معنى النظام المفتوح المصدر، والتحقق الرياضي."),
    ("إزاي تعمل تطبيقاتك", "خطوات العمل: الماك، التطبيق المرافق، النماذج، التجميع والتثبيت والنشر."),
    ("اللي ناقص والمشاكل", "مفيش متجر تطبيقات، مفيش واتساب ويوتيوب وسبوتيفاي، المكالمات والرسائل، ومتطلبات الماك."),
    ("لمين الجهاز ده ومين ميشتريش", "الاستخدامات المنطقية، والمقارنة بالسعر والقيمة، والبدائل."),
    ("الخلاصة والمستقبل", "الخلاصة، ومعنى المنتج ده لمستقبل متاجر التطبيقات، ودعوة للمشاهدة والاشتراك."),
]


def build_long(payload: dict, cfg: dict, target_seconds: int = 900) -> dict:
    """سكربت فيديو طويل (15 دقيقة مثلًا) بأجزاء: كل نداء يكتب قسم، والناتج يتجمع.

    بيستخدم نفس plumbing بتاع Gemini ونفس القواعد المعتمدة.
    """
    per_scene = 4.5                     # ثانية تقريبية للمشهد
    total = max(40, int(round(target_seconds / per_scene)))
    per_section = max(8, int(round(total / len(SECTIONS))))
    minutes = max(1, int(round(target_seconds / 60)))

    facts = {"topic": payload.get("topic", ""), "title": payload.get("title", ""),
             "points": payload.get("points", []), "sources": payload.get("sources", [])}
    scenes: list[dict] = []
    for idx, (name, brief) in enumerate(SECTIONS, start=1):
        payload_i = dict(facts)
        payload_i["section"] = {"number": idx, "name": name, "brief": brief,
                                "scenes": per_section, "already_written": len(scenes)}
        data = _llm_long(payload_i, cfg, minutes)
        got = [sc for sc in (data.get("scenes") or []) if (sc.get("text") or "").strip()]
        if not got:
            raise LLMFailed(f"Gemini مرجّعش مشاهد للقسم «{name}»")
        for sc in got[:per_section]:
            scenes.append({"text": sc["text"].strip(),
                           "headline": (sc.get("headline") or sc["text"])[:42]})
    if not scenes:
        raise LLMFailed("مفيش مشاهد في السكربت الطويل")

    short_n = 7
    return {
        "title": (payload.get("title") or payload.get("topic") or "").strip(),
        "hook": scenes[0]["text"],
        "scenes": scenes,
        "short_scenes": list(range(min(short_n, len(scenes)))),
        "cta": "لو الفيديو فادك، اشترك في قناة تكنو تك وفعّل الجرس، وقولي في الكومنتات رأيك.",
        "hashtags": ["#تكنو_تك", "#تقنية", "#موبايلات", "#اندرويد", "#تكنولوجيا"],
        "sources": payload.get("sources", []),
        "target_seconds": target_seconds,
    }


def _llm_long(payload: dict, cfg: dict, minutes: int) -> dict:
    llm = cfg["llm"]
    if not llm.get("enabled") or not llm.get("api_key"):
        raise LLMFailed("Gemini مش متظبط")
    system = LONG_PROMPT.format(minutes=minutes) + rules_mod.prompt_block()
    if _is_gemini(llm):
        base = (llm.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
        if base.endswith("/openai"):
            base = base[: -len("/openai")]
        model = (llm.get("model") or "gemini-3.5-flash-lite").strip()
        if model.startswith("models/"):
            model = model[len("models/"):]
        body = {"systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user",
                              "parts": [{"text": json.dumps(payload, ensure_ascii=False)}]}],
                "generationConfig": {"temperature": 0.75, "responseMimeType": "application/json"}}
        models = [model] + [m for m in GEMINI_FALLBACK_MODELS if m != model]
        last: Exception | None = None
        for name in models:
            for attempt in (0, 1):
                try:
                    return _gemini_once(base, name, llm, body)
                except requests.HTTPError as exc:
                    code = getattr(getattr(exc, "response", None), "status_code", 0)
                    last = exc
                    if code in GEMINI_RETRY_CODES:
                        if attempt == 0:
                            time.sleep(1.5)
                            continue
                        break
                    raise
        raise last if last else RuntimeError("Gemini: مفيش موديل رد")
    body = {"model": llm["model"],
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": json.dumps(payload, ensure_ascii=False)}],
            "temperature": 0.75, "response_format": {"type": "json_object"}}
    r = requests.post(f"{llm['base_url'].rstrip('/')}/chat/completions",
                      headers={"Authorization": f"Bearer {llm['api_key']}"}, json=body, timeout=180)
    r.raise_for_status()
    return _parse_json(r.json()["choices"][0]["message"]["content"])


def _template(payload: dict) -> dict:
    topic = payload.get("topic", "").strip()
    title = (payload.get("title") or topic).strip()
    points = [p.strip() for p in payload.get("points", []) if p and p.strip()]
    sources = payload.get("sources", [])
    hook = f"لو {topic} يهمك، الفيديو ده هيوفر عليك وقت. اقعد معايا دقيقتين وأنا هوضحلك كل حاجة بسرعة."
    scenes = []
    for i, p in enumerate(points):
        lead = ["أول حاجة", "تاني حاجة", "تالت حاجة", "رابع حاجة", "خامس حاجة",
                "سادس حاجة", "سابع حاجة"][i] if i < 7 else f"النقطة رقم {i + 1}"
        scenes.append({"text": f"{lead}: {p}", "headline": p if len(p) <= 42 else p[:40].rsplit(" ", 1)[0] + "…"})
    if not scenes:
        scenes = [{"text": topic, "headline": topic[:42]}]
    return {
        "title": title,
        "hook": hook,
        "scenes": scenes,
        "short_scenes": list(range(min(3, len(scenes)))),
        "cta": "لو الفيديو فادك، اشترك في قناة تكنو تك وفعّل الجرس، وقولي في الكومنتات رأيك.",
        "hashtags": ["#تكنو_تك", "#تقنية", "#موبايلات", "#اندرويد", "#تكنولوجيا"],
        "sources": sources,
    }


class NeedsAgent(RuntimeError):
    """وضع «انستنكت»: التطبيق مش بيكلم أي موديل — الطلب بيستنى الأجنت يكتب."""


class LLMFailed(RuntimeError):
    """وضع Gemini فشل. ممنوع الرجوع للقالب بصمت."""


def mode(cfg: dict) -> str:
    """مين بيكتب السكربت: gemini (التطبيق) أو instinct (الأجنت)."""
    m = (cfg.get("llm") or {}).get("mode") or "gemini"
    return m if m in ("gemini", "instinct") else "gemini"


def build(payload: dict, cfg: dict) -> dict:
    if mode(cfg) == "instinct":
        raise NeedsAgent(payload.get("topic", ""))
    target = int(payload.get("target_seconds") or 0)
    if target > 260:                    # القاعدة الأولى: طلب صريح لمدة أطول
        data = build_long(payload, cfg, target)
        data["topic"] = payload.get("topic", "")
        return data
    data = _llm(payload, cfg)
    if not data:
        raise LLMFailed("Gemini ماردش — مفيش سكربت، ومش هنستخدم قالب بدلًا منه")
    data.setdefault("sources", payload.get("sources", []))
    data.setdefault("hashtags", ["#تكنو_تك", "#تقنية"])
    data.setdefault("short_scenes", list(range(min(3, len(data.get("scenes", []))))))
    data["topic"] = payload.get("topic", "")
    return data
