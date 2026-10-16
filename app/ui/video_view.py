"""视频/图片显示控件。"""
from __future__ import annotations

from typing import Optional

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import QLabel, QSizePolicy


class VideoView(QLabel):
    """按比例自适应显示 BGR 图像。"""

    def __init__(self, text: str = "等待图像…", parent=None) -> None:
        super().__init__(text, parent)
        self.setObjectName("VideoView")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(560, 360)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self._pixmap: Optional[QPixmap] = None
        self._text = text

    # ------------------------------------------------------------
    @staticmethod
    def to_pixmap(bgr) -> Optional[QPixmap]:
        if bgr is None:
            return None
        try:
            import cv2
            import numpy as np

            if not isinstance(bgr, np.ndarray):
                return None
            frame = bgr
            if frame.ndim == 2:
                frame = cv2.cvtColor(frame, cv2.COLOR_GRAY2BGR)
            if frame.ndim == 3 and frame.shape[2] == 4:
                frame = cv2.cvtColor(frame, cv2.COLOR_BGRA2RGB)
            else:
                frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            frame = np.ascontiguousarray(frame)
            height, width, channels = frame.shape
            image = QImage(frame.data, width, height, channels * width, QImage.Format_RGB888)
            return QPixmap.fromImage(image.copy())
        except Exception:
            return None

    def show_frame(self, bgr) -> None:
        pixmap = self.to_pixmap(bgr)
        if pixmap is None:
            return
        self._pixmap = pixmap
        self._rescale()

    def show_pixmap(self, pixmap: QPixmap) -> None:
        self._pixmap = pixmap
        self._rescale()

    def _rescale(self) -> None:
        if self._pixmap is None:
            return
        self.setPixmap(self._pixmap.scaled(
            self.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def show_message(self, text: str) -> None:
        self._pixmap = None
        self._text = text
        self.setText(text)

    def clear_frame(self) -> None:
        self.show_message("等待图像…")

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        self._rescale()

    def snapshot(self):
        """返回当前显示的原始尺寸图像（QPixmap），无图像时为 None。"""
        return self._pixmap
