"""Tests for the attribution optimizer — the depth piece must actually be correct."""
import numpy as np

from engine.attribution import (assign_multi, best_fill, greedy_fill,
                                stranded_by_greedy, worked_example)


def test_no_contention_returns_full_sum():
    assert best_fill([50, 30, 20], 400) == 100.0


def test_greedy_strands_value_optimal_does_not():
    # the canonical example
    assert greedy_fill([250, 240, 160], 400) == 250.0
    assert best_fill([250, 240, 160], 400) == 400.0
    assert stranded_by_greedy([250, 240, 160], 400) == 150.0


def test_optimal_never_exceeds_cap():
    for cap in (100, 250, 399, 400):
        assert best_fill([250, 240, 160, 90, 33], cap) <= cap + 1e-9


def test_optimal_ge_greedy_always():
    rng = np.random.default_rng(0)
    for _ in range(200):
        n = int(rng.integers(1, 8))
        amts = [round(float(rng.uniform(5, 300)), 2) for _ in range(n)]
        cap = float(rng.uniform(50, 400))
        assert best_fill(amts, cap) >= greedy_fill(amts, cap) - 1e-9


def test_empty_and_zero_cap():
    assert best_fill([], 400) == 0.0
    assert best_fill([10, 20], 0) == 0.0


def test_worked_example_payload():
    ex = worked_example()
    assert ex["greedy"] == 250.0 and ex["optimal"] == 400.0


def test_assign_multi_picks_diagonal():
    m = np.array([[50.0, 1.0], [1.0, 40.0]])
    assert set(assign_multi(m)) == {(0, 0), (1, 1)}


def test_assign_multi_ignores_ineligible_zeros():
    m = np.array([[0.0, 0.0], [0.0, 30.0]])
    assert assign_multi(m) == [(1, 1)]
