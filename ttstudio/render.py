"""الرندر: مشاهد بكين برنز + تجميع + مؤثرات انتقال + لونج وشورت."""
from __future__ import annotations

import json
import os
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import tts


def _run(args: list[str]) -> None:
    proc = subprocess.run(args, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {proc.stderr[-1200:]}")


def make_whoosh(path: str | Path, seconds: float = 0.7) -> Path:
    """مؤثر انتقال (بدون موسيقى) — ضوضاء مُفلترة بتطلع كـ swoosh."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
          "-f", "lavfi", "-i", f"anoisesrc=d={seconds}:c=pink:a=0.7",
          "-af", ("highpass=f=250,lowpass=f=7000,"
                  "afade=t=in:st=0:d=0.06,afade=t=out:st=0.22:d=0.45,volume=0.55"),
          "-ar", "44100", "-ac", "2", str(p)])
    return p


def scene_clip(frame: str | Path, audio: str | Path, duration: float, size: tuple[int, int],
               out: str | Path, fps: int = 25, zoom: float = 0.10, pad: float = 0.35) -> Path:
    w, h = size
    frames = max(2, int(round(duration * fps)))
    src_w, src_h = int(w * 1.12) // 2 * 2, int(h * 1.12) // 2 * 2
    vf = (
        f"scale={src_w}:{src_h}:force_original_aspect_ratio=increase,"
        f"crop={src_w}:{src_h},"
        f"zoompan=z='min(1+{zoom}*on/{frames},{1 + zoom})':"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={w}x{h}:fps={fps},"
        f"format=yuv420p"
    )
    af = f"aresample=44100,apad=pad_dur={pad},atrim=0:{duration:.3f},asetpts=N/SR/TB"
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
          "-loop", "1", "-i", str(frame), "-i", str(audio),
          "-filter_complex", f"[0:v]{vf}[v];[1:a]{af}[a]",
          "-map", "[v]", "-map", "[a]", "-t", f"{duration:.3f}",
          "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage", "-crf", "21",
          "-threads", "0", "-r", str(fps),
          "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2",
          "-pix_fmt", "yuv420p", str(out)])
    return Path(out)


def concat(clips: list[Path], out: Path, workdir: Path) -> Path:
    lst = workdir / "concat.txt"
    lst.write_text("".join(f"file '{c.resolve()}'\n" for c in clips), "utf-8")
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
          "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out)])
    return out


def add_whooshes(base: Path, boundaries: list[float], whoosh: Path, out: Path,
                 volume: float = 0.35, workdir: Path | None = None) -> Path:
    """يحط مؤثر انتقال عند كل حد مشهد."""
    if not boundaries:
        base.replace(out)
        return out
    inputs = ["-i", str(base), "-i", str(whoosh)]
    parts, labels = [], []
    n = len(boundaries)
    parts.append(f"[1:a]asplit={n}" + "".join(f"[s{i}]" for i in range(n)))
    for i, t in enumerate(boundaries):
        ms = int(max(0.0, t - 0.15) * 1000)
        parts.append(f"[s{i}]adelay={ms}|{ms},volume={volume}[w{i}]")
        labels.append(f"[w{i}]")
    parts.append(f"[0:a]{''.join(labels)}amix=inputs={n + 1}:duration=first:normalize=0[a]")
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs,
          "-filter_complex", ";".join(parts), "-map", "0:v", "-map", "[a]",
          "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", str(out)])
    return Path(out)


def build_video(segments: list[dict], size: tuple[int, int], out_path: Path, workdir: Path,
                cfg: dict, whoosh: Path | None = None) -> dict:
    """segments: [{frame, audio, duration}] → فيديو واحد بالمقاس المطلوب."""
    r = cfg["render"]
    fps = int(r.get("fps", 25))
    pad = float(r.get("pad_seconds", 0.35))
    zoom = float(r.get("kenburns_zoom", 0.10))
    clips_dir = workdir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    # قاعدة 42: ممنوع إعادة استخدام كليب قديم — بنفضّي كليبات النسخة دي قبل الرندر
    for stale in clips_dir.glob(f"{out_path.stem}_*.mp4"):
        try:
            stale.unlink()
        except OSError:
            pass
    jobs = []
    for i, seg in enumerate(segments):
        dur = max(1.2, seg["duration"] + pad)
        # بصمة للكليب: لو الكادر أو الصوت اتغيروا، الكليب القديم مايتعادش استخدامه
        sig = ""
        try:
            sig = (f"{int(Path(seg['frame']).stat().st_mtime)}-"
                   f"{int(Path(seg['audio']).stat().st_mtime)}")
        except Exception:  # noqa: BLE001
            sig = ""
        tag = f"_{abs(hash(sig)) % 100000:05d}" if sig else ""
        jobs.append((i, dur, clips_dir / f"{out_path.stem}_{i:02d}{tag}.mp4", seg))

    def _one(job):
        i, dur, out, seg = job
        if out.exists() and out.stat().st_size > 20000:
            return out                     # استئناف: الكليب اتعمل قبل كده
        part = out.with_name(out.stem + ".part.mp4")   # ffmpeg محتاج امتداد معروف
        scene_clip(seg["frame"], seg["audio"], dur, size, part, fps=fps, zoom=zoom, pad=pad)
        os.replace(part, out)              # ما يبقاش كليب ناقص لو العملية اتقطعت
        return out

    workers = max(1, min(4, (os.cpu_count() or 1) + 1))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        clips = list(pool.map(_one, jobs))
    boundaries, t = [], 0.0
    for _, dur, _, _seg in jobs:
        t += dur
        boundaries.append(t)
    base = concat(clips, workdir / f"{out_path.stem}_base.mp4", workdir)
    if whoosh and whoosh.exists():
        add_whooshes(base, boundaries[:-1], whoosh, out_path, float(r.get("whoosh_volume", 0.35)))
    else:
        base.replace(out_path)
    return {"path": str(out_path), "duration": round(tts.probe_duration(out_path), 2),
            "size": list(size), "scenes": len(segments),
            "rendered_at": int(out_path.stat().st_mtime) if out_path.exists() else 0}


def make_preview(src: str | Path, dst: str | Path, width: int = 720) -> Path:
    """نسخة خفيفة للمعاينة على الموبايل (بتفتح بسرعة على النت الضعيف)."""
    src, dst = Path(src), Path(dst)
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
          "-vf", f"scale={width}:-2:flags=fast_bilinear",
          "-c:v", "libx264", "-preset", "ultrafast", "-crf", "32", "-tune", "stillimage",
          "-c:a", "aac", "-b:a", "96k", "-ac", "1",
          "-movflags", "+faststart", str(dst)])
    return dst
