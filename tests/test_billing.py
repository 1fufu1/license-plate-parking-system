"""计费规则测试：不满 1 小时按 1 小时计、免费时长、会员折扣、封顶。"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.models import BillingResult  # noqa: E402
from app.services.billing import BillingRule, ceil_hours, compute_fee  # noqa: E402

RULE = BillingRule(
    rates={"small": 2.0, "large": 4.0, "new_energy": 2.0},
    free_minutes=0, daily_caps={}, member_discount=0.8,
)


def test_ceil_hours_rule():
    assert ceil_hours(0) == 0
    assert ceil_hours(1) == 1
    assert ceil_hours(59) == 1
    assert ceil_hours(60) == 1
    assert ceil_hours(61) == 2
    assert ceil_hours(120) == 2
    assert ceil_hours(121) == 3


def test_small_car_two_yuan_per_hour():
    r = compute_fee("2026-01-01 08:00:00", "2026-01-01 09:30:00", "small", rule=RULE)
    assert r.minutes == 90
    assert r.billed_hours == 2
    assert r.amount == 4.0
    assert "不满 1 小时按 1 小时计" in r.detail


def test_large_car_four_yuan_per_hour():
    r = compute_fee("2026-01-01 08:00:00", "2026-01-01 10:31:00", "large", rule=RULE)
    assert r.billed_hours == 3
    assert r.amount == 12.0


def test_less_than_one_hour_charges_one_hour():
    r = compute_fee("2026-01-01 08:00:00", "2026-01-01 08:05:00", "small", rule=RULE)
    assert r.billed_hours == 1
    assert r.amount == 2.0


def test_free_minutes():
    rule = BillingRule(rates={"small": 2.0}, free_minutes=30, daily_caps={}, member_discount=0.8)
    r = compute_fee("2026-01-01 08:00:00", "2026-01-01 08:20:00", "small", rule=rule)
    assert r.amount == 0.0
    r2 = compute_fee("2026-01-01 08:00:00", "2026-01-01 08:45:00", "small", rule=rule)
    assert r2.amount == 2.0


def test_member_discount():
    r = compute_fee("2026-01-01 08:00:00", "2026-01-01 12:00:00", "small",
                    rule=RULE, is_member=True)
    assert r.original_amount == 8.0
    assert round(r.amount, 2) == 6.4
    assert r.discount == 0.8


def test_daily_cap():
    rule = BillingRule(rates={"small": 2.0}, free_minutes=0,
                       daily_caps={"small": 10.0}, member_discount=0.8)
    r = compute_fee("2026-01-01 08:00:00", "2026-01-02 09:00:00", "small", rule=rule)
    assert r.amount == 20.0  # 2 天 × 封顶 10 元


def test_zero_or_negative_duration():
    r = compute_fee("2026-01-01 08:00:00", "2026-01-01 08:00:00", "small", rule=RULE)
    assert r.amount == 0.0 and r.billed_hours == 0


def test_billing_result_duration_text():
    r = BillingResult(minutes=135)
    assert r.duration_text == "2小时15分钟"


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
