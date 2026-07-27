"""Model A — calibrated redemption-propensity.

Per member x benefit x period, predict P(redeem within the reset window).
LightGBM with a benefit-id categorical feature (one model, shared signal),
a strict TEMPORAL split (random splits leak across the reset boundary and
inflate AUC into the tell-tale 0.95+ bug range), and isotonic CALIBRATION —
because the probability is multiplied into a dollar figure shown to a customer,
calibration matters more than ranking.

Features are OBSERVABLE only — never the latent archetype/segment labels.
The strongest feature (member x benefit historical redemption rate) is computed
leak-safe from strictly earlier periods.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.isotonic import IsotonicRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

from engine.catalog import load_catalog
from engine.window import WINDOW_START

# Temporal split: train on the first 12 months, validate on the next 3, test on
# whatever remains. DERIVED from WINDOW_START rather than written as absolute
# dates — these were once hardcoded to the original window, and moving `as_of`
# silently pushed almost every row into the test fold (6k train / 219k test,
# AUC 0.56). A split that depends on the window must be computed from it.
TRAIN_MONTHS = 12
VAL_MONTHS = 3

_start = pd.Timestamp(WINDOW_START)
TRAIN_END = _start + pd.DateOffset(months=TRAIN_MONTHS)
VAL_END = TRAIN_END + pd.DateOffset(months=VAL_MONTHS)

CAT_FEATURES = ["tier", "benefit_id", "reset_kind"]
# OBSERVABLE, leak-safe features only. We deliberately EXCLUDE same-period
# eligible_spend: capture is mechanically determined by on-card eligible spend,
# so including it leaks the label (AUC -> ~1.0). Historical behaviour is fair game.
NUM_FEATURES = ["tenure_months", "enrolled", "carrier_on_card", "medallion",
                "enrollment_required", "cap_eff",
                "hist_redeem_rate", "member_hist_redeem",
                "period_month_sin", "period_month_cos"]


@dataclass
class PropensityModel:
    model: LGBMClassifier
    iso: IsotonicRegression
    metrics: dict = field(default_factory=dict)
    global_rate: float = 0.5

    def predict(self, X: pd.DataFrame) -> np.ndarray:
        raw = self.model.predict_proba(X[CAT_FEATURES + NUM_FEATURES])[:, 1]
        return self.iso.predict(raw)


# --------------------------------------------------------------------------- #
# feature engineering
# --------------------------------------------------------------------------- #
def build_features(state: pd.DataFrame, members: pd.DataFrame,
                   catalog=None) -> pd.DataFrame:
    cat = catalog or load_catalog()
    df = state[state["family"].isin(["credit", "lounge"])].copy()
    df["period_start"] = pd.to_datetime(df["period_start"])
    df["redeemed"] = (df["captured"] > 0).astype(int)

    # member attributes
    m = members.set_index("member_id")
    for col in ["tenure_months", "carrier_on_card", "medallion"]:
        df[col] = df["member_id"].map(m[col]) if col in m else 0
    df["carrier_on_card"] = df["carrier_on_card"].astype(float)
    df["medallion"] = df["medallion"].astype(float)
    df["enrolled"] = df["enrolled"].astype(float)

    # benefit attributes
    reset_kind = {b.id: b.reset_kind for b in cat.benefits}
    req = {b.id: int(b.enrollment_required) for b in cat.benefits}
    df["reset_kind"] = df["benefit_id"].map(reset_kind)
    df["enrollment_required"] = df["benefit_id"].map(req)

    # seasonality
    mo = df["period_start"].dt.month
    df["period_month_sin"] = np.sin(2 * np.pi * mo / 12)
    df["period_month_cos"] = np.cos(2 * np.pi * mo / 12)

    # leak-safe historical redemption rate per member x benefit (earlier periods)
    df = df.sort_values(["member_id", "benefit_id", "period_start"])
    grp = df.groupby(["member_id", "benefit_id"])["redeemed"]
    df["hist_redeem_rate"] = (grp.apply(lambda s: s.shift(1).expanding().mean())
                              .reset_index(level=[0, 1], drop=True))

    # leak-safe member-level historical redemption habit (across benefits)
    df = df.sort_values(["member_id", "period_start"])
    mgrp = df.groupby("member_id")["redeemed"]
    df["member_hist_redeem"] = (mgrp.apply(lambda s: s.shift(1).expanding().mean())
                                .reset_index(level=0, drop=True))

    # benefit global prior (for cold-start fill)
    prior = df.groupby("benefit_id")["redeemed"].transform("mean")
    df["hist_redeem_rate"] = df["hist_redeem_rate"].fillna(prior)
    df["member_hist_redeem"] = df["member_hist_redeem"].fillna(df["redeemed"].mean())

    for c in CAT_FEATURES:
        df[c] = df[c].astype("category")
    return df


def temporal_split(df: pd.DataFrame):
    tr = df[df["period_start"] < TRAIN_END]
    va = df[(df["period_start"] >= TRAIN_END) & (df["period_start"] < VAL_END)]
    te = df[df["period_start"] >= VAL_END]
    return tr, va, te


# --------------------------------------------------------------------------- #
# train + calibrate
# --------------------------------------------------------------------------- #
def train(state, members, catalog=None, verbose=True) -> tuple[PropensityModel, pd.DataFrame]:
    df = build_features(state, members, catalog)
    tr, va, te = temporal_split(df)
    Xtr, ytr = tr[CAT_FEATURES + NUM_FEATURES], tr["redeemed"]
    Xva, yva = va[CAT_FEATURES + NUM_FEATURES], va["redeemed"]
    Xte, yte = te[CAT_FEATURES + NUM_FEATURES], te["redeemed"]

    model = LGBMClassifier(
        n_estimators=400, learning_rate=0.03, num_leaves=48,
        subsample=0.8, colsample_bytree=0.8, min_child_samples=60,
        reg_lambda=2.0, random_state=0, n_jobs=-1, verbose=-1)
    model.fit(Xtr, ytr, categorical_feature=CAT_FEATURES)

    # isotonic calibration on the validation fold
    raw_va = model.predict_proba(Xva)[:, 1]
    iso = IsotonicRegression(out_of_bounds="clip").fit(raw_va, yva)

    raw_te = model.predict_proba(Xte)[:, 1]
    cal_te = iso.predict(raw_te)
    metrics = {
        "auc": float(roc_auc_score(yte, raw_te)),
        "pr_auc": float(average_precision_score(yte, raw_te)),
        "brier_raw": float(brier_score_loss(yte, raw_te)),
        "brier_calibrated": float(brier_score_loss(yte, cal_te)),
        "test_pos_rate": float(yte.mean()),
        "n_train": len(tr), "n_val": len(va), "n_test": len(te),
    }
    pm = PropensityModel(model=model, iso=iso, metrics=metrics,
                         global_rate=float(ytr.mean()))
    if verbose:
        print("Propensity Model A (temporal split, isotonic-calibrated):")
        for k, v in metrics.items():
            print(f"  {k:18s} {v:.4f}" if isinstance(v, float) else f"  {k:18s} {v}")

    # reliability table (for the calibration plot in the deck)
    rel = pd.DataFrame({"p": cal_te, "y": yte.values})
    rel["bin"] = pd.cut(rel["p"], bins=np.linspace(0, 1, 11))
    reliability = rel.groupby("bin", observed=True).agg(
        pred=("p", "mean"), actual=("y", "mean"), n=("y", "size")).reset_index(drop=True)
    return pm, reliability


def score_state(state, members, pm: PropensityModel, catalog=None) -> pd.Series:
    """Return calibrated p_redeem aligned to `state` index (credit+lounge rows)."""
    df = build_features(state, members, catalog)
    p = pm.predict(df)
    return pd.Series(p, index=df.index)


if __name__ == "__main__":
    from engine.paths import MEMBER_BENEFIT_STATE, MEMBERS
    state = pd.read_parquet(MEMBER_BENEFIT_STATE)
    members = pd.read_parquet(MEMBERS)
    pm, rel = train(state, members)
    print("\nReliability (calibrated):")
    print(rel.to_string(index=False))
