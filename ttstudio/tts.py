"""الصوت العربي: edge-tts (أصوات مايكروسوفت المجانية) مع بديل gTTS.

التوليد بيتم على التوازي (4 طلبات في نفس الوقت) وكل طلب ليه مهلة، عشان أي
مشكلة في الخدمة متعطّلش البايبلاين.
"""
from __future__ import annotations

import asyncio
import subprocess
import time
from pathlib import Path

TIMEOUT = 60.0
CONCURRENCY = 6
GEMINI_TTS_MODEL = "gemini-2.5-flash-preview-tts"
DEFAULT_GEMINI_VOICE = "Fenrir"     # اختيار المستخدم — صوت شاب مصري مقبول عنده


class VoiceFailed(RuntimeError):
    """الصوت فشل. ممنوع الرجوع بصمت لصوت فصحى (gTTS) — المستخدم رفضه."""


def diacritize(text: str, cfg: dict) -> str:
    """تشكيل كامل بالذكاء الاصطناعي قبل التوليد — من غيره النطق بيبقى غلط."""
    import json as _json
    import re as _re

    import requests

    llm = cfg.get("llm") or {}
    key = llm.get("api_key") or ""
    if not key:
        return text
    base = (llm.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    prompt = ("حوّل النص ده لمصري عامي طبيعي، وحط عليه تشكيل كامل على كل حرف محتاج "
              "عشان يتقرأ صح في تحويل النص لصوت. متغيرش المعنى ومتزيدش كلام. "
              "رجّع JSON فقط: {\"text\": \"...\"}\n\n" + text)
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"}}
    for model in ("gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite"):
        try:
            r = requests.post(f"{base}/models/{model}:generateContent",
                              headers={"x-goog-api-key": key}, json=body, timeout=90)
            if r.status_code != 200:
                continue
            parts = r.json()["candidates"][0]["content"].get("parts") or []
            raw = "".join(p.get("text", "") for p in parts)
            raw = _re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=_re.M).strip()
            out = _json.loads(raw).get("text", "").strip()
            if out:
                return out
        except Exception:  # noqa: BLE001
            continue
    return text


def _diac_batch(chunk: list[str], base: str, key: str) -> list[str]:
    import json as _json
    import re as _re

    import requests

    prompt = ("حوّل كل نص لمصري عامي طبيعي وحط عليه تشكيل كامل عشان يتقرأ صح في تحويل النص لصوت. "
              "متغيرش المعنى ومتزيدش كلام، وكل عنصر يفضل منفصل. "
              "رجّع JSON فقط: {\"texts\": [\"...\"]} بنفس الترتيب والعدد.\n\n"
              + _json.dumps(chunk, ensure_ascii=False))
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"}}
    for model in ("gemini-3.5-flash", "gemini-flash-latest"):
        try:
            r = requests.post(f"{base}/models/{model}:generateContent",
                              headers={"x-goog-api-key": key}, json=body, timeout=90)
            if r.status_code != 200:
                continue
            raw = "".join(p.get("text", "") for p in
                          r.json()["candidates"][0]["content"].get("parts") or [])
            raw = _re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=_re.M).strip()
            got = _json.loads(raw).get("texts") or []
            if got:
                return got
        except Exception:  # noqa: BLE001
            continue
    return []


def _synthesize_grouped(items: list[tuple[str, Path]], diacs: list[str], cfg: dict,
                        group: int) -> list[Path]:
    """توليد قسم كامل في طلب واحد ثم تقطيعه — يقلّل عدد الطلبات جدًا (كوتا)."""
    results: list[Path] = []
    for i in range(0, len(items), group):
        chunk_d = diacs[i:i + group]
        chunk_paths = [Path(p) for _, p in items[i:i + group]]
        joined = " … ".join(chunk_d)
        big = chunk_paths[0].with_name(chunk_paths[0].stem + "_sec.mp3")
        _gemini_one(joined, big, cfg)
        weights = [max(1, len(d)) for d in chunk_d]
        parts = split_on_silence(big, len(chunk_paths), weights)
        if len(parts) != len(chunk_paths):
            raise VoiceFailed(f"تقطيع القسم طلع {len(parts)} مقطع بدل {len(chunk_paths)}")
        for part, dest in zip(parts, chunk_paths):
            part.replace(dest)
        big.unlink(missing_ok=True)
        results.extend(chunk_paths)
    return results


def verify_transcript(audio: Path, expected: str, cfg: dict) -> dict:
    """يتأكد إن الصوت المتولّد بيتحوّل لنفس الكلام المكتوب (مش فصحى ولا كلام تاني)."""
    import base64
    import json as _json
    import re as _re

    import requests

    llm = cfg.get("llm") or {}
    key = llm.get("api_key") or ""
    if not key:
        return {"ok": None, "why": "مفيش مفتاح"}
    base = (llm.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    try:
        raw = Path(audio).read_bytes()
        if len(raw) > 6_000_000:
            return {"ok": None, "why": "الملف كبير للفحص"}
        body = {"contents": [{"role": "user", "parts": [
            {"text": "اكتب اللي بيتقال في التسجيل ده بالحرف بالعربي، من غير أي تعليق."},
            {"inlineData": {"mimeType": "audio/mp3", "data": base64.b64encode(raw).decode()}}]}]}
        r = requests.post(f"{base}/models/gemini-flash-latest:generateContent",
                          headers={"x-goog-api-key": key}, json=body, timeout=180)
        if r.status_code != 200:
            return {"ok": None, "why": f"HTTP {r.status_code}"}
        heard = "".join(p.get("text", "") for p in
                        r.json()["candidates"][0]["content"].get("parts") or []).strip()
    except Exception as exc:  # noqa: BLE001
        return {"ok": None, "why": f"{type(exc).__name__}"}

    def words(t: str) -> set[str]:
        t = _re.sub(r"[^\w\s\u0600-\u06FF]", " ", t)
        return {w for w in t.split() if len(w) > 2}

    exp, got = words(expected), words(heard)
    overlap = len(exp & got) / max(1, len(exp))
    return {"ok": overlap >= 0.6, "overlap": round(overlap, 2), "heard": heard[:400]}


def diacritize_many(texts: list[str], cfg: dict, batch: int = 20) -> list[str]:
    """تشكيل دفعات: نداء واحد لكل ٢٠ مقطع، وبيرجع نفس عدد النصوص بالترتيب."""
    import json
    import json as _json
    import re as _re
    from pathlib import Path as _Path

    import requests

    llm = cfg.get("llm") or {}
    key = llm.get("api_key") or ""
    if not key:
        return texts
    base = (llm.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    cache_path = Path(cfg.get("paths", {}).get("cache", "/tmp")) / "diac_cache.json"
    try:
        cache = json.loads(cache_path.read_text("utf-8"))
    except Exception:  # noqa: BLE001
        cache = {}
    out: list[str] = []
    for i in range(0, len(texts), batch):
        chunk = texts[i:i + batch]
        if all(t in cache for t in chunk):
            out.extend(cache[t] for t in chunk)
            continue
        prompt = ("حوّل كل نص لمصري عامي طبيعي وحط عليه تشكيل كامل عشان يتقرأ صح في تحويل النص لصوت. "
                  "متغيرش المعنى ومتزيدش كلام، وكل عنصر يفضل منفصل. "
                  "رجّع JSON فقط: {\"texts\": [\"...\"]} بنفس الترتيب والعدد.\n\n"
                  + _json.dumps(chunk, ensure_ascii=False))
        body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
                "generationConfig": {"temperature": 0.3, "responseMimeType": "application/json"}}
        got: list[str] = []
        for model in ("gemini-3.5-flash", "gemini-flash-latest", "gemini-3.5-flash-lite"):
            try:
                r = requests.post(f"{base}/models/{model}:generateContent",
                                  headers={"x-goog-api-key": key}, json=body, timeout=120)
                if r.status_code != 200:
                    continue
                raw = "".join(p.get("text", "") for p in
                              r.json()["candidates"][0]["content"].get("parts") or [])
                raw = _re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=_re.M).strip()
                got = _json.loads(raw).get("texts") or []
                if len(got) == len(chunk):
                    break
            except Exception:  # noqa: BLE001
                got = []
        if len(got) != len(chunk):
            # محاولة تانية بدفعة أصغر، وبعدها نكمّل بالنص الأصلي بدل ٢٠ نداء فردي
            small = _diac_batch(chunk[:8], base, key)
            got = small if len(small) == min(8, len(chunk)) else chunk[:len(chunk)]
            got = list(got) + chunk[len(got):]
        for t, g in zip(chunk, got):
            cache[t] = g
        out.extend(got)
        try:
            cache_path.write_text(json.dumps(cache, ensure_ascii=False), "utf-8")
        except Exception:  # noqa: BLE001
            pass
    return out


def _silences(path: Path, noise: str = "-35dB", dur: float = 0.18) -> list[tuple[float, float]]:
    """يرجّع فترات الصمت (بداية، نهاية) في ملف صوتي."""
    import re as _re

    out = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(path),
                          "-af", f"silencedetect=n={noise}:d={dur}", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    starts = [float(x) for x in _re.findall(r"silence_start: ([0-9.]+)", out)]
    ends = [float(x) for x in _re.findall(r"silence_end: ([0-9.]+)", out)]
    return list(zip(starts, ends[:len(starts)]))


def split_on_silence(audio: Path, count: int, weights: list[float] | None = None) -> list[Path]:
    """يقسّم ملف واحد لعدد مقاطع عند أنسب نقاط صمت (أو بنسبة النص لو الصمت قليل)."""
    total = probe_duration(audio)
    sil = _silences(audio)
    cuts: list[float] = []
    if len(sil) >= count - 1:
        # نختار أقرب صمت لكل حد متوقع حسب نسبة عدد الحروف
        weights = weights or [1.0] * count
        acc, targets = 0.0, []
        ssum = sum(weights)
        for w in weights[:-1]:
            acc += w
            targets.append(total * acc / ssum)
        pool = sorted(((s + e) / 2, s, e) for s, e in sil)
        for t in targets:
            if not pool:
                cuts.append(t)
                continue
            best = min(pool, key=lambda c: abs(c[0] - t))
            pool.remove(best)
            cuts.append(best[0])
    else:
        weights = weights or [1.0] * count
        acc, ssum = 0.0, sum(weights)
        for w in weights[:-1]:
            acc += w
            cuts.append(total * acc / ssum)
    cuts = sorted(c for c in cuts if 0.2 < c < total - 0.2)
    parts, start = [], 0.0
    for c in cuts:
        parts.append((start, max(0.25, c - start)))
        start = c
    parts.append((start, max(0.25, total - start)))
    out_paths = []
    for i, (st, dur) in enumerate(parts):
        dst = audio.with_name(f"{audio.stem}_p{i:02d}.mp3")
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                        "-ss", f"{st:.3f}", "-t", f"{dur:.3f}", "-i", str(audio),
                        "-codec:a", "libmp3lame", "-b:a", "96k", str(dst)], check=True)
        out_paths.append(dst)
    return out_paths


def _gemini_one(text: str, out: Path, cfg: dict) -> None:
    """Gemini TTS: يرجّع PCM خام → نحوّله mp3."""
    import base64
    import wave

    import requests

    llm = cfg.get("llm") or {}
    key = llm.get("api_key") or ""
    if not key:
        raise VoiceFailed("مفيش مفتاح Gemini للصوت")
    base = (llm.get("base_url") or "https://generativelanguage.googleapis.com/v1beta").rstrip("/")
    voice = (cfg.get("voice") or {}).get("name") or DEFAULT_GEMINI_VOICE
    body = {"contents": [{"role": "user",
                          "parts": [{"text": "اقرأ النص ده بصوت مصري طبيعي: " + text}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {
                                     "prebuiltVoiceConfig": {"voiceName": voice}}}}}
    last = ""
    for attempt in (0, 1, 2):
        r = requests.post(f"{base}/models/{GEMINI_TTS_MODEL}:generateContent",
                          headers={"x-goog-api-key": key}, json=body, timeout=180)
        if r.status_code == 200:
            for part in r.json()["candidates"][0]["content"].get("parts") or []:
                data = (part.get("inlineData") or {}).get("data")
                if not data:
                    continue
                raw = base64.b64decode(data)
                wav = out.with_suffix(".wav")
                w = wave.open(str(wav), "wb")
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
                w.writeframes(raw); w.close()
                subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                                "-i", str(wav), "-codec:a", "libmp3lame", "-b:a", "96k", str(out)],
                               check=True)
                wav.unlink(missing_ok=True)
                return
        last = f"{r.status_code} {r.text[:120]}"
        time.sleep(1.5)
    raise VoiceFailed(f"Gemini TTS فشل: {last}")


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
        # ممنوع الرجوع لـ gTTS (فصحى) بصمت — لو الصوت المصري فشل، الطلب يفشل ويتبلّغ
        await _edge_one(text, out, cfg, sem)

    await asyncio.gather(*(job(t, p) for t, p in items))


def synthesize_many(items: list[tuple[str, Path]], cfg: dict) -> list[Path]:
    """items: [(نص, مسار)] → يولّد كل المقاطع مرة واحدة على التوازي."""
    for _, p in items:
        Path(p).parent.mkdir(parents=True, exist_ok=True)
    provider = cfg["voice"].get("provider", "edge")
    if provider == "gtts":
        for t, p in items:
            _gtts_one(t, p)
        return [p for _, p in items]

    if provider == "gemini":
        texts = [t for t, _ in items]
        # النص بيتقرا زي ما هو مكتوب بالمصري (مفيش تشكيل) — قرار المستخدم
        diacs = diacritize_many(texts, cfg) if (cfg.get("voice") or {}).get("diacritize") else texts
        group = int((cfg.get("voice") or {}).get("group_size") or 0)
        if group > 1 and len(items) > 1:
            # توليد بأقسام: طلب واحد لكل مجموعة، وبعدها تقطيع على الصمت
            return _synthesize_grouped(items, diacs, cfg, group)
        from concurrent.futures import ThreadPoolExecutor

        jobs = [(d, Path(p)) for d, (_, p) in zip(diacs, items)]
        with ThreadPoolExecutor(max_workers=CONCURRENCY) as pool:
            list(pool.map(lambda j: _gemini_one(j[0], j[1], cfg), jobs))
        return [p for _, p in items]

    try:
        asyncio.run(_run_batch(items, cfg))
    except Exception as exc:  # noqa: BLE001
        raise VoiceFailed(f"الصوت المصري فشل: {exc}") from exc
    return [p for _, p in items]


def synthesize(text: str, out_path: str | Path, cfg: dict) -> Path:
    out = Path(out_path)
    synthesize_many([(text, out)], cfg)
    return out
