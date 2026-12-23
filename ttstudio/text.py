"""أدوات رسم النص العربي (تشكيل الحروف + الاتجاه من اليمين للشمال)."""
from __future__ import annotations

import os
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = Path(os.environ.get("TT_FONT_DIR", ROOT / "assets" / "fonts"))
# Cairo: خط عربي حديث وبيغطي اللاتيني كمان (مهم لأسماء زي Android و WhatsApp)
CAIRO = str(FONT_DIR / "Cairo-var.ttf")
DISPLAY = CAIRO
BOLD = CAIRO
REGULAR = CAIRO
LATIN = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
LATIN_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
WEIGHTS = {"display": "Black", "bold": "Bold", "regular": "Regular"}

# اتجاه ولغة موحّدين لكل نص عربي مرسوم
RTL = {"direction": "rtl", "language": "ar"}


def font(path: str, size: int, weight: str | None = None) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(path, max(8, int(size)))
    if weight:
        try:
            f.set_variation_by_name(weight)
        except Exception:  # خط ثابت مش متغير
            pass
    return f


def display(size: int) -> ImageFont.FreeTypeFont:
    return font(DISPLAY, size, WEIGHTS["display"])


def bold(size: int) -> ImageFont.FreeTypeFont:
    return font(BOLD, size, WEIGHTS["bold"])


def regular(size: int) -> ImageFont.FreeTypeFont:
    return font(REGULAR, size, WEIGHTS["regular"])


def text_width(draw: ImageDraw.ImageDraw, text: str, f: ImageFont.FreeTypeFont) -> float:
    return draw.textlength(text, font=f, **RTL)


def wrap(text: str, f: ImageFont.FreeTypeFont, max_w: int, draw: ImageDraw.ImageDraw) -> list[str]:
    words = text.split()
    if not words:
        return [""]
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = (cur + " " + w).strip()
        if text_width(draw, cand, f) <= max_w or not cur:
            cur = cand
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def fit(
    text: str,
    font_path: str,
    max_w: int,
    max_h: int,
    start: int,
    min_size: int = 28,
    max_lines: int = 4,
    draw: ImageDraw.ImageDraw | None = None,
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """يصغّر الخط لحد ما النص يدخل في المساحة المحددة."""
    scratch = draw or ImageDraw.Draw(Image.new("L", (10, 10)))
    size = start
    weight = "Black" if font_path == DISPLAY else None
    while size >= min_size:
        f = font(font_path, size, weight)
        lines = wrap(text, f, max_w, scratch)
        line_h = int(size * 1.32)
        if len(lines) <= max_lines and len(lines) * line_h <= max_h:
            return f, lines
        size -= max(4, size // 18)
    f = font(font_path, min_size, weight)
    return f, wrap(text, f, max_w, scratch)[:max_lines]


def draw_rtl(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, f, fill, anchor="ra", **kw):
    draw.text(xy, text, font=f, fill=fill, anchor=anchor, **RTL, **kw)


def text_block(
    lines: list[str],
    f: ImageFont.FreeTypeFont,
    fill=None,
    gradient: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None,
    extrude: int = 0,
    extrude_color: tuple[int, int, int] = (120, 78, 0),
    glow: int = 0,
    glow_color: tuple[int, int, int] = (255, 190, 60),
    line_gap: float = 1.32,
) -> Image.Image:
    """يبني صورة RGBA للنص بظل بارز (3D) وتدرّج لوني."""
    scratch = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    line_h = int(f.size * line_gap)
    widths = [int(text_width(scratch, ln, f)) for ln in lines] or [10]
    pad = extrude + glow + 6
    w = max(widths) + pad * 2
    h = line_h * len(lines) + pad * 2
    block = Image.new("RGBA", (w, h), (0, 0, 0, 0))

    def draw_lines(target: ImageDraw.ImageDraw, dx: int, dy: int, color):
        for i, ln in enumerate(lines):
            y = pad + i * line_h + dy
            target.text((w - pad + dx, y), ln, font=f, fill=color, anchor="ra", **RTL)

    if extrude:
        ext = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        de = ImageDraw.Draw(ext)
        for i in range(extrude, 0, -1):
            shade = tuple(int(c * (0.45 + 0.55 * (1 - i / extrude))) for c in extrude_color)
            draw_lines(de, i, i, shade + (255,))
        block.alpha_composite(ext)

    if glow:
        mask = Image.new("L", (w, h), 0)
        dm = ImageDraw.Draw(mask)
        for i, ln in enumerate(lines):
            dm.text((w - pad, pad + i * line_h), ln, font=f, fill=255, anchor="ra", **RTL)
        from PIL import ImageFilter

        halo = mask.filter(ImageFilter.GaussianBlur(glow))
        halo_layer = Image.new("RGBA", (w, h), glow_color + (0,))
        halo_layer.putalpha(halo.point(lambda v: int(v * 0.85)))
        block.alpha_composite(halo_layer)

    if gradient:
        mask = Image.new("L", (w, h), 0)
        dm = ImageDraw.Draw(mask)
        for i, ln in enumerate(lines):
            dm.text((w - pad, pad + i * line_h), ln, font=f, fill=255, anchor="ra", **RTL)
        top, bottom = gradient
        grad = Image.new("RGB", (1, h))
        for y in range(h):
            t = y / max(1, h - 1)
            grad.putpixel((0, y), tuple(int(top[c] + (bottom[c] - top[c]) * t) for c in range(3)))
        grad = grad.resize((w, h))
        face = grad.convert("RGBA")
        face.putalpha(mask)
        block.alpha_composite(face)
    elif fill:
        face = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        df = ImageDraw.Draw(face)
        draw_lines(df, 0, 0, fill)
        block.alpha_composite(face)

    return block
