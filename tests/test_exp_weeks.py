"""exp_service 的週 / 天推算 — 每週練等時數 → 需要幾週、幾天"""

import pytest

from src.domain.exp_service import (
    days_needed, format_days, format_weeks, weeks_needed,
)


# ── weeks_needed ───────────────────────────────────────────

def test_weeks_is_hours_over_hours_per_week():
    assert weeks_needed(30, 10) == 3.0
    assert weeks_needed(5, 10) == 0.5


def test_weeks_none_when_hours_unknown():
    """time_hours 算不出來（沒填練功效率）→ 週數也不該亂猜"""
    assert weeks_needed(None, 10) is None


@pytest.mark.parametrize("per_week", [0, 0.0, -5])
def test_weeks_none_when_no_weekly_hours(per_week):
    """每週時數留 0 / 負值 → 不推算"""
    assert weeks_needed(30, per_week) is None


def test_weeks_zero_hours_is_zero_not_none():
    """已達標（還需 0 小時）是 0 週，不是「無法估算」"""
    assert weeks_needed(0, 10) == 0.0


@pytest.mark.parametrize("bad", ["abc", object()])
def test_weeks_none_on_garbage_input(bad):
    assert weeks_needed(bad, 10) is None
    assert weeks_needed(30, bad) is None


# ── days_needed ────────────────────────────────────────────

def test_days_is_weeks_times_seven():
    assert days_needed(30, 10) == 21.0
    assert days_needed(5, 10) == 3.5


def test_days_follows_weeks_none():
    assert days_needed(None, 10) is None
    assert days_needed(30, 0) is None


# ── 格式化 ─────────────────────────────────────────────────

def test_format_weeks_one_decimal():
    assert format_weeks(3.0) == "3.0 週"
    assert format_weeks(2.44) == "2.4 週"


def test_format_days_one_decimal():
    assert format_days(21.0) == "21.0 天"
    assert format_days(3.56) == "3.6 天"


def test_format_none_is_dash():
    assert format_weeks(None) == "—"
    assert format_days(None) == "—"


def test_format_negative_clamped_to_zero():
    assert format_weeks(-1) == "0.0 週"
    assert format_days(-1) == "0.0 天"
