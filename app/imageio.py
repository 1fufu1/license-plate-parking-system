"""图片读写工具：兼容含中文/空格等非 ASCII 字符的路径。

OpenCV 在 Windows 上的 cv2.imread / cv2.imwrite 走的是 ANSI 文件接口，
遇到中文路径会直接失败（返回 None）。本模块改用 numpy.fromfile +
cv2.imdecode 的方式读写，彻底规避该问题。

（实测：项目位于 D:\\工作区\\... 这类中文目录时，
cv2.imread 必然失败，而本模块的 imread 正常。）
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional


def imread(path, flags: Optional[int] = None) -> Any:
    """读取图片，支持中文路径。失败返回 None。"""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    if flags is None:
        flags = cv2.IMREAD_COLOR
    try:
        data = np.fromfile(str(path), dtype=np.uint8)
        if data.size == 0:
            return None
        return cv2.imdecode(data, flags)
    except Exception:
        return None


def imwrite(path, image: Any, ext: Optional[str] = None) -> bool:
    """写出图片，支持中文路径。"""
    try:
        import cv2
        import numpy as np  # noqa: F401
    except ImportError:
        return False
    if image is None:
        return False
    if ext is None:
        ext = Path(str(path)).suffix or ".jpg"
    if not ext.startswith("."):
        ext = "." + ext
    try:
        ok, buffer = cv2.imencode(ext, image)
        if not ok:
            return False
        buffer.tofile(str(path))
        return True
    except Exception:
        return False


def imread_gray(path) -> Any:
    try:
        import cv2

        return imread(path, cv2.IMREAD_GRAYSCALE)
    except ImportError:
        return None
