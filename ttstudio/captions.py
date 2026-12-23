"""كابشن ووصف وهاشتاجات لكل منصة.

قاعدة الهاشتاجات (من ملاحظات المستخدم على بوستات تيك توك):
- بين نهاية جملة الـ CTA وأول هاشتاج مسافة واحدة بالظبط — لا لزق ولا سطر فاضي.
- مفيش هاشتاج متكرر، ولا ترتيب معكوس: الترتيب بيفضل زي ما جه.
"""
from __future__ import annotations

import re

# هاشتاج = # + حروف/أرقام/شرطة سفلية (عربي أو لاتيني)
HASHTAG_RE = re.compile(r"#[\w\u0600-\u06FF\u0750-\u077F]+")


def _norm_tag(tag: str) -> str:
    """يوحّد شكل الهاشتاج: # واحدة في الأول، وأي مسافة جوّاه تتحوّل _."""
    tag = (tag or "").strip().lstrip("#").strip()
    if not tag:
        return ""
    return "#" + re.sub(r"\s+", "_", tag)


def _unique(tags) -> list[str]:
    """يشيل التكرار (بدون حساسية لحالة الحروف) ويحافظ على الترتيب."""
    out: list[str] = []
    seen: set[str] = set()
    for t in tags:
        t = _norm_tag(t)
        if not t:
            continue
        k = t.lower()
        if k in seen:
            continue
        seen.add(k)
        out.append(t)
    return out


def split_cta(cta: str) -> tuple[str, list[str]]:
    """يفصل نص الـ CTA عن أي هاشتاجات جواه — ملزوقة (#تقنية) أو مفصولة بمسافة."""
    cta = (cta or "").strip()
    found = HASHTAG_RE.findall(cta)
    text = HASHTAG_RE.sub(" ", cta)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+\n", "\n", text).strip(" \t،,")
    return text, found


def format_caption(cta: str, tags=None) -> str:
    """جملة الـ CTA + مسافة واحدة + الهاشتاجات (من غير تكرار ولا عكس ترتيب)."""
    text, inside = split_cta(cta)
    all_tags = _unique([*inside, *(tags or [])])
    joined = " ".join(all_tags)
    if not text:
        return joined
    return f"{text} {joined}" if joined else text


def build(script: dict, cfg: dict) -> dict:
    ch = cfg["channel"]
    title = script["title"][:95]
    points = [s["text"] for s in script["scenes"]]
    raw_tags = script.get("hashtags", [])
    tags = " ".join(_unique(raw_tags))
    cta_text, _ = split_cta(script["cta"])
    cta_line = format_caption(script["cta"], raw_tags)
    sources = script.get("sources", [])
    src_block = "\n".join(f"- {s}" for s in sources) if sources else ""

    yt_desc = "\n".join([
        script["hook"], "", "في الفيديو:", *[f"• {p}" for p in points[:10]], "",
        cta_text, "",
        f"قناة تكنو تك: youtube.com/{ch['youtube']}",
        f"تيك توك: tiktok.com/{ch['tiktok']}",
        f"فيسبوك: facebook.com/{ch['facebook']}",
        "", "المصادر:" if src_block else "", src_block,
        "", tags,
    ]).strip()

    short_caption = f"{script['title']}\n\n{cta_line}"

    return {
        "youtube": {
            "title": f"{title} | تكنو تك",
            "description": yt_desc,
            "tags": [t.lstrip("#") for t in _unique(raw_tags)][:15],
            "privacy": cfg["publish"]["youtube"].get("privacy", "public"),
        },
        "tiktok": {"caption": short_caption[:2100]},
        "facebook": {"caption": f"{script['hook']}\n\n{cta_line}"},
    }
