# -*- coding: utf-8 -*-
"""OpenCV 传统视觉车牌识别引擎。

只依赖 opencv-python + numpy + Pillow，不加载任何深度学习模型。流程：

1. 车牌定位：BGR→HSV（先中值滤波抑制逐像素色度噪声），按蓝 / 黄 / 绿号牌底色做颜色分割，
   形态学开+闭填平字符"洞"，findContours 取外轮廓，再按宽高比、绝对尺寸、面积占比、
   矩形度、底色覆盖率、垂直边缘密度打分筛选。面积占比只做下限过滤，
   因此"整张图就是车牌"的小图也能通过；一个颜色候选都找不到时，
   退回"整幅图就是一块车牌"的假设直接进入切分。
2. 矫正：minAreaRect + 四点透视统一到 440x140。
3. 字符切分：先裁到号牌底色区域并剥掉四周白色边框；字符掩膜取"与底色中值的差值"
   再做 Otsu，与字符极性（蓝牌亮字 / 黄绿牌暗字）无关；连通域去噪后同时生成两类假设：
   (a) 按位宽权重等分槽位（首位汉字更宽）再在投影波谷处对齐内部边界；
   (b) 垂直投影段落按目标位数 7/8 在最小间隙处合并、在波谷处切开。
4. 字符识别：PIL 用 msyh.ttc / simhei.ttf 两种字体渲染省份汉字 + 字母数字模板，
   归一化到 20x40，用 cv2.matchTemplate(TM_CCOEFF_NORMED) 匹配；
   模板再加膨胀 / 腐蚀变体，两种字体互相交叉验证。按位置约束限制候选字符。
5. 置信度 = 各字符匹配分的加权平均（均值 + 最差字符），
   低于阈值仍返回最佳猜测并在 message 中提示人工确认。

对外只暴露 OpenCVPlateEngine 与 estimate_vehicle_type。
"""
from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .base import BBox, BasePlateEngine, EngineUnavailable, RecognitionResult, top_k
from .plate_utils import (
    LETTERS,
    LETTER_DIGITS,
    PROVINCE_CHARS,
    fix_common_errors,
    is_valid_plate,
    normalize_plate,
)

try:
    import cv2
    import numpy as np
except Exception:
    cv2 = None
    np = None

try:
    from PIL import Image, ImageDraw, ImageFont
except Exception:
    Image = ImageDraw = ImageFont = None

PLATE_W, PLATE_H = 440, 140
CHAR_W, CHAR_H = 20, 40

COLOR_RANGES = {
    "blue": ((100, 43, 46), (124, 255, 255)),
    "green": ((35, 43, 46), (99, 255, 255)),
    "yellow": ((15, 43, 46), (34, 255, 255)),
}
_COLOR_ORDER = ("blue", "green", "yellow")

_FONT_CANDIDATES = (
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simhei.ttf",
    "C:/Windows/Fonts/simsun.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
)
_GLYPH_FONT_SIZE = 96
_FONT_LIMIT = 2

_ALL_TEMPLATE_CHARS = "".join(
    sorted(set(PROVINCE_CHARS)) + [c for c in LETTER_DIGITS if c not in PROVINCE_CHARS]
)

_TEMPLATE_LOCK = threading.RLock()
_TEMPLATE_VARIANTS = None
_TEMPLATE_FONTS = ()


def _odd(value, low=3, high=63):
    value = int(max(low, min(high, value)))
    return value if value % 2 == 1 else value + 1


def _order_points(pts):
    rect = np.zeros((4, 2), dtype=np.float32)
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    rect[0] = pts[int(np.argmin(s))]
    rect[2] = pts[int(np.argmax(s))]
    rect[1] = pts[int(np.argmin(d))]
    rect[3] = pts[int(np.argmax(d))]
    return rect


def _active_runs(active):
    runs = []
    start = -1
    for i, v in enumerate(active):
        if v and start < 0:
            start = i
        elif not v and start >= 0:
            runs.append((start, i - 1))
            start = -1
    if start >= 0:
        runs.append((start, len(active) - 1))
    return runs


def _merge_adjacent(runs, gap):
    if not runs:
        return []
    out = [[int(runs[0][0]), int(runs[0][1])]]
    for a, b in runs[1:]:
        if a - out[-1][1] - 1 <= gap:
            out[-1][1] = int(b)
        else:
            out.append([int(a), int(b)])
    return [(a, b) for a, b in out]


def _pick_fonts(limit=_FONT_LIMIT):
    found = []
    for path in _FONT_CANDIDATES:
        try:
            if os.path.exists(path):
                found.append(path)
        except Exception:
            continue
        if len(found) >= limit:
            break
    return found


def _render_glyph(ch, font):
    if Image is None or ImageDraw is None or np is None:
        return None
    size = _GLYPH_FONT_SIZE
    canvas = Image.new("L", (size * 2, size * 2), 0)
    draw = ImageDraw.Draw(canvas)
    try:
        draw.text((size // 2, size // 2), ch, font=font, fill=255)
    except Exception:
        return None
    arr = np.asarray(canvas, dtype=np.uint8)
    ys, xs = np.where(arr > 32)
    if xs.size == 0:
        return None
    return arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def _render_glyph_cv(ch):
    if cv2 is None or np is None:
        return None
    canvas = np.zeros((120, 120), dtype=np.uint8)
    try:
        cv2.putText(canvas, ch, (8, 96), cv2.FONT_HERSHEY_SIMPLEX, 3.2, 255, 7, cv2.LINE_AA)
    except Exception:
        return None
    ys, xs = np.where(canvas > 32)
    if xs.size == 0:
        return None
    return canvas[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def _glyph_variants(glyph):
    if glyph is None or glyph.size == 0:
        return []
    canvas = cv2.resize(glyph, (CHAR_W, CHAR_H), interpolation=cv2.INTER_AREA)
    _thr, binary = cv2.threshold(canvas, 96, 255, cv2.THRESH_BINARY)
    if cv2.countNonZero(binary) < 8:
        return []
    kernel = np.ones((2, 2), np.uint8)
    out = [binary.astype(np.float32)]
    dil = cv2.dilate(binary, kernel, iterations=1)
    if cv2.countNonZero(dil) >= 8:
        out.append(dil.astype(np.float32))
    ero = cv2.erode(binary, kernel, iterations=1)
    if cv2.countNonZero(ero) >= 8:
        out.append(ero.astype(np.float32))
    return out


def _build_all_templates():
    if cv2 is None or np is None:
        raise EngineUnavailable("未安装 opencv-python / numpy")
    fonts = _pick_fonts()
    variants = {}
    for font_path in fonts:
        font = None
        if ImageFont is not None:
            try:
                font = ImageFont.truetype(font_path, _GLYPH_FONT_SIZE)
            except Exception:
                font = None
        if font is None:
            continue
        for ch in _ALL_TEMPLATE_CHARS:
            glyph = _render_glyph(ch, font)
            if glyph is None:
                continue
            variants.setdefault(ch, []).extend(_glyph_variants(glyph))
    if not variants:
        for ch in LETTER_DIGITS:
            glyph = _render_glyph_cv(ch)
            if glyph is not None:
                variants.setdefault(ch, []).extend(_glyph_variants(glyph))
    if not variants:
        raise EngineUnavailable("无法生成字符模板：缺少可用字体")
    return variants, tuple(fonts)


def _templates():
    global _TEMPLATE_VARIANTS, _TEMPLATE_FONTS
    with _TEMPLATE_LOCK:
        if _TEMPLATE_VARIANTS is None:
            _TEMPLATE_VARIANTS, _TEMPLATE_FONTS = _build_all_templates()
        return _TEMPLATE_VARIANTS


def _font_note():
    with _TEMPLATE_LOCK:
        return "；".join(_TEMPLATE_FONTS) if _TEMPLATE_FONTS else "cv2.putText"


def _slot_runs(prof, band_h, target, cn_weight=1.6):
    """按位宽权重等分字符槽位，再在投影波谷处对齐内部边界。"""
    if target < 2 or target > 8:
        return None
    thr = max(1.0, 0.02 * band_h)
    cols = np.where(prof >= thr)[0]
    if cols.size == 0:
        return None
    x0 = int(cols.min())
    x1 = int(cols.max())
    span = x1 - x0 + 1
    if span < target * 6:
        return None
    weights = [cn_weight] + [1.0] * (target - 1)
    total = float(sum(weights))
    cuts = [x0]
    acc = 0.0
    for wt in weights:
        acc += wt
        cuts.append(x0 + int(round(span * acc / total)))
    cuts[0] = x0
    cuts[-1] = x1 + 1
    win = max(2, int((span / float(target)) * 0.20))
    for i in range(1, target):
        c = cuts[i]
        lo = max(cuts[i - 1] + 2, c - win)
        hi = min(cuts[i + 1] - 2, c + win)
        if hi <= lo:
            continue
        seg = prof[lo:hi + 1]
        if seg.size == 0:
            continue
        cuts[i] = lo + int(np.argmin(seg))
    runs = []
    for i in range(target):
        a, b = cuts[i], cuts[i + 1] - 1
        if b < a:
            return None
        runs.append((int(a), int(b)))
    return runs


def _fit_runs(runs, target, prof):
    work = [[int(a), int(b)] for a, b in runs]
    if not work:
        return None
    if len(work) > target:
        while len(work) > target:
            gaps = [work[i + 1][0] - work[i][1] - 1 for i in range(len(work) - 1)]
            idx = int(np.argmin(gaps))
            work[idx][1] = work[idx + 1][1]
            del work[idx + 1]
    elif len(work) < target:
        while len(work) < target:
            order = sorted(range(len(work)), key=lambda i: -(work[i][1] - work[i][0]))
            split = False
            for idx in order:
                a, b = work[idx]
                span = b - a + 1
                if span < 12:
                    continue
                lo = a + int(span * 0.35)
                hi = b - int(span * 0.35)
                if hi <= lo:
                    continue
                seg = prof[lo:hi + 1]
                cut = lo + int(np.argmin(seg))
                peak = float(prof[a:b + 1].max())
                if peak > 0 and float(prof[cut]) > 0.55 * peak:
                    continue
                work[idx] = [a, cut]
                work.insert(idx + 1, [cut + 1, b])
                split = True
                break
            if not split:
                return None
    return [(a, b) for a, b in work]


@dataclass
class _Candidate:
    bbox: BBox
    color: str
    rect: Any
    score: float
    fallback: bool = False


class OpenCVPlateEngine(BasePlateEngine):
    key = "opencv"
    display_name = "OpenCV 传统视觉引擎"
    description = "颜色分割定位 + 投影切分 + 多字体模板匹配"

    def __init__(self, confidence_threshold=0.60):
        super().__init__(confidence_threshold)
        self._lock = threading.RLock()
        self._templates = {}
        self._font_path = ""
        self.last_debug = {}

    def is_available(self) -> bool:
        try:
            return cv2 is not None and np is not None
        except Exception:
            return False

    def warmup(self):
        try:
            self._templates = _templates()
            self._font_path = _font_note()
        except Exception:
            self._templates = self._templates or {}

    def release(self):
        with self._lock:
            self._templates = {}

    @property
    def font_path(self):
        return self._font_path

    @property
    def template_path(self) -> Path:
        """字符模板缓存路径（本引擎在内存中构建模板，不使用磁盘缓存）。"""
        return Path(__file__).resolve().parent.parent / "resources" / "plate_char_templates.npz"

    def _ensure_templates(self):
        if not self._templates:
            self._templates = _templates()
            self._font_path = _font_note()

    def recognize(self, image, *, fast=False, draw=True):
        start = time.perf_counter()
        result = RecognitionResult(engine=self.key)
        try:
            self._recognize_into(result, image, fast, draw)
        except Exception as exc:
            result.plate_no = ""
            result.annotated = None
            if not result.message:
                result.message = "识别失败：%s" % exc
        finally:
            result.elapsed_ms = (time.perf_counter() - start) * 1000.0
        return result

    def _recognize_into(self, result, image, fast, draw):
        frame, reason = self._validate_image(image)
        if frame is None:
            result.message = reason
            return
        try:
            self._ensure_templates()
        except Exception:
            self._templates = {}
        h, w = frame.shape[:2]
        max_w = 720 if fast else 1280
        scale = 1.0
        if w > max_w:
            scale = max_w / float(w)
            work = cv2.resize(frame, (max_w, max(1, int(round(h * scale)))),
                              interpolation=cv2.INTER_AREA)
        else:
            work = frame
        candidates = self._detect(work, fast)
        if not candidates:
            result.message = "未检测到车牌"
            return
        ranked = []
        limit = 2 if fast else 3
        for cand in candidates[:limit]:
            warp = self._warp(work, cand)
            if warp is None:
                continue
            for plate, conf, valid in self._recognize_warp(warp, cand.color, fast):
                if not plate:
                    continue
                rank = conf + (0.10 if valid else 0.0)
                ranked.append((rank, plate, conf, valid, cand.bbox))
            if ranked and not fast:
                best = max(ranked, key=lambda item: item[0])
                if best[3] and best[2] >= self.confidence_threshold:
                    break
        if not ranked:
            result.message = "未检测到车牌（字符切分失败）"
            return
        ranked.sort(key=lambda item: (-item[0], -len(item[1]), item[1]))
        best = ranked[0]
        result.plate_no = normalize_plate(best[1])
        if not result.plate_no:
            result.message = "未检测到车牌"
            return
        result.confidence = round(float(min(1.0, max(0.0, best[2]))), 4)
        seen = {}
        for _rank, plate, conf, _valid, _bbox in ranked:
            plate = normalize_plate(plate)
            if plate and plate not in seen:
                seen[plate] = round(float(min(1.0, max(0.0, conf))), 4)
        result.candidates = top_k(list(seen.items()), 5)
        x, y, bw, bh = best[4]
        if scale != 1.0:
            inv = 1.0 / scale
            x, y, bw, bh = (int(round(x * inv)), int(round(y * inv)),
                            int(round(bw * inv)), int(round(bh * inv)))
        x = max(0, min(int(x), frame.shape[1] - 1))
        y = max(0, min(int(y), frame.shape[0] - 1))
        bw = max(1, min(int(bw), frame.shape[1] - x))
        bh = max(1, min(int(bh), frame.shape[0] - y))
        result.bbox = (x, y, bw, bh)
        messages = []
        if result.confidence < self.confidence_threshold:
            messages.append("识别置信度偏低，请人工确认")
        if not is_valid_plate(result.plate_no):
            messages.append("号牌格式校验未通过，请人工确认")
        result.message = "；".join(messages)
        if draw:
            result.annotated = self._annotate(frame, result.bbox, result.plate_no)

    @staticmethod
    def _validate_image(image):
        if cv2 is None or np is None:
            return None, "未安装 opencv-python / numpy，引擎不可用"
        if image is None:
            return None, "图像为空（None），未检测到车牌"
        if isinstance(image, (str, bytes, bytearray)):
            return None, "图像类型不支持（%s）" % type(image).__name__
        try:
            arr = np.asarray(image)
        except Exception:
            return None, "图像类型不支持（%s）" % type(image).__name__
        if arr.size == 0:
            return None, "图像内容为空，未检测到车牌"
        try:
            if arr.ndim == 2:
                arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
            elif arr.ndim == 3 and arr.shape[2] == 4:
                arr = cv2.cvtColor(arr, cv2.COLOR_BGRA2BGR)
            elif arr.ndim == 3 and arr.shape[2] == 1:
                arr = cv2.cvtColor(arr[:, :, 0], cv2.COLOR_GRAY2BGR)
            elif arr.ndim != 3 or arr.shape[2] < 3:
                return None, "图像通道数不支持（shape=%s）" % (tuple(arr.shape),)
        except Exception:
            return None, "图像格式不支持，未检测到车牌"
        if arr.dtype != np.uint8:
            try:
                arr = np.clip(arr, 0, 255).astype(np.uint8)
            except Exception:
                return None, "图像数据类型不支持（%s）" % arr.dtype
        h, w = arr.shape[:2]
        if w < 30 or h < 10 or w * h < 300:
            return None, "图像过小（%dx%d），无法识别车牌" % (w, h)
        return np.ascontiguousarray(arr[:, :, :3]), ""

    def _detect(self, frame, fast):
        h, w = frame.shape[:2]
        # 先中值滤波再做 HSV：抑制逐像素色度噪声，避免灰色背景被误判成绿/蓝
        hsv = cv2.cvtColor(cv2.medianBlur(frame, 5), cv2.COLOR_BGR2HSV)
        hsv = cv2.GaussianBlur(hsv, (3, 3), 0)
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sobel = cv2.convertScaleAbs(cv2.Sobel(gray, cv2.CV_16S, 1, 0, ksize=3))
        frame_area = float(w * h)
        kx = _odd(max(5, min(25, int(w * 0.03))), 3, 25)
        ky = _odd(max(3, min(13, int(h * 0.02))), 3, 13)
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (kx, ky))
        k3 = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
        out = []
        for color in _COLOR_ORDER:
            lo, hi = COLOR_RANGES[color]
            mask = cv2.inRange(hsv, np.array(lo, np.int32), np.array(hi, np.int32))
            if cv2.countNonZero(mask) < max(24, 0.0012 * frame_area):
                continue
            clean = cv2.medianBlur(mask, 5)
            clean = cv2.morphologyEx(clean, cv2.MORPH_OPEN, k3)
            clean = cv2.morphologyEx(clean, cv2.MORPH_CLOSE, kernel)
            contours, _ = cv2.findContours(clean, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            for contour in contours:
                cand = self._score_contour(contour, mask, sobel, color, frame_area, w, h)
                if cand is not None:
                    out.append(cand)
        out.sort(key=lambda c: c.score, reverse=True)
        kept = []
        for cand in out:
            if any(self._iou(cand.bbox, k.bbox) > 0.55 for k in kept):
                continue
            kept.append(cand)
            if len(kept) >= (2 if fast else 5):
                break
        if not kept:
            color = self._dominant_color(frame)
            kept.append(_Candidate(bbox=(0, 0, w, h), color=color,
                                   rect=((w / 2.0, h / 2.0), (float(w), float(h)), 0.0),
                                   score=0.01, fallback=True))
        self.last_debug = {"candidates": [(c.bbox, c.color, round(c.score, 3), c.fallback) for c in kept]}
        return kept

    @staticmethod
    def _iou(a, b):
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        x0, y0 = max(ax, bx), max(ay, by)
        x1, y1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
        if x1 <= x0 or y1 <= y0:
            return 0.0
        inter = float((x1 - x0) * (y1 - y0))
        union = float(aw * ah + bw * bh) - inter
        return inter / union if union > 0 else 0.0

    @staticmethod
    def _dominant_color(frame):
        try:
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            best, best_n = "blue", 0
            for color in _COLOR_ORDER:
                lo, hi = COLOR_RANGES[color]
                n = int(cv2.countNonZero(cv2.inRange(hsv, np.array(lo, np.int32), np.array(hi, np.int32))))
                if n > best_n:
                    best, best_n = color, n
            if best_n < 0.01 * frame.shape[0] * frame.shape[1]:
                return "blue"
            return best
        except Exception:
            return "blue"

    @staticmethod
    def _score_contour(contour, mask, sobel, color, frame_area, frame_w, frame_h):
        x, y, w, h = cv2.boundingRect(contour)
        if w < 40 or h < 12:
            return None
        aspect = w / float(h)
        if aspect < 1.6 or aspect > 6.0:
            return None
        area_ratio = (w * h) / frame_area
        if area_ratio < 0.0008:
            return None
        if not (w >= 60 or (2.0 <= aspect <= 5.5 and h >= 15)):
            return None
        rect = cv2.minAreaRect(contour)
        (cx, cy), (rw, rh), angle = rect
        if rw < rh:
            rw, rh = rh, rw
            angle += 90.0
            rect = ((cx, cy), (rw, rh), angle)
        if rh < 2:
            return None
        rotate_aspect = rw / float(rh)
        if not (2.0 <= rotate_aspect <= 5.6):
            return None
        rect_area = float(rw * rh)
        if rect_area <= 1:
            return None
        fill = float(cv2.contourArea(contour)) / rect_area
        if fill < 0.45:
            return None
        x0, y0 = max(0, x), max(0, y)
        x1, y1 = min(mask.shape[1], x + w), min(mask.shape[0], y + h)
        if x1 - x0 < 2 or y1 - y0 < 2:
            return None
        roi_mask = mask[y0:y1, x0:x1]
        coverage = cv2.countNonZero(roi_mask) / float(roi_mask.size)
        if coverage < 0.28:
            return None
        roi_edge = sobel[y0:y1, x0:x1]
        edge_density = float((roi_edge > 60).mean())
        aspect_score = float(np.exp(-((rotate_aspect - 3.15) / 1.2) ** 2))
        size_score = min(1.0, (w * h) / (0.05 * frame_area))
        fill_score = min(1.0, max(0.0, fill))
        coverage_score = float(np.exp(-((coverage - 0.65) / 0.35) ** 2))
        edge_score = min(1.0, edge_density / 0.14)
        score = (0.40 * aspect_score + 0.16 * size_score + 0.18 * fill_score
                 + 0.16 * coverage_score + 0.10 * edge_score)
        return _Candidate(bbox=(x, y, w, h), color=color, rect=rect, score=round(score, 4))

    @staticmethod
    def _warp(frame, cand):
        try:
            h, w = frame.shape[:2]
            if cand.fallback:
                box = np.float32([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]])
            else:
                (cx, cy), (rw, rh), angle = cand.rect
                box = cv2.boxPoints(((cx, cy), (rw * 1.02, rh * 1.04), angle))
                box = _order_points(box.astype(np.float32))
            dst = np.float32([[0, 0], [PLATE_W - 1, 0], [PLATE_W - 1, PLATE_H - 1], [0, PLATE_H - 1]])
            matrix = cv2.getPerspectiveTransform(box, dst)
            return cv2.warpPerspective(frame, matrix, (PLATE_W, PLATE_H), flags=cv2.INTER_LINEAR)
        except Exception:
            return None

    @staticmethod
    def _refine_plate(warp, color):
        try:
            h, w = warp.shape[:2]
            hsv = cv2.cvtColor(warp, cv2.COLOR_BGR2HSV)
            lo, hi = COLOR_RANGES.get(color, COLOR_RANGES["blue"])
            mask = cv2.inRange(hsv, np.array(lo, np.int32), np.array(hi, np.int32))
            mask = cv2.medianBlur(mask, 5)
            mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3)))
            num, _labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
            if num <= 1:
                return warp
            best = max(range(1, num), key=lambda i: int(stats[i][4]))
            x, y, bw, bh, area = (int(v) for v in stats[best][:5])
            if area < 0.15 * h * w or bw < w * 0.5 or bh < h * 0.35:
                return warp
            pad_x, pad_y = max(1, int(bw * 0.01)), max(1, int(bh * 0.01))
            x0 = max(0, x - pad_x)
            y0 = max(0, y - pad_y)
            x1 = min(w, x + bw + pad_x)
            y1 = min(h, y + bh + pad_y)
            if x1 - x0 < 80 or y1 - y0 < 24:
                return warp
            return warp[y0:y1, x0:x1]
        except Exception:
            return warp

    @staticmethod
    def _char_mask(gray, color):
        """字符掩膜 = 明显偏离号牌底色的像素。

        号牌底色总是占多数像素，先用中值估计底色，再对"与底色的差值"做 Otsu，
        这样与字符极性（蓝牌亮字 / 黄绿牌暗字）无关，也不会把白色边框当成字符。
        """
        gray = cv2.GaussianBlur(gray, (3, 3), 0)
        bg = int(np.median(gray))
        diff = cv2.absdiff(gray, np.full_like(gray, bg, dtype=np.uint8))
        _thr, mask = cv2.threshold(diff, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        if cv2.countNonZero(mask) < 20:
            # 退化情况（底色几乎全同）：回退到按颜色的极性判断
            _t2, bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
            mask = bright if color == "blue" else cv2.bitwise_not(bright)
        return np.ascontiguousarray(mask)

    @staticmethod
    def _strip_blank_and_frame(mask):
        h, w = mask.shape[:2]
        if h < 8 or w < 8:
            return mask
        rows = (mask > 0).mean(axis=1)
        cols = (mask > 0).mean(axis=0)
        top = 0
        while top < h and rows[top] < 0.02:
            top += 1
        bottom = h
        while bottom > top and rows[bottom - 1] < 0.02:
            bottom -= 1
        left = 0
        while left < w and cols[left] < 0.02:
            left += 1
        right = w
        while right > left and cols[right - 1] < 0.02:
            right -= 1
        top2, bottom2, left2, right2 = top, bottom, left, right
        while top2 < bottom2 and rows[top2] > 0.75:
            top2 += 1
        while bottom2 > top2 and rows[bottom2 - 1] > 0.75:
            bottom2 -= 1
        while left2 < right2 and cols[left2] > 0.75:
            left2 += 1
        while right2 > left2 and cols[right2 - 1] > 0.75:
            right2 -= 1
        if bottom2 - top2 < 0.3 * h or right2 - left2 < 0.3 * w:
            return mask[top:bottom, left:right] if (bottom > top and right > left) else mask
        return mask[top2:bottom2, left2:right2]

    @staticmethod
    def _clean_components(mask):
        h, w = mask.shape[:2]
        if h < 6 or w < 6:
            return mask
        num, labels, stats, _centroids = cv2.connectedComponentsWithStats(mask, 8)
        out = np.zeros_like(mask)
        min_area = max(6.0, 0.0008 * h * w)
        for i in range(1, num):
            x, y, bw, bh, area = (int(v) for v in stats[i][:5])
            if area < min_area:
                continue
            # 整块边框
            if bw >= 0.85 * w and bh >= 0.85 * h:
                continue
            # 横贯整幅的细长白边（透视后可能倾斜成一条线）
            if bw >= 0.92 * w and bh <= 0.10 * h:
                continue
            if bh >= 0.92 * h and bw <= 0.10 * w:
                continue
            # 贴着裁剪边缘的细长残留（倾斜后的边框线）；只删细的，绝不删字符部件
            if (x <= 1 or y <= 1 or x + bw >= w - 1 or y + bh >= h - 1):
                if (bw >= 0.30 * w and bh <= 0.06 * h) or (bh >= 0.30 * h and bw <= 0.06 * w):
                    continue
            # 大而空的连通域 = 倾斜边框线；字符部件的填充率都在 0.2 以上
            if bw * bh > 0 and area < 0.08 * bw * bh and (bw >= 0.35 * w or bh >= 0.35 * h):
                continue
            out[labels == i] = 255
        return out

    def _segment(self, warp, color):
        plate = self._refine_plate(warp, color)
        gray = cv2.cvtColor(plate, cv2.COLOR_BGR2GRAY)
        mask = self._char_mask(gray, color)
        mask = self._strip_blank_and_frame(mask)
        mask = self._clean_components(mask)
        if cv2.countNonZero(mask) < 20:
            return []
        row_ink = np.where((mask > 0).any(axis=1))[0]
        if row_ink.size == 0:
            return []
        y0, y1 = int(row_ink.min()), int(row_ink.max())
        if (y1 - y0 + 1) < 0.2 * mask.shape[0]:
            return []
        band = np.ascontiguousarray(mask[y0:y1 + 1])
        band_h, band_w = band.shape
        if band_h < 8 or band_w < 24:
            return []
        prof = (band > 0).sum(axis=0).astype(np.float32)
        thr = max(1.0, 0.02 * band_h)
        runs = _active_runs(prof >= thr)
        if not runs:
            return []
        runs = _merge_adjacent(runs, max(1, min(3, int(round(0.006 * band_w)))))
        runs = [r for r in runs if float(prof[r[0]:r[1] + 1].max()) >= max(2.0, 0.06 * band_h)]
        if not runs:
            return []
        hypotheses = []
        seen = set()
        for target in (7, 8):
            options = []
            slot = _slot_runs(prof, band_h, target)
            if slot:
                options.append(slot)
            fitted = _fit_runs(runs, target, prof)
            if fitted:
                options.append(fitted)
            for option in options:
                key = tuple(option)
                if key in seen:
                    continue
                seen.add(key)
                patches = self._runs_to_patches(band, option)
                if patches:
                    hypotheses.append(patches)
        return hypotheses

    @staticmethod
    def _runs_to_patches(band, runs):
        if cv2 is None or np is None:
            return None
        patches = []
        height, width = band.shape[:2]
        for a, b in runs:
            a = max(0, min(int(a), width - 1))
            b = max(a, min(int(b), width - 1))
            sub = band[:, a:b + 1]
            ys = np.where(sub.any(axis=1))[0]
            if ys.size < 2:
                return None
            if int(ys.max() - ys.min() + 1) < 0.25 * height:
                return None
            sub = sub[ys.min():ys.max() + 1]
            xs = np.where(sub.any(axis=0))[0]
            if xs.size < 2:
                return None
            sub = sub[:, xs.min():xs.max() + 1]
            if sub.shape[0] < 4 or sub.shape[1] < 2:
                return None
            resized = cv2.resize(sub, (CHAR_W, CHAR_H), interpolation=cv2.INTER_AREA)
            _thr, binary = cv2.threshold(resized, 96, 255, cv2.THRESH_BINARY)
            if cv2.countNonZero(binary) < 8:
                return None
            patches.append(binary.astype(np.float32))
        if len(patches) < 6:
            return None
        return patches

    @staticmethod
    def _char_list(templates, pos, total):
        def keep(chars):
            return [c for c in chars if c in templates]
        if pos == 0:
            chars = keep(PROVINCE_CHARS)
            return chars or keep(LETTER_DIGITS)
        if pos == 1:
            chars = keep(LETTERS)
            return chars or keep(LETTER_DIGITS)
        if total == 8 and pos == 2:
            chars = keep("DF")
            return chars or keep(LETTER_DIGITS)
        return keep(LETTER_DIGITS) or keep(PROVINCE_CHARS)

    @staticmethod
    def _score_patch(patch, chars, templates):
        scores = []
        for ch in chars:
            variants = templates.get(ch)
            if not variants:
                continue
            best = -1.0
            for variant in variants:
                try:
                    res = cv2.matchTemplate(patch, variant, cv2.TM_CCOEFF_NORMED)
                except Exception:
                    continue
                if res.size:
                    value = float(res[0, 0])
                    if value > best:
                        best = value
            if best > -1.0:
                scores.append((ch, best))
        scores.sort(key=lambda item: item[1], reverse=True)
        return scores

    def _recognize_warp(self, warp, color, fast):
        out = []
        templates = self._templates or {}
        if not templates:
            return out
        for patches in self._segment(warp, color):
            total = len(patches)
            chars = []
            scores = []
            failed = False
            for pos, patch in enumerate(patches):
                ranked = self._score_patch(patch, self._char_list(templates, pos, total), templates)
                if not ranked:
                    failed = True
                    break
                chars.append(ranked[0][0])
                scores.append(max(0.0, float(ranked[0][1])))
            if failed or len(chars) != total:
                continue
            raw = "".join(chars)
            plate = normalize_plate(raw)
            if not plate:
                continue
            confidence = self._plate_confidence(scores)
            out.append((plate, confidence, is_valid_plate(plate)))
            fixed = fix_common_errors(raw)
            if fixed and fixed != plate:
                out.append((fixed, confidence * 0.97, is_valid_plate(fixed)))
        return out

    @staticmethod
    def _plate_confidence(scores):
        if not scores:
            return 0.0
        values = [min(1.0, max(0.0, float(s))) for s in scores]
        mean = sum(values) / len(values)
        worst = min(values)
        return max(0.0, min(1.0, 0.7 * mean + 0.3 * worst))

    def _annotate(self, frame, bbox, text):
        try:
            canvas = frame.copy()
            x, y, w, h = bbox
            cv2.rectangle(canvas, (x, y), (x + w, y + h), (0, 215, 255), 2)
            corner = max(6, h // 5)
            for px, py, dx, dy in ((x, y, 1, 1), (x + w, y, -1, 1), (x, y + h, 1, -1), (x + w, y + h, -1, -1)):
                cv2.line(canvas, (px, py), (px + dx * corner, py), (0, 140, 255), 3)
                cv2.line(canvas, (px, py), (px, py + dy * corner), (0, 140, 255), 3)
            self._put_text(canvas, text or "未识别", (x, max(20, y - 8)))
            return canvas
        except Exception:
            return frame

    @staticmethod
    def _put_text(canvas, text, org):
        color = (0, 215, 255)
        if all(ord(c) < 128 for c in text) or Image is None:
            try:
                cv2.putText(canvas, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
            except Exception:
                pass
            return
        try:
            fonts = _pick_fonts(1)
            font = ImageFont.truetype(fonts[0], 30) if fonts else None
            if font is None:
                cv2.putText(canvas, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
                return
            width, height = 240, 44
            img = Image.new("L", (width, height), 0)
            ImageDraw.Draw(img).text((4, 6), text, font=font, fill=255)
            arr = np.asarray(img, dtype=np.uint8)
            x0 = max(0, min(canvas.shape[1] - 1, org[0]))
            y0 = max(0, org[1] - height + 4)
            y1 = min(canvas.shape[0], y0 + height)
            x1 = min(canvas.shape[1], x0 + width)
            if y1 <= y0 or x1 <= x0:
                return
            sub = arr[:y1 - y0, :x1 - x0]
            mask = sub > 0
            canvas[y0:y1, x0:x1][mask] = color
        except Exception:
            try:
                cv2.putText(canvas, text, org, cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
            except Exception:
                pass


def estimate_vehicle_type(image, bbox):
    try:
        if cv2 is None or np is None or image is None or bbox is None:
            return "small"
        arr = np.asarray(image)
        if arr.ndim != 3 or arr.shape[2] < 3 or arr.size == 0:
            return "small"
        h, w = arr.shape[:2]
        x, y, bw, bh = (int(v) for v in list(bbox)[:4])
        x0, y0 = max(0, min(x, w - 1)), max(0, min(y, h - 1))
        x1, y1 = max(x0 + 1, min(x + bw, w)), max(y0 + 1, min(y + bh, h))
        roi = arr[y0:y1, x0:x1, :3]
        if roi.size == 0:
            return "small"
        hsv = cv2.cvtColor(np.ascontiguousarray(roi), cv2.COLOR_BGR2HSV)
        counts = {}
        for color in _COLOR_ORDER:
            lo, hi = COLOR_RANGES[color]
            counts[color] = int(cv2.countNonZero(cv2.inRange(hsv, np.array(lo, np.int32), np.array(hi, np.int32))))
        pixels = float(roi.shape[0] * roi.shape[1])
        green = counts["green"] / pixels
        yellow = counts["yellow"] / pixels
        blue = counts["blue"] / pixels
        if green >= 0.12 and green >= max(blue, yellow):
            return "new_energy"
        if yellow > max(blue, green) and yellow >= 0.12:
            return "large"
        return "small"
    except Exception:
        return "small"


__all__ = ["OpenCVPlateEngine", "estimate_vehicle_type"]
