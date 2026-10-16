"""识别增强：给任意识别引擎加一层「外扩重试」包装。

背景
----
实测发现：当车牌几乎占满整幅画面（例如用户截取的单张车牌图、或近距离抓拍）时，
识别模型的检测器反而容易漏检；把图像四周外扩一部分背景后再送入模型，
检出率会显著提升（实测 HyperLPR3 在样例集上由 8% 提升到 58% 以上）。

本模块不修改各引擎内部实现，而是在外层按「原图 → 外扩 35% → 外扩 60% → 外扩 90%」
依次重试，并把命中结果的车牌框坐标换算回原图，因此对界面完全透明。
"""
from __future__ import annotations

from typing import Any, List, Optional, Tuple

from .base import BasePlateEngine, RecognitionResult
from .plate_utils import fix_common_errors, is_valid_plate, normalize_plate

DEFAULT_RATIOS_FULL = (0.35, 0.60, 0.90)
DEFAULT_RATIOS_FAST = (0.35,)


def pad_image(image, ratio: float, value: int = 40):
    """在图像四周外扩 ratio 比例的背景，返回 (新图, 水平偏移, 垂直偏移)。"""
    try:
        import cv2

        height, width = image.shape[:2]
        pad_x = max(1, int(width * ratio))
        pad_y = max(1, int(height * ratio))
        padded = cv2.copyMakeBorder(image, pad_y, pad_y, pad_x, pad_x,
                                    cv2.BORDER_CONSTANT, value=(value, value, value))
        return padded, pad_x, pad_y
    except Exception:
        return image, 0, 0


class PaddingFallbackEngine(BasePlateEngine):
    """包装另一个引擎：识别失败时外扩图像重试。"""

    def __init__(self, inner: BasePlateEngine, confidence_threshold: Optional[float] = None) -> None:
        super().__init__(confidence_threshold or inner.confidence_threshold)
        self.inner = inner
        self.key = inner.key
        self.display_name = inner.display_name
        self.description = inner.description

    # ------------------------------------------------------------ 生命周期
    def is_available(self) -> bool:
        return self.inner.is_available()

    def warmup(self) -> None:
        self.inner.warmup()

    def release(self) -> None:
        self.inner.release()

    # ------------------------------------------------------------ 识别
    def recognize(self, image: Any, *, fast: bool = False, draw: bool = True) -> RecognitionResult:
        first = self.inner.recognize(image, fast=fast, draw=draw)
        if first.plate_no:
            return first
        if image is None or not hasattr(image, "shape"):
            return first

        ratios = DEFAULT_RATIOS_FAST if fast else DEFAULT_RATIOS_FULL
        attempts: List[Tuple[RecognitionResult, Any]] = []
        original = image
        for ratio in ratios:
            padded, offset_x, offset_y = pad_image(original, ratio)
            if padded is original:
                continue
            result = self.inner.recognize(padded, fast=fast, draw=False)
            if not result.plate_no:
                continue
            if result.bbox:
                x, y, w, h = result.bbox
                result.bbox = (int(x - offset_x), int(y - offset_y), int(w), int(h))
            result.engine = self.inner.key
            result.message = ("" if result.confidence >= self.confidence_threshold
                              else "识别置信度偏低，请人工确认")
            attempts.append((result, padded))

        if not attempts:
            return first

        def sort_key(item: Tuple[RecognitionResult, Any]) -> Tuple[int, float]:
            result = item[0]
            valid = 1 if is_valid_plate(result.plate_no) else 0
            return (valid, result.confidence)

        best, _ = max(attempts, key=sort_key)
        if draw and best.bbox is not None:
            best.annotated = self._annotate(original, best)
        elif draw:
            best.annotated = original.copy() if hasattr(original, "copy") else None
        # 合并各次尝试的候选，便于界面展示
        extra = []
        for result, _ in attempts:
            extra.extend(result.candidates or [(result.plate_no, result.confidence)])
        seen = {}
        for plate, confidence in extra:
            plate = fix_common_errors(plate)
            if plate and confidence > seen.get(plate, 0):
                seen[plate] = confidence
        best.candidates = sorted(seen.items(), key=lambda kv: kv[1], reverse=True)[:5]
        return best

    # ------------------------------------------------------------ 绘制
    @staticmethod
    def _annotate(frame, result: RecognitionResult):
        try:
            import cv2

            canvas = frame.copy()
            if result.bbox:
                x, y, w, h = result.bbox
                cv2.rectangle(canvas, (x, y), (x + w, y + h), (0, 255, 0), 2)
                label = f"{result.plate_no} {result.confidence:.0%}"
                cv2.putText(canvas, label, (x, max(20, y - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            return canvas
        except Exception:
            return frame
