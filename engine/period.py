"""Reset-period accrual engine.

Every benefit resets its cap on a schedule. Off-by-one errors here silently
corrupt every downstream dollar, so this module is small, pure, and unit-tested
before anything depends on it.

Two public functions, both driven by a benefit's `reset_rule` (from the DSL):

    period_key(rule, on, enroll_date)     -> str    stable id for the active period
    period_bounds(rule, on, enroll_date)  -> (start, end)   half-open [start, end)

Plus a proration helper for mid-period enrollment so a member who joins halfway
through a semiannual window does not silently receive the full cap.

Dates are Python `date` objects. All windows are half-open [start, end): a
transaction on `end` belongs to the *next* period.
"""
from __future__ import annotations

from datetime import date
from typing import Tuple


# --------------------------------------------------------------------------- #
# small calendar helpers (no external deps, leap-year safe)
# --------------------------------------------------------------------------- #
def _add_months(d: date, months: int) -> date:
    """Add months, clamping the day to the target month's length."""
    m0 = d.month - 1 + months
    year = d.year + m0 // 12
    month = m0 % 12 + 1
    # clamp day
    if month == 2:
        last = 29 if (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)) else 28
    elif month in (4, 6, 9, 11):
        last = 30
    else:
        last = 31
    return date(year, month, min(d.day, last))


def _days_between(a: date, b: date) -> int:
    return (b - a).days


# --------------------------------------------------------------------------- #
# period bounds per reset kind
# --------------------------------------------------------------------------- #
def period_bounds(rule: dict, on: date, enroll_date: date | None = None) -> Tuple[date, date]:
    """Return the half-open [start, end) window containing `on` for this rule."""
    kind = rule["kind"]
    anchor = rule.get("anchor", "calendar")

    if kind == "monthly":
        start = date(on.year, on.month, 1)
        return start, _add_months(start, 1)

    if kind == "calendar_year":
        return date(on.year, 1, 1), date(on.year + 1, 1, 1)

    if kind == "medallion_year":
        # Medallion year runs Feb 1 -> Jan 31 (next year).
        if on.month >= 2:
            return date(on.year, 2, 1), date(on.year + 1, 2, 1)
        return date(on.year - 1, 2, 1), date(on.year, 2, 1)

    if kind == "semiannual":
        if anchor == "enroll_date":
            if enroll_date is None:
                raise ValueError("semiannual anchor=enroll_date requires enroll_date")
            return _anchored_semiannual(enroll_date, on)
        # calendar-anchored: Jan-Jun / Jul-Dec
        if on.month <= 6:
            return date(on.year, 1, 1), date(on.year, 7, 1)
        return date(on.year, 7, 1), date(on.year + 1, 1, 1)

    if kind == "rolling_years":
        n = int(rule["n_years"])
        if anchor == "enroll_date":
            if enroll_date is None:
                raise ValueError("rolling_years anchor=enroll_date requires enroll_date")
            base = enroll_date
        else:
            base = date(on.year - (on.year % n), 1, 1)  # fixed n-year grid off year 0
        # advance in n-year steps until we contain `on`
        start = base
        while _add_years(start, n) <= on:
            start = _add_years(start, n)
        while start > on:
            start = _add_years(start, -n)
        return start, _add_years(start, n)

    raise ValueError(f"unknown reset kind {kind!r}")


def _add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:
        # Feb 29 -> Feb 28 on non-leap target
        return d.replace(year=d.year + years, day=28)


def _anchored_semiannual(enroll: date, on: date) -> Tuple[date, date]:
    """Six-month windows stepping forward from the enrollment date."""
    start = enroll
    # step forward in 6-month increments until the window contains `on`
    while _add_months(start, 6) <= on:
        start = _add_months(start, 6)
    while start > on:
        start = _add_months(start, -6)
    return start, _add_months(start, 6)


def period_key(rule: dict, on: date, enroll_date: date | None = None) -> str:
    """Stable, human-readable identifier for the active period."""
    start, _ = period_bounds(rule, on, enroll_date)
    kind = rule["kind"]
    if kind == "monthly":
        return f"{start:%Y-%m}"
    if kind == "calendar_year":
        return f"{start.year}"
    if kind == "medallion_year":
        return f"MED{start.year}"          # e.g. MED2024 = Feb2024-Jan2025
    if kind == "semiannual":
        return f"{start:%Y-%m}+6m"
    if kind == "rolling_years":
        n = rule["n_years"]
        return f"{start:%Y-%m-%d}+{n}y"
    return f"{start:%Y-%m-%d}"


# --------------------------------------------------------------------------- #
# proration for mid-period enrollment
# --------------------------------------------------------------------------- #
def proration_factor(rule: dict, enroll_date: date, on: date) -> float:
    """Fraction of a period's cap available given mid-period enrollment.

    If the member was enrolled before the period started -> full cap (1.0).
    If they enroll partway through the *current* period, they get the fraction
    of the window that remains from their enrollment date. Calendar-anchored
    benefits prorate; enroll-anchored benefits never need proration (their
    window starts at enrollment) so return 1.0.
    """
    if rule.get("anchor") == "enroll_date":
        return 1.0
    start, end = period_bounds(rule, on, enroll_date)
    if enroll_date <= start:
        return 1.0
    if enroll_date >= end:
        return 0.0
    total = _days_between(start, end)
    remaining = _days_between(enroll_date, end)
    return round(remaining / total, 4)


if __name__ == "__main__":
    from datetime import date as _d
    demo = [
        ({"kind": "monthly", "anchor": "calendar"}, _d(2024, 3, 15), None),
        ({"kind": "calendar_year", "anchor": "calendar"}, _d(2024, 3, 15), None),
        ({"kind": "medallion_year", "anchor": "calendar"}, _d(2024, 1, 20), None),
        ({"kind": "semiannual", "anchor": "enroll_date"}, _d(2024, 5, 10), _d(2023, 3, 1)),
        ({"kind": "rolling_years", "anchor": "calendar", "n_years": 4}, _d(2024, 3, 15), None),
    ]
    for rule, on, enr in demo:
        print(f"{rule['kind']:15s} on={on}  key={period_key(rule, on, enr):16s} "
              f"bounds={period_bounds(rule, on, enr)}")
