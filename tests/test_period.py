"""Unit tests for the reset-period engine — the silent-corruption risk.

Covers: monthly, calendar-year, medallion-year (Feb-Jan wrap), calendar- and
enroll-anchored semiannual, rolling 4-year windows, leap years, half-open
boundary semantics, and mid-period enrollment proration.
"""
from datetime import date

import pytest

from engine.period import period_bounds, period_key, proration_factor

MONTHLY = {"kind": "monthly", "anchor": "calendar"}
CAL_YEAR = {"kind": "calendar_year", "anchor": "calendar"}
MEDALLION = {"kind": "medallion_year", "anchor": "calendar"}
SEMI_CAL = {"kind": "semiannual", "anchor": "calendar"}
SEMI_ENROLL = {"kind": "semiannual", "anchor": "enroll_date"}
ROLLING4 = {"kind": "rolling_years", "anchor": "calendar", "n_years": 4}


# ------------------------------------------------------------------ monthly --
def test_monthly_bounds():
    assert period_bounds(MONTHLY, date(2024, 3, 15)) == (date(2024, 3, 1), date(2024, 4, 1))


def test_monthly_december_wraps_year():
    assert period_bounds(MONTHLY, date(2024, 12, 31)) == (date(2024, 12, 1), date(2025, 1, 1))


def test_monthly_key():
    assert period_key(MONTHLY, date(2024, 3, 15)) == "2024-03"


# -------------------------------------------------------------- calendar yr --
def test_calendar_year_bounds():
    assert period_bounds(CAL_YEAR, date(2024, 7, 1)) == (date(2024, 1, 1), date(2025, 1, 1))


def test_calendar_year_jan1_belongs_to_that_year():
    start, _ = period_bounds(CAL_YEAR, date(2024, 1, 1))
    assert start == date(2024, 1, 1)


# ------------------------------------------------------------- medallion yr --
def test_medallion_after_feb():
    assert period_bounds(MEDALLION, date(2024, 6, 1)) == (date(2024, 2, 1), date(2025, 2, 1))


def test_medallion_january_belongs_to_previous_year_window():
    # Jan 2024 is still in the Feb2023-Jan2024 Medallion year.
    assert period_bounds(MEDALLION, date(2024, 1, 20)) == (date(2023, 2, 1), date(2024, 2, 1))


def test_medallion_feb1_is_new_window():
    assert period_bounds(MEDALLION, date(2024, 2, 1)) == (date(2024, 2, 1), date(2025, 2, 1))


def test_medallion_key_format():
    assert period_key(MEDALLION, date(2024, 6, 1)) == "MED2024"


# ----------------------------------------------------------- semiannual cal --
def test_semiannual_calendar_first_half():
    assert period_bounds(SEMI_CAL, date(2024, 3, 1)) == (date(2024, 1, 1), date(2024, 7, 1))


def test_semiannual_calendar_second_half():
    assert period_bounds(SEMI_CAL, date(2024, 9, 1)) == (date(2024, 7, 1), date(2025, 1, 1))


def test_semiannual_july1_is_second_half():
    start, _ = period_bounds(SEMI_CAL, date(2024, 7, 1))
    assert start == date(2024, 7, 1)


# -------------------------------------------------------- semiannual enroll --
def test_semiannual_enroll_anchored_windows_step_from_enroll():
    enroll = date(2023, 3, 1)
    # 2024-05-10 is in the window starting 2024-03-01 (steps: Mar23, Sep23, Mar24)
    assert period_bounds(SEMI_ENROLL, date(2024, 5, 10), enroll) == (
        date(2024, 3, 1), date(2024, 9, 1))


def test_semiannual_enroll_on_enroll_date():
    enroll = date(2023, 3, 1)
    assert period_bounds(SEMI_ENROLL, date(2023, 3, 1), enroll) == (
        date(2023, 3, 1), date(2023, 9, 1))


def test_semiannual_enroll_requires_enroll_date():
    with pytest.raises(ValueError):
        period_bounds(SEMI_ENROLL, date(2024, 5, 10), None)


# --------------------------------------------------------------- rolling 4y --
def test_rolling_4y_contains_date():
    start, end = period_bounds(ROLLING4, date(2024, 3, 15))
    assert start <= date(2024, 3, 15) < end
    assert end.year - start.year == 4


def test_rolling_4y_grid_is_stable():
    # Two dates in the same 4-year window share bounds.
    a = period_bounds(ROLLING4, date(2024, 3, 15))
    b = period_bounds(ROLLING4, date(2025, 11, 1))
    assert a == b


# ------------------------------------------------------------------ leap yr --
def test_leap_year_feb29_add_months():
    # Enrolling Feb 29 2024, +6m twice lands cleanly without crashing.
    enroll = date(2024, 2, 29)
    start, end = period_bounds(SEMI_ENROLL, date(2024, 8, 30), enroll)
    assert start == date(2024, 8, 29)  # Feb29 + 6m clamps to Aug 29
    assert end == date(2025, 2, 28)    # +6m from Aug29 -> Feb 28 (2025 non-leap)


# ------------------------------------------------------------- half-open bd --
def test_half_open_boundary_month_end_belongs_to_next():
    # April 1 is NOT in the March window.
    start, end = period_bounds(MONTHLY, date(2024, 3, 31))
    assert date(2024, 4, 1) == end
    next_start, _ = period_bounds(MONTHLY, date(2024, 4, 1))
    assert next_start == date(2024, 4, 1)


# ------------------------------------------------------------- proration ----
def test_proration_enrolled_before_period_is_full():
    assert proration_factor(CAL_YEAR, date(2023, 6, 1), date(2024, 6, 1)) == 1.0


def test_proration_mid_period_is_fractional():
    # Enroll July 1 2024 in a calendar-year benefit -> ~half remains.
    f = proration_factor(CAL_YEAR, date(2024, 7, 1), date(2024, 8, 1))
    assert 0.49 < f < 0.51


def test_proration_enroll_anchored_always_full():
    # enroll-anchored windows start at enrollment, so never prorate.
    assert proration_factor(SEMI_ENROLL, date(2024, 5, 15), date(2024, 6, 1)) == 1.0


def test_proration_enroll_after_period_end_is_zero():
    f = proration_factor(MONTHLY, date(2024, 5, 1), date(2024, 3, 15))
    assert f == 0.0
