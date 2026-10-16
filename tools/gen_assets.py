"""生成应用图标等资源文件。"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

RESOURCE_DIR = ROOT / "app" / "resources"


def _font(size: int):
    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "simsun.ttc"):
        path = Path("C:/Windows/Fonts") / name
        if path.exists():
            try:
                return ImageFont.truetype(str(path), size)
            except Exception:
                continue
    return ImageFont.load_default()


def make_logo(size: int = 256) -> Image.Image:
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([4, 4, size - 4, size - 4], radius=int(size * 0.22),
                           fill=(37, 99, 235, 255))
    draw.rounded_rectangle([int(size * 0.16), int(size * 0.30),
                            int(size * 0.84), int(size * 0.86)],
                           radius=int(size * 0.06), fill=(255, 255, 255, 255))
    draw.text((size * 0.5, size * 0.55), "P", font=_font(int(size * 0.42)),
              fill=(37, 99, 235, 255), anchor="mm")
    draw.text((size * 0.5, size * 0.20), "智慧停车", font=_font(int(size * 0.10)),
              fill=(255, 255, 255, 255), anchor="mm")
    return image


def main() -> int:
    RESOURCE_DIR.mkdir(parents=True, exist_ok=True)
    logo = make_logo(256)
    png = RESOURCE_DIR / "logo.png"
    logo.save(png)
    ico = RESOURCE_DIR / "logo.ico"
    logo.save(ico, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"已生成：{png}")
    print(f"已生成：{ico}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
