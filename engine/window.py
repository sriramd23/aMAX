"""Simulation window + active-period enumeration (shared by generator & pipeline).

Kept separate from period.py (pure calendar logic) because the window is a
property of this dataset, not of the reset rules themselves.
"""
from __future__ import annotations

from datetime import date, timedelta

from engine.period import period_bounds, period_key

WINDOW_START = date(2025, 1, 1)
WINDOW_MONTHS = 18
# "Today" for the demo. Deliberately MID-period, not on a period boundary: on a
# 1st-of-month every monthly benefit's newest period has just closed, so the
# latest state row gets paired with the NEXT period's reset date — one period's
# dollars quoted against another period's deadline. Mid-month, the newest
# period is the OPEN one and value/deadline refer to the same window.
#
# The window keeps the original shape: start on a 1 January so the previous
# calendar year is complete (calendar_year benefits need one full cycle to
# accrue against), with `as_of` partway through the current year.
AS_OF = date(2026, 7, 26)         # window is [START, AS_OF)


def _next_month(d: date) -> date:
    return (d.replace(day=1) + timedelta(days=32)).replace(day=1)


def periods_in_window(rule: dict, enroll_date, start=WINDOW_START, as_of=AS_OF):
    """Distinct active periods overlapping [start, as_of).

    Returns list of (period_key, period_start, period_end, representative_date).
    """
    seen: dict[str, tuple] = {}
    cur = start
    while cur < as_of:
        try:
            pk = period_key(rule, cur, enroll_date)
            pstart, pend = period_bounds(rule, cur, enroll_date)
        except ValueError:
            break
        if pk not in seen:
            seen[pk] = (pstart, pend, max(pstart, start))
        # jump to the next period (falls back to next month if bounds degenerate)
        cur = pend if pend > cur else _next_month(cur)
    return [(pk, *v) for pk, v in seen.items()]


def date_period_key(rule: dict, d, enroll_date) -> str:
    return period_key(rule, d, enroll_date)
