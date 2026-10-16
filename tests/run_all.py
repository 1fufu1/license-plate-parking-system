"""运行全部单元测试：python tests/run_all.py"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from _runner import run_modules  # noqa: E402

MODULES = [
    "test_plate_utils",
    "test_billing",
    "test_parking_flow",
    "test_statistics_export",
    "test_ui_smoke",
]

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(run_modules(MODULES))
