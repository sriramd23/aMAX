"""Entitlement mapper — a compiled predicate engine + classifier fallback.

Each benefit's predicate (from benefits.yaml) is compiled once into a matcher
callable. A normalized transaction is matched against the benefits of the
member's tier:

    rule-match      -> deterministic benefit_id  (~majority of eligible spend)
    no rule + low   -> TF-IDF + logistic-regression classifier fallback
      classifier confidence too low -> ABSTAIN (never guess)

The mapper reports coverage and abstention as first-class metrics — abstention
is a feature we surface, not a bug we hide.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from engine.catalog import Benefit, load_catalog
from engine.merchants import BY_TOKEN
from engine.normalize import clean_descriptor, normalize

CLASSIFIER_THRESHOLD = 0.45
AIRFARE_TICKET_AMOUNT = 150.0     # airline charge above this = ticket (excluded)


# --------------------------------------------------------------------------- #
# predicate compilation
# --------------------------------------------------------------------------- #
def _expand_merchant_set(merchant_set: list[str]) -> tuple[set[str], list[str]]:
    """Split into exact tokens and prefix wildcards (e.g. 'resy_*')."""
    exact, prefixes = set(), []
    for m in merchant_set:
        if m.endswith("*"):
            prefixes.append(m[:-1])
        else:
            exact.add(m)
    return exact, prefixes


def _excluded(benefit: Benefit, token: str, amount: float) -> bool:
    """Benefit-specific exclusions (the canonical airline ticket edge case)."""
    for ex in benefit.exclusions:
        if ex == "airfare_ticket":
            merch = BY_TOKEN.get(token)
            if merch and merch.category == "travel" and amount > AIRFARE_TICKET_AMOUNT:
                return True   # a large airline charge is a ticket, not an incidental fee
        if ex == "fast_food":
            merch = BY_TOKEN.get(token)
            if merch and merch.mcc == 5814:
                return True
    return False


def compile_matchers(catalog=None):
    """Return {tier: [(benefit, matcher_fn)]} where matcher(token, mcc, amount)->bool."""
    catalog = catalog or load_catalog()
    by_tier: dict[str, list] = {}
    for b in catalog.benefits:
        if b.family != "credit":
            continue   # lounge/protection are event-derived, not txn-mapped
        exact, prefixes = _expand_merchant_set(b.predicate.get("merchant_set", []))
        mcc_set = set(b.predicate.get("mcc_set", []))

        def matcher(token, mcc, amount, _exact=exact, _pre=prefixes,
                    _mcc=mcc_set, _b=b):
            if token is None:
                return False
            hit = token in _exact or any(token.startswith(p) for p in _pre)
            if not hit:
                return False
            if _mcc and mcc not in _mcc:
                return False
            if _excluded(_b, token, amount):
                return False
            return True

        by_tier.setdefault(b.tier, []).append((b, matcher))
    return by_tier


# --------------------------------------------------------------------------- #
# classifier fallback (trained on rule-labeled, high-confidence rows)
# --------------------------------------------------------------------------- #
class BenefitClassifier:
    """Char n-gram TF-IDF + logistic regression over cleaned descriptors."""

    def __init__(self):
        from sklearn.feature_extraction.text import TfidfVectorizer
        from sklearn.linear_model import LogisticRegression
        from sklearn.pipeline import Pipeline
        self.pipe = Pipeline([
            ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4),
                                      min_df=3)),
            ("clf", LogisticRegression(max_iter=300, C=4.0)),
        ])
        self.fitted = False

    def fit(self, cleaned: list[str], labels: list[str]):
        if len(set(labels)) < 2:
            return self
        self.pipe.fit(cleaned, labels)
        self.fitted = True
        return self

    def predict(self, cleaned: str) -> tuple[str | None, float]:
        if not self.fitted:
            return None, 0.0
        proba = self.pipe.predict_proba([cleaned])[0]
        i = int(np.argmax(proba))
        label = self.pipe.classes_[i]
        p = float(proba[i])
        return (None if label == "__none__" else label), p


# --------------------------------------------------------------------------- #
# dataframe-level mapping
# --------------------------------------------------------------------------- #
@dataclass
class MapStats:
    n: int
    coverage: float          # fraction assigned to a benefit (rule or classifier)
    rule_share: float
    classifier_share: float
    abstain_share: float


def map_transactions(txns: pd.DataFrame, members: pd.DataFrame,
                     catalog=None, train_classifier: bool = True):
    """Return (mapped_df, stats). mapped_df adds token/benefit_id/map_method/map_conf.

    Vectorized: descriptors are cleaned once, resolution runs on the *unique*
    (cleaned, mcc) pairs, and the classifier predicts on unique cleaned strings
    in a single batch — so cost scales with distinct descriptors, not rows.
    """
    catalog = catalog or load_catalog()
    by_tier = compile_matchers(catalog)
    tier_of = members.set_index("member_id")["tier"].to_dict()

    df = txns.copy()
    df["tier"] = df["member_id"].map(tier_of)
    df["_cleaned"] = df["raw_descriptor"].map(clean_descriptor)

    # ---- resolve unique (cleaned, mcc) pairs
    uniq = df[["_cleaned", "mcc"]].drop_duplicates()
    tok_map, conf_map = {}, {}
    for cleaned, mcc in zip(uniq["_cleaned"], uniq["mcc"]):
        nr = normalize(cleaned, int(mcc))   # cleaned is already clean; idempotent
        tok_map[(cleaned, mcc)] = nr.token
        conf_map[(cleaned, mcc)] = nr.confidence
    key = list(zip(df["_cleaned"], df["mcc"]))
    df["token"] = [tok_map[k] for k in key]
    df["map_confidence"] = [conf_map[k] for k in key]

    # ---- rule match on unique (tier, token, mcc) combos (amount handled after)
    combos = df.loc[df["token"].notna() & (df["map_confidence"] >= 0.78),
                    ["tier", "token", "mcc"]].drop_duplicates()
    rule_lookup: dict[tuple, str] = {}
    for tier, token, mcc in zip(combos["tier"], combos["token"], combos["mcc"]):
        best_pri, bid = 10**9, None
        for b, matcher in by_tier.get(tier, []):
            if matcher(token, int(mcc), 0.0) and b.priority < best_pri:
                best_pri, bid = b.priority, b.id
        if bid is not None:
            rule_lookup[(tier, token, mcc)] = bid
    df["benefit_id"] = [rule_lookup.get((t, tok, m))
                        for t, tok, m in zip(df["tier"], df["token"], df["mcc"])]

    # airline-incidental exclusion depends on amount (ticket vs fee)
    air_ids = [b.id for b in catalog.benefits if "airfare_ticket" in b.exclusions]
    if air_ids:
        excl = df["benefit_id"].isin(air_ids) & (df["amount"] > AIRFARE_TICKET_AMOUNT)
        df.loc[excl, "benefit_id"] = None

    df["map_method"] = np.where(df["benefit_id"].notna(), "rule", None)

    # ---- classifier fallback (batched on unique cleaned strings)
    if train_classifier:
        train_mask = df["benefit_id"].notna()
        none_mask = df["benefit_id"].isna() & (df["map_confidence"] >= 0.9)
        n_none = min(int(none_mask.sum()), int(train_mask.sum() * 0.5) + 1)
        Xtr = pd.concat([df.loc[train_mask, "_cleaned"],
                         df.loc[none_mask, "_cleaned"].sample(n_none, random_state=0)])
        ytr = pd.concat([df.loc[train_mask, "benefit_id"],
                         pd.Series(["__none__"] * n_none)])
        clf = BenefitClassifier().fit(Xtr.tolist(), ytr.tolist())

        if clf.fitted:
            unresolved = df["benefit_id"].isna()
            uc = df.loc[unresolved, "_cleaned"].drop_duplicates().tolist()
            if uc:
                proba = clf.pipe.predict_proba(uc)
                classes = clf.pipe.classes_
                best_i = proba.argmax(axis=1)
                pred = {c: (classes[i], float(proba[r, i]))
                        for r, (c, i) in enumerate(zip(uc, best_i))}
                valid_by_tier = {t: {b.id for b, _ in bs}
                                 for t, bs in by_tier.items()}
                for i in df.index[unresolved]:
                    label, p = pred[df.at[i, "_cleaned"]]
                    if (label != "__none__" and p >= CLASSIFIER_THRESHOLD
                            and label in valid_by_tier.get(df.at[i, "tier"], set())):
                        df.at[i, "benefit_id"] = label
                        df.at[i, "map_method"] = "classifier"

    df["map_method"] = pd.Series(df["map_method"], index=df.index).fillna("abstain")
    df.drop(columns=["_cleaned"], inplace=True)

    n = len(df)
    stats = MapStats(
        n=n,
        coverage=float((df["map_method"] != "abstain").mean()),
        rule_share=float((df["map_method"] == "rule").mean()),
        classifier_share=float((df["map_method"] == "classifier").mean()),
        abstain_share=float((df["map_method"] == "abstain").mean()),
    )
    return df, stats


if __name__ == "__main__":
    from engine.paths import MEMBERS, TRANSACTIONS
    txns = pd.read_parquet(TRANSACTIONS)
    members = pd.read_parquet(MEMBERS)
    mapped, stats = map_transactions(txns, members)
    print(f"rows={stats.n:,}  coverage={stats.coverage:.1%}  "
          f"rule={stats.rule_share:.1%}  classifier={stats.classifier_share:.1%}  "
          f"abstain={stats.abstain_share:.1%}")
    print(mapped["benefit_id"].value_counts().head(12))
