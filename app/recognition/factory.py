"""识别引擎工厂：按名称创建引擎，auto 模式自动挑选可用后端。"""
from __future__ import annotations

import threading
from typing import Dict, List, Optional, Tuple, Type

from .base import BasePlateEngine
from .simulated_engine import SimulatedPlateEngine

ENGINE_ORDER = ("hyperlpr", "opencv", "simulated")
_lock = threading.RLock()
_cache: Dict[str, BasePlateEngine] = {}


def _classes() -> Dict[str, Type[BasePlateEngine]]:
    """延迟导入，避免缺少 cv2 时影响整个程序启动。"""
    mapping: Dict[str, Type[BasePlateEngine]] = {"simulated": SimulatedPlateEngine}
    try:
        from .hyperlpr_engine import HyperLPR3Engine

        mapping["hyperlpr"] = HyperLPR3Engine
    except Exception:  # pragma: no cover
        pass
    try:
        from .opencv_engine import OpenCVPlateEngine

        mapping["opencv"] = OpenCVPlateEngine
    except Exception:  # pragma: no cover
        pass
    return mapping


def available_engines() -> List[Tuple[str, str, bool, str]]:
    """返回 [(key, 显示名, 是否可用, 说明), ...]。"""
    out: List[Tuple[str, str, bool, str]] = []
    classes = _classes()
    for key in ENGINE_ORDER:
        cls = classes.get(key)
        if cls is None:
            out.append((key, key, False, "模块缺失"))
            continue
        try:
            engine = cls()
            out.append((key, engine.display_name, engine.is_available(), engine.description))
        except Exception as exc:  # pragma: no cover
            out.append((key, key, False, f"初始化失败：{exc}"))
    return out


def resolve_engine_key(name: str = "auto") -> str:
    """把 auto 解析成实际可用的引擎 key。"""
    name = (name or "auto").strip().lower()
    classes = _classes()
    if name != "auto":
        if name in classes:
            return name
        return "simulated"
    for key in ENGINE_ORDER:
        cls = classes.get(key)
        if cls is None:
            continue
        try:
            if cls().is_available():
                return key
        except Exception:
            continue
    return "simulated"


def get_engine(name: str = "auto", confidence_threshold: float = 0.60,
               use_cache: bool = True) -> BasePlateEngine:
    """创建（或复用）识别引擎实例。"""
    key = resolve_engine_key(name)
    cache_key = f"{key}:{confidence_threshold:.2f}"
    with _lock:
        if use_cache and cache_key in _cache:
            return _cache[cache_key]
        cls = _classes().get(key)
        if cls is None:
            cls = SimulatedPlateEngine
        engine = cls(confidence_threshold=confidence_threshold)
        if key in ("hyperlpr", "opencv"):
            # 车牌占满画面时容易漏检，外包一层「外扩重试」
            from .robust import PaddingFallbackEngine

            engine = PaddingFallbackEngine(engine)
        if use_cache:
            _cache[cache_key] = engine
        return engine


def engine_status_text() -> str:
    """用于界面状态栏的一行摘要。"""
    parts = []
    for key, display, ok, note in available_engines():
        parts.append(f"{display}{'✔' if ok else '✘'}")
    return " | ".join(parts)
