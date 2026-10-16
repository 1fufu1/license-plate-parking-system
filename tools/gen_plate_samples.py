# -*- coding: utf-8 -*-
"""生成车牌演示样本图，放到 app/resources/samples/ 下。

用途：让界面里的「图片识别」演示有现成素材。
每块号牌会生成两张图：

* <车牌>.jpg       —— 干净号牌（440x140 放大 2 倍，880x280）
* <车牌>_scene.jpg —— 号牌贴在深色背景上（模拟相机画面）

直接运行：

    python tools/gen_plate_samples.py
    python tools/gen_plate_samples.py --out app/resources/samples
    python tools/gen_plate_samples.py --no-scene

只依赖 Pillow / numpy / opencv-python，不依赖识别引擎，可脱离主程序运行。
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    import cv2
except Exception:  # pragma: no cover
    cv2 = None

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:  # pragma: no cover
    Image = ImageDraw = ImageFont = None


# --------------------------------------------------------------------------- 配置
PLATE_W, PLATE_H = 440, 140
SCALE = 2

# 号牌底色 / 字符颜色（RGB）
PLATE_RGB = {
    "blue": (26, 68, 190),      # 普通小型车：蓝底白字
    "yellow": (255, 210, 0),    # 大型车：黄底黑字
    "green": (40, 180, 90),     # 新能源：绿底黑字
}
TEXT_RGB = {
    "blue": (252, 252, 252),
    "yellow": (20, 20, 20),
    "green": (20, 20, 20),
}

# 演示车牌池：(车牌, 底色)
DEFAULT_PLATES: List[Tuple[str, str]] = [
    ("京A12345", "blue"),
    ("沪B88888", "blue"),
    ("粤B12345", "blue"),
    ("苏E66666", "blue"),
    ("浙A56789", "blue"),
    ("川A00001", "blue"),
    ("冀A88888", "blue"),
    ("京AD12345", "green"),
    ("粤BD00001", "green"),
    ("沪AF12345", "green"),
    ("鲁A66666", "yellow"),
    ("鄂B12345", "yellow"),
]

FONT_CANDIDATES: Tuple[str, ...] = (
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/System/Library/Fonts/PingFang.ttc",
)


def pick_font_path() -> str:
    for path in FONT_CANDIDATES:
        try:
            if os.path.exists(path):
                return path
        except Exception:
            continue
    return ""


def _glyph_bitmap(ch: str, font) -> "np.ndarray":
    """把单个字符渲染成紧凑灰度图。"""
    canvas = Image.new("L", (420, 420), 0)
    ImageDraw.Draw(canvas).text((90, 90), ch, font=font, fill=255)
    arr = np.asarray(canvas, dtype=np.uint8)
    ys, xs = np.where(arr > 40)
    if xs.size == 0:
        return np.zeros((8, 8), np.uint8)
    return arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def render_plate(text: str, kind: str, font_path: str,
                 size: Tuple[int, int] = (PLATE_W, PLATE_H)) -> "np.ndarray":
    """合成一张标准比例的号牌，返回 BGR 图。"""
    if cv2 is None or Image is None:
        raise RuntimeError("需要 opencv-python 与 Pillow")
    width, height = size
    canvas = np.zeros((height, width, 3), np.uint8)
    canvas[:, :] = PLATE_RGB[kind][::-1]
    cv2.rectangle(canvas, (0, 0), (width - 1, height - 1), (235, 235, 235), 3)

    font = ImageFont.truetype(font_path, 92)
    text_bgr = TEXT_RGB[kind][::-1]
    # 首位汉字（或字母）占更宽槽位
    weights = [1.7] + [1.0] * max(0, len(text) - 1)
    margin = 22
    unit = (width - 2 * margin) / float(sum(weights))
    char_height = int(height * 0.60)

    x = float(margin)
    for ch, weight in zip(text, weights):
        slot = weight * unit
        glyph = _glyph_bitmap(ch, font)
        gh, gw = glyph.shape[:2]
        scale = min(char_height / float(gh), (slot * 0.90) / float(gw))
        nw = max(1, int(round(gw * scale)))
        nh = max(1, int(round(gh * scale)))
        resized = cv2.resize(glyph, (nw, nh), interpolation=cv2.INTER_AREA)
        x0 = int(round(x + (slot - nw) / 2.0))
        y0 = (height - nh) // 2
        x0 = max(0, min(x0, width - nw))
        y0 = max(0, min(y0, height - nh))
        roi = canvas[y0:y0 + nh, x0:x0 + nw]
        roi[resized > 60] = text_bgr
        x += slot
    return canvas


def make_scene(plate: "np.ndarray", seed: int,
               frame: Tuple[int, int] = (620, 900)) -> "np.ndarray":
    """把号牌贴到深色背景上，模拟相机抓拍画面（带轻微噪声）。"""
    height, width = frame
    rng = np.random.default_rng(seed)
    background = np.full((height, width, 3), 46, np.uint8)
    background = np.clip(
        background.astype(np.int16) + rng.integers(-6, 7, background.shape),
        0, 255).astype(np.uint8)

    ph, pw = plate.shape[:2]
    x = (width - pw) // 2
    y = (height - ph) // 2
    background[y:y + ph, x:x + pw] = plate
    frame_f = background.astype(np.float32)
    frame_f += rng.normal(0.0, 3.0, frame_f.shape)
    return np.clip(frame_f, 0, 255).astype(np.uint8)


def save_jpeg(path: Path, image: "np.ndarray", quality: int = 95) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, buf = cv2.imencode(".jpg", image, [int(cv2.IMWRITE_JPEG_QUALITY), quality])
    if not ok:
        raise RuntimeError("JPEG 编码失败：%s" % path)
    buf.tofile(str(path))


def generate(out_dir: Optional[Path] = None,
             plates: Sequence[Tuple[str, str]] = DEFAULT_PLATES,
             with_scene: bool = True,
             verbose: bool = True) -> List[Path]:
    """生成样本图，返回写出的文件列表。"""
    if out_dir is None:
        try:
            from app.config import SAMPLE_DIR

            out_dir = Path(SAMPLE_DIR)
        except Exception:
            out_dir = PROJECT_ROOT / "app" / "resources" / "samples"
    out_dir = Path(out_dir)
    font_path = pick_font_path()
    if not font_path:
        raise RuntimeError("找不到可用的中文字体（msyh.ttc / simhei.ttf ...）")

    written: List[Path] = []
    big_size = (PLATE_W * SCALE, PLATE_H * SCALE)
    for index, (text, kind) in enumerate(plates):
        plate = render_plate(text, kind, font_path, size=big_size)
        clean_path = out_dir / ("%s.jpg" % text)
        save_jpeg(clean_path, plate)
        written.append(clean_path)
        if with_scene:
            scene_path = out_dir / ("%s_scene.jpg" % text)
            save_jpeg(scene_path, make_scene(plate, seed=200 + index))
            written.append(scene_path)
        if verbose:
            print("生成 %s%s" % (clean_path, " + scene" if with_scene else ""))
    if verbose:
        print("-" * 60)
        print("共写出 %d 个文件到 %s" % (len(written), out_dir))
    return written


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="生成车牌演示样本图")
    parser.add_argument("--out", default=None, help="输出目录，默认 app/resources/samples")
    parser.add_argument("--no-scene", action="store_true", help="只生成干净号牌图")
    args = parser.parse_args(argv)

    out_dir = Path(args.out) if args.out else None
    generate(out_dir=out_dir, with_scene=not args.no_scene)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
