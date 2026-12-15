"""Generate the MediFlow application icon. Run: python tools/make_icon.py

Design: a blue-to-purple rounded square with a play button inside two circular "conversion" arrows.
Sizes up to 40 px use a simplified mark (play button only) because fine details disappear there.
Writes assets/icons/mediflow.png (512 px) and mediflow.ico (16-256 px, one hand-rendered image per size).
"""
import math
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

OUT = Path(__file__).resolve().parents[1] / "assets" / "icons"
ICO_SIZES = (16, 20, 24, 32, 40, 48, 64, 96, 128, 256)
STOPS = [(0.0, (62, 90, 238)), (0.55, (106, 98, 246)), (1.0, (168, 112, 255))]


def _gradient(size: int) -> Image.Image:
    """Diagonal 3-stop gradient (cheap: built from a small image and enlarged)."""
    n = 256
    small = Image.new("RGB", (n, n))
    px = small.load()
    for y in range(n):
        for x in range(n):
            t = (x + y) / (2 * (n - 1))
            for (t0, c0), (t1, c1) in zip(STOPS, STOPS[1:]):
                if t <= t1:
                    k = (t - t0) / (t1 - t0)
                    px[x, y] = tuple(round(c0[i] + (c1[i] - c0[i]) * k) for i in range(3))
                    break
    return small.resize((size, size), Image.Resampling.BICUBIC)


def _rounded_triangle(draw: ImageDraw.ImageDraw, cx: float, cy: float, w: float, h: float, r: float) -> None:
    """Right-pointing triangle with rounded corners; its centroid sits at (cx, cy)."""
    x0 = cx - w / 3
    pts = [(x0, cy - h / 2), (x0, cy + h / 2), (x0 + w, cy)]
    gx, gy = sum(p[0] for p in pts) / 3, sum(p[1] for p in pts) / 3
    # shrink towards the centroid so that adding the rounding radius restores the size
    inner = []
    for px, py in pts:
        d = math.hypot(px - gx, py - gy)
        k = max(0.0, (d - 2 * r) / d)
        inner.append((gx + (px - gx) * k, gy + (py - gy) * k))
    draw.polygon(inner, fill="white")
    for (ax, ay), (bx, by) in zip(inner, inner[1:] + inner[:1]):
        draw.line([(ax, ay), (bx, by)], fill="white", width=int(2 * r))
    for px, py in inner:
        draw.ellipse((px - r, py - r, px + r, py + r), fill="white")


def _arrow_arc(draw: ImageDraw.ImageDraw, cx: float, cy: float, radius: float, width: float,
               a0: float, a1: float) -> None:
    """Clockwise arc band from angle a0 to a1 (degrees, 0 = 3 o'clock) with a round tail and an arrowhead."""
    steps = 90
    angles = [math.radians(a0 + (a1 - a0) * i / steps) for i in range(steps + 1)]
    outer = [(cx + (radius + width / 2) * math.cos(a), cy + (radius + width / 2) * math.sin(a)) for a in angles]
    inner = [(cx + (radius - width / 2) * math.cos(a), cy + (radius - width / 2) * math.sin(a)) for a in angles]
    draw.polygon(outer + inner[::-1], fill="white")
    tx, ty = cx + radius * math.cos(angles[0]), cy + radius * math.sin(angles[0])
    draw.ellipse((tx - width / 2, ty - width / 2, tx + width / 2, ty + width / 2), fill="white")
    a = angles[-1]
    ex, ey = cx + radius * math.cos(a), cy + radius * math.sin(a)
    rad, tan = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
    spread, length = width * 1.25, width * 1.9
    draw.polygon([(ex + rad[0] * spread, ey + rad[1] * spread), (ex - rad[0] * spread, ey - rad[1] * spread),
                  (ex + tan[0] * length, ey + tan[1] * length)], fill="white")


def render(size: int) -> Image.Image:
    work = max(size * 4, 1024)  # supersampling gives clean edges
    simple = size <= 40
    # background: rounded square with gradient and a soft top highlight
    pad = work * 0.035
    mask = Image.new("L", (work, work), 0)
    ImageDraw.Draw(mask).rounded_rectangle((pad, pad, work - pad, work - pad), radius=work * 0.225, fill=255)
    bg = _gradient(work).convert("RGBA")
    gloss = Image.new("L", (work, work), 0)
    gp = gloss.load()
    for y in range(int(work * 0.55)):
        v = int(70 * (1 - y / (work * 0.55)) ** 1.6)
        for x in range(0, work, 1):
            gp[x, y] = v
    bg.alpha_composite(Image.merge("RGBA", (Image.new("L", (work, work), 255),) * 3 + (gloss,)))
    icon = Image.new("RGBA", (work, work), (0, 0, 0, 0))
    icon.paste(bg, mask=mask)

    # glyph on its own layer so that it can cast a soft shadow
    glyph = Image.new("L", (work, work), 0)
    d = ImageDraw.Draw(glyph)
    c = work / 2
    if simple:
        _rounded_triangle(d, c + work * 0.02, c, work * 0.50, work * 0.56, work * 0.045)
    else:
        _arrow_arc(d, c, c, work * 0.315, work * 0.082, 24, 152)
        _arrow_arc(d, c, c, work * 0.315, work * 0.082, 204, 332)
        _rounded_triangle(d, c + work * 0.012, c, work * 0.235, work * 0.27, work * 0.02)
    shadow = glyph.filter(ImageFilter.GaussianBlur(work * 0.012))
    shadow_layer = Image.new("RGBA", (work, work), (20, 20, 80, 0))
    shadow_layer.putalpha(shadow.point(lambda v: int(v * 0.38)))
    offset = Image.new("RGBA", (work, work), (0, 0, 0, 0))
    offset.paste(shadow_layer, (0, int(work * 0.012)))
    icon = Image.alpha_composite(icon, ImageChops.multiply(offset, Image.new("RGBA", (work, work), "white")))
    white = Image.new("RGBA", (work, work), (255, 255, 255, 255))
    white.putalpha(glyph)
    icon.alpha_composite(white)
    return icon.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    render(512).save(OUT / "mediflow.png")
    frames = {s: render(s) for s in ICO_SIZES}
    frames[256].save(OUT / "mediflow.ico", format="ICO", sizes=[(s, s) for s in ICO_SIZES],
                     append_images=[frames[s] for s in ICO_SIZES if s != 256])
    print("icons written to", OUT)


if __name__ == "__main__":
    main()
