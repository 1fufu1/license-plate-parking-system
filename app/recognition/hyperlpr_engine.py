"""HyperLPR3 深度学习识别引擎（可选依赖）。

安装方式：```pip install hyperlpr3 onnxruntime```
未安装时 :meth:`is_available` 返回 False，程序会自动回退到其它引擎。
"""
from __future__ import annotations

import time
from typing import Any, List, Optional, Tuple

from .base import BasePlateEngine, EngineUnavailable, RecognitionResult, top_k
from .plate_utils import fix_common_errors, is_valid_plate, normalize_plate


class HyperLPR3Engine(BasePlateEngine):
    key = "hyperlpr"
    display_name = "HyperLPR3 深度学习引擎"
    description = "基于 CRNN 的中文车牌识别，精度最高，需额外安装 hyperlpr3 与 onnxruntime"

    def __init__(self, confidence_threshold: float = 0.60) -> None:
        super().__init__(confidence_threshold)
        self._catcher = None
        self._error: Optional[str] = None

    # onnxruntime >= 1.20 与 PyQt5 5.15 在同一个进程内会出现原生崩溃
    # （创建 InferenceSession 时 0xC0000005），实测 1.19.2 正常。
    MAX_ONNXRUNTIME = (1, 20)

    # ------------------------------------------------------------ 生命周期
    def is_available(self) -> bool:
        try:
            import hyperlpr3  # noqa: F401
            import cv2  # noqa: F401
        except Exception as exc:  # pragma: no cover - 依赖缺失分支
            self._error = str(exc)
            return False
        try:
            import onnxruntime  # noqa: F401

            parts = []
            for token in str(onnxruntime.__version__).split(".")[:2]:
                digits = "".join(ch for ch in token if ch.isdigit())
                parts.append(int(digits or 0))
            while len(parts) < 2:
                parts.append(0)
            if tuple(parts) >= self.MAX_ONNXRUNTIME:
                self._error = (
                    f"onnxruntime {onnxruntime.__version__} 与 PyQt5 存在兼容性冲突，"
                    '请执行：pip install "onnxruntime<1.20"')
                return False
        except Exception:  # pragma: no cover
            pass
        return True

    def warmup(self) -> None:
        if self._catcher is not None:
            return
        try:
            import hyperlpr3 as lpr3

            self._catcher = lpr3.LicensePlateCatcher(detect_level=lpr3.DETECT_LEVEL_LOW)
        except Exception as exc:  # pragma: no cover
            self._error = str(exc)
            self._catcher = None

    def release(self) -> None:
        self._catcher = None

    # ------------------------------------------------------------ 识别
    def recognize(self, image: Any, *, fast: bool = False, draw: bool = True) -> RecognitionResult:
        start = time.perf_counter()
        result = RecognitionResult(engine=self.key)
        if not self.is_available():
            result.message = f"未安装 hyperlpr3（{self._error}）"
            result.elapsed_ms = (time.perf_counter() - start) * 1000
            return result
        if image is None:
            result.message = "图像为空"
            result.elapsed_ms = (time.perf_counter() - start) * 1000
            return result

        try:
            import cv2
            import numpy as np

            frame = image
            if not isinstance(frame, np.ndarray):
                result.message = "不支持的图像类型"
                return result
            if frame.ndim == 2:
                frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
            if frame.ndim == 3 and frame.shape[2] == 4:
                frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
            if min(frame.shape[:2]) < 16:
                result.message = "图像过小"
                return result

            self.warmup()
            if self._catcher is None:
                result.message = f"模型加载失败：{self._error}"
                return result

            items = self._catcher(frame) or []
            candidates: List[Tuple[str, float]] = []
            best: Optional[Tuple[str, float, Optional[tuple]]] = None
            for item in items:
                # HyperLPR3 返回 (车牌, 置信度, 类型, [x1,y1,x2,y2])
                raw_plate = normalize_plate(str(item[0])) if len(item) > 0 else ""
                confidence = float(item[1]) if len(item) > 1 else 0.0
                box = item[3] if len(item) > 3 else None
                if not raw_plate:
                    continue
                plate = raw_plate if is_valid_plate(raw_plate) else fix_common_errors(raw_plate)
                bbox = None
                if box is not None and len(box) == 4:
                    x1, y1, x2, y2 = [int(v) for v in box]
                    bbox = (x1, y1, max(1, x2 - x1), max(1, y2 - y1))
                candidates.append((plate, confidence))
                if best is None or confidence > best[1]:
                    best = (plate, confidence, bbox)

            if best is None:
                result.message = "未检测到车牌"
                annotated = frame.copy() if draw else None
                result.annotated = annotated
                return result

            result.plate_no = best[0]
            result.confidence = best[1]
            result.bbox = best[2]
            result.candidates = top_k(candidates)
            if result.confidence < self.confidence_threshold:
                result.message = "识别置信度偏低，请人工确认"
            if draw:
                result.annotated = self._annotate(frame, result)
            return result
        except Exception as exc:  # pragma: no cover - 运行时保护
            result.message = f"识别出错：{exc}"
            return result
        finally:
            result.elapsed_ms = (time.perf_counter() - start) * 1000

    # ------------------------------------------------------------ 绘制
    @staticmethod
    def _annotate(frame, result: RecognitionResult):
        import cv2

        canvas = frame.copy()
        if result.bbox:
            x, y, w, h = result.bbox
            cv2.rectangle(canvas, (x, y), (x + w, y + h), (0, 255, 0), 2)
            label = f"{result.plate_no} {result.confidence:.0%}"
            ty = max(20, y - 8)
            cv2.putText(canvas, label, (x, ty), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
        return canvas
