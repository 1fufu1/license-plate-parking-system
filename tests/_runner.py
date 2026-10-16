"""极简测试运行器：不依赖 pytest 也能跑全部用例。

用法：
    python tests/run_all.py
也兼容 pytest：直接 pytest tests/ 即可。
"""
from __future__ import annotations

import importlib
import traceback
from typing import Callable, List, Tuple


def collect(module) -> List[Tuple[str, Callable[[], None]]]:
    items = []
    for name in dir(module):
        if name.startswith("test_") and callable(getattr(module, name)):
            items.append((name, getattr(module, name)))
    return sorted(items)


def run_modules(names: List[str]) -> int:
    passed = failed = 0
    failures = []
    for name in names:
        module = importlib.import_module(name)
        print(f"\n=== {name} ===")
        for func_name, func in collect(module):
            try:
                func()
            except Exception as exc:
                failed += 1
                failures.append((name, func_name, traceback.format_exc()))
                print(f"  [FAIL] {func_name}: {exc}")
            else:
                passed += 1
                print(f"  [PASS] {func_name}")
    print("\n" + "=" * 60)
    print(f"通过 {passed} 项，失败 {failed} 项")
    for module_name, func_name, tb in failures:
        print("-" * 60)
        print(f"{module_name}.{func_name}")
        print(tb)
    return 1 if failed else 0
