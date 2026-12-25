"""قاعدة 45: كل فيديو يبدأ بستينج الشعار وينتهي بكارت النهاية.

الملفين معتمدين من المستخدم (٢٥ ديسمبر ٢٠٢٦) وفي assets/sting/:
  sting_v.mp4  1080×1920
  sting_h.mp4  1920×1080
كل واحد ٨٤ فريم / ٢.٨ ثانية / ٣٠fps / H.264 / صامت، وآخر فريم فيه هو
الهولد المعتمد، وهو نفسه اللي بيتحط ككارت نهاية ثابت.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STING_DIR = ROOT / "assets" / "sting"
STING_V = STING_DIR / "sting_v.mp4"
STING_H = STING_DIR / "sting_h.mp4"

HEAD_SECONDS = 2.8      # طول الستينج زي ما اتعمل بالظبط
END_SECONDS = 2.0       # كارت النهاية: الهولد ثابت
LAST_FRAME = 83         # آخر فريم في الستينج (٨٤ فريم من 0 لـ83)
SIZE = 16               # بصمة الفريم 16×16 رمادي
SAME = 18.0             # أقصى فرق مسموح بين فريمين يعتبروا نفس الصورة


def reference(vertical: bool) -> Path:
    return STING_V if vertical else STING_H


def _probe(path: Path) -> dict:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height:format=duration",
         "-of", "default=nw=1", str(path)],
        capture_output=True, text=True, timeout=45)
    w = h = 0
    dur = 0.0
    for line in out.stdout.splitlines():
        k, _, v = line.partition("=")
        if k == "width":
            w = int(v or 0)
        elif k == "height":
            h = int(v or 0)
        elif k == "duration":
            try:
                dur = float(v or 0)
            except ValueError:
                dur = 0.0
    return {"width": w, "height": h, "duration": dur}


def _has_audio(path: Path) -> bool:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a",
                          "-show_entries", "stream=index", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, timeout=45)
    return bool(out.stdout.strip())


def _gray(path: Path, last: bool = False) -> list[int] | None:
    """بصمة الفريم الأول أو الأخير: 16×16 رمادي."""
    args = ["ffmpeg", "-v", "error"]
    if last:
        args += ["-sseof", "-0.12"]
    args += ["-i", str(path), "-frames:v", "1",
             "-vf", f"scale={SIZE}:{SIZE}:flags=area,format=gray",
             "-f", "rawvideo", "-"]
    try:
        out = subprocess.run(args, capture_output=True, timeout=90)
    except Exception:  # noqa: BLE001
        return None
    raw = out.stdout[-SIZE * SIZE:]
    return list(raw) if len(raw) == SIZE * SIZE else None


def _diff(a: list[int] | None, b: list[int] | None) -> float:
    if not a or not b or len(a) != len(b):
        return 999.0
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def check(video: Path) -> tuple[bool, str]:
    """(True, "") لو الفيديو بيبدأ بالستينج وينتهي بكارت النهاية."""
    video = Path(video)
    info = _probe(video)
    if not info["width"]:
        return False, "الملف مش فيديو سليم"
    ref = reference(info["height"] > info["width"])
    if not ref.exists():
        return False, f"ملف الستينج مش موجود: {ref}"
    d_head = _diff(_gray(video), _gray(ref))
    d_tail = _diff(_gray(video, last=True), _gray(ref, last=True))
    bad = []
    if d_head > SAME:
        bad.append(f"أول فريم مش الستينج (فرق {d_head:.0f})")
    if d_tail > SAME:
        bad.append(f"آخر فريم مش كارت النهاية (فرق {d_tail:.0f})")
    if bad:
        return False, " | ".join(bad)
    return True, ""


def wrap(video: Path, out: Path | None = None) -> Path:
    """بيلزق الستينج في الأول وكارت النهاية في الآخر. بيرجع مسار الملف النهائي."""
    video = Path(video)
    out = Path(out) if out else video
    info = _probe(video)
    if not info["width"]:
        raise ValueError(f"مش فيديو سليم: {video}")
    ok, _why = check(video)
    if ok:
        return video                       # متلفّف خلاص
    w, h = info["width"], info["height"]
    ref = reference(h > w)
    if not ref.exists():
        raise FileNotFoundError(ref)
    fps = 30
    fit = f"scale={w}:{h}:force_original_aspect_ratio=decrease,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td) / (out.stem + "_sting.mp4")
        still = Path(td) / "endcard.png"
        ex = subprocess.run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.12", "-i", str(ref),
                             "-frames:v", "1", str(still)],
                            capture_output=True, text=True, timeout=120)
        if ex.returncode != 0 or not still.exists():
            raise RuntimeError(f"مش قادر أطلع فريم النهاية: {ex.stderr[-300:]}")
        audio_in = _has_audio(video)
        filt = [
            f"[0:v]{fit},setsar=1,fps={fps}[v0]",
            f"[1:v]scale={w}:{h},setsar=1,fps={fps}[v1]",
            f"[2:v]{fit},setsar=1,fps={fps},trim=duration={END_SECONDS},setpts=PTS-STARTPTS[v2]",
            f"anullsrc=r=48000:cl=stereo,atrim=0:{HEAD_SECONDS},asetpts=N/SR/TB[a0]",
        ]
        if audio_in:
            filt.append(f"[1:a]aresample=48000,apad=whole_dur={max(1.0, info['duration'])},asetpts=N/SR/TB[a1]")
        else:
            filt.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{max(1.0, info['duration'])},"
                        "asetpts=N/SR/TB[a1]")
        filt.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{END_SECONDS},asetpts=N/SR/TB[a2]")
        filt.append("[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[v][a]")
        args = ["ffmpeg", "-y", "-v", "error",
                "-i", str(ref), "-i", str(video),
                "-loop", "1", "-framerate", str(fps), "-t", str(END_SECONDS), "-i", str(still),
                "-filter_complex", ";".join(filt), "-map", "[v]", "-map", "[a]",
                "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
                "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "160k",
                "-movflags", "+faststart", str(tmp)]
        res = subprocess.run(args, capture_output=True, text=True, timeout=1800)
        if res.returncode != 0 or not tmp.exists() or tmp.stat().st_size < 10000:
            raise RuntimeError(f"فشل لزق الستينج (rc={res.returncode}): {res.stderr[-600:]}")
        tmp.replace(out)
    return out
