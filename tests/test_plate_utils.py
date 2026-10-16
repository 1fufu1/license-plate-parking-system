"""车牌工具测试。"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.recognition import plate_utils as pu  # noqa: E402


def test_normalize_plate():
    assert pu.normalize_plate(" 京a·12345 ") == "京A12345"
    assert pu.normalize_plate("京Ａ１２３４５") == "京A12345"
    assert pu.normalize_plate(None) == ""
    assert pu.normalize_plate("###") == ""


def test_valid_plate():
    assert pu.is_valid_plate("京A12345")
    assert pu.is_valid_plate("粤B88888")
    assert pu.is_valid_plate("沪C1234挂")
    assert not pu.is_valid_plate("京I12345")      # 不使用字母 I
    assert not pu.is_valid_plate("A12345")
    assert not pu.is_valid_plate("京A1234")       # 长度不足


def test_new_energy_plate():
    assert pu.is_new_energy("京AD12345")
    assert pu.is_new_energy("粤BD00001")
    assert not pu.is_new_energy("京A12345")
    assert pu.plate_type_label("京AD12345") == "新能源号牌"


def test_fix_common_errors():
    assert pu.fix_common_errors("京A12O45") == "京A12045"
    # 已合法的不做修改
    assert pu.fix_common_errors("京A12345") == "京A12345"


def test_similarity_and_mask():
    assert pu.plate_similarity("京A12345", "京A12345") == 1.0
    assert 0.0 <= pu.plate_similarity("京A12345", "京A12346") < 1.0
    assert pu.mask_plate("京A12345") == "京A1**45"


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from _runner import collect

    failed = 0
    for name, fn in collect(sys.modules[__name__]):
        try:
            fn()
            print(f"[PASS] {name}")
        except Exception as exc:
            failed += 1
            print(f"[FAIL] {name}: {exc}")
    raise SystemExit(1 if failed else 0)
