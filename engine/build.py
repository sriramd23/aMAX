"""Pipeline orchestration + materialization.

Runs the full batch:  normalize -> map -> value -> propensity -> decide,
then materializes what the API serves:

    member_benefit_state.parquet   one row per member x benefit x period
    mapped_transactions.parquet    transactions with resolved benefit_id
    nudges.parquet                 ranked nudges per member
    portfolio_summary.json         issuer-view aggregates
    members/<id>.json              member-view payloads

Run:  python -m engine.build
"""
from __future__ import annotations

import json
import time

import numpy as np
import pandas as pd

from engine import decisioner, propensity
from engine.catalog import load_catalog
from engine.mapper import map_transactions
from engine.paths import (ENROLLMENTS, FLIGHTS, LOUNGE_SWIPES, MAPPED_TXNS,
                          MEMBER_BENEFIT_STATE, MEMBERS, MEMBERS_DIR, NUDGES,
                          PORTFOLIO_SUMMARY, REDEMPTIONS, TRANSACTIONS,
                          ensure_dirs)
from engine.valuation import value_all
from engine.window import AS_OF

CURRENT_YEAR = AS_OF.year


def run(write_member_json: bool = True, verbose: bool = True):
    ensure_dirs()
    cat = load_catalog()
    members = pd.read_parquet(MEMBERS)
    txns = pd.read_parquet(TRANSACTIONS)
    red = pd.read_parquet(REDEMPTIONS)
    enr = pd.read_parquet(ENROLLMENTS)
    flights = pd.read_parquet(FLIGHTS)
    lounge = pd.read_parquet(LOUNGE_SWIPES)

    t0 = time.time()
    mapped, mapstats = map_transactions(txns, members, cat)
    t1 = time.time()
    state = value_all(mapped, members, red, enr, txns, flights, lounge, cat)
    t2 = time.time()

    # ---- propensity: train, calibrate, score -> realizable
    pm, reliability = propensity.train(state, members, cat, verbose=verbose)
    p = propensity.score_state(state, members, pm, cat)
    state.loc[p.index, "p_redeem"] = p.values
    state["realizable"] = (state["reachable"] * state["p_redeem"]).round(2)
    t3 = time.time()

    # ---- nudges
    nudges = decisioner.build_nudges(state, members, cat)
    t4 = time.time()

    # ---- persist tables
    mapped.to_parquet(MAPPED_TXNS, index=False)
    state.to_parquet(MEMBER_BENEFIT_STATE, index=False)
    nudges.to_parquet(NUDGES, index=False)

    # ---- serving artifacts
    summary = portfolio_summary(state, nudges, members, mapstats, pm, cat)
    with open(PORTFOLIO_SUMMARY, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=2)
    reliability.to_json(MEMBERS_DIR.parent / "reliability.json", orient="records")

    if write_member_json:
        write_member_payloads(state, nudges, members, cat)
    t5 = time.time()

    if verbose:
        print(f"\nTiming: map {t1-t0:.0f}s | value {t2-t1:.0f}s | "
              f"propensity {t3-t2:.0f}s | nudge {t4-t3:.0f}s | serve {t5-t4:.0f}s")
        print(f"state_rows={len(state):,}  nudges={len(nudges):,}  "
              f"members_nudged={nudges['member_id'].nunique() if len(nudges) else 0:,}")
        print(f"Portfolio face=${summary['portfolio']['face']/1e6:.2f}M  "
              f"reachable=${summary['portfolio']['reachable']/1e6:.2f}M  "
              f"realizable=${summary['portfolio']['realizable']/1e6:.2f}M")
    return state, nudges, summary


# --------------------------------------------------------------------------- #
# issuer-view portfolio summary
# --------------------------------------------------------------------------- #
def portfolio_summary(state, nudges, members, mapstats, pm, cat) -> dict:
    credit_lounge = state[state["family"].isin(["credit", "lounge"])]
    credit = state[state["family"] == "credit"]
    lounge = state[state["family"] == "lounge"]
    prot = state[state["family"] == "protection"]

    # face-leakage decomposition
    gap = credit_lounge.groupby("gap")["face"].sum()
    # breakage by benefit (this year)
    cur = credit_lounge[pd.to_datetime(credit_lounge["period_start"]).dt.year == CURRENT_YEAR]
    by_ben = cur.groupby("benefit_id").agg(
        entitled=("cap_eff", "sum"), captured=("captured", "sum"),
        face=("face", "sum"), reachable=("reachable", "sum")).reset_index()
    # Breakage is a share of DOLLARS entitled. Lounge benefits have no dollar cap
    # (entitled = 0) and count visits in `captured`, so the ratio collides two
    # units and blows up: Priority Pass reported -1638.0. It is not a small
    # breakage — it is undefined, so say so with null rather than print a number.
    has_cap = by_ben["entitled"] > 0
    by_ben["breakage_rate"] = np.where(
        has_cap, (1 - by_ben["captured"] / by_ben["entitled"].where(has_cap, 1)).round(3),
        np.nan)
    by_ben["breakage_rate"] = by_ben["breakage_rate"].astype(object).where(
        by_ben["breakage_rate"].notna(), None)
    label = {b.id: b.label for b in cat.benefits}
    tier_of = {b.id: b.tier for b in cat.benefits}
    fam_of = {b.id: b.family for b in cat.benefits}
    by_ben["label"] = by_ben["benefit_id"].map(label)
    by_ben["tier"] = by_ben["benefit_id"].map(tier_of)

    # engagement: share of members using >= 3 distinct benefits (this year)
    used = (cur[cur["captured"] > 0].groupby("member_id")["benefit_id"].nunique())
    engagement_rate = float((used >= 3).mean()) if len(used) else 0.0

    # segment x benefit breakage heatmap (using observable tier + gap)
    heat = (credit_lounge.groupby(["tier", "gap"])["face"].sum()
            .reset_index().to_dict(orient="records"))

    stranded = float(state.get("greedy_stranded", pd.Series(dtype=float)).sum())
    dist = _member_distribution(cur, members)

    return {
        "as_of": AS_OF.isoformat(),
        "n_members": int(len(members)),
        # credit waterfall (consistent: entitled = captured + face)
        "portfolio": {
            "entitled": float(credit["cap_eff"].sum()),
            "captured": float(credit["captured"].sum()),
            "face": float(credit["face"].sum()),
            "reachable": float(credit["reachable"].sum()),
            "realizable": float(credit["realizable"].sum()),
        },
        "lounge": {
            "face": float(lounge["face"].sum()),
            "reachable": float(lounge["reachable"].sum()),
            "realizable": float(lounge["realizable"].sum()),
        },
        "face_decomposition": {
            "awareness": float(gap.get("awareness", 0)),
            "access": float(gap.get("access", 0)),
            "mismatch": float(gap.get("mismatch", 0)),
        },
        "protection": {
            "latent_coverage": float(prot["latent_coverage"].sum()),
            "expected_value": float(prot["expected_protection_value"].sum()),
        },
        "member_distribution": dist,
        "engagement_rate_ge3": engagement_rate,
        "attribution_greedy_stranded": stranded,
        "by_benefit": by_ben.sort_values("face", ascending=False).to_dict(orient="records"),
        "breakage_heatmap": heat,
        "mapping": {
            "coverage": mapstats.coverage, "rule_share": mapstats.rule_share,
            "classifier_share": mapstats.classifier_share,
            "abstain_share": mapstats.abstain_share,
        },
        "propensity_metrics": pm.metrics,
    }


def _member_distribution(cur, members) -> dict:
    """Across-the-book distribution stats for the issuer view.

    Aggregates only — count, mean, median, p90, max — never a member id or a row.
    The sign-in page shows these to a member who has not authenticated yet, so
    nothing here may be traceable to an individual account. `max` is the single
    largest per-member figure, which is a distribution statistic, not a record.
    """
    per = (cur.groupby("member_id")
              .agg(entitled=("cap_eff", "sum"), captured=("captured", "sum"),
                   face=("face", "sum"), realizable=("realizable", "sum")))
    if per.empty:
        return {}
    per["capture_rate"] = (per["captured"] / per["entitled"].clip(lower=1))
    tier = members.set_index("member_id")["tier"]
    per = per.join(tier, how="left")

    def stats(s):
        return {"mean": round(float(s.mean()), 2),
                "median": round(float(s.median()), 2),
                "p90": round(float(s.quantile(0.90)), 2),
                "max": round(float(s.max()), 2)}

    by_tier = []
    for t, g in per.groupby("tier", observed=True):
        by_tier.append({
            "tier": str(t), "n_members": int(len(g)),
            "avg_unclaimed": round(float(g["face"].mean()), 2),
            "max_unclaimed": round(float(g["face"].max()), 2),
            "avg_claimable": round(float(g["realizable"].mean()), 2),
            "avg_capture_rate": round(float(g["capture_rate"].mean()), 4),
        })
    by_tier.sort(key=lambda r: -r["avg_unclaimed"])

    return {
        "n_members": int(len(per)),
        "unclaimed": stats(per["face"]),
        "claimed": stats(per["captured"]),
        "claimable": stats(per["realizable"]),
        "capture_rate": {"mean": round(float(per["capture_rate"].mean()), 4),
                         "median": round(float(per["capture_rate"].median()), 4),
                         "max": round(float(per["capture_rate"].max()), 4)},
        "share_claiming_nothing": round(float((per["captured"] <= 0).mean()), 4),
        "by_tier": by_tier,
    }


# --------------------------------------------------------------------------- #
# member-view payloads
# --------------------------------------------------------------------------- #
_RESET_LABEL = {
    "monthly": "monthly", "semiannual": "semiannual",
    "calendar_year": "calendar year", "medallion_year": "medallion year",
}


def _reset_label(rule: dict) -> str:
    """Human wording for a reset rule — what the member view prints under a row."""
    kind = (rule or {}).get("kind", "")
    if kind == "rolling_years":
        return f"rolling {rule.get('years', 4)} years"
    return _RESET_LABEL.get(kind, kind.replace("_", " "))


def _evidence(gap, face, reachable, offcard, enrolled, cap, captured) -> str:
    """One sentence of why a row appears, built from the row's own numbers.

    Tone rules are enforced here, not left to the frontend: never "wasted" or
    "lost", and the wrong-card claim only appears when off-card eligible spend
    was actually observed (offcard > 0), because it is an evidence claim.
    """
    if face <= 0.005:
        return "You have claimed all of this for the current cycle."
    off = (f" You also spent {_usd(offcard)} on things this covers, but paid with "
           "another card. Putting that spend here would have used this benefit."
           if offcard > 0 else "")
    if gap == "mismatch":
        return ("Nothing you bought this cycle qualifies for this one, so there is no "
                "way for you to use it. We do not count it as money waiting for you.")
    if gap == "access":
        if not enrolled:
            return ("You have not signed up for this yet, and it only pays out once "
                    f"you have. That leaves {_usd(face)} unused." + off)
        return (f"{_usd(face)} is still unused, and anything left does not roll over "
                "into the next cycle." + off)
    used = f"You have used {_usd(captured)} of {_usd(cap)}. " if cap > 0 else ""
    if reachable >= face - 0.005:
        route = (f"All {_usd(face)} of what is left matches the way you already spend.")
    else:
        route = (f"{_usd(reachable)} of the {_usd(face)} left matches the way you "
                 "already spend.")
    return used + route + off


def _usd(v: float) -> str:
    return f"${v:,.2f}"


def write_member_payloads(state, nudges, members, cat):
    label = {b.id: b.label for b in cat.benefits}
    fam_of = {b.id: b.family for b in cat.benefits}
    fee_of = {t: cat.annual_fee(t) for t in cat.tiers}
    reset_of = {b.id: _reset_label(b.reset_rule) for b in cat.benefits}

    st = state.copy()
    st["period_start"] = pd.to_datetime(st["period_start"])
    st["period_end"] = pd.to_datetime(st["period_end"])
    cur_year = st[st["period_start"].dt.year == CURRENT_YEAR]

    nud_by_member = {m: g for m, g in nudges.groupby("member_id")} if len(nudges) else {}
    # pre-split by member to avoid O(n^2) filtering
    cy_by_member = {m: g for m, g in cur_year.groupby("member_id")}

    written = 0
    empty = cur_year.iloc[0:0]
    for mrow in members.itertuples(index=False):
        mid = mrow.member_id
        cy = cy_by_member.get(mid, empty)
        cl = cy[cy["family"].isin(["credit", "lounge"])]
        entitled = float(cl["cap_eff"].sum())
        captured = float(cl["captured"].sum())
        face = float(cl["face"].sum())
        reachable = float(cl["reachable"].sum())
        realizable = float(cl["realizable"].sum())

        # Lounge access has no dollar cap, so it contributes face but no
        # entitlement — mixing the families makes face exceed entitled and the
        # member-view waterfall step UP. Split them the way portfolio_summary
        # already does: the waterfall is credit-only, lounge is its own line.
        cr = cl[cl["family"] == "credit"]
        lg = cl[cl["family"] == "lounge"]

        # top nudges
        tn = []
        if mid in nud_by_member:
            for r in nud_by_member[mid].itertuples(index=False):
                tn.append({"benefit_id": r.benefit_id,
                           "label": label.get(r.benefit_id, r.benefit_id),
                           "trigger": r.trigger, "realizable": float(r.realizable),
                           "days_to_reset": int(r.days_to_reset), "reason": r.reason})

        # coverage (protection awareness)
        cov = []
        pc = cy[cy["family"] == "protection"]
        for r in pc.itertuples(index=False):
            if r.latent_coverage > 0:
                cov.append({"benefit_id": r.benefit_id,
                            "label": label.get(r.benefit_id, r.benefit_id),
                            "latent_coverage": float(r.latent_coverage),
                            "expected_value": float(r.expected_protection_value)})

        # per-benefit breakdown (this year, aggregated across periods)
        bens = []
        agg = cl.groupby("benefit_id").agg(
            cap=("cap_eff", "sum"), cap_used=("captured", "sum"),
            face=("face", "sum"), reachable=("reachable", "sum"),
            realizable=("realizable", "sum"), offcard=("offcard_eligible", "sum"),
            # the live period drives cause, enrolment and countdown — aggregating
            # `gap` across periods would blend a resolved cause with a live one
            gap=("gap", "last"), enrolled=("enrolled", "last"),
            period_end=("period_end", "max")).reset_index()
        # NB: every local here is b_-prefixed. `face`/`reachable`/`captured` are
        # the member's summary totals computed above; shadowing one of them here
        # silently rewrites the headline figure with the last benefit's value.
        for r in agg.itertuples(index=False):
            b_cap, b_used = float(r.cap), float(r.cap_used)
            b_face, b_reach = float(r.face), float(r.reachable)
            b_offcard, b_gap = float(r.offcard), str(r.gap)
            b_enrolled = bool(r.enrolled)
            if b_face <= 0.005:
                b_gap = "none"
            b_days = (r.period_end.date() - AS_OF).days if pd.notna(r.period_end) else None
            bens.append({"benefit_id": r.benefit_id,
                         "label": label.get(r.benefit_id, r.benefit_id),
                         "family": fam_of.get(r.benefit_id, "credit"),
                         "cap": round(b_cap, 2),
                         "captured": round(b_used, 2),
                         "face": round(b_face, 2),
                         "reachable": round(b_reach, 2),
                         "realizable": round(float(r.realizable), 2),
                         "gap": b_gap,
                         "enrolled": b_enrolled,
                         "offcard_eligible": round(b_offcard, 2),
                         "reset": reset_of.get(r.benefit_id, ""),
                         "days_to_reset": b_days,
                         "evidence": _evidence(b_gap, b_face, b_reach, b_offcard,
                                               b_enrolled, b_cap, b_used)})

        payload = {
            "member_id": mid, "tier": mrow.tier,
            "annual_fee": fee_of.get(mrow.tier, 0), "as_of": AS_OF.isoformat(),
            "summary": {
                "entitled_ytd": round(entitled, 2), "captured_ytd": round(captured, 2),
                "capture_rate": round(captured / entitled, 3) if entitled else 0.0,
                "face_leakage": round(face, 2), "reachable": round(reachable, 2),
                "realizable": round(realizable, 2),
                # credit-only, so entitled >= face >= reachable >= realizable holds
                "credit": {
                    "entitled": round(float(cr["cap_eff"].sum()), 2),
                    "captured": round(float(cr["captured"].sum()), 2),
                    "face": round(float(cr["face"].sum()), 2),
                    "reachable": round(float(cr["reachable"].sum()), 2),
                    "realizable": round(float(cr["realizable"].sum()), 2),
                },
                # visits, not dollars — `captured` here is a visit count
                "lounge": {
                    "visits": int(lg["captured"].sum()),
                    "face": round(float(lg["face"].sum()), 2),
                    "reachable": round(float(lg["reachable"].sum()), 2),
                    "realizable": round(float(lg["realizable"].sum()), 2),
                },
            },
            "top_nudges": tn, "coverage": cov,
            "benefits": sorted(bens, key=lambda x: -x["reachable"]),
        }
        with open(MEMBERS_DIR / f"{mid}.json", "w", encoding="utf-8") as fh:
            json.dump(payload, fh)
        written += 1
    return written


if __name__ == "__main__":
    run()
