"""End-to-end trace for ONE member — the video's 40-second walkthrough.

Auto-selects a compelling Platinum member (multiple dollar nudges, real
reachable value) and prints their story: transactions -> mapping -> three-tier
leakage -> the nudge that fires -> what they've captured. Concrete beats
comprehensive in a demo.

Run:  python -m scripts.demo_member [member_id]
"""
import sys

import pandas as pd

from engine.mapper import map_transactions
from engine.paths import (MEMBER_BENEFIT_STATE, MEMBERS, NUDGES, TRANSACTIONS)


def pick_member(nudges, state, members) -> str:
    dollar = nudges[nudges["kind"] == "dollar"] if "kind" in nudges else nudges
    cand = (dollar.groupby("member_id")
            .agg(n=("benefit_id", "size"), val=("realizable", "sum"))
            .reset_index())
    plat = set(members[members["tier"] == "platinum"]["member_id"])
    cand = cand[cand["member_id"].isin(plat) & (cand["n"] >= 2)]
    cand = cand.sort_values("val", ascending=False)
    return cand.iloc[len(cand) // 20]["member_id"]   # a strong-but-typical one


def main():
    members = pd.read_parquet(MEMBERS)
    state = pd.read_parquet(MEMBER_BENEFIT_STATE)
    nudges = pd.read_parquet(NUDGES)
    txns = pd.read_parquet(TRANSACTIONS)

    mid = sys.argv[1] if len(sys.argv) > 1 else pick_member(nudges, state, members)
    m = members[members["member_id"] == mid].iloc[0]

    print("=" * 72)
    print(f"MEMBER {mid}   tier={m['tier']}   tenure={m['tenure_months']}mo")
    print("=" * 72)

    # 1) raw transactions -> normalized -> mapped benefit
    mt = txns[txns["member_id"] == mid]
    mapped, _ = map_transactions(mt, members)
    show = mapped[mapped["benefit_id"].notna()].head(6)
    print("\n1) TRANSACTIONS -> ENTITLEMENT MAPPING (sample)")
    for r in show.itertuples(index=False):
        print(f"   {r.raw_descriptor:30s} mcc={r.mcc} ${r.amount:6.2f} "
              f"-> {r.benefit_id} [{r.map_method}]")

    # 2) three-tier leakage (this year)
    st = state[state["member_id"] == mid].copy()
    st["period_start"] = pd.to_datetime(st["period_start"])
    cy = st[st["period_start"].dt.year == 2025]
    cl = cy[cy["family"].isin(["credit", "lounge"])]
    print("\n2) THREE-TIER LEAKAGE (2025)")
    print(f"   entitled  ${cl['cap_eff'].sum():8.0f}")
    print(f"   captured  ${cl['captured'][cl.family=='credit'].sum():8.0f}")
    print(f"   FACE      ${cl['face'].sum():8.0f}   (entitled not yet used)")
    print(f"   REACHABLE ${cl['reachable'].sum():8.0f}   (their behaviour could capture)")
    print(f"   REALIZABLE ${cl['realizable'].sum():7.0f}   (P(redeem|nudge) x reachable)")

    # 3) the nudges that fire
    nd = nudges[nudges["member_id"] == mid].sort_values("score", ascending=False)
    print("\n3) NUDGES THAT FIRE")
    for r in nd.itertuples(index=False):
        print(f"   [{r.trigger}] score={r.score:.1f}  {r.reason}")

    # 4) protection awareness
    prot = cy[cy["family"] == "protection"]
    if len(prot):
        tot = prot["latent_coverage"].sum()
        print(f"\n4) COVERAGE YOU ALREADY HAVE: ${tot:,.0f} active protection "
              f"(awareness, not a loss)")
    print("=" * 72)


if __name__ == "__main__":
    main()
