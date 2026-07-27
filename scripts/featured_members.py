"""Pick the demo's featured members — derived from the data, not hand-chosen.

    python -m scripts.featured_members

The member picker in the dashboard needs a handful of accounts that actually
exemplify different failure modes, otherwise a random member id lands on a
forgettable case. This scores every member against five archetypes and writes
the winners to `artifacts/featured_members.json`.

Selection is deterministic and reproducible from the built state, so the deck
can say "these are the top-scoring examples of each pattern" rather than "these
are the ones we liked". Re-run it after `run.py build`.

The five patterns, and why each earns a slot in the demo:
  awareness  the habit was there, the benefit was not known  -> nudges work
  access     enrolment never completed                       -> a product fix
  mismatch   no eligible behaviour at all                    -> DON'T nudge; route
                                                                to the product team
  optimizer  already capturing most of the entitlement       -> the honest control
  dormant    barely engaging with the card at all            -> the hard case
"""
from __future__ import annotations

import json

import pandas as pd

from engine.paths import ARTIFACTS, MEMBER_BENEFIT_STATE
from engine.window import AS_OF

OUT = ARTIFACTS / "featured_members.json"
CURRENT_YEAR = AS_OF.year

# a featured member must be worth looking at — these keep the picker off
# accounts whose story is real but whose numbers are too small to read on screen
MIN_FACE = 200.0
MIN_ENTITLED = 300.0


def _member_frame() -> pd.DataFrame:
    st = pd.read_parquet(MEMBER_BENEFIT_STATE)
    st = st[st["family"].isin(["credit", "lounge"])].copy()
    st["period_start"] = pd.to_datetime(st["period_start"])
    st = st[st["period_start"].dt.year == CURRENT_YEAR]

    gap_face = (st.pivot_table(index="member_id", columns="gap", values="face",
                               aggfunc="sum", fill_value=0.0))
    for c in ("awareness", "access", "mismatch"):
        if c not in gap_face.columns:
            gap_face[c] = 0.0

    agg = st.groupby("member_id").agg(
        tier=("tier", "first"),
        entitled=("cap_eff", "sum"), captured=("captured", "sum"),
        face=("face", "sum"), reachable=("reachable", "sum"),
        realizable=("realizable", "sum"),
        offcard=("offcard_eligible", "sum"),
        n_benefits=("benefit_id", "nunique"))

    df = agg.join(gap_face[["awareness", "access", "mismatch"]])
    df["capture_rate"] = (df["captured"] / df["entitled"]).fillna(0.0)
    total = df[["awareness", "access", "mismatch"]].sum(axis=1).replace(0, pd.NA)
    for c in ("awareness", "access", "mismatch"):
        df[f"{c}_share"] = (df[c] / total).fillna(0.0)
    return df.reset_index()


def pick(df: pd.DataFrame) -> list[dict]:                     # noqa: C901
    """Top-scoring member for each archetype. Scores are intentionally simple —
    a share times a magnitude — so the choice is auditable from the table."""
    ok = df[(df["face"] >= MIN_FACE) & (df["entitled"] >= MIN_ENTITLED)].copy()
    if ok.empty:                                   # tiny datasets: relax the floors
        ok = df.copy()

    picks, taken = [], set()

    def take(sub, score_col, key, headline, why):
        sub = sub[~sub["member_id"].isin(taken)]
        if sub.empty:
            return
        r = sub.nlargest(1, score_col).iloc[0]
        taken.add(r["member_id"])
        picks.append({
            "member_id": r["member_id"], "case": key, "tier": r["tier"],
            "headline": headline,
            "why_this_member": why(r),
            "capture_rate": round(float(r["capture_rate"]), 3),
            "face": round(float(r["face"]), 2),
            "realizable": round(float(r["realizable"]), 2),
            "gap_share": {c: round(float(r[f"{c}_share"]), 3)
                          for c in ("awareness", "access", "mismatch")},
        })

    ok["s_awareness"] = ok["awareness_share"] * ok["realizable"]
    take(ok, "s_awareness", "awareness",
         "The habit was there; the benefit was not known",
         lambda r: (f"{r['awareness_share']:.0%} of this member's unclaimed value is "
                    f"awareness gap, with ${r['realizable']:,.0f} realizable — the "
                    "case a nudge is actually built for."))

    ok["s_access"] = ok["access_share"] * ok["access"]
    take(ok, "s_access", "access",
         "Eligible, interested, never enrolled",
         lambda r: (f"${r['access']:,.0f} sits behind an enrolment step that was never "
                    "completed. No amount of reminding about the credit fixes a "
                    "broken enrolment flow."))

    ok["s_mismatch"] = ok["mismatch_share"] * ok["mismatch"]
    take(ok, "s_mismatch", "mismatch",
         "Wrong product, not a wrong member",
         lambda r: (f"{r['mismatch_share']:.0%} of the shortfall has no route through "
                    "this member's own behaviour. We suppress these from the nudge "
                    "feed and route them to the product team instead."))

    opt = ok[ok["capture_rate"] >= 0.60]
    if opt.empty:
        opt = ok.nlargest(50, "capture_rate")
    opt = opt.assign(s_opt=opt["capture_rate"] * opt["entitled"])
    take(opt, "s_opt", "optimizer",
         "Already capturing most of it",
         lambda r: (f"{r['capture_rate']:.0%} capture rate. The honest control case — "
                    "the engine should have little to say, and says little."))

    dor = ok[ok["capture_rate"] <= 0.15]
    if dor.empty:
        dor = ok.nsmallest(50, "capture_rate")
    dor = dor.assign(s_dor=dor["face"])
    take(dor, "s_dor", "dormant",
         "Paying the fee, using almost none of it",
         lambda r: (f"{r['capture_rate']:.0%} capture rate against ${r['entitled']:,.0f} "
                    "entitled. The largest single opportunity and the hardest to move."))

    # The five patterns above all score highest on Platinum, because Platinum has
    # the most benefits and so the most to leave unclaimed. A picker showing five
    # Platinum accounts cannot demonstrate that the engine handles the other two
    # products at all, so top up with the best remaining example from each missing
    # tier. No member holds more than one tier in this data — switching member is
    # the only way to switch product.
    # Deliberately searched over `df`, not `ok`: the size floors that keep the
    # five patterns readable would exclude Gold and Everyday entirely, since a
    # Gold account's whole entitlement is smaller than the Platinum face floor.
    # Screening out the small tiers for being small defeats the purpose.
    have = {p["tier"] for p in picks}
    for t in ("gold", "everyday"):
        if t in have:
            continue
        sub = df[(df["tier"] == t) & (~df["member_id"].isin(taken))]
        if sub.empty:
            print(f"  note: no {t} member in the data — tier omitted")
            continue
        sub = sub.assign(s_tier=sub["awareness_share"] * sub["realizable"])
        take(sub, "s_tier", t,
             f"The same engine on a {t} account",
             lambda r, t=t: (f"A {t} account carries fewer benefits and a smaller fee, "
                             f"so the numbers are smaller — {r['capture_rate']:.0%} "
                             "capture. The maths does not change."))

    return picks


def main():
    df = _member_frame()
    picks = pick(df)
    OUT.write_text(json.dumps({"as_of": AS_OF.isoformat(), "featured": picks},
                              indent=2), encoding="utf-8")
    print(f"wrote {OUT}  ({len(picks)} featured members)\n")
    for p in picks:
        g = p["gap_share"]
        print(f"  {p['case']:10s} {p['member_id']}  {p['tier']:9s} "
              f"capture {p['capture_rate']:5.1%}  face ${p['face']:>9,.2f}  "
              f"realizable ${p['realizable']:>8,.2f}   "
              f"aware {g['awareness']:.0%} / access {g['access']:.0%} / "
              f"mismatch {g['mismatch']:.0%}")


if __name__ == "__main__":
    main()
