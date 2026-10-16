"""识别引擎的公共接口与结果结构。

不同识别后端（HyperLPR3 / OpenCV 传统视觉 / 演示模拟）都实现
:class:`BasePlateEngine`，UI 层只依赖本模块定义的数据结构，
因此更换引擎不需要修改界面代码。
"""
from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, List, Optional, Sequence, Tuple

BBox = Tuple[int, int, int, int]  # x, y, w, h


class EngineUnavailable(RuntimeError):
    """引擎依赖缺失或初始化失败。"""


@dataclass
class RecognitionResult:
    """一次识别调用的结果。"""

    plate_no: str = ""                     # 归一化后的车牌号，未识别到为空串
    confidence: float = 0.0                # 0~1
    engine: str = ""                       # 引擎标识
    elapsed_ms: float = 0.0                # 耗时
    bbox: Optional[BBox] = None            # 车牌在图像中的位置
    candidates: List[Tuple[str, float]] = field(default_factory=list)
    annotated: Any = None                  # 带标注的图像（BGR ndarray），可为 None
    message: str = ""                      # 状态提示，例如「未检测到车牌」

    @property
    def ok(self) -> bool:
        return bool(self.plate_no)

    @property
    def status_text(self) -> str:
        if self.plate_no:
            return f"识别成功：{self.plate_no}（置信度 {self.confidence:.0%}）"
        return self.message or "未检测到车牌"


class BasePlateEngine(ABC):
    """车牌识别引擎抽象基类。"""

    key: str = "base"
    display_name: str = "基础引擎"
    description: str = ""

    def __init__(self, confidence_threshold: float = 0.60) -> None:
        self.confidence_threshold = confidence_threshold

    # ---------------------------------------------------------------- 生命周期
    def is_available(self) -> bool:
        """依赖是否满足。"""
        return True

    def warmup(self) -> None:
        """可选的预热（加载模型），失败不应抛出致命异常。"""
        return None

    def release(self) -> None:
        """释放资源。"""
        return None

    # ---------------------------------------------------------------- 识别
    @abstractmethod
    def recognize(self, image: Any, *, fast: bool = False, draw: bool = True) -> RecognitionResult:
        """识别单帧图像。

        :param image: BGR 三通道 numpy 数组
        :param fast: 实时预览模式下调低精度以提速
        :param draw: 是否在返回结果中附带绘制了车牌框的标注图
        """

    # ---------------------------------------------------------------- 工具
    @staticmethod
    def _timed(fn):
        start = time.perf_counter()
        value = fn()
        return value, (time.perf_counter() - start) * 1000.0


def top_k(candidates: Sequence[Tuple[str, float]], k: int = 5) -> List[Tuple[str, float]]:
    return sorted(candidates, key=lambda item: item[1], reverse=True)[:k]
