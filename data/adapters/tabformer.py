"""Adapter: IBM TabFormer credit-card transactions -> our canonical schema.

Source: https://www.kaggle.com/datasets/ealtman2019/credit-card-transactions
        (also IBM/TabFormer on GitHub) — 24.4M transactions, 2,000 users,
        6,139 cards, 1991-2020.

TabFormer columns:
    User, Card, Year, Month, Day, Time, Amount, Use Chip, Merchant Name,
    Merchant City, Merchant State, Zip, MCC, Errors?, Is Fraud?

WHAT THIS ADAPTER CAN AND CANNOT DO — read before trusting it
-------------------------------------------------------------
CAN:  supply real *structure* — genuine MCC codes, real amount distributions,
      real per-user transaction cadence and seasonality.
CANNOT: supply merchant descriptors. TabFormer's `Merchant Name` is an OPAQUE
      NUMERIC ID (label-encoded in IBM's own loader), not a text string like
      "TST* MARLOW OSTERIA NY". So this dataset cannot exercise or validate
      `engine/normalize.py`. We map it to `merchant_ref` and leave
      `raw_descriptor` empty rather than fabricating a descriptor from the ID —
      inventing one would make the normalizer look validated when it is not.
CANNOT: supply redemptions, enrollments, lounge swipes or benefit entitlements.
      Those are issuer-proprietary and exist in no public dataset. TabFormer
      therefore CALIBRATES our generator; it does not replace it.

Two entry points:
    load_tabformer(path)         -> canonical transactions frame
    build_calibration(df)        -> CalibrationProfile (empirical distributions)
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from engine.normalize import MCC_FAMILY

# TabFormer's exact header, used to detect the format
TABFORMER_COLUMNS = [
    "User", "Card", "Year", "Month", "Day", "Time", "Amount", "Use Chip",
    "Merchant Name", "Merchant City", "Merchant State", "Zip", "MCC",
    "Errors?", "Is Fraud?",
]

# our canonical transaction contract (engine/build.py reads exactly these)
CANONICAL_COLUMNS = [
    "txn_id", "member_id", "ts", "raw_descriptor", "mcc", "amount",
    "tender_on_card", "geo",
]


# --------------------------------------------------------------------------- #
# column mapping
# --------------------------------------------------------------------------- #
def _parse_amount(s: pd.Series) -> pd.Series:
    """TabFormer amounts are strings like '$134.09' (negatives are refunds).

    Deliberately dtype-agnostic: pandas 2.x reads this column as `object` and
    pandas 3.x as `str`, so gating the strip on `dtype == object` silently
    yields all-NaN under 3.x. Always normalise through the string path.
    """
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce")
    cleaned = (s.astype(str).str.strip()
               .str.replace("$", "", regex=False)
               .str.replace(",", "", regex=False)
               .str.replace("(", "-", regex=False)     # (12.34) = negative
               .str.replace(")", "", regex=False))
    return pd.to_numeric(cleaned, errors="coerce")


def _parse_ts(df: pd.DataFrame) -> pd.Series:
    """Year/Month/Day/Time (HH:MM) -> a single timestamp."""
    time = df["Time"].astype(str).str.strip()
    hh = pd.to_numeric(time.str.slice(0, 2), errors="coerce").fillna(0)
    mm = pd.to_numeric(time.str.slice(3, 5), errors="coerce").fillna(0)
    base = pd.to_datetime(dict(year=df["Year"], month=df["Month"], day=df["Day"]),
                          errors="coerce")
    return base + pd.to_timedelta(hh, unit="h") + pd.to_timedelta(mm, unit="m")


def load_tabformer(path: str | Path, nrows: int | None = None,
                   drop_fraud: bool = True) -> pd.DataFrame:
    """Read a TabFormer CSV and return it in our canonical transaction schema.

    `raw_descriptor` is deliberately left EMPTY — see the module docstring.
    `tender_on_card` is True for every row: TabFormer observes only this
    issuer's card, so off-card spend is unobservable by construction (which is
    exactly the real-world visibility limit our gross-up models).
    """
    df = pd.read_csv(path, nrows=nrows)
    missing = [c for c in ("Amount", "MCC", "User") if c not in df.columns]
    if missing:
        raise ValueError(f"not a TabFormer export — missing columns: {missing}")

    if drop_fraud and "Is Fraud?" in df.columns:
        df = df[df["Is Fraud?"].astype(str).str.strip().str.lower() != "yes"]

    amount = _parse_amount(df["Amount"])
    out = pd.DataFrame({
        "txn_id": np.arange(1, len(df) + 1),
        # User+Card is the account identity; User alone is the member
        "member_id": "T" + df["User"].astype(str).str.zfill(6),
        "ts": _parse_ts(df),
        "raw_descriptor": "",                      # NOT AVAILABLE — see docstring
        "mcc": pd.to_numeric(df["MCC"], errors="coerce").astype("Int64"),
        "amount": amount,
        "tender_on_card": True,
        "geo": df.get("Merchant State", pd.Series([""] * len(df))).astype(str),
    })
    # opaque merchant id kept for cohort analysis, never for descriptor work
    if "Merchant Name" in df.columns:
        out["merchant_ref"] = df["Merchant Name"].astype(str)
    out = out[out["amount"].notna() & out["ts"].notna()]
    out = out[out["amount"] > 0]                   # drop refunds/reversals
    return out.reset_index(drop=True)


# --------------------------------------------------------------------------- #
# calibration profile
# --------------------------------------------------------------------------- #
@dataclass
class CalibrationProfile:
    """Empirical distributions the generator can be fitted to.

    Everything here is a *distributional* summary — no row-level real data is
    copied, so the profile is safe to commit and cheap to ship.
    """
    source: str
    n_transactions: int
    n_members: int
    # MCC family -> share of transactions
    mcc_family_share: dict = field(default_factory=dict)
    # MCC family -> (median, p90) amount
    amount_by_family: dict = field(default_factory=dict)
    # transactions per member per month
    txns_per_member_month: float = 0.0
    # month-of-year -> relative volume (1.0 = average)
    month_seasonality: dict = field(default_factory=dict)
    overall_amount_median: float = 0.0
    overall_amount_p90: float = 0.0

    def to_json(self, path: str | Path):
        Path(path).write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")

    @staticmethod
    def from_json(path: str | Path) -> "CalibrationProfile":
        return CalibrationProfile(**json.loads(Path(path).read_text(encoding="utf-8")))


def build_calibration(df: pd.DataFrame, source: str = "tabformer") -> CalibrationProfile:
    """Summarise a canonical transaction frame into a CalibrationProfile."""
    d = df.copy()
    d["family"] = d["mcc"].map(MCC_FAMILY).fillna("other")
    d["month"] = pd.to_datetime(d["ts"]).dt.month
    d["ym"] = pd.to_datetime(d["ts"]).dt.to_period("M")

    share = (d["family"].value_counts(normalize=True)).round(5).to_dict()
    amt = (d.groupby("family")["amount"]
           .agg(median="median", p90=lambda s: float(np.percentile(s, 90))))
    amount_by_family = {k: [round(float(v["median"]), 2), round(float(v["p90"]), 2)]
                        for k, v in amt.to_dict(orient="index").items()}

    per_member_month = float(len(d) / max(d["member_id"].nunique(), 1)
                             / max(d["ym"].nunique(), 1))

    vol = d.groupby("month").size()
    seasonality = (vol / vol.mean()).round(4).to_dict()

    return CalibrationProfile(
        source=source,
        n_transactions=int(len(d)),
        n_members=int(d["member_id"].nunique()),
        mcc_family_share={str(k): float(v) for k, v in share.items()},
        amount_by_family=amount_by_family,
        txns_per_member_month=round(per_member_month, 3),
        month_seasonality={str(k): float(v) for k, v in seasonality.items()},
        overall_amount_median=round(float(d["amount"].median()), 2),
        overall_amount_p90=round(float(np.percentile(d["amount"], 90)), 2),
    )


if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    frame = load_tabformer(sys.argv[1], nrows=int(sys.argv[2]) if len(sys.argv) > 2 else None)
    print(frame.head().to_string())
    print()
    prof = build_calibration(frame)
    print(json.dumps(asdict(prof), indent=2)[:1500])
