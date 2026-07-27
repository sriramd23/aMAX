"""Nudge decisioner - rank candidate nudges by expected value under a fatigue
budget, with a hard guardrail against value-destroying prompts.

For each member's CURRENT open period, every benefit with reachable value is a
candidate nudge scored by:

    score = realizable x urgency(days_to_reset) x novelty(never_nudged)

Selection is a 0/1 knapsack with unit weights and a monthly attention budget
-> top-K by score. Fatigue is a CONSTRAINT, not a penalty term.

Guardrails (in code, and on a slide):
  * never recommend incremental spend that exceeds the benefit value;
  * suppress `mismatch` members (no eligible behaviour) - they route to the
    issuer product view, not the member nudge feed;
  * latent-coverage (protection) nudges are awareness-only, never dollar-loss.

Each nudge carries a trigger from the taxonomy:
  reset_approaching | eligible_spend_wrong_card | latent_coverage_awareness
"""
from __future__ import annotations

import pandas as pd

from engine.catalog import load_catalog
from engine.period import period_bounds
from engine.window import AS_OF

FATIGUE_BUDGET = 3          # max nudges surfaced per member per cycle
URGENCY_KNEE = 30           # days: within this, urgency ramps up sharply
MIN_REALIZABLE = 1.0        # ignore sub-$1 opportunities


def _days_to_reset(row, benefit, enroll_date) -> int:
    """Days until THIS ROW'S period closes.

    Deliberately derived from the row's own `period_end`, never from
    `period_bounds(rule, AS_OF)`: those differ whenever the row belongs to a
    period other than the one containing AS_OF, which would pair one period's
    dollar value with a different period's deadline.
    """
    end = getattr(row, "period_end", None)
    if end is None:
        ed = enroll_date.date() if hasattr(enroll_date, "date") else enroll_date
        try:
            _, end = period_bounds(benefit.reset_rule, AS_OF, ed)
        except ValueError:
            return 60
    end = end.date() if hasattr(end, "date") else end
    return max(0, (end - AS_OF).days)


def _is_open(row) -> bool:
    """True if the row's period is still open at AS_OF (i.e. still actionable)."""
    end = getattr(row, "period_end", None)
    if end is None:
        return True
    end = end.date() if hasattr(end, "date") else end
    return end > AS_OF


def _urgency(days: int) -> float:
    # 1.0 when the reset is imminent, decaying toward ~0.4 when far away
    return round(0.4 + 0.6 * max(0.0, (URGENCY_KNEE - min(days, URGENCY_KNEE))
                                 / URGENCY_KNEE) + (0.0 if days > 0 else 0.2), 3)


def current_rows(state: pd.DataFrame) -> pd.DataFrame:
    """Latest open period per member x benefit (what we'd nudge on today)."""
    s = state.copy()
    s["period_start"] = pd.to_datetime(s["period_start"])
    idx = s.groupby(["member_id", "benefit_id"])["period_start"].idxmax()
    return s.loc[idx]


def build_nudges(state, members, catalog=None) -> pd.DataFrame:
    cat = catalog or load_catalog()
    enroll_date = members.set_index("member_id")["enroll_date"]
    cur = current_rows(state)

    label = {b.id: b.label for b in cat.benefits}
    ben = {b.id: b for b in cat.benefits}
    rows = []
    for r in cur.itertuples(index=False):
        b = ben[r.benefit_id]
        # ---- protection: awareness-only nudge (never a dollar-loss claim)
        if r.family == "protection":
            if r.latent_coverage > 0:
                rows.append(dict(
                    member_id=r.member_id, benefit_id=r.benefit_id,
                    trigger="latent_coverage_awareness",
                    realizable=0.0, score=0.15,  # low, informational
                    days_to_reset=_days_to_reset(r, b, enroll_date[r.member_id]),
                    reason=(f"You have ${r.latent_coverage:,.0f} of active "
                            f"{label[r.benefit_id].lower()} - no claims filed."),
                    kind="awareness"))
            continue

        # ---- guardrail: mismatch / no reachable value -> not a member nudge
        if r.gap == "mismatch" or r.reachable < MIN_REALIZABLE:
            continue
        # ---- guardrail: never nudge on a period that has already closed.
        # That value is realized breakage, not a recoverable opportunity.
        if not _is_open(r):
            continue
        # ---- guardrail: never suggest incremental spend > benefit value.
        # (Statement credits are 1:1 spend->credit; a min-spend threshold above
        #  the cap would be value-destroying - dropped here.)
        min_spend = b.predicate.get("min_spend_threshold", 0)
        if min_spend and min_spend > (r.cap_eff or 0):
            continue

        days = _days_to_reset(r, b, enroll_date[r.member_id])
        urgency = _urgency(days)
        realizable = float(r.realizable)
        if realizable < MIN_REALIZABLE:
            continue
        novelty = 1.0        # no nudge history yet; all candidates are novel
        score = round(realizable * urgency * novelty, 3)

        # trigger: "wrong card" is an EVIDENCE claim — we are telling the member
        # we saw eligible spend go somewhere else. It may therefore only fire on
        # observed OFF-card eligible spend, never on combined eligible spend
        # (which includes on-card spend already routed correctly).
        offcard = float(getattr(r, "offcard_eligible", 0.0) or 0.0)
        wrong_card = (r.gap == "awareness" and offcard > 0)
        trigger = "eligible_spend_wrong_card" if wrong_card else "reset_approaching"
        if trigger == "eligible_spend_wrong_card":
            reason = (f"You spent ${offcard:,.0f} on purchases eligible for your "
                      f"{label[r.benefit_id]} using another card - routing that "
                      f"here would capture about ${realizable:,.0f}; "
                      f"resets in {days} days.")
        else:
            reason = (f"${realizable:,.0f} {label[r.benefit_id]} still available - "
                      f"resets in {days} days.")
        rows.append(dict(
            member_id=r.member_id, benefit_id=r.benefit_id, trigger=trigger,
            realizable=round(realizable, 2), score=score, days_to_reset=days,
            reason=reason, kind="dollar"))

    nudges = pd.DataFrame(rows)
    if nudges.empty:
        return nudges

    # ---- fatigue budget: keep top-K by score per member (unit-weight knapsack)
    nudges = nudges.sort_values(["member_id", "score"], ascending=[True, False])
    nudges["rank"] = nudges.groupby("member_id").cumcount() + 1
    nudges = nudges[nudges["rank"] <= FATIGUE_BUDGET].reset_index(drop=True)
    return nudges


if __name__ == "__main__":
    from engine.paths import MEMBER_BENEFIT_STATE, MEMBERS
    state = pd.read_parquet(MEMBER_BENEFIT_STATE)
    members = pd.read_parquet(MEMBERS)
    nudges = build_nudges(state, members)
    print(f"nudges={len(nudges):,}  members_nudged={nudges['member_id'].nunique():,}")
    print(nudges["trigger"].value_counts())
    print()
    print(nudges.head(6)[["member_id", "benefit_id", "trigger", "realizable",
                          "score", "reason"]].to_string(index=False))
