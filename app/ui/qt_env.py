"""Qt 运行环境引导。

Windows 上如果项目/虚拟环境安装路径包含中文（例如 D:\\工作区\\...），
PyQt5 自带的 Qt 会找不到 platform 插件并报：

    qt.qpa.plugin: Could not find the Qt platform plugin "windows" in ""

本模块在创建 QApplication **之前**显式设置 QT_QPA_PLATFORM_PLUGIN_PATH，
即可彻底规避该问题。
"""
from __future__ import annotations

import os
from pathlib import Path


def ensure_qt_plugins() -> str:
    """设置 Qt 插件搜索路径，返回 platforms 目录（失败时返回空串）。"""
    if os.environ.get("QT_QPA_PLATFORM_PLUGIN_PATH"):
        return os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"]
    try:
        import PyQt5  # noqa: F401  只为定位安装目录

        root = Path(PyQt5.__file__).resolve().parent
        plugins = root / "Qt5" / "plugins"
        platforms = plugins / "platforms"
        if platforms.is_dir():
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = str(platforms)
            os.environ.setdefault("QT_PLUGIN_PATH", str(plugins))
            return str(platforms)
    except Exception:
        pass
    return ""


__all__ = ["ensure_qt_plugins"]
