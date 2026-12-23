"""كابشن ووصف وهاشتاجات لكل منصة."""
from __future__ import annotations


def _clean(tags: list[str]) -> str:
    out = []
    for t in tags:
        t = t.strip()
        if not t:
            continue
        out.append(t if t.startswith("#") else "#" + t.replace(" ", "_"))
    return " ".join(dict.fromkeys(out))


def build(script: dict, cfg: dict) -> dict:
    ch = cfg["channel"]
    title = script["title"][:95]
    points = [s["text"] for s in script["scenes"]]
    tags = _clean(script.get("hashtags", []))
    sources = script.get("sources", [])
    src_block = "\n".join(f"- {s}" for s in sources) if sources else ""

    yt_desc = "\n".join([
        script["hook"], "", "في الفيديو:", *[f"• {p}" for p in points[:10]], "",
        script["cta"], "",
        f"قناة تكنو تك: youtube.com/{ch['youtube']}",
        f"تيك توك: tiktok.com/{ch['tiktok']}",
        f"فيسبوك: facebook.com/{ch['facebook']}",
        "", "المصادر:" if src_block else "", src_block,
        "", tags,
    ]).strip()

    short_caption = f"{script['title']}\n\n{script['cta']}\n\n{tags}"

    return {
        "youtube": {
            "title": f"{title} | تكنو تك",
            "description": yt_desc,
            "tags": [t.strip("#") for t in tags.split()][:15],
            "privacy": cfg["publish"]["youtube"].get("privacy", "public"),
        },
        "tiktok": {"caption": short_caption[:2100]},
        "facebook": {"caption": f"{script['hook']}\n\n{script['cta']}\n\n{tags}"},
    }
