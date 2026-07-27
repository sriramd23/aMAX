"""Attribution — assign transactions to a capped benefit optimally, not greedily.

Per-transaction statement credits are *indivisible units*: a $50 Saks charge
either counts toward the $50 remaining cap or it does not — you cannot credit
a fraction of it beyond the cap. So "which transactions fill this cap" is a
0/1 knapsack, and naive greedy (largest-first) strands value:

    cap = $400,  eligible = [$250, $240, $160]
    greedy largest-first : 250, then 240->490>cap skip, 160->410>cap skip = $250
    optimal               : 240 + 160                                   = $400
    greedy strands $150.

`best_fill` returns the optimal creditable amount (<= cap); `greedy_fill` is the
baseline we benchmark against so the portfolio can report dollars greedy would
strand. We also expose `assign_multi` (scipy.linear_sum_assignment) for the
other contention form — one transaction eligible for several benefits.
"""
from __future__ import annotations

from itertools import combinations

import numpy as np
from scipy.optimize import linear_sum_assignment

# above this count we fall back to greedy (subset enumeration gets expensive);
# real member x benefit x period cells almost always have far fewer than this.
EXACT_MAX_N = 16


def _cents(x: float) -> int:
    return int(round(x * 100))


def best_fill(amounts, cap: float) -> float:
    """Max total of a subset of `amounts` not exceeding `cap` (0/1 knapsack)."""
    amts = [a for a in amounts if a > 0]
    if not amts or cap <= 0:
        return 0.0
    total = sum(amts)
    if total <= cap + 1e-9:
        return round(total, 2)                      # no contention
    cap_c = _cents(cap)
    ac = [_cents(a) for a in amts]
    n = len(ac)
    if n <= EXACT_MAX_N:
        best = 0
        # subset enumeration; prune subsets that already exceed cap
        for r in range(1, n + 1):
            for combo in combinations(ac, r):
                s = sum(combo)
                if s <= cap_c and s > best:
                    best = s
        return round(best / 100.0, 2)
    return greedy_fill(amounts, cap)                # large n -> greedy


def greedy_fill(amounts, cap: float) -> float:
    """Baseline: take transactions largest-first while they fit."""
    used = 0.0
    for a in sorted((x for x in amounts if x > 0), reverse=True):
        if used + a <= cap + 1e-9:
            used += a
    return round(used, 2)


def stranded_by_greedy(amounts, cap: float) -> float:
    """Dollars the optimal fill captures that greedy leaves on the table."""
    return round(best_fill(amounts, cap) - greedy_fill(amounts, cap), 2)


def assign_multi(value_matrix: np.ndarray) -> list[tuple[int, int]]:
    """One transaction -> one benefit assignment maximizing total value.

    `value_matrix[i, j]` = value of crediting transaction i to benefit j
    (use 0 / -inf for ineligible). Returns list of (txn_idx, benefit_idx).
    Solved as min-cost assignment on the negated matrix.
    """
    if value_matrix.size == 0:
        return []
    cost = -np.asarray(value_matrix, dtype=float)
    rows, cols = linear_sum_assignment(cost)
    return [(int(r), int(c)) for r, c in zip(rows, cols)
            if value_matrix[r, c] > 0]


def worked_example() -> dict:
    """The deck's depth slide: greedy strands value the optimizer recovers."""
    cap, eligible = 400.0, [250.0, 240.0, 160.0]
    return {
        "cap": cap, "eligible": eligible,
        "greedy": greedy_fill(eligible, cap),
        "optimal": best_fill(eligible, cap),
        "stranded_by_greedy": stranded_by_greedy(eligible, cap),
    }


if __name__ == "__main__":
    ex = worked_example()
    print("Attribution worked example (indivisible per-transaction credits):")
    print(f"  cap = ${ex['cap']:.0f}, eligible = {ex['eligible']}")
    print(f"  greedy largest-first : ${ex['greedy']:.0f}")
    print(f"  optimal knapsack     : ${ex['optimal']:.0f}")
    print(f"  greedy strands       : ${ex['stranded_by_greedy']:.0f}")
    m = np.array([[50, 0, 0], [0, 40, 0], [0, 0, 25]])
    print("assign_multi diag ->", assign_multi(m))
