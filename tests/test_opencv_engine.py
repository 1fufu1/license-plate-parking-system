# -*- coding: utf-8 -*-
"""OpenCV 传统视觉车牌识别引擎的合成车牌测试。

用 PIL 合成号牌（蓝底白字 / 黄底黑字 / 绿底黑字新能源），
贴到更大的深色背景上并叠加噪声、旋转、透视与亮度扰动，
调用 OpenCVPlateEngine 识别，统计检测率、整牌准确率与逐字符准确率。

两种跑法都支持：

    python tests/test_opencv_engine.py
    pytest tests/test_opencv_engine.py -q

样本字体在 msyh.ttc 与 simhei.ttf 之间交替，用来检验跨字体的泛化能力。
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np  # noqa: E402
import cv2  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app.recognition.base import RecognitionResult  # noqa: E402
from app.recognition.opencv_engine import (  # noqa: E402
    OpenCVPlateEngine,
    estimate_vehicle_type,
)
from app.recognition.plate_utils import normalize_plate  # noqa: E402

# --------------------------------------------------------------------------- 配置
PLATE_W, PLATE_H = 440, 140

PLATE_RGB = {
    "blue": (26, 68, 190),
    "yellow": (255, 210, 0),
    "green": (30, 190, 80),
}
TEXT_RGB = {
    "blue": (252, 252, 252),
    "yellow": (16, 16, 16),
    "green": (16, 16, 16),
}

FONT_PATHS = {
    "msyh": "C:/Windows/Fonts/msyh.ttc",
    "simhei": "C:/Windows/Fonts/simhei.ttf",
}
FONT_FALLBACKS = (
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/System/Library/Fonts/PingFang.ttc",
)

# (车牌, 底色, 字体, 场景参数, 是否干净样本)
# 场景参数：noise 噪声 sigma，angle 旋转角度，persp 透视强度，
#           bright 亮度系数，frame 画布尺寸，x2 号牌放大倍数
SAMPLES = [
    ("京A12345", "blue", "msyh", {}, True),
    ("沪B88888", "blue", "simhei", {}, True),
    ("粤B12345", "blue", "msyh", {}, True),
    ("苏E66666", "yellow", "msyh", {}, True),
    ("浙A56789", "blue", "simhei", {}, True),
    ("川A12345", "blue", "msyh", {}, True),
    ("京AD12345", "green", "msyh", {}, True),
    ("粤BD00001", "green", "simhei", {}, True),
    ("鲁A66666", "yellow", "simhei", {}, True),
    ("津B54321", "blue", "msyh", {"frame": (720, 1280)}, True),
    ("冀A00001", "blue", "msyh", {"noise": 5.0}, False),
    ("渝A12345", "blue", "msyh", {"persp": 0.06, "noise": 3.0}, False),
    ("蒙A67890", "blue", "simhei", {"angle": 3.0, "noise": 3.0}, False),
    ("津B54321", "blue", "msyh", {"bright": 0.75, "noise": 4.0}, False),
    ("鄂B12345", "yellow", "msyh", {"noise": 4.0}, False),
    ("川A12345", "blue", "msyh", {"noise": 4.0}, False),
    ("京N88888", "blue", "simhei", {"frame": (360, 640), "noise": 5.0}, False),
    ("京A12345", "blue", "msyh", {"x2": True}, True),
]

MIN_DETECT_RATE = 1.0
MIN_CLEAN_ACCURACY = 0.80
MIN_NOISY_ACCURACY = 0.60


def _font_path(name: str) -> str:
    path = FONT_PATHS.get(name, "")
    if path and os.path.exists(path):
        return path
    for candidate in FONT_FALLBACKS:
        if os.path.exists(candidate):
            return candidate
    raise RuntimeError("找不到可用的中文字体，无法合成测试号牌")


def render_plate(text: str, kind: str, font_name: str,
                 size=(PLATE_W, PLATE_H)) -> "np.ndarray":
    """合成一张号牌，返回 BGR 图。字号按字符数自适应，保证不溢出。"""
    width, height = size
    count = len(text)
    base_size = int(min(88, (width - 44) / (1.7 + count - 1) * 1.42))
    canvas = np.zeros((height, width, 3), np.uint8)
    canvas[:, :] = PLATE_RGB[kind][::-1]
    cv2.rectangle(canvas, (3, 3), (width - 4, height - 4), (236, 236, 236), 3)
    image = Image.fromarray(cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype(_font_path(font_name), max(12, int(base_size * height / PLATE_H)))
    draw.text((width // 2, height // 2 + 4), text, font=font,
              fill=TEXT_RGB[kind], anchor="mm")
    return cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)


def compose_scene(plate: "np.ndarray", params: dict, seed: int) -> "np.ndarray":
    """把号牌贴到深色背景上，叠加噪声 / 旋转 / 透视 / 亮度变化。"""
    frame = params.get("frame", (420, 700))
    height, width = frame
    rng = np.random.default_rng(seed)
    canvas = np.full((height, width, 3), 46, np.uint8)
    canvas = np.clip(canvas.astype(np.int16) + rng.integers(-6, 7, canvas.shape),
                     0, 255).astype(np.uint8)

    patch = plate
    if params.get("x2"):
        patch = cv2.resize(patch, (PLATE_W * 2, PLATE_H * 2),
                           interpolation=cv2.INTER_LINEAR)
    ph, pw = patch.shape[:2]

    angle = float(params.get("angle", 0.0))
    if angle:
        matrix = cv2.getRotationMatrix2D((pw / 2.0, ph / 2.0), angle, 1.0)
        patch = cv2.warpAffine(patch, matrix, (pw, ph), borderValue=(46, 46, 46))

    persp = float(params.get("persp", 0.0))
    if persp:
        src = np.float32([[0, 0], [pw - 1, 0], [pw - 1, ph - 1], [0, ph - 1]])
        dx, dy = persp * pw, persp * ph * 0.5
        dst = np.float32([[dx, dy * 0.2], [pw - 1 - dx * 0.5, 0],
                          [pw - 1, ph - 1], [dx * 0.3, ph - 1 - dy]])
        matrix = cv2.getPerspectiveTransform(src, dst)
        patch = cv2.warpPerspective(patch, matrix, (pw, ph), borderValue=(46, 46, 46))

    ph, pw = patch.shape[:2]
    if pw > width or ph > height:
        patch = cv2.resize(patch, (min(pw, width), min(ph, height)))
        ph, pw = patch.shape[:2]
    x, y = (width - pw) // 2, (height - ph) // 2
    canvas[y:y + ph, x:x + pw] = patch

    data = canvas.astype(np.float32) * float(params.get("bright", 1.0))
    noise = float(params.get("noise", 0.0))
    if noise:
        data = data + rng.normal(0.0, noise, data.shape)
    return np.clip(data, 0, 255).astype(np.uint8)


def build_cases():
    """返回 [(期望车牌, 是否干净样本, 图像), ...]。"""
    cases = []
    for index, (plate, kind, font_name, params, clean) in enumerate(SAMPLES):
        patch = render_plate(plate, kind, font_name)
        cases.append((plate, clean, compose_scene(patch, params, seed=100 + index)))
    return cases


def _engine() -> OpenCVPlateEngine:
    engine = OpenCVPlateEngine()
    engine.warmup()
    return engine


# --------------------------------------------------------------------------- 评测
def evaluate(verbose: bool = True) -> dict:
    engine = _engine()
    if not engine.is_available():
        raise RuntimeError("当前环境缺少 opencv-python / numpy，无法运行引擎测试")

    cases = build_cases()
    detected = whole = 0
    char_ok = char_total = 0
    clean_total = clean_ok = 0
    noisy_total = noisy_ok = 0
    conf_sum = 0.0
    rows = []

    for expected, clean, image in cases:
        result = engine.recognize(image)
        has_box = result.bbox is not None and result.bbox[2] > 0 and result.bbox[3] > 0
        detected += 1 if has_box else 0
        got = normalize_plate(result.plate_no)
        exp = normalize_plate(expected)
        ok = got == exp
        whole += 1 if ok else 0
        matches = sum(1 for a, b in zip(exp, got) if a == b)
        char_ok += matches
        char_total += len(exp)
        conf_sum += result.confidence
        if clean:
            clean_total += 1
            clean_ok += 1 if ok else 0
        else:
            noisy_total += 1
            noisy_ok += 1 if ok else 0
        rows.append((expected, result.plate_no or "(未识别)", result.confidence,
                     matches, len(exp), result.bbox, ok, result.message))

    total = len(cases)
    stats = {
        "total": total,
        "detected": detected,
        "detect_rate": detected / total,
        "whole_ok": whole,
        "whole_accuracy": whole / total,
        "char_ok": char_ok,
        "char_total": char_total,
        "char_accuracy": char_ok / max(1, char_total),
        "clean_ok": clean_ok,
        "clean_total": clean_total,
        "clean_accuracy": clean_ok / max(1, clean_total),
        "noisy_ok": noisy_ok,
        "noisy_total": noisy_total,
        "noisy_accuracy": noisy_ok / max(1, noisy_total),
        "avg_confidence": conf_sum / total,
    }

    if verbose:
        print("引擎：%s (%s)  模板字体：%s" % (engine.display_name, engine.key,
                                              engine.font_path or "未知"))
        print("-" * 84)
        for expected, got, conf, matches, length, bbox, ok, message in rows:
            print("期望 %-9s 实际 %-9s 置信度 %5.1f%%  字符 %d/%d  框 %-20s %s"
                  % (expected, got, conf * 100, matches, length,
                     str(bbox) if bbox else "无",
                     "OK" if ok else "失败"))
            if message:
                print("        message: %s" % message)
        print("-" * 84)
        print("样本总数        : %d" % total)
        print("检测到 bbox     : %d/%d = %.1f%%"
              % (detected, total, stats["detect_rate"] * 100))
        print("干净样本整牌    : %d/%d = %.1f%%"
              % (clean_ok, clean_total, stats["clean_accuracy"] * 100))
        print("含噪样本整牌    : %d/%d = %.1f%%"
              % (noisy_ok, noisy_total, stats["noisy_accuracy"] * 100))
        print("整牌准确率      : %d/%d = %.1f%%"
              % (whole, total, stats["whole_accuracy"] * 100))
        print("逐字符准确率    : %d/%d = %.1f%%"
              % (char_ok, char_total, stats["char_accuracy"] * 100))
        print("平均置信度      : %.1f%%" % (stats["avg_confidence"] * 100))
    return stats


# --------------------------------------------------------------------------- 测试
def test_recognition_accuracy():
    stats = evaluate(verbose=True)
    assert stats["detect_rate"] >= MIN_DETECT_RATE, "存在未检测到 bbox 的样本"
    assert stats["clean_accuracy"] >= MIN_CLEAN_ACCURACY, (
        "干净样本整牌准确率 %.1f%% 低于 %.0f%%"
        % (stats["clean_accuracy"] * 100, MIN_CLEAN_ACCURACY * 100))
    assert stats["noisy_accuracy"] >= MIN_NOISY_ACCURACY, (
        "含噪样本整牌准确率 %.1f%% 低于 %.0f%%"
        % (stats["noisy_accuracy"] * 100, MIN_NOISY_ACCURACY * 100))


def test_invalid_inputs_do_not_raise():
    engine = _engine()
    bad_inputs = [
        None,
        "not-an-image",
        b"bytes-not-image",
        [1, 2, 3],
        np.zeros((5, 5, 3), dtype=np.uint8),
        np.zeros((0, 0, 3), dtype=np.uint8),
        np.zeros((120, 200), dtype=np.uint8),
        np.zeros((80, 240, 3), dtype=np.float32),
    ]
    for item in bad_inputs:
        result = engine.recognize(item)
        assert isinstance(result, RecognitionResult)
        assert isinstance(result.plate_no, str)
        assert 0.0 <= result.confidence <= 1.0
        assert result.elapsed_ms >= 0.0
        annotated = engine.recognize(item, draw=True)
        assert isinstance(annotated, RecognitionResult)

    assert estimate_vehicle_type(None, None) == "small"
    assert estimate_vehicle_type(np.zeros((5, 5, 3), np.uint8), (0, 0, 4, 4)) == "small"


def main() -> int:
    try:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    stats = evaluate(verbose=True)
    try:
        test_invalid_inputs_do_not_raise()
        invalid_ok = True
    except AssertionError as exc:
        invalid_ok = False
        print("异常输入测试失败：%s" % exc)
    passed = (stats["detect_rate"] >= MIN_DETECT_RATE
              and stats["clean_accuracy"] >= MIN_CLEAN_ACCURACY
              and stats["noisy_accuracy"] >= MIN_NOISY_ACCURACY
              and invalid_ok)
    print("-" * 84)
    print("异常输入（None / 灰度 / 5x5 / 字符串）：%s" % ("PASS" if invalid_ok else "FAIL"))
    print("总体结论：%s" % ("PASS" if passed else "FAIL"))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())