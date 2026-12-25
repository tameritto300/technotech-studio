"""البايبلاين الكامل: موضوع + نقاط + صور → سكربت → صوت → كروت → لونج + شورت + كابشن.

مقسّم مرحلتين عشان يشتغل على السيرفر من غير ما يعلّق الطلب:
  prepare: سكربت + صوت + كروت وكادرات (يتخزن في prep.json)
  render : الفيديو الطويل + الشورت + الكابشن
"""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from . import captions, cards, logs, render, rules, script, tts

REEL_MAX_SECONDS = rules.REEL_MAX_SECONDS


def _retry(fn, attempts: int = 3, delay: float = 1.5, label: str = ""):
    """إعادة محاولة تلقائية للخطوات اللي بتفشل (شبكة / TTS / رندر)."""
    last = None
    for i in range(max(1, attempts)):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001
            last = exc
            logs.log_error(f"retry:{label}#{i + 1}", exc)
            if i + 1 < attempts:
                time.sleep(delay * (i + 1))
    raise last


def _status(project_dir: Path, stage: str, percent: int, message: str = "", extra: dict | None = None):
    data = {"stage": stage, "percent": percent, "message": message,
            "updated": time.strftime("%Y-%m-%dT%H:%M:%S"), **(extra or {})}
    (project_dir / "status.json").write_text(json.dumps(data, ensure_ascii=False), "utf-8")


def prepare(pd: Path, spec: dict, cfg: dict) -> dict:
    for sub in ("audio", "frames", "cards", "out", "work", "images"):
        (pd / sub).mkdir(parents=True, exist_ok=True)

    _status(pd, "script", 5, "بكتب السكربت...")
    scr = None
    if spec.get("reuse_script") and (pd / "script.json").exists():
        try:
            cached = json.loads((pd / "script.json").read_text("utf-8"))
            if cached.get("scenes"):
                scr = cached          # استئناف: السكربت موجود، متعيدهوش من الأول
        except Exception:  # noqa: BLE001
            scr = None
    if scr is None:
        scr = script.build({**spec, "target_seconds": spec.get("target_seconds") or 0}, cfg)
    # قاعدة 40: توصية بصفحة تكنو تك على فيسبوك — جملة منطوقة في الـCTA (باسم الصفحة، من غير لينك)
    _reco = "وتابع صفحة تكنو تك على فيسبوك"
    if _reco not in (scr.get("cta") or ""):
        scr["cta"] = ((scr.get("cta") or "").strip().rstrip(".") + "، " + _reco + ".").strip("، ")
    (pd / "script.json").write_text(json.dumps(scr, ensure_ascii=False, indent=2), "utf-8")

    images = [p for p in spec.get("images", []) if p]
    scenes = []
    for i, sc in enumerate(scr["scenes"]):
        img = images[i] if i < len(images) else (images[-1] if images else None)
        scenes.append({"text": sc["text"], "headline": sc.get("headline", ""), "image": img})

    # الصوت: الموجود منه بيتعاد استخدامه (لو المشروع اتعمل قبل كده)
    _status(pd, "voice", 12, "بسجل الصوت...")
    jobs, todo = [], []
    for name, text in [("hook", scr["hook"])] + \
            [(f"scene_{i:02d}", sc["text"]) for i, sc in enumerate(scenes)] + [("cta", scr["cta"])]:
        p = pd / "audio" / f"{name}.mp3"
        jobs.append((text, p))
        if not (p.exists() and p.stat().st_size > 1500):
            todo.append((text, p))
    if todo:
        _retry(lambda: tts.synthesize_many(todo, cfg), attempts=int(cfg.get("security", {}).get("retry_attempts", 3)),
               label="tts")

    segments = [{"kind": "hook", "audio": str(jobs[0][1]), "duration": tts.probe_duration(jobs[0][1]),
                 "headline": scr["title"]}]
    for i, sc in enumerate(scenes):
        a = jobs[i + 1][1]
        segments.append({"kind": "scene", "audio": str(a), "duration": tts.probe_duration(a),
                         "headline": sc["headline"], "image": sc["image"], "index": i})
    segments.append({"kind": "cta", "audio": str(jobs[-1][1]), "duration": tts.probe_duration(jobs[-1][1]),
                     "headline": "اشترك في قناة تكنو تك"})

    # الكروت والكادرات
    _status(pd, "cards", 24, "برسم الكروت...")
    long_size = tuple(cfg["render"]["long_size"])
    short_size = tuple(cfg["render"]["short_size"])
    kicker = f"{cfg['channel']['name']} • {cfg['channel'].get('tagline', 'أحدث أخبار التقنية')}"
    cards.opening_card(cfg, scr["title"], kicker, long_size).save(
        pd / "cards" / "opening_long.png")
    cards.opening_card(cfg, scr["title"], kicker, short_size).save(
        pd / "cards" / "opening_short.png")
    cards.thumbnail(cfg, scr["title"]).save(pd / "cards" / "thumbnail.jpg", quality=92)
    cards.end_card(cfg, long_size).save(pd / "cards" / "end_long.png")
    cards.end_card(cfg, short_size).save(pd / "cards" / "end_short.png")

    for i, seg in enumerate(segments):
        if seg["kind"] == "hook":
            fl, fs = pd / "cards" / "opening_long.png", pd / "cards" / "opening_short.png"
        elif seg["kind"] == "cta":
            fl, fs = pd / "cards" / "end_long.png", pd / "cards" / "end_short.png"
        else:
            fl = pd / "frames" / f"long_{i:02d}.png"
            fs = pd / "frames" / f"short_{i:02d}.png"
            cards.scene_frame(seg.get("image"), long_size, cfg, headline=seg.get("headline"),
                              seed=i).save(fl)
            cards.scene_frame(seg.get("image"), short_size, cfg, headline=seg.get("headline"),
                              seed=i).save(fs)
        seg["frame_long"], seg["frame_short"] = str(fl), str(fs)

    prep = {"script": scr, "segments": segments}
    (pd / "prep.json").write_text(json.dumps(prep, ensure_ascii=False, indent=2), "utf-8")
    _status(pd, "prepared", 30, "السكربت والصوت والكروت جاهزين")
    return prep


def render_all(pd: Path, cfg: dict) -> dict:
    prep = json.loads((pd / "prep.json").read_text("utf-8"))
    scr, segments = prep["script"], prep["segments"]
    long_size = tuple(cfg["render"]["long_size"])
    short_size = tuple(cfg["render"]["short_size"])

    whoosh = render.make_whoosh(pd / "work" / "whoosh.wav")

    _status(pd, "long", 35, "برندر الفيديو الطويل (1920×1080)...")
    long_segments = [{"frame": s["frame_long"], "audio": s["audio"], "duration": s["duration"]}
                     for s in segments]
    long_info = _retry(lambda: render.build_video(long_segments, long_size, pd / "out" / "long.mp4",
                                                  pd / "work", cfg, whoosh), label="render-long")
    _status(pd, "long", 72, f"اللونج جاهز ({long_info['duration']} ثانية)")

    _status(pd, "short", 75, "برندر الشورت (1080×1920)...")
    picks = set(scr.get("short_scenes", []))
    short_segments = [segments[0]]
    spent = segments[0]["duration"]
    for i, s in enumerate(segments[1:-1]):
        if i in picks and spent + s["duration"] <= 30:
            short_segments.append(s)
            spent += s["duration"]
    short_segments.append(segments[-1])
    # قاعدة القناة: لو الشورت بنفس طول الفيديو، مننشرهوش كريل — نقصّره
    long_total = sum(s["duration"] for s in segments)
    while len(short_segments) > 3 and sum(s["duration"] for s in short_segments) > long_total - 6:
        short_segments.pop(-2)
    short_segments = [{"frame": s["frame_short"], "audio": s["audio"], "duration": s["duration"]}
                      for s in short_segments]
    short_info = _retry(lambda: render.build_video(short_segments, short_size, pd / "out" / "short.mp4",
                                                   pd / "work", cfg, whoosh), label="render-short")

    # قاعدة 39: نسخة ريل للفيسبوك — عمودية، مقصوصة من سكربت اللونج، لحد 90 ثانية
    _status(pd, "reel", 85, "برندر نسخة الريل للفيسبوك...")
    reel_segments, spent_reel = [], 0.0
    for seg in segments:
        if reel_segments and spent_reel + seg["duration"] > REEL_MAX_SECONDS:
            break
        reel_segments.append(seg)
        spent_reel += seg["duration"]
    if reel_segments[-1] is not segments[-1]:
        reel_segments.append(segments[-1])
    reel_rows = [{"frame": s["frame_short"], "audio": s["audio"], "duration": s["duration"]}
                 for s in reel_segments]
    reel_info = _retry(lambda: render.build_video(reel_rows, short_size, pd / "out" / "reel.mp4",
                                                  pd / "work", cfg, whoosh), label="render-reel")

    # قاعدة 45: ستينج في الأول وكارت نهاية في الآخر لكل نسخة
    from . import sting as _sting
    for _info, _name in ((long_info, "long.mp4"), (short_info, "short.mp4"), (reel_info, "reel.mp4")):
        _path = pd / "out" / _name
        if not _path.exists():
            continue
        try:
            _before = _sting._probe(_path)["duration"]
            _sting.wrap(_path)
            _after = _sting._probe(_path)["duration"]
            if _after > _before:
                _info["duration"] = round(_after, 2)
                _info["sting"] = True
        except Exception as exc:  # noqa: BLE001
            logs.log_error("sting-wrap", exc)

    # قاعدة 43: فحص النطق بالتحويل الصوتي على الصوت النهائي (في الخلفية)
    def _asr_check() -> None:
        try:
            items = {}
            for s in segments:
                name = Path(s["audio"]).stem
                exp = next((x for x in [scr.get("hook")] +
                            [sc.get("text", "") for sc in scr.get("scenes", [])] +
                            [scr.get("cta")] if x and name in ("hook", "cta")) or "", "")
                if name.startswith("scene_"):
                    idx = int(name.split("_")[1])
                    exp = scr["scenes"][idx].get("text", "") if idx < len(scr["scenes"]) else ""
                if not exp:
                    continue
                res = tts.verify_transcript(Path(s["audio"]), exp, cfg)
                items[name] = {"ok": bool(res.get("ok")), "heard": (res.get("heard") or "")[:200],
                               "overlap": res.get("overlap")}
            (pd / "transcript_check.json").write_text(
                json.dumps({"checked_at": time.strftime("%Y-%m-%d %H:%M"), "items": items},
                           ensure_ascii=False, indent=2), "utf-8")
        except Exception as exc:  # noqa: BLE001
            logs.log_error("asr-check", exc)

    threading.Thread(target=_asr_check, daemon=True, name="asr-check").start()

    # نسخة المعاينة بتتعمل في الخلفية عشان ما تأخرش تسليم الفيديو
    def _previews() -> None:
        try:
            render.make_preview(pd / "out" / "short.mp4", pd / "out" / "short_preview.mp4", 480)
            render.make_preview(pd / "out" / "long.mp4", pd / "out" / "long_preview.mp4", 640)
            from . import vault
            if vault.enabled():
                vault.push(pd.parent, pd.name,
                           only=["out/short_preview.mp4", "out/long_preview.mp4"])
        except Exception as exc:  # noqa: BLE001
            logs.log_error("preview", exc)

    threading.Thread(target=_previews, daemon=True, name="previews").start()

    caps = captions.build(scr, cfg)
    (pd / "captions.json").write_text(json.dumps(caps, ensure_ascii=False, indent=2), "utf-8")

    manifest = {
        "title": scr["title"],
        "topic": scr.get("topic", ""),
        "hook": scr["hook"],
        "long": long_info,
        "short": short_info,
        "reel": reel_info,
        "cards": {"opening": "cards/opening_long.png", "opening_short": "cards/opening_short.png",
                  "thumbnail": "cards/thumbnail.jpg", "end": "cards/end_long.png"},
        "captions": caps,
        "sources": scr.get("sources", []),
        "files": {"long": "out/long.mp4", "short": "out/short.mp4", "captions": "captions.json",
                  "script": "script.json", "thumbnail": "cards/thumbnail.jpg",
                  "long_preview": "out/long_preview.mp4",
                  "short_preview": "out/short_preview.mp4"},
    }
    (pd / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), "utf-8")
    _status(pd, "done", 100, "الفيديوهات جاهزة", {"manifest": manifest})
    return manifest


def run(pd: str | Path, spec: dict, cfg: dict) -> dict:
    pd = Path(pd)
    prepare(pd, spec, cfg)
    return render_all(pd, cfg)
