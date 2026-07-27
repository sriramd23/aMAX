"""Score the three-tier valuation against ground truth (truth.parquet).

Reports MAE and bias per benefit family at the member level — the credibility
number: because we control the DGP, we can measure our own estimator error.
"""
import numpy as np
import pandas as pd

from engine.catalog import load_catalog
from engine.mapper import map_transactions
from engine.paths import (ENROLLMENTS, FLIGHTS, LOUNGE_SWIPES, MEMBERS,
                          REDEMPTIONS, TRANSACTIONS, TRUTH)
from engine.valuation import value_all


def mae_bias(pred, true):
    d = pred - true
    return float(np.abs(d).mean()), float(d.mean())


def main():
    cat = load_catalog()
    members = pd.read_parquet(MEMBERS)
    txns = pd.read_parquet(TRANSACTIONS)
    red = pd.read_parquet(REDEMPTIONS)
    enr = pd.read_parquet(ENROLLMENTS)
    flights = pd.read_parquet(FLIGHTS)
    lounge = pd.read_parquet(LOUNGE_SWIPES)
    truth = pd.read_parquet(TRUTH)

    import time
    t0 = time.time()
    mapped, _ = map_transactions(txns, members, cat)
    t1 = time.time()
    state = value_all(mapped, members, red, enr, txns, flights, lounge, cat)
    t2 = time.time()
    print(f"map {t1-t0:.0f}s  value {t2-t1:.0f}s  state_rows={len(state):,}")
    print()

    # ---- member-level aggregation, per family
    for fam in ["credit", "lounge"]:
        ps = (state[state.family == fam].groupby("member_id")[["face", "reachable"]]
              .sum())
        ts = (truth[truth.family == fam].groupby("member_id")
              [["true_face", "true_reachable"]].sum())
        j = ps.join(ts, how="outer").fillna(0.0)
        fm, fb = mae_bias(j["face"], j["true_face"])
        rm, rb = mae_bias(j["reachable"], j["true_reachable"])
        print(f"[{fam}]  FACE      MAE=${fm:7.2f}  bias=${fb:+7.2f}   "
              f"(mean true ${j.true_face.mean():.0f})")
        print(f"[{fam}]  REACHABLE MAE=${rm:7.2f}  bias=${rb:+7.2f}   "
              f"(mean true ${j.true_reachable.mean():.0f})")

    ps = (state[state.family == "protection"].groupby("member_id")
          [["latent_coverage", "expected_protection_value"]].sum())
    ts = (truth[truth.family == "protection"].groupby("member_id")
          [["latent_coverage", "expected_protection_value"]].sum())
    j = ps.join(ts, how="outer", lsuffix="_p", rsuffix="_t").fillna(0.0)
    lm, lb = mae_bias(j["latent_coverage_p"], j["latent_coverage_t"])
    print(f"[protection] LATENT COVERAGE MAE=${lm:7.2f}  bias=${lb:+7.2f}  "
          f"(mean true ${j.latent_coverage_t.mean():.0f})")

    # ---- OBSERVABILITY audit (not an accuracy score).
    # Off-card spend is only PARTLY visible to an issuer, so observed off-card
    # is expected to fall short of latent off-card by construction. Measuring
    # that ratio is how we calibrate OFFCARD_VISIBILITY_GROSSUP instead of
    # guessing it. Reported separately so it is never read as estimator error.
    print()
    if "offcard_eligible" in state.columns:
        from engine.valuation import OFFCARD_VISIBILITY_GROSSUP as GROSSUP
        ps = (state[state.family == "credit"].groupby("member_id")
              [["oncard_eligible", "offcard_eligible"]].sum())
        ts = (truth[truth.family == "credit"].groupby("member_id")
              [["oncard_eligible", "offcard_eligible"]].sum())
        j = ps.join(ts, how="outer", lsuffix="_p", rsuffix="_t").fillna(0.0)
        on_obs, on_lat = j.oncard_eligible_p.mean(), j.oncard_eligible_t.mean()
        off_obs, off_lat = j.offcard_eligible_p.mean(), j.offcard_eligible_t.mean()
        vis = off_obs / off_lat if off_lat else float("nan")
        print("OBSERVABILITY AUDIT (observed vs latent eligible spend / member):")
        print(f"  on-card   observed=${on_obs:8.2f}  latent=${on_lat:8.2f}")
        print(f"  off-card  observed=${off_obs:8.2f}  latent=${off_lat:8.2f}"
              f"   visibility={vis:.0%}")
        print(f"  implied gross-up = {1/vis:.2f}x   (configured "
              f"OFFCARD_VISIBILITY_GROSSUP = {GROSSUP:.2f}x)")

    # ---- portfolio headline
    print()
    print("PORTFOLIO (predicted vs truth), $ millions:")
    for col_p, col_t, lab in [("face", "true_face", "face"),
                              ("reachable", "true_reachable", "reachable")]:
        p = state[state.family.isin(["credit", "lounge"])][col_p].sum() / 1e6
        t = truth[truth.family.isin(["credit", "lounge"])][col_t].sum() / 1e6
        print(f"  {lab:10s} pred=${p:6.2f}M  truth=${t:6.2f}M")

    # face-leakage decomposition (issuer story)
    print()
    print("Face-leakage decomposition (predicted, credit):")
    dec = state[state.family == "credit"].groupby("gap")["face"].sum() / 1e6
    for g in ["awareness", "access", "mismatch"]:
        print(f"  {g:10s} ${dec.get(g, 0):.2f}M")


if __name__ == "__main__":
    main()
