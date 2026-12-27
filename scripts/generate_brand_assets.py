"""Generate the AURIX mark PNG and multi-resolution Windows ICO from one design."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
SIZE = 512


def _linear_gradient(size: int, start: tuple[int, int, int], end: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGB", (size, size))
    pixels = image.load()
    for y in range(size):
        for x in range(size):
            t = min(1.0, max(0.0, (x + y) / (2 * size - 2)))
            pixels[x, y] = tuple(round(start[i] * (1 - t) + end[i] * t) for i in range(3))
    return image


def build_mark(size: int = SIZE) -> Image.Image:
    scale = size / SIZE
    base = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    background = _linear_gradient(size, (22, 48, 73), (34, 25, 65)).convert("RGBA")
    mask = Image.new("L", (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    inset = round(18 * scale)
    radius = round(108 * scale)
    mask_draw.rounded_rectangle((inset, inset, size - inset - 1, size - inset - 1), radius=radius, fill=255)
    base.alpha_composite(Image.composite(background, Image.new("RGBA", (size, size)), mask))

    draw = ImageDraw.Draw(base)
    draw.rounded_rectangle(
        (inset, inset, size - inset - 1, size - inset - 1),
        radius=radius,
        outline=(78, 126, 157, 255),
        width=max(1, round(5 * scale)),
    )

    glow = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse(
        (round(88 * scale), round(88 * scale), round(424 * scale), round(424 * scale)),
        outline=(61, 225, 244, 150),
        width=max(1, round(15 * scale)),
    )
    glow = glow.filter(ImageFilter.GaussianBlur(max(1, round(12 * scale))))
    base.alpha_composite(glow)

    rings = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    rd = ImageDraw.Draw(rings)
    rd.arc(
        (round(66 * scale), round(134 * scale), round(446 * scale), round(378 * scale)),
        start=202,
        end=332,
        fill=(165, 139, 255, 245),
        width=max(2, round(8 * scale)),
    )
    rings = rings.rotate(-28, resample=Image.Resampling.BICUBIC, center=(size // 2, size // 2))
    base.alpha_composite(rings)

    mask_mark = Image.new("L", (size, size), 0)
    md = ImageDraw.Draw(mask_mark)
    points = [
        (round(154 * scale), round(356 * scale)),
        (round(256 * scale), round(140 * scale)),
        (round(358 * scale), round(356 * scale)),
    ]
    stroke = max(2, round(31 * scale))
    md.line(points, fill=255, width=stroke, joint="curve")
    for x, y in (points[0], points[2]):
        md.ellipse((x - stroke // 2, y - stroke // 2, x + stroke // 2, y + stroke // 2), fill=255)

    cross = max(2, round(24 * scale))
    md.line(
        (round(207 * scale), round(262 * scale), round(305 * scale), round(262 * scale)),
        fill=255,
        width=cross,
    )
    gradient = Image.new("RGBA", (size, size))
    grad_px = gradient.load()
    for y in range(size):
        for x in range(size):
            t = min(1.0, max(0.0, (x / size * 0.55) + (y / size * 0.45)))
            stops = ((85, 232, 237), (216, 251, 255), (165, 138, 255))
            if t < 0.5:
                local = t * 2
                col = tuple(round(stops[0][i] * (1-local) + stops[1][i] * local) for i in range(3))
            else:
                local = (t - 0.5) * 2
                col = tuple(round(stops[1][i] * (1-local) + stops[2][i] * local) for i in range(3))
            grad_px[x, y] = (*col, 255)
    mark = Image.composite(gradient, Image.new("RGBA", (size, size)), mask_mark)
    soft = mask_mark.filter(ImageFilter.GaussianBlur(max(1, round(11 * scale))))
    halo = Image.new("RGBA", (size, size), (83, 224, 245, 0))
    halo.putalpha(soft.point(lambda value: round(value * 0.35)))
    base.alpha_composite(halo)
    base.alpha_composite(mark)

    draw = ImageDraw.Draw(base)
    dot_r = max(2, round(13 * scale))
    cx, cy = round(256 * scale), round(256 * scale)
    draw.ellipse((cx-dot_r, cy-dot_r, cx+dot_r, cy+dot_r), fill=(240, 253, 255, 255))
    orbit_dot = round(8 * scale)
    ox, oy = round(393 * scale), round(171 * scale)
    draw.ellipse((ox-orbit_dot, oy-orbit_dot, ox+orbit_dot, oy+orbit_dot), fill=(165, 138, 255, 255))
    return base


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    mark = build_mark(SIZE)
    mark.save(ASSETS / "aurix-mark.png", format="PNG", optimize=True)
    icon = build_mark(256)
    icon.save(
        ASSETS / "aurix.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated {ASSETS / 'aurix-mark.png'} and {ASSETS / 'aurix.ico'}")


if __name__ == "__main__":
    main()
