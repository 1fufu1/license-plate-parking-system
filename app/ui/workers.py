"""后台线程：摄像头实时识别、单张图片识别、批量识别。"""
from __future__ import annotations

import time
from typing import Any, List, Optional

from PyQt5.QtCore import QThread, pyqtSignal


class CameraWorker(QThread):
    """打开摄像头/视频文件，持续读取画面并按间隔调用识别引擎。

    :param source: 摄像头序号（0、1…）或视频文件路径
    """

    frame_ready = pyqtSignal(object)      # np.ndarray BGR
    result_ready = pyqtSignal(object)     # RecognitionResult
    failed = pyqtSignal(str)

    def __init__(self, engine, source: Any = 0, interval_ms: int = 350,
                 mirror: bool = False, parent=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.source = source
        self.interval_ms = max(80, int(interval_ms))
        self.mirror = mirror
        self._stop = False
        self.last_plate = ""

    def stop(self) -> None:
        self._stop = True
        if not self.wait(2500):
            self.terminate()

    def run(self) -> None:  # pragma: no cover - 依赖真实摄像头
        try:
            import cv2
        except Exception as exc:
            self.failed.emit(f"未安装 opencv-python：{exc}")
            return

        index = self.source
        capture = None
        try:
            if isinstance(index, int):
                capture = cv2.VideoCapture(index, cv2.CAP_DSHOW)
                if not capture.isOpened():
                    capture.release()
                    capture = cv2.VideoCapture(index)
            else:
                capture = cv2.VideoCapture(str(index))
            if capture is None or not capture.isOpened():
                self.failed.emit("无法打开摄像头/视频源，请检查设备连接或换成图片识别模式")
                return
            capture.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)

            is_file = not isinstance(index, int)
            last_recognize = 0.0
            while not self._stop:
                ok, frame = capture.read()
                if not ok or frame is None:
                    if is_file:
                        capture.set(cv2.CAP_PROP_POS_FRAMES, 0)  # 视频循环播放
                        self.msleep(30)
                        continue
                    self.msleep(30)
                    continue
                if self.mirror:
                    frame = cv2.flip(frame, 1)
                self.frame_ready.emit(frame)
                now = time.perf_counter() * 1000.0
                if now - last_recognize >= self.interval_ms:
                    last_recognize = now
                    try:
                        result = self.engine.recognize(frame, fast=True, draw=True)
                        self.result_ready.emit(result)
                    except Exception as exc:
                        self.failed.emit(f"识别出错：{exc}")
                self.msleep(5)
        finally:
            if capture is not None:
                capture.release()


class RecognizeWorker(QThread):
    """对单张图片执行识别（避免界面卡顿）。"""

    done = pyqtSignal(object, object)   # RecognitionResult, 标注图

    def __init__(self, engine, image, draw: bool = True, parent=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.image = image
        self.draw = draw

    def run(self) -> None:
        try:
            result = self.engine.recognize(self.image, draw=self.draw)
        except Exception as exc:  # pragma: no cover
            from ..recognition.base import RecognitionResult

            result = RecognitionResult(message=f"识别出错：{exc}")
        self.done.emit(result, getattr(result, "annotated", None))


class BatchRecognizeWorker(QThread):
    """批量识别目录下的图片，用于测试与报表。"""

    progress = pyqtSignal(int, int, object)   # 当前, 总数, RecognitionResult
    finished_all = pyqtSignal(list)

    def __init__(self, engine, images: List[Any], parent=None) -> None:
        super().__init__(parent)
        self.engine = engine
        self.images = images
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def run(self) -> None:
        results = []
        total = len(self.images)
        for index, image in enumerate(self.images, 1):
            if self._stop:
                break
            result = self.engine.recognize(image, fast=False, draw=False)
            results.append(result)
            self.progress.emit(index, total, result)
        self.finished_all.emit(results)
