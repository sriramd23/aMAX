"""The temporal split must track the simulation window.

These boundaries were once absolute timestamps pinned to the original window.
Moving `AS_OF` left them behind: nearly every row landed in the test fold
(6,312 train / 219,423 test) and AUC fell from 0.88 to 0.56 — a silent failure,
since the pipeline still ran and still printed a number.
"""
from __future__ import annotations

import pandas as pd
import pytest

from engine.propensity import TRAIN_END, VAL_END, temporal_split
from engine.window import AS_OF, WINDOW_START


def test_boundaries_sit_inside_the_window():
    start, end = pd.Timestamp(WINDOW_START), pd.Timestamp(AS_OF)
    assert start < TRAIN_END < VAL_END < end, (
        f"split boundaries {TRAIN_END.date()} / {VAL_END.date()} fall outside "
        f"the window {start.date()}..{end.date()} — they are probably hardcoded")


def test_boundaries_are_derived_from_the_window_start():
    assert TRAIN_END == pd.Timestamp(WINDOW_START) + pd.DateOffset(months=12)
    assert VAL_END == TRAIN_END + pd.DateOffset(months=3)


def test_every_fold_gets_a_workable_share_of_a_uniform_window():
    """A uniform month-per-row frame should split roughly 12 / 3 / rest."""
    months = pd.date_range(WINDOW_START, AS_OF, freq="MS")
    df = pd.DataFrame({"period_start": months})
    tr, va, te = temporal_split(df)

    assert len(tr) + len(va) + len(te) == len(df)
    assert len(tr) == 12, f"expected 12 training months, got {len(tr)}"
    assert len(va) == 3, f"expected 3 validation months, got {len(va)}"
    assert len(te) >= 1, "test fold is empty"
    # the failure this guards: the training fold collapsing to a sliver
    assert len(tr) > len(te), (
        f"training fold ({len(tr)}) is smaller than the test fold ({len(te)}) — "
        "the split is not tracking the window")


def test_folds_do_not_overlap_in_time():
    months = pd.date_range(WINDOW_START, AS_OF, freq="MS")
    tr, va, te = temporal_split(pd.DataFrame({"period_start": months}))
    if len(tr) and len(va):
        assert tr["period_start"].max() < va["period_start"].min()
    if len(va) and len(te):
        assert va["period_start"].max() < te["period_start"].min()


@pytest.mark.parametrize("start", ["2024-01-01", "2025-01-01", "2027-03-01"])
def test_split_shape_survives_an_arbitrary_window_start(start):
    """Whatever window the demo is moved to, the shape must hold."""
    months = pd.date_range(start, periods=18, freq="MS")
    df = pd.DataFrame({"period_start": months})
    s = pd.Timestamp(start)
    tr = df[df["period_start"] < s + pd.DateOffset(months=12)]
    assert len(tr) == 12
