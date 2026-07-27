"""Score the entitlement mapper against ground truth (true_token).

Gold label = the benefit a transaction *should* map to, derived deterministically
from its TRUE merchant token + mcc + the member's tier. Noise merchants -> 'none'.
Reports precision / recall / macro-F1, coverage, and abstention.
"""
import numpy as np
import pandas as pd
from sklearn.metrics import classification_report, f1_score

from engine.catalog import load_catalog
from engine.mapper import compile_matchers, map_transactions
from engine.paths import MEMBERS, TRANSACTIONS


def gold_labels(txns, members, catalog):
    by_tier = compile_matchers(catalog)
    tier_of = members.set_index("member_id")["tier"].to_dict()
    air_ids = [b.id for b in catalog.benefits if "airfare_ticket" in b.exclusions]
    out = []
    # cache on (tier, true_token, mcc, is_ticket)
    cache = {}
    for mid, tok, mcc, amt in zip(txns["member_id"], txns["true_token"],
                                  txns["mcc"], txns["amount"]):
        tier = tier_of[mid]
        k = (tier, tok, int(mcc))
        if k not in cache:
            best_pri, bid = 10**9, "none"
            for b, matcher in by_tier.get(tier, []):
                if matcher(tok, int(mcc), 1.0) and b.priority < best_pri:
                    best_pri, bid = b.priority, b.id
            cache[k] = bid
        bid = cache[k]
        if bid in air_ids and amt > 150:
            bid = "none"
        out.append(bid)
    return out


def main():
    cat = load_catalog()
    txns = pd.read_parquet(TRANSACTIONS)
    members = pd.read_parquet(MEMBERS)

    mapped, stats = map_transactions(txns, members, cat)
    gold = gold_labels(txns, members, cat)
    pred = mapped["benefit_id"].fillna("none").tolist()

    g = np.array(gold)
    p = np.array(pred)

    # eligible = rows whose gold is a real benefit
    elig = g != "none"
    print(f"transactions        : {len(g):,}")
    print(f"truly benefit-linked : {elig.sum():,} ({elig.mean():.1%})")
    print(f"coverage (assigned)  : {stats.coverage:.1%}  "
          f"[rule {stats.rule_share:.1%} | clf {stats.classifier_share:.1%}]")
    print(f"abstention           : {stats.abstain_share:.1%}")
    print()

    # overall accuracy on eligible rows
    recall_elig = (p[elig] == g[elig]).mean()
    assigned = p != "none"
    precision_assigned = (p[assigned] == g[assigned]).mean() if assigned.sum() else 0
    print(f"recall  (eligible correctly mapped) : {recall_elig:.3f}")
    print(f"precision (assigned rows correct)   : {precision_assigned:.3f}")

    macro = f1_score(g, p, average="macro", labels=[b.id for b in cat.benefits
                     if b.family == "credit"], zero_division=0)
    print(f"macro-F1 over credit benefits       : {macro:.3f}")
    print()
    print(classification_report(g, p, labels=[b.id for b in cat.benefits
          if b.family == "credit"], zero_division=0, digits=3))


if __name__ == "__main__":
    main()
