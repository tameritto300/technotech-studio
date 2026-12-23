"""الصوت العربي: edge-tts (أصوات مايكروسوفت المجانية) مع بديل gTTS.

التوليد بيتم على التوازي (4 طلبات في نفس الوقت) وكل طلب ليه مهلة، عشان أي
مشكلة في الخدمة متعطّلش البايبلاين.
"""
from __future__ import annotations

import asyncio
import subprocess
from pathlib import Path

TIMEOUT = 30.0
CONCURRENCY = 4


def probe_duration(path: str | Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    try:
        return float(out)
    except ValueError:
        return 0.0


async def _edge_one(text: str, out: Path, cfg: dict, sem: asyncio.Semaphore) -> None:
    import edge_tts

    v = cfg["voice"]
    async with sem:
        for _ in range(2):
            try:
                comm = edge_tts.Communicate(text, v["name"], rate=v.get("rate", "+0%"),
                                            volume=v.get("volume", "+0%"))
                await asyncio.wait_for(comm.save(str(out)), timeout=TIMEOUT)
                if out.exists() and out.stat().st_size > 1500:
                    return
            except Exception as exc:  # noqa: BLE001
                print(f"[tts] edge retry: {type(exc).__name__}")
                await asyncio.sleep(0.8)
    raise RuntimeError("edge-tts failed")


def _gtts_one(text: str, out: Path) -> None:
    from gtts import gTTS

    gTTS(text, lang="ar", slow=False).save(str(out))


async def _run_batch(items, cfg) -> None:
    sem = asyncio.Semaphore(CONCURRENCY)

    async def job(text: str, out: Path):
        try:
            await _edge_one(text, out, cfg, sem)
        except Exception:  # noqa: BLE001
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, _gtts_one, text, out)

    await asyncio.gather(*(job(t, p) for t, p in items))


def synthesize_many(items: list[tuple[str, Path]], cfg: dict) -> list[Path]:
    """items: [(نص, مسار)] → يولّد كل المقاطع مرة واحدة على التوازي."""
    for _, p in items:
        Path(p).parent.mkdir(parents=True, exist_ok=True)
    if cfg["voice"].get("provider", "edge") == "gtts":
        for t, p in items:
            _gtts_one(t, p)
        return [p for _, p in items]
    asyncio.run(_run_batch(items, cfg))
    return [p for _, p in items]


def synthesize(text: str, out_path: str | Path, cfg: dict) -> Path:
    out = Path(out_path)
    synthesize_many([(text, out)], cfg)
    return out
