"""演示（模拟）识别引擎。

用途：课堂演示、无摄像头/无网络环境下的功能走查。
它并不真正识别图像内容，而是按预设车牌池依次「识别」出车牌，
以便完整演示入场登记、出场结算、黑名单预警等业务流程。

⚠️ 正式使用请切换到 hyperlpr 或 opencv 引擎。
"""
from __future__ import annotations

import time
from typing import Any, List, Optional

from .base import BasePlateEngine, RecognitionResult
from .plate_utils import normalize_plate

DEFAULT_POOL: List[str] = [
    "京A12345", "京B88888", "沪A66666", "粤B12345", "苏E88888",
    "浙A56789", "川A12345", "京AD12345", "粤BD00001", "冀A00001",
]


class SimulatedPlateEngine(BasePlateEngine):
    key = "simulated"
    display_name = "演示引擎（模拟识别）"
    description = "按预设车牌池依次返回结果，用于无摄像头环境下的功能演示"

    def __init__(self, confidence_threshold: float = 0.60,
                 pool: Optional[List[str]] = None) -> None:
        super().__init__(confidence_threshold)
        self.pool: List[str] = [normalize_plate(p) for p in (pool or DEFAULT_POOL)]
        self._index = 0
        self.last_plate = ""

    def set_pool(self, plates: List[str]) -> None:
        self.pool = [normalize_plate(p) for p in plates if normalize_plate(p)]
        self._index = 0

    def next_plate(self) -> str:
        if not self.pool:
            return ""
        plate = self.pool[self._index % len(self.pool)]
        self._index += 1
        self.last_plate = plate
        return plate

    def recognize(self, image: Any, *, fast: bool = False, draw: bool = True) -> RecognitionResult:
        start = time.perf_counter()
        result = RecognitionResult(engine=self.key)
        plate = self.next_plate()
        if not plate:
            result.message = "车牌池为空"
            result.elapsed_ms = (time.perf_counter() - start) * 1000
            return result
        result.plate_no = plate
        result.confidence = 0.98
        result.candidates = [(plate, 0.98)]
        height = width = 0
        try:
            if hasattr(image, "shape"):
                height, width = int(image.shape[0]), int(image.shape[1])
        except Exception:
            height = width = 0
        if width and height:
            w, h = int(width * 0.32), int(height * 0.10)
            result.bbox = (int(width * 0.34), int(height * 0.72), w, h)
            if draw:
                result.annotated = self._annotate(image, result)
        result.elapsed_ms = (time.perf_counter() - start) * 1000
        return result

    @staticmethod
    def _annotate(frame, result: RecognitionResult):
        try:
            import cv2

            canvas = frame.copy()
            if result.bbox:
                x, y, w, h = result.bbox
                cv2.rectangle(canvas, (x, y), (x + w, y + h), (0, 215, 255), 2)
                cv2.putText(canvas, f"{result.plate_no} (演示)", (x, max(20, y - 8)),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 215, 255), 2)
            return canvas
        except Exception:
            return frame
