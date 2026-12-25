"""توليد كروت الفيديو: كارت الافتتاح، المصغّرة، كارت النهاية، وخلفيات المشاهد."""
from __future__ import annotations

import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from . import text as T

LAST_META: dict = {}

YELLOW_TOP = (255, 228, 96)
YELLOW_BOTTOM = (255, 152, 0)
CYAN = (0, 226, 255)
PURPLE = (124, 58, 237)
LATIN_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


# ---------------------------------------------------------------- خلفيات
def _radial(w: int, h: int, cx: float, cy: float, r: float, color, strength: float) -> np.ndarray:
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.sqrt(((xx - cx * w) / r) ** 2 + ((yy - cy * h) / r) ** 2)
    falloff = np.clip(1.0 - d, 0, 1) ** 2
    layer = np.zeros((h, w, 3), dtype=np.float32)
    for i in range(3):
        layer[:, :, i] = falloff * color[i] * strength
    return layer


def glow_background(w: int, h: int, seed: int = 3) -> Image.Image:
    rng = random.Random(seed)
    base = np.zeros((h, w, 3), dtype=np.float32)
    base[:, :] = (6, 9, 20)
    base += _radial(w, h, 0.20, 0.22, 1.10, CYAN, 0.50)
    base += _radial(w, h, 0.84, 0.80, 1.15, PURPLE, 0.52)
    base += _radial(w, h, 0.60, 0.08, 0.70, (255, 170, 40), 0.18)
    overlay = Image.new("RGB", (w, h), (0, 0, 0))
    od = ImageDraw.Draw(overlay)
    for _ in range(12):
        x = rng.randint(-int(w * 0.2), int(w * 1.2))
        od.line([(x, 0), (x + int(w * 0.22), h)], fill=(26, 78, 105), width=rng.randint(1, 3))
    base += np.asarray(overlay, dtype=np.float32) * 0.30
    noise = np.random.default_rng(seed).normal(0, 3.0, (h, w, 1)).repeat(3, axis=2)
    arr = np.clip(base + noise, 0, 255).astype(np.uint8)
    img = Image.fromarray(arr)
    vig = _radial(w, h, 0.5, 0.5, 1.40, (0, 0, 0), 1.0)
    arr = np.clip(np.asarray(img, dtype=np.float32) - vig * 0.50, 0, 255).astype(np.uint8)
    return Image.fromarray(arr).convert("RGBA")


def _vignette(img: Image.Image, strength: float = 0.5) -> Image.Image:
    w, h = img.size
    vig = _radial(w, h, 0.5, 0.5, 1.4, (0, 0, 0), 1.0)
    arr = np.clip(np.asarray(img.convert("RGB"), dtype=np.float32) - vig * strength, 0, 255)
    return Image.fromarray(arr.astype(np.uint8)).convert("RGBA")


def rounded(img: Image.Image, radius: int) -> Image.Image:
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, img.size[0] - 1, img.size[1] - 1], radius, fill=255)
    out = img.convert("RGBA")
    out.putalpha(mask)
    return out


# ---------------------------------------------------------------- الشعار
def make_logo(size: int = 512) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    grad = Image.new("RGB", (size, size))
    gd = ImageDraw.Draw(grad)
    for y in range(size):
        t = y / (size - 1)
        gd.line([(0, y), (size, y)], fill=tuple(int(CYAN[i] + (PURPLE[i] - CYAN[i]) * t) for i in range(3)))
    img.alpha_composite(rounded(grad.convert("RGBA"), int(size * 0.26)))
    d = ImageDraw.Draw(img)
    f = T.font(LATIN_BOLD, int(size * 0.44))
    d.text((size // 2, size // 2 - size * 0.02), "TT", font=f, fill=(255, 255, 255, 255), anchor="mm")
    return img


def logo_lockup(cfg: dict, height: int = 96) -> Image.Image:
    """الشعار + اسم القناة تحته (يوضع أعلى يسار الكادر)."""
    logo_path = Path(cfg["paths"]["logo"])
    if logo_path.exists():
        logo = Image.open(logo_path).convert("RGBA")
    else:
        logo = make_logo(256)
    logo = logo.resize((height, height), Image.LANCZOS)
    name = cfg["channel"]["name"]
    f = T.bold(int(height * 0.30))
    scratch = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    tw = int(T.text_width(scratch, name, f)) + int(height * 0.16)
    w = max(height, tw)
    h = height + int(height * 0.58)
    canvas = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    canvas.alpha_composite(logo, ((w - height) // 2, 0))
    d = ImageDraw.Draw(canvas)
    T.draw_rtl(d, (w - int(height * 0.08), height + int(height * 0.16)), name, f, (235, 242, 255, 240),
               anchor="ra", stroke_width=max(1, height // 40), stroke_fill=(0, 0, 0, 170))
    return canvas


# ---------------------------------------------------------------- صورة الشخص
def _placeholder_person(h: int) -> Image.Image:
    """سيلويت مؤقت مكان صورة تامر — يتشال أول ما تتحط صورة حقيقية في assets/photos/me.png."""
    w = int(h * 0.70)
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    body = [(int(w * 0.50), int(h * 0.36)), (int(w * 0.84), int(h * 0.54)), (int(w * 0.90), h),
            (int(w * 0.10), h), (int(w * 0.16), int(h * 0.54))]
    d.polygon(body, fill=(32, 40, 62, 120))
    d.ellipse([int(w * 0.32), int(h * 0.07), int(w * 0.68), int(h * 0.42)], fill=(36, 44, 66, 130))
    d.line(body + [body[0]], fill=(0, 200, 235, 70), width=max(2, h // 260))
    from PIL import ImageFilter
    fade = Image.new("L", (w, h), 255)
    fd = ImageDraw.Draw(fade)
    fade_h = int(h * 0.22)
    for i in range(fade_h):
        fd.line([(0, h - 1 - i), (w, h - 1 - i)], fill=int(255 * (1 - i / fade_h) ** 1.4))
    fade = fade.filter(ImageFilter.GaussianBlur(max(2, h // 90)))
    img.putalpha(Image.composite(img.getchannel("A"), Image.new("L", (w, h), 0), fade))
    return img


def _feather(im: Image.Image, side: str = "left", amount: float = 0.16) -> Image.Image:
    """يذوّب حواف الصورة في الخلفية (قاعدة 14: ممنوع خط قطع مستقيم)."""
    from PIL import ImageFilter
    w, h = im.size
    mask = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(mask)
    span = max(6, int(w * amount))
    for i in range(span):
        a = int(255 * (i / span) ** 1.25)
        if side in ("left", "both"):
            d.line([(i, 0), (i, h)], fill=a)
        if side in ("right", "both"):
            d.line([(w - 1 - i, 0), (w - 1 - i, h)], fill=a)
    # ذوبان سفلي خفيف برضه
    span_v = max(4, int(h * 0.05))
    for i in range(span_v):
        a = int(255 * (i / span_v) ** 1.4)
        d.line([(0, h - 1 - i), (w, h - 1 - i)], fill=a)
    mask = mask.filter(ImageFilter.GaussianBlur(max(3, w // 70)))
    im = im.copy()
    im.putalpha(Image.composite(im.getchannel("A"), Image.new("L", (w, h), 0), mask))
    return im


def _person_image(cfg: dict, h: int) -> Image.Image:
    photos_dir = Path(cfg["paths"]["photos"])
    for ext in ("png", "webp", "jpg", "jpeg"):
        p = photos_dir / f"me.{ext}"
        if p.exists():
            im = Image.open(p).convert("RGBA")
            ratio = h / im.height
            im = im.resize((int(im.width * ratio), h), Image.LANCZOS)
            return _feather(im, "both", 0.14)
    return _placeholder_person(h)


# ---------------------------------------------------------------- أدوات تنسيق
def _paste_right(canvas: Image.Image, block: Image.Image, right_x: int, top_y: int, pad: int):
    """يلزق بلوك نص بحيث حرفه الأيمن يقع على right_x."""
    canvas.alpha_composite(block, (right_x - (block.width - pad), top_y))


def _title_block(title: str, max_w: int, max_h: int, start: int):
    scratch = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    f, lines = T.fit(title, T.DISPLAY, max_w, max_h, start, max_lines=3, draw=scratch)
    block = T.text_block(lines, f, gradient=(YELLOW_TOP, YELLOW_BOTTOM),
                         extrude=max(4, f.size // 14), glow=max(9, f.size // 8))
    pad = max(4, f.size // 14) + max(9, f.size // 8) + 6
    return block, f, pad


# ---------------------------------------------------------------- كروت
def opening_card(cfg: dict, title: str, kicker: str, size: tuple[int, int], seed: int = 3) -> Image.Image:
    w, h = size
    vertical = h > w
    img = glow_background(w, h, seed)
    d = ImageDraw.Draw(img)

    LAST_META.clear()
    LAST_META.update({"kind": "opening", "size": [w, h]})
    if vertical:
        person = _person_image(cfg, int(h * 0.58))
        person = _bleed(person, {"left": 0.22, "right": 0.22, "top": 0.16})
        px = (w - person.width) // 2
        img.alpha_composite(person, (max(0, px), h - person.height))
        LAST_META["photo"] = [max(0, px), h - person.height, person.width, person.height]
        lock = logo_lockup(cfg, int(h * 0.075))
        img.alpha_composite(lock, (int(w * 0.06), int(h * 0.030)))
        LAST_META["logo"] = [int(w * 0.06), int(h * 0.030), lock.width, lock.height]

        margin = int(w * 0.07)
        block, f, pad = _title_block(title, w - margin * 2, int(h * 0.19), int(h * 0.068))
        top = int(h * 0.150)
        _paste_right(img, block, w - margin, top, pad)
        LAST_META["title"] = [w - margin - block.width, top, block.width, block.height]
        kf = T.bold(int(h * 0.021))
        T.draw_rtl(d, (w - margin, top - int(h * 0.032)), kicker, kf, (*CYAN, 240), anchor="ra")
    else:
        person = _person_image(cfg, int(h * 0.68))
        img.alpha_composite(person, (int(w * 0.015), h - person.height))
        lock = logo_lockup(cfg, int(h * 0.085))
        img.alpha_composite(lock, (int(w * 0.040), int(h * 0.045)))

        margin = int(w * 0.045)
        right = w - margin
        block, f, pad = _title_block(title, int(w * 0.54), int(h * 0.40), int(h * 0.150))
        top = int(h * 0.30) + (int(h * 0.40) - block.height) // 2
        _paste_right(img, block, right, top, pad)
        kf = T.bold(int(h * 0.030))
        T.draw_rtl(d, (right, top - int(h * 0.055)), kicker, kf, (*CYAN, 240), anchor="ra")
        bar_y = top + block.height + int(h * 0.02)
        d.rounded_rectangle([right - int(w * 0.15), bar_y, right, bar_y + int(h * 0.013)],
                            int(h * 0.0065), fill=(*CYAN, 210))
    return img.convert("RGB")


def thumbnail(cfg: dict, title: str, kicker: str = "تكنو تك") -> Image.Image:
    return opening_card(cfg, title, kicker, (1280, 720))


def end_card(cfg: dict, size: tuple[int, int]) -> Image.Image:
    w, h = size
    img = glow_background(w, h, 11)
    d = ImageDraw.Draw(img)
    main = "اشترك في قناتي"
    block, f, pad = _title_block(main, int(w * 0.62), int(h * 0.15), int(h * 0.085))
    _paste_right(img, block, (w + block.width - pad * 2) // 2 + pad, int(h * 0.245), pad)
    # قاعدة 15: اسم القناة كبير وواضح، و«اشترك في قناتي» فوقه
    name = cfg["channel"]["name"]
    nb, nf2, npad = _title_block(name, int(w * 0.78), int(h * 0.22), int(h * 0.135))
    name_top = int(h * 0.45)
    _paste_right(img, nb, (w + nb.width - npad * 2) // 2 + npad, name_top, npad)
    hf = T.font(T.LATIN_BOLD, int(h * 0.024))
    rows = [f"YouTube  {cfg['channel']['youtube']}", f"TikTok  {cfg['channel']['tiktok']}",
            f"Facebook  {cfg['channel']['facebook']}"]
    y = name_top + nb.height + int(h * 0.02)
    for ln in rows:
        d.text((w // 2, y), ln, font=hf, fill=(178, 208, 235, 235), anchor="ma")
        y += int(h * 0.042)
    cx, cy, s = w // 2, int(h * 0.135), int(h * 0.032)
    d.polygon([(cx, cy - s), (cx + s, cy + s * 0.45), (cx - s, cy + s * 0.45)], fill=(*CYAN, 235))
    d.rounded_rectangle([cx - s, cy + s * 0.55, cx + s, cy + s * 0.75], int(s * 0.12), fill=(*CYAN, 235))
    return img.convert("RGB")


def scene_frame(image_path: str | Path | None, size: tuple[int, int], cfg: dict,
                headline: str | None = None, seed: int = 0) -> Image.Image:
    """كادر مشهد: الصورة تملأ الشاشة بالكامل + الشعار + عنوان كبير اختياري."""
    w, h = size
    if image_path and Path(image_path).exists():
        src = Image.open(image_path).convert("RGB")
        src_ratio, dst_ratio = src.width / src.height, w / h
        if abs(src_ratio - dst_ratio) < 0.08:
            scale = max(w / src.width, h / src.height)
            src = src.resize((max(w, int(src.width * scale) + 1), max(h, int(src.height * scale) + 1)),
                             Image.LANCZOS)
            left, top = (src.width - w) // 2, (src.height - h) // 2
            img = src.crop((left, top, left + w, top + h)).convert("RGBA")
        else:
            from PIL import ImageFilter
            scale = max(w / src.width, h / src.height) * 1.25
            bg = src.resize((int(src.width * scale) + 1, int(src.height * scale) + 1), Image.LANCZOS)
            left, top = (bg.width - w) // 2, (bg.height - h) // 2
            img = bg.crop((left, top, left + w, top + h)).filter(ImageFilter.GaussianBlur(34)).convert("RGBA")
            img.alpha_composite(Image.new("RGBA", (w, h), (4, 6, 14, 165)))
            fit_scale = min(w * 0.94 / src.width, h * 0.56 / src.height)
            fg = src.resize((int(src.width * fit_scale), int(src.height * fit_scale)), Image.LANCZOS)
            fg = rounded(fg.convert("RGBA"), int(min(fg.size) * 0.04))
            shadow = Image.new("RGBA", (fg.width + 60, fg.height + 60), (0, 0, 0, 0))
            sh = ImageDraw.Draw(shadow)
            sh.rounded_rectangle([30, 36, fg.width + 30, fg.height + 44], int(min(fg.size) * 0.04),
                                 fill=(0, 0, 0, 160))
            shadow = shadow.filter(ImageFilter.GaussianBlur(22))
            fy = int(h * 0.40) - fg.height // 2
            img.alpha_composite(shadow, ((w - shadow.width) // 2, fy - 30))
            img.alpha_composite(fg, ((w - fg.width) // 2, fy))
        shade = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(shade)
        shade_h = int(h * 0.42)
        for i in range(shade_h):
            sd.line([(0, h - i), (w, h - i)], fill=(3, 6, 14, int(140 * (i / shade_h) ** 1.5)))
        img.alpha_composite(shade)
    else:
        img = glow_background(w, h, seed)
    img = _vignette(img, 0.22)

    lock = logo_lockup(cfg, int(h * 0.092))
    img.alpha_composite(lock, (int(w * 0.032), int(h * 0.030)))

    if headline:
        margin = int(w * 0.05)
        scratch = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        start = int(h * (0.040 if h > w else 0.052))
        f, lines = T.fit(headline, T.DISPLAY, w - margin * 2, int(h * 0.22), start, max_lines=3,
                         draw=scratch)
        block = T.text_block(lines, f, fill=(255, 255, 255, 255), extrude=max(3, f.size // 20),
                             extrude_color=(8, 8, 10), glow=max(6, f.size // 10), glow_color=(0, 0, 0))
        pad = max(3, f.size // 20) + max(6, f.size // 10) + 6
        top = int(h * 0.72) - block.height // 2
        band = Image.new("RGBA", (w, block.height + int(h * 0.05)), (0, 0, 0, 0))
        bd = ImageDraw.Draw(band)
        bh = band.height
        for yy in range(bh):
            a = int(120 * (1 - abs((yy - bh / 2) / (bh / 2)) ** 1.2))
            bd.line([(0, yy), (w, yy)], fill=(2, 4, 10, a))
        img.alpha_composite(band, (0, top - int(h * 0.025)))
        _paste_right(img, block, w - margin, top, pad)
    return img.convert("RGB")


# ---------------------------------------------------------------- كروت بصورته (طلب ٢٤ ديسمبر)
def _person_crop(cfg: dict, target_w: int, target_h: int, x_focus: float = 0.5) -> Image.Image | None:
    """صورة تامر مقصوصة من نصّها (الوش فوق) وحوافها مذوّبة — مفيش خط قطع مستقيم."""
    photos = Path(cfg["paths"]["photos"])
    src = None
    for ext in ("jpg", "jpeg", "png", "webp"):
        f = photos / f"me.{ext}"
        if f.exists():
            src = f
            break
    if src is None:
        return None
    im = Image.open(src).convert("RGBA")
    scale = max(target_w / im.width, target_h / im.height)
    im = im.resize((int(im.width * scale) + 1, int(im.height * scale) + 1), Image.LANCZOS)
    left = int((im.width - target_w) * x_focus)
    top = int((im.height - target_h) * 0.10)
    im = im.crop((left, top, left + target_w, top + target_h))
    return _feather(im, "both", 0.13)


def _bleed(im: Image.Image, spans: dict | None = None) -> Image.Image:
    """يذوّب الحواف المطلوبة بتدرّج ناعم (smoothstep) — مفيش خط قطع ولا هيرلاين."""
    from PIL import ImageFilter
    spans = spans or {"left": 0.30, "bottom": 0.26}
    w, h = im.size
    mask = Image.new("L", (w, h), 255)
    d = ImageDraw.Draw(mask)

    def ramp(n: int) -> list[int]:
        out = []
        for i in range(n):
            t = i / max(1, n - 1)
            out.append(int(255 * (t * t * (3 - 2 * t))))
        return out

    if "left" in spans:
        n = max(6, int(w * spans["left"]))
        for i, a in enumerate(ramp(n)):
            d.line([(i, 0), (i, h)], fill=a)
    if "right" in spans:
        n = max(6, int(w * spans["right"]))
        for i, a in enumerate(ramp(n)):
            d.line([(w - 1 - i, 0), (w - 1 - i, h)], fill=a)
    if "top" in spans:
        n = max(6, int(h * spans["top"]))
        for i, a in enumerate(ramp(n)):
            d.line([(0, i), (w, i)], fill=a)
    if "bottom" in spans:
        n = max(6, int(h * spans["bottom"]))
        for i, a in enumerate(ramp(n)):
            d.line([(0, h - 1 - i), (w, h - 1 - i)], fill=a)
    mask = mask.filter(ImageFilter.GaussianBlur(max(4, w // 55)))
    im = im.copy()
    im.putalpha(Image.composite(im.getchannel("A"), Image.new("L", (w, h), 0), mask))
    return im


def _panel(img: Image.Image, box_w: int, max_h: int, radius: int) -> Image.Image:
    """يحوّل الصورة لكادر مدوّر جاهز للزق."""
    from PIL import ImageFilter
    ratio = img.height / img.width
    w = box_w
    h = min(max_h, int(w * ratio))
    im = img.resize((w, h), Image.LANCZOS).convert("RGBA")
    im = rounded(im, radius)
    shadow = Image.new("RGBA", (w + 60, h + 60), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rounded_rectangle([30, 34, w + 30, h + 40], radius, fill=(0, 0, 0, 175))
    shadow = shadow.filter(ImageFilter.GaussianBlur(18))
    out = Image.new("RGBA", (w + 60, h + 60), (0, 0, 0, 0))
    out.alpha_composite(shadow)
    out.alpha_composite(im, (30, 30))
    return out


def scene_card(cfg: dict, image_path: str | Path | None, size: tuple[int, int],
               headline: str, seed: int = 0) -> Image.Image:
    """كارت مشهد: لوجو القناة فوق شمال، صورته كبيرة يمين، العنوان على شماله، وصورة المحتوى تحت."""
    w, h = size
    img = glow_background(w, h, seed)
    d = ImageDraw.Draw(img)
    LAST_META.clear()
    LAST_META.update({"kind": "scene", "size": [w, h]})

    lock = logo_lockup(cfg, int(h * 0.082))
    lx, ly = int(w * 0.045), int(h * 0.026)
    img.alpha_composite(lock, (lx, ly))
    LAST_META["logo"] = [lx, ly, lock.width, lock.height]

    pw, ph = int(w * 0.66), int(h * 0.50)
    person = _person_crop(cfg, pw, ph)
    if person is not None:
        person = _bleed(person, {"left": 0.34, "bottom": 0.30})
        px, py = w - pw + int(w * 0.06), -int(h * 0.004)
        img.alpha_composite(person, (px, py))
        LAST_META["photo"] = [max(0, px + int(pw * 0.26)), py, int(pw * 0.74), ph]

    margin = int(w * 0.045)
    right = int(w * 0.480)
    text_w = int(w * 0.455)
    scratch = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    f, lines = T.fit(headline, T.DISPLAY, text_w, int(h * 0.34), int(h * 0.046),
                     max_lines=3, draw=scratch)
    block = T.text_block(lines, f, fill=(255, 255, 255, 255),
                         extrude=max(3, f.size // 22), extrude_color=(8, 8, 10),
                         glow=max(6, f.size // 11), glow_color=(0, 0, 0))
    pad = max(3, f.size // 22) + max(6, f.size // 11) + 6
    top = int(h * 0.175)
    _paste_right(img, block, right, top, pad)
    LAST_META["title"] = [right - block.width, top, block.width, block.height]
    bar_y = top + block.height + int(h * 0.022)
    d.rounded_rectangle([right - int(w * 0.16), bar_y, right, bar_y + int(h * 0.010)],
                        int(h * 0.005), fill=(*CYAN, 220))

    if image_path and Path(image_path).exists():
        p = _panel(Image.open(image_path), int(w * 0.92), int(h * 0.345), int(w * 0.028))
        img.alpha_composite(p, ((w - p.width) // 2, int(h * 0.590) - 30))
        LAST_META["content"] = [(w - p.width) // 2 + 30, int(h * 0.590), p.width - 60, p.height - 60]
    return img.convert("RGB")


def end_card_platform(cfg: dict, size: tuple[int, int], platform: str) -> Image.Image:
    """كارت النهاية: صورته خلفية كاملة، اللوجو والاسم فوق شمال، واللينك بتاع منصة واحدة بس."""
    w, h = size
    img = glow_background(w, h, 11)
    LAST_META.clear()
    LAST_META.update({"kind": "end", "size": [w, h], "platform": platform})

    person = _person_crop(cfg, w, h, x_focus=0.62)
    if person is not None:
        img.alpha_composite(person, (0, 0))
        LAST_META["photo"] = [0, 0, w, int(h * 0.86)]

    scrim = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(scrim)
    start_y = int(h * 0.30)
    span = max(1, int(h * 0.24))
    for y in range(start_y, h):
        a = int(248 * min(1.0, (y - start_y) / span))
        sd.line([(0, y), (w, y)], fill=(3, 5, 12, a))
    for y in range(0, int(h * 0.16)):
        sd.line([(0, y), (w, y)], fill=(3, 5, 12, int(190 * (1 - y / (h * 0.16)))))
    img.alpha_composite(scrim)
    d = ImageDraw.Draw(img)

    lock = logo_lockup(cfg, int(h * 0.082))
    lx, ly = int(w * 0.045), int(h * 0.030)
    halo = Image.new("RGBA", (lock.width + 60, lock.height + 60), (0, 0, 0, 0))
    ImageDraw.Draw(halo).rounded_rectangle([0, 0, halo.width - 1, halo.height - 1], int(h * 0.02),
                                           fill=(4, 7, 16, 150))
    img.alpha_composite(halo, (lx - 30, ly - 30))
    img.alpha_composite(lock, (lx, ly))
    LAST_META["logo"] = [lx, ly, lock.width, lock.height]

    cx, cy, s2 = w // 2, int(h * 0.885), int(h * 0.026)
    d.polygon([(cx, cy - s2), (cx + s2, cy + s2 * 0.45), (cx - s2, cy + s2 * 0.45)], fill=(*CYAN, 240))
    d.rounded_rectangle([cx - s2, cy + s2 * 0.55, cx + s2, cy + s2 * 0.75], int(s2 * 0.12), fill=(*CYAN, 240))

    main = "اشترك في قناتي" if platform == "youtube" else "تابعني"
    block, f, pad = _title_block(main, int(w * 0.62), int(h * 0.12), int(h * 0.068))
    _paste_right(img, block, (w + block.width - pad * 2) // 2 + pad, int(h * 0.445), pad)
    name = cfg["channel"]["name"]
    nb, nf2, npad = _title_block(name, int(w * 0.80), int(h * 0.20), int(h * 0.130))
    name_top = int(h * 0.575)
    _paste_right(img, nb, (w + nb.width - npad * 2) // 2 + npad, name_top, npad)
    LAST_META["title"] = [int(w * 0.10), int(h * 0.445), int(w * 0.80), name_top + nb.height - int(h * 0.445)]

    link = {"youtube": f"youtube.com/{cfg['channel']['youtube']}",
            "tiktok": f"tiktok.com/{cfg['channel']['tiktok']}",
            "facebook": f"facebook.com/{cfg['channel']['facebook']}"}[platform]
    hf = T.font(T.LATIN_BOLD, int(h * 0.026))
    ly2 = name_top + nb.height + int(h * 0.030)
    d.rounded_rectangle([int(w * 0.12), ly2 - int(h * 0.008), int(w * 0.88), ly2 + int(h * 0.042)],
                        int(h * 0.012), fill=(0, 0, 0, 130))
    d.text((w // 2, ly2 + int(h * 0.014)), link, font=hf, fill=(226, 240, 252, 250), anchor="mm")
    LAST_META["link_text"] = link
    try:  # قاعدة 44: بنسجّل المنصة واللينك عشان الفحص يتأكد إن الكارت منصة واحدة بس
        import json as _json
        meta_dir = Path(LAST_META.get("meta_dir") or ".")
        (meta_dir / f"end_meta_{platform}.json").write_text(
            _json.dumps({"platform": platform, "link": link, "title": main,
                         "link_text": link}, ensure_ascii=False, indent=2), "utf-8")
    except Exception:  # noqa: BLE001
        pass

    # متوسط الإضاءة ورا النص — لازم يبقى غامق عشان النص يبان
    band = img.convert("L").crop((int(w * 0.10), int(h * 0.44), int(w * 0.90), ly2 + int(h * 0.05)))
    px = list(band.getdata())
    LAST_META["text_band_luma"] = round(sum(px) / max(1, len(px)), 1)
    return img.convert("RGB")
