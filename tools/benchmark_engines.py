# -*- coding: utf-8 -*-
"""识别引擎对比测试：在 app/resources/samples 上逐个引擎跑一遍，输出准确率。

用法：
    python tools/benchmark_engines.py                # 测试全部可用引擎
    python tools/benchmark_engines.py opencv hyperlpr
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.recognition.factory import available_engines, get_engine  # noqa: E402
from app.recognition.plate_utils import normalize_plate  # noqa: E402

SAMPLE_DIR = ROOT / "app" / "resources" / "samples"


def expected_of(path: Path) -> str:
    """从文件名推断期望车牌，例如 京A12345_scene.jpg -> 京A12345。"""
    return normalize_plate(path.name.split("_")[0].split(".")[0])


def collect_samples(scene_only: bool) -> list:
    files = sorted(SAMPLE_DIR.glob("*.jpg")) + sorted(SAMPLE_DIR.glob("*.png"))
    if scene_only:
        files = [f for f in files if "_scene" in f.name]
    return [(f, expected_of(f)) for f in files]


def run_engine(key: str, samples) -> dict:
    engine = get_engine(key, 0.6, use_cache=False)
    if not engine.is_available():
        return {"key": key, "skipped": True, "reason": engine.description}
    try:
        import cv2  # noqa: F401
    except ImportError:
        return {"key": key, "skipped": True, "reason": "未安装 opencv-python"}
    from app.imageio import imread

    whole_ok = 0
    char_hit = char_total = 0
    elapsed = 0.0
    details = []
    for item in samples:
        if len(item) == 3:          # (名称, BGR 图像, 期望车牌)
            name, image, expected = item
        else:                       # (路径, 期望车牌)
            path, expected = item
            name = path.name
            image = imread(path)
        if image is None:
            continue
        t0 = time.perf_counter()
        result = engine.recognize(image, draw=False)
        elapsed += (time.perf_counter() - t0) * 1000
        got = result.plate_no or ""
        if got == expected:
            whole_ok += 1
        hit = sum(1 for a, b in zip(expected, got) if a == b)
        char_hit += hit
        char_total += max(len(expected), len(got))
        details.append((name, expected, got or "(空)", result.confidence, hit, len(expected)))
    return {
        "key": key, "engine": engine.display_name, "skipped": False,
        "whole_ok": whole_ok, "count": len(details), "char_hit": char_hit,
        "char_total": char_total, "avg_ms": elapsed / max(1, len(details)), "details": details,
    }


REALISTIC_PLATES = ["京A12345", "沪B88888", "粤C66666", "苏E12345", "浙A56789",
                    "川A00001", "鲁A66666", "鄂B12345", "冀A88888",
                    "京AD12345", "粤BD00001", "沪AF12345"]


def build_realistic_samples():
    """生成更接近真实抓拍的测试图：1280x720 场景，车牌约占画面宽度的 28%，含噪声与轻微旋转。"""
    import cv2
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont

    font_path = None
    for name in ("msyh.ttc", "simhei.ttf", "simsun.ttc"):
        candidate = Path("C:/Windows/Fonts") / name
        if candidate.exists():
            font_path = str(candidate)
            break
    if font_path is None:
        return []

    rng = np.random.RandomState(2026)
    out = []
    for index, plate in enumerate(REALISTIC_PLATES):
        green = len(plate) == 8
        pw, ph = 440, 140
        bg = (30, 190, 80) if green else (26, 68, 190)
        fg = (10, 10, 10) if green else (255, 255, 255)
        img = Image.new("RGB", (pw, ph), bg)
        draw = ImageDraw.Draw(img)
        draw.rectangle([3, 3, pw - 4, ph - 4], outline=(255, 255, 255), width=3)
        draw.text((pw // 2, ph // 2 + 4), plate, font=ImageFont.truetype(font_path, 88),
                  fill=fg, anchor="mm")
        plate_img = cv2.cvtColor(np.array(img), cv2.COLOR_RGB2BGR)

        canvas = np.full((720, 1280, 3), 52, dtype=np.uint8)
        canvas = cv2.rectangle(canvas, (0, 480), (1280, 720), (38, 38, 42), -1)
        scale = 0.28 * 1280 / pw
        resized = cv2.resize(plate_img, (int(pw * scale), int(ph * scale)))
        h, w = resized.shape[:2]
        angle = float(rng.uniform(-6, 6))
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        resized = cv2.warpAffine(resized, matrix, (w, h), borderValue=(52, 52, 52))
        x = int(rng.uniform(120, 1280 - w - 120))
        y = int(rng.uniform(430, 560))
        canvas[y:y + h, x:x + w] = resized
        canvas = cv2.GaussianBlur(canvas, (3, 3), 0)
        canvas = np.clip(canvas.astype(np.int16)
                         + rng.normal(0, 4, canvas.shape), 0, 255).astype(np.uint8)
        out.append((f"realistic_{plate}.jpg", canvas, plate))
    return out


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    wanted = [a for a in sys.argv[1:] if not a.startswith("-")]
    realistic = "--realistic" in sys.argv
    keys = wanted or [k for k, _n, ok, _d in available_engines() if ok]

    if realistic:
        samples = build_realistic_samples()
        print(f"测试集：{len(samples)} 张（1280x720 模拟抓拍，车牌约占画面宽度 28%，含噪声与轻微旋转）\n")
    else:
        samples = collect_samples(scene_only=True)
        if not samples:
            print(f"未找到样例图片，请先运行：python tools/gen_plate_samples.py\n目录：{SAMPLE_DIR}")
            return 1
        print(f"测试集：{len(samples)} 张（目录 {SAMPLE_DIR}，车牌占满画面）\n")

    for key in keys:
        stats = run_engine(key, samples)
        if stats.get("skipped"):
            print(f"[跳过] {key}：{stats['reason']}\n")
            continue
        print(f"===== {stats['engine']} ({key}) =====")
        for name, expected, got, conf, hit, total in stats["details"]:
            flag = "✓" if got == expected else " "
            print(f"  {flag} {name:<26} 期望 {expected:<10} 识别 {got:<10} "
                  f"置信度 {conf:.2f}  字符 {hit}/{total}")
        whole = stats["whole_ok"] / max(1, stats["count"])
        chars = stats["char_hit"] / max(1, stats["char_total"])
        print(f"  → 整牌准确率 {stats['whole_ok']}/{stats['count']} = {whole:.0%}，"
              f"逐字符准确率 {stats['char_hit']}/{stats['char_total']} = {chars:.0%}，"
              f"平均耗时 {stats['avg_ms']:.0f} ms\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
