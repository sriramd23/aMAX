"""Fit the synthetic generator to a real transaction dataset.

    python -m scripts.calibrate --real path/to/credit_card_transactions-ibm_v2.csv
    python -m scripts.calibrate --compare        # synthetic vs shipped profile

What this does and does not claim
---------------------------------
It fits *distributional* properties — MCC-family mix, amount medians/p90 per
family, transactions per member per month, month-of-year seasonality — from a
real dataset, and writes them to `config/calibration.json`. The generator reads
that profile so its spend looks like real spend rather than like our guesses.

It does NOT make the benefit labels real. Redemptions, enrolments and
entitlements exist in no public dataset (see PROPOSAL.md §5.4), so the ground
truth stays synthetic. This raises the realism of the INPUT distribution; it is
not external validation of the OUTPUT.

`--compare` scores our current synthetic data against the profile so the gap is
a reported number rather than an assumption.
"""
from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

import numpy as np
import pandas as pd

from data.adapters.tabformer import (CalibrationProfile, build_calibration,
                                     load_tabformer)
from engine.normalize import MCC_FAMILY
from engine.paths import TRANSACTIONS

PROFILE_PATH = Path("config/calibration.json")


def _profile_from_synthetic() -> CalibrationProfile:
    df = pd.read_parquet(TRANSACTIONS)
    return build_calibration(df, source="synthetic (data/generate.py)")


def compare(real: CalibrationProfile, synth: CalibrationProfile) -> pd.DataFrame:
    """Family-level share comparison — the headline calibration gap."""
    fams = sorted(set(real.mcc_family_share) | set(synth.mcc_family_share))
    rows = []
    for f in fams:
        r = real.mcc_family_share.get(f, 0.0)
        s = synth.mcc_family_share.get(f, 0.0)
        rows.append(dict(family=f, real_share=round(r, 4),
                         synthetic_share=round(s, 4),
                         abs_gap=round(abs(r - s), 4)))
    out = pd.DataFrame(rows).sort_values("abs_gap", ascending=False)
    return out.reset_index(drop=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", help="path to the TabFormer CSV")
    ap.add_argument("--nrows", type=int, default=2_000_000,
                    help="rows to read from the real CSV (default 2M)")
    ap.add_argument("--compare", action="store_true",
                    help="compare current synthetic data to the shipped profile")
    args = ap.parse_args()

    if args.real:
        print(f"reading {args.real} (nrows={args.nrows:,}) ...")
        df = load_tabformer(args.real, nrows=args.nrows)
        prof = build_calibration(df, source=f"tabformer:{Path(args.real).name}")
        PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
        prof.to_json(PROFILE_PATH)
        print(f"wrote {PROFILE_PATH}")
        print(f"  {prof.n_transactions:,} txns / {prof.n_members:,} members")
        print(f"  median amount ${prof.overall_amount_median}  "
              f"p90 ${prof.overall_amount_p90}")
        print(f"  txns/member/month {prof.txns_per_member_month}")
        print("\n  MCC family mix:")
        for k, v in sorted(prof.mcc_family_share.items(),
                           key=lambda kv: -kv[1])[:12]:
            print(f"    {k:12s} {v:6.2%}")

    if args.compare or not args.real:
        if not PROFILE_PATH.exists():
            print(f"no profile at {PROFILE_PATH} — run with --real first")
            return
        real = CalibrationProfile.from_json(PROFILE_PATH)
        synth = _profile_from_synthetic()
        print(f"\nCALIBRATION GAP  (reference: {real.source})")
        print(f"  reference : {real.n_transactions:,} txns, "
              f"median ${real.overall_amount_median}, "
              f"{real.txns_per_member_month} txns/member/month")
        print(f"  synthetic : {synth.n_transactions:,} txns, "
              f"median ${synth.overall_amount_median}, "
              f"{synth.txns_per_member_month} txns/member/month")
        cmp = compare(real, synth)
        print()
        print(cmp.to_string(index=False))
        print(f"\n  total absolute share divergence: {cmp.abs_gap.sum():.3f}"
              "   (0 = identical mix, 2 = disjoint)")


if __name__ == "__main__":
    main()
