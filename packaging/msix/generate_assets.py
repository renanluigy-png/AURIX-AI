"""Generate Microsoft Store artwork from the shared AURIX brand mark."""

from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.generate_brand_assets import build_mark


def make_icon(size: tuple[int, int], destination: Path) -> None:
    width, height = size
    canvas = Image.new("RGBA", size, (8, 13, 25, 255))
    mark_size = min(width, height)
    mark = build_mark(512).resize(
        (mark_size, mark_size),
        Image.Resampling.LANCZOS,
    )
    x = (width - mark_size) // 2
    y = (height - mark_size) // 2
    canvas.alpha_composite(mark, (x, y))
    canvas.save(destination, format="PNG", optimize=True)


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("Uso: generate_assets.py <pasta-de-staging>")
    assets = Path(sys.argv[1]) / "Assets"
    assets.mkdir(parents=True, exist_ok=True)
    for name, size in {
        "StoreLogo.png": (50, 50),
        "Square44x44Logo.png": (44, 44),
        "Square150x150Logo.png": (150, 150),
        "Wide310x150Logo.png": (310, 150),
        "SplashScreen.png": (620, 300),
    }.items():
        make_icon(size, assets / name)


if __name__ == "__main__":
    main()
