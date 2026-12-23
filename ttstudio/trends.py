"""ترندات اليوم: جوجل نيوز RSS (مصر/العالم العربي/عالمي) + Tavily اختياري."""
from __future__ import annotations

import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

FEEDS = {
    "مصر": "https://news.google.com/rss/search?q={q}&hl=ar&gl=EG&ceid=EG:ar",
    "العالم العربي": "https://news.google.com/rss/search?q={q}&hl=ar&gl=AE&ceid=AE:ar",
    "عالمي": "https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en",
}
QUERIES = {
    "مصر": "هواتف OR تقنية OR اتصالات OR ذكاء اصطناعي",
    "العالم العربي": "هواتف OR تقنية OR ذكاء اصطناعي",
    "عالمي": "smartphone OR technology OR AI launch",
}


def _fetch(url: str, limit: int) -> list[dict]:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (TechnoTechStudio)"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read()
    root = ET.fromstring(data)
    out = []
    for item in root.iter("item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub = (item.findtext("pubDate") or "").strip()
        src = item.find("{*}source")
        if title:
            out.append({"title": title, "link": link, "published": pub,
                        "source": (src.text if src is not None else "")})
        if len(out) >= limit:
            break
    return out


def fetch_trends(region: str = "مصر", limit: int = 12) -> list[dict]:
    url = FEEDS.get(region, FEEDS["مصر"]).format(q=urllib.parse.quote(QUERIES.get(region, "")))
    try:
        return _fetch(url, limit)
    except Exception as exc:  # noqa: BLE001
        return [{"title": f"تعذر جلب الترندات: {exc}", "link": "", "published": "", "source": ""}]


def all_regions(limit: int = 6) -> dict:
    return {region: fetch_trends(region, limit) for region in FEEDS}
