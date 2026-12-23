"""يولّد أيقونات التطبيق وسبلاش سكرين بكل المقاسات من تصميم واحد."""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "ui" / "icons"
OUT.mkdir(parents=True, exist_ok=True)
FONT = ROOT / "assets" / "fonts" / "Cairo-var.ttf"
AR_FONT = ROOT / "assets" / "fonts" / "Tajawal-Bold.ttf"

ACCENT = (0, 226, 255)
ACCENT2 = (124, 58, 237)
BG = (7, 11, 22)


def _grad(size: int) -> Image.Image:
    img = Image.new("RGB", (size, size))
    d = ImageDraw.Draw(img)
    for y in range(size):
        t = y / max(1, size - 1)
        r = int(ACCENT[0] * (1 - t) + ACCENT2[0] * t)
        g = int(ACCENT[1] * (1 - t) + ACCENT2[1] * t)
        b = int(ACCENT[2] * (1 - t) + ACCENT2[2] * t)
        d.line([(0, y), (size, y)], fill=(r, g, b))
    return img


def icon(size: int, maskable: bool = False) -> Image.Image:
    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = _grad(size).convert("RGBA")
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1],
                                           radius=int(size * (0.22 if not maskable else 0.5)), fill=255)
    base.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(base)
    fs = int(size * (0.44 if not maskable else 0.34))
    font = ImageFont.truetype(str(FONT), fs)
    text = "TT"
    box = d.textbbox((0, 0), text, font=font)
    tw, th = box[2] - box[0], box[3] - box[1]
    d.text(((size - tw) / 2 - box[0], (size - th) / 2 - box[1] - size * 0.02), text,
           font=font, fill=(255, 255, 255, 255))
    return base


def splash(w: int, h: int) -> Image.Image:
    img = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(img)
    for y in range(int(h * 0.55)):
        a = 1 - y / (h * 0.55)
        d.line([(0, y), (w, y)], fill=(int(7 + 12 * a), int(11 + 22 * a), int(22 + 40 * a)))
    s = int(min(w, h) * 0.30)
    ic = icon(s).convert("RGBA")
    img.paste(ic, ((w - s) // 2, int(h * 0.36)), ic)
    font = ImageFont.truetype(str(AR_FONT), int(min(w, h) * 0.055))
    text = "تكنو تك ستوديو"
    box = d.textbbox((0, 0), text, font=font)
    d.text(((w - (box[2] - box[0])) / 2, int(h * 0.36) + s + int(min(w, h) * 0.04)), text,
           font=font, fill=(234, 240, 255))
    return img


def main() -> None:
    for s in (72, 96, 128, 144, 152, 167, 180, 192, 256, 384, 512, 1024):
        icon(s).save(OUT / f"icon-{s}.png")
    icon(512, maskable=True).save(OUT / "maskable-512.png")
    icon(180).save(OUT / "apple-touch-icon.png")
    icon(32).save(ROOT / "ui" / "favicon-32.png")
    for w, h in ((750, 1334), (1170, 2532), (1242, 2208), (1536, 2048), (2048, 2732)):
        splash(w, h).save(OUT / f"splash-{w}x{h}.png")
    print("icons:", len(list(OUT.glob('*.png'))))


if __name__ == "__main__":
    main()
