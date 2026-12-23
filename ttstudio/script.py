"""بناء سكربت الفيديو: LLM اختياري، أو قالب منظم من غير أي مفتاح."""
from __future__ import annotations

import json
import re

import requests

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


def _llm(payload: dict, cfg: dict) -> dict | None:
    llm = cfg["llm"]
    if not llm.get("enabled") or not llm.get("api_key"):
        return None
    body = {
        "model": llm["model"],
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
        ],
        "temperature": 0.7,
        "response_format": {"type": "json_object"},
    }
    try:
        r = requests.post(f"{llm['base_url'].rstrip('/')}/chat/completions",
                          headers={"Authorization": f"Bearer {llm['api_key']}"},
                          json=body, timeout=120)
        r.raise_for_status()
        txt = r.json()["choices"][0]["message"]["content"]
        txt = re.sub(r"^```(?:json)?|```$", "", txt.strip(), flags=re.M).strip()
        return json.loads(txt)
    except Exception as exc:  # noqa: BLE001
        print(f"[script] LLM فشل: {exc}")
        return None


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


def build(payload: dict, cfg: dict) -> dict:
    data = _llm(payload, cfg) or _template(payload)
    data.setdefault("sources", payload.get("sources", []))
    data.setdefault("hashtags", ["#تكنو_تك", "#تقنية"])
    data.setdefault("short_scenes", list(range(min(3, len(data.get("scenes", []))))))
    data["topic"] = payload.get("topic", "")
    return data
