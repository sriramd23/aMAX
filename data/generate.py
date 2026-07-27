"""Synthetic data generator with a KNOWN generative truth.

Because we control the data-generating process, we can score our own estimator
against ground truth (truth.parquet) — the credibility anchor few hackathon
teams have. Everything is seeded and deterministic.

Behavioural archetypes drive category engagement, on-card routing, enrollment
completion, redemption, flights/lounge use, and a 4-segment nudge-response
label (persuadables / sure-things / lost-causes / sleeping-dogs).

Outputs (to artifacts/):
    members.parquet         member_id, tier, tenure_months, enroll_date, archetype, segment, ...
    transactions.parquet    txn_id, member_id, ts, raw_descriptor, mcc, amount, tender_on_card, geo, true_token
    redemptions.parquet     member_id, benefit_id, ts, amount, channel   (what was actually captured)
    flights.parquet         member_id, ts, origin, dest, airline, layover_min, delayed
    lounge_swipes.parquet   member_id, ts, airport, program
    truth.parquet           per member x benefit x period ground-truth leakage tiers (HOLDOUT)

Run:  python -m data.generate --members 5000 --seed 7
"""
from __future__ import annotations

import argparse
from datetime import date, timedelta

import numpy as np
import pandas as pd

from data.calibration import load as load_calibration
from engine.catalog import load_catalog
from engine.merchants import BY_TOKEN, CATALOG, merchant
from engine.paths import (ARTIFACTS, ENROLLMENTS, FLIGHTS, LOUNGE_SWIPES,
                          MEMBERS, REDEMPTIONS, TRANSACTIONS, TRUTH, ensure_dirs)
from engine.period import period_bounds, period_key, proration_factor
from engine.window import AS_OF, WINDOW_START, periods_in_window

# --------------------------------------------------------------------------- #
# simulation window (constants live in engine/window.py)
# --------------------------------------------------------------------------- #
GEOS = ["NY", "CA", "IL", "TX", "FL", "WA", "MA", "GA", "CO", "AZ"]

# airport day-pass rates (lounge shadow price)
AIRPORTS = {
    "JFK": 79, "LAX": 65, "ORD": 59, "ATL": 59, "SFO": 69,
    "DFW": 59, "MIA": 65, "SEA": 55, "BOS": 60, "DEN": 55,
}
AIRLINE_TOKENS = ["delta_air", "united_air", "american_air", "jetblue_air"]

# --------------------------------------------------------------------------- #
# nudge-response segments (uplift framing: base vs nudged redemption prob)
# --------------------------------------------------------------------------- #
SEGMENTS = {
    "persuadable":  {"base": 0.15, "nudge": 0.65},   # big positive uplift
    "sure_thing":   {"base": 0.85, "nudge": 0.90},   # high level, tiny uplift
    "lost_cause":   {"base": 0.03, "nudge": 0.06},   # nothing moves them
    "sleeping_dog": {"base": 0.40, "nudge": 0.20},   # nudging BACKFIRES
}

# --------------------------------------------------------------------------- #
# archetypes
# --------------------------------------------------------------------------- #
CATS = ["dining", "hotel", "travel", "streaming", "rideshare",
        "retail", "transit", "grocery", "wireless", "electronics"]

ARCHETYPES = {
    "optimizer": {
        "weight": 0.12, "on_card": 0.90, "enroll": 0.95, "lounge_use": 0.80,
        "flights_yr": 8, "seg": (0.20, 0.70, 0.05, 0.05),
        "tier": (0.45, 0.35, 0.20),
        "aff": dict(dining=.8, hotel=.5, travel=.7, streaming=.7, rideshare=.7,
                    retail=.6, transit=.3, grocery=.6, wireless=.9, electronics=.3)},
    "frequent_traveler": {
        "weight": 0.15, "on_card": 0.80, "enroll": 0.80, "lounge_use": 0.75,
        "flights_yr": 16, "seg": (0.35, 0.45, 0.10, 0.10),
        "tier": (0.70, 0.20, 0.10),
        "aff": dict(dining=.6, hotel=.8, travel=.95, streaming=.4, rideshare=.6,
                    retail=.4, transit=.2, grocery=.4, wireless=.9, electronics=.3)},
    "urban_foodie": {
        "weight": 0.18, "on_card": 0.60, "enroll": 0.60, "lounge_use": 0.30,
        "flights_yr": 2, "seg": (0.45, 0.30, 0.15, 0.10),
        "tier": (0.35, 0.40, 0.25),
        "aff": dict(dining=.95, hotel=.2, travel=.25, streaming=.8, rideshare=.85,
                    retail=.5, transit=.6, grocery=.6, wireless=.9, electronics=.3)},
    "dormant": {
        "weight": 0.20, "on_card": 0.30, "enroll": 0.20, "lounge_use": 0.10,
        "flights_yr": 1, "seg": (0.15, 0.05, 0.70, 0.10),
        "tier": (0.30, 0.35, 0.35),
        "aff": dict(dining=.2, hotel=.05, travel=.1, streaming=.3, rideshare=.2,
                    retail=.2, transit=.15, grocery=.3, wireless=.8, electronics=.15)},
    "unaware_but_eligible": {
        "weight": 0.20, "on_card": 0.45, "enroll": 0.30, "lounge_use": 0.20,
        "flights_yr": 3, "seg": (0.60, 0.10, 0.15, 0.15),
        "tier": (0.40, 0.35, 0.25),
        "aff": dict(dining=.7, hotel=.4, travel=.5, streaming=.6, rideshare=.6,
                    retail=.5, transit=.4, grocery=.5, wireless=.85, electronics=.3)},
    "mismatched": {   # holds a travel card, never travels
        "weight": 0.15, "on_card": 0.60, "enroll": 0.55, "lounge_use": 0.15,
        "flights_yr": 0.3, "seg": (0.30, 0.20, 0.35, 0.15),
        "tier": (0.70, 0.30, 0.00),
        "aff": dict(dining=.6, hotel=.05, travel=.05, streaming=.6, rideshare=.5,
                    retail=.6, transit=.5, grocery=.6, wireless=.85, electronics=.35)},
}
ARCH_NAMES = list(ARCHETYPES)
ARCH_WEIGHTS = np.array([ARCHETYPES[a]["weight"] for a in ARCH_NAMES])
ARCH_WEIGHTS = ARCH_WEIGHTS / ARCH_WEIGHTS.sum()
SEG_NAMES = list(SEGMENTS)


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def benefit_category(benefit) -> str:
    """Primary spend category of a credit benefit (from its merchant tokens)."""
    for tok in benefit.predicate.get("merchant_set", []):
        if tok in BY_TOKEN:
            return BY_TOKEN[tok].category
    return "retail"


def render_descriptor(token: str, rng: np.random.Generator) -> str:
    m = merchant(token)
    tmpl = rng.choice(m.descriptor_templates)
    n = str(rng.integers(1000, 99999999))
    g = rng.choice(GEOS)
    name = rng.choice(["BISTRO", "OSTERIA", "BRASSERIE", "TAVERNA", "KITCHEN 21",
                       "THE TABLE", "MARLOW", "GRAMERCY"])
    return tmpl.replace("{n}", n).replace("{g}", g).replace("{name}", name)


def rand_ts_in(rng, start: date, end: date) -> date:
    lo = max(start, WINDOW_START)
    hi = min(end, AS_OF)
    span = max((hi - lo).days, 1)
    return lo + timedelta(days=int(rng.integers(0, span)))


# --------------------------------------------------------------------------- #
# main generation
# --------------------------------------------------------------------------- #
def generate(n_members: int, seed: int):
    rng = np.random.default_rng(seed)
    cat = load_catalog()
    CAL = load_calibration()          # empirical profile if fitted, else defaults
    ensure_dirs()

    members, txns, redemptions, flights, lounge, truth = [], [], [], [], [], []
    enrollments = []
    txn_id = 0

    for mid in range(n_members):
        member_id = f"M{mid:06d}"
        arch = rng.choice(ARCH_NAMES, p=ARCH_WEIGHTS)
        a = ARCHETYPES[arch]
        tier = rng.choice(["platinum", "gold", "everyday"], p=np.array(a["tier"]))
        segment = rng.choice(SEG_NAMES, p=np.array(a["seg"]))
        seg = SEGMENTS[segment]

        tenure = int(rng.integers(3, 61))
        enroll_date = AS_OF - timedelta(days=int(tenure * 30.44))
        carrier_on_card = rng.random() < a["aff"]["wireless"]
        medallion = (arch == "frequent_traveler" and rng.random() < 0.6)

        members.append(dict(
            member_id=member_id, tier=tier, tenure_months=tenure,
            enroll_date=enroll_date, archetype=arch, segment=segment,
            carrier_on_card=carrier_on_card, medallion=medallion,
            p_redeem_base=seg["base"], p_redeem_nudge=seg["nudge"]))

        tier_benefits = cat.for_tier(tier)

        # ---- monthly NOISE transactions (force the mapper to abstain/classify)
        # Volume, category mix and amounts follow config/calibration.json when a
        # real dataset has been fitted (scripts/calibrate.py); otherwise they
        # fall back to the hand-chosen defaults below.
        noise_tokens = CAL.noise_tokens()
        month = WINDOW_START
        while month < AS_OF:
            n_noise = CAL.noise_count(rng, month.month)
            for _ in range(n_noise):
                tok = CAL.pick_noise_token(rng, noise_tokens)
                m = merchant(tok)
                txn_id += 1
                txns.append(dict(
                    txn_id=txn_id, member_id=member_id,
                    ts=rand_ts_in(rng, month, (month.replace(day=1) +
                                  timedelta(days=32)).replace(day=1)),
                    raw_descriptor=render_descriptor(tok, rng), mcc=m.mcc,
                    amount=CAL.amount(rng, m.category),
                    tender_on_card=True, geo=str(rng.choice(GEOS)), true_token=tok))
            month = (month.replace(day=1) + timedelta(days=32)).replace(day=1)

        # ---- CREDIT benefits: capture / leakage generative model
        for b in tier_benefits:
            if b.family != "credit":
                continue
            bcat = benefit_category(b)
            affinity = a["aff"].get(bcat, 0.1)
            enrolled = (not b.enrollment_required) or (rng.random() < a["enroll"])
            enrollments.append(dict(member_id=member_id, benefit_id=b.id,
                                    enrolled=enrolled,
                                    enrollment_required=b.enrollment_required))
            merch_tokens = [t for t in b.predicate.get("merchant_set", []) if t in BY_TOKEN]
            if not merch_tokens:
                continue

            for pk, pstart, pend, rep in periods_in_window(b.reset_rule, enroll_date):
                prorate = proration_factor(b.reset_rule, enroll_date, rep)
                cap_eff = float(b.amount_cap) * prorate
                if cap_eff <= 0:
                    continue

                engaged = rng.random() < affinity
                oncard_elig = offcard_elig = 0.0
                captured = 0.0
                if engaged:
                    desire = cap_eff * float(rng.uniform(0.3, 1.5))
                    oncard_share = float(np.clip(rng.normal(a["on_card"], 0.15), 0.05, 0.98))
                    oncard_elig = desire * oncard_share
                    offcard_elig = desire * (1 - oncard_share)
                    if enrolled:
                        captured = min(oncard_elig, cap_eff)

                    # emit on-card eligible transactions (1-3)
                    remaining = oncard_elig
                    for _ in range(int(rng.integers(1, 4))):
                        if remaining <= 1:
                            break
                        amt = min(remaining, float(rng.uniform(5, cap_eff + 20)))
                        remaining -= amt
                        tok = rng.choice(merch_tokens)
                        m = merchant(tok)
                        txn_id += 1
                        txns.append(dict(
                            txn_id=txn_id, member_id=member_id,
                            ts=rand_ts_in(rng, pstart, pend),
                            raw_descriptor=render_descriptor(tok, rng), mcc=m.mcc,
                            amount=round(amt, 2), tender_on_card=True,
                            geo=str(rng.choice(GEOS)), true_token=tok))

                    # emit a subset of OFF-card eligible spend (enrichment visibility)
                    if offcard_elig > 5 and rng.random() < 0.5:
                        tok = rng.choice(merch_tokens)
                        m = merchant(tok)
                        txn_id += 1
                        txns.append(dict(
                            txn_id=txn_id, member_id=member_id,
                            ts=rand_ts_in(rng, pstart, pend),
                            raw_descriptor=render_descriptor(tok, rng), mcc=m.mcc,
                            amount=round(offcard_elig, 2), tender_on_card=False,
                            geo=str(rng.choice(GEOS)), true_token=tok))

                    if captured > 0:
                        redemptions.append(dict(
                            member_id=member_id, benefit_id=b.id,
                            ts=rand_ts_in(rng, pstart, pend),
                            amount=round(captured, 2), channel="statement_credit"))

                # ---- ground truth tiers
                true_face = cap_eff - captured
                reach_pot = min(oncard_elig + offcard_elig, cap_eff)
                true_reach = max(0.0, reach_pot - captured)
                true_realizable = seg["nudge"] * true_reach
                if not engaged:
                    gap = "mismatch"
                elif b.enrollment_required and not enrolled:
                    gap = "access"
                else:
                    gap = "awareness"

                truth.append(dict(
                    member_id=member_id, benefit_id=b.id, period_key=pk,
                    family="credit", tier=tier, archetype=arch, segment=segment,
                    cap_eff=round(cap_eff, 2), captured=round(captured, 2),
                    oncard_eligible=round(oncard_elig, 2),
                    offcard_eligible=round(offcard_elig, 2),
                    engaged=engaged, enrolled=enrolled, gap=gap,
                    redeemed=captured > 0,
                    true_face=round(true_face, 2),
                    true_reachable=round(true_reach, 2),
                    true_realizable=round(true_realizable, 2),
                    latent_coverage=0.0, expected_protection_value=0.0))

        # ---- FLIGHTS + LOUNGE (shadow-price family)
        n_flights = int(rng.poisson(max(a["flights_yr"] * 1.5, 0.1)))
        member_flights = []
        delayed_by_year: dict[int, int] = {}       # feeds trip-delay coverage
        for _ in range(n_flights):
            ts = rand_ts_in(rng, WINDOW_START, AS_OF)
            origin, dest = rng.choice(list(AIRPORTS), size=2, replace=False)
            airline = rng.choice(AIRLINE_TOKENS)
            layover = int(rng.choice([40, 75, 110, 150, 240], p=[.25, .2, .25, .2, .1]))
            delayed = rng.random() < 0.18
            if delayed:
                delayed_by_year[ts.year] = delayed_by_year.get(ts.year, 0) + 1
            flights.append(dict(member_id=member_id, ts=ts, origin=origin, dest=dest,
                                airline=airline, layover_min=layover, delayed=delayed))
            member_flights.append((ts, origin, airline, layover))
            # a small airline incidental-fee transaction sometimes (baggage/seat)
            if rng.random() < 0.35:
                m = merchant(airline)
                txn_id += 1
                txns.append(dict(
                    txn_id=txn_id, member_id=member_id, ts=ts,
                    raw_descriptor=render_descriptor(airline, rng), mcc=m.mcc,
                    amount=round(float(rng.uniform(30, 90)), 2), tender_on_card=True,
                    geo=str(rng.choice(GEOS)), true_token=airline))

        # lounge missed-visit accounting per lounge benefit
        for b in tier_benefits:
            if b.family != "lounge":
                continue
            # eligible opportunities = flights with a >=90min window at an airport w/ lounge
            opps = [(ts, origin) for (ts, origin, airline, lay) in member_flights
                    if lay >= 90 and origin in AIRPORTS]
            if b.lounge.get("program") == "delta_skyclub":
                opps = [(ts, o) for (ts, o, air, lay) in
                        [(t, o, air, lay) for (t, o, air, lay) in member_flights]
                        if air == "delta_air" and lay >= 90 and o in AIRPORTS]
            visits_cap = b.lounge.get("visits_cap")
            # lounge programs can require activation too (Priority Pass Select).
            # Unenrolled members still lose the value, but the gap is ACCESS.
            l_enrolled = ((not b.enrollment_required)
                          or (rng.random() < a["enroll"]))
            enrollments.append(dict(member_id=member_id, benefit_id=b.id,
                                    enrolled=l_enrolled,
                                    enrollment_required=b.enrollment_required))
            per_period = {}
            for ts, origin in opps:
                pk = period_key(b.reset_rule, ts, enroll_date)
                per_period.setdefault(pk, []).append((ts, origin))
            for pk, opplist in per_period.items():
                used, missed_value, missed_ct = 0, 0.0, 0
                for ts, origin in opplist:
                    if visits_cap is not None and used >= visits_cap:
                        break
                    day_pass = b.lounge.get("value_per_visit") or AIRPORTS[origin]
                    if rng.random() < a["lounge_use"]:
                        used += 1
                        lounge.append(dict(member_id=member_id, ts=ts, airport=origin,
                                           program=b.lounge.get("program")))
                    else:
                        missed_ct += 1
                        missed_value += day_pass
                if missed_ct == 0 and used == 0:
                    continue
                true_face = missed_value
                true_reach = missed_value            # behaviour exists -> fully reachable
                true_realizable = seg["nudge"] * true_reach
                truth.append(dict(
                    member_id=member_id, benefit_id=b.id, period_key=pk,
                    family="lounge", tier=tier, archetype=arch, segment=segment,
                    cap_eff=0.0, captured=float(used), oncard_eligible=0.0,
                    offcard_eligible=0.0, engaged=len(opplist) > 0,
                    enrolled=l_enrolled,
                    gap=("mismatch" if true_reach <= 0 else
                         ("awareness" if l_enrolled else "access")),
                    redeemed=used > 0,
                    true_face=round(true_face, 2), true_reachable=round(true_reach, 2),
                    true_realizable=round(true_realizable, 2),
                    latent_coverage=0.0, expected_protection_value=0.0))

        # ---- LARGE-TICKET purchases (protection triggers)
        n_big = int(rng.poisson(a["aff"]["electronics"] * 2))
        big_by_year = {}
        for _ in range(n_big):
            ts = rand_ts_in(rng, WINDOW_START, AS_OF)
            tok = rng.choice(["best_buy", "apple_store", "home_depot"])
            m = merchant(tok)
            amt = round(float(rng.uniform(220, 1800)), 2)
            txn_id += 1
            txns.append(dict(txn_id=txn_id, member_id=member_id, ts=ts,
                             raw_descriptor=render_descriptor(tok, rng), mcc=m.mcc,
                             amount=amt, tender_on_card=True, geo=str(rng.choice(GEOS)),
                             true_token=tok))
            big_by_year.setdefault(ts.year, []).append(amt)

        # ---- PROTECTION benefits (contingent value, latent coverage)
        for b in tier_benefits:
            if b.family != "protection":
                continue
            c = b.contingent
            for yr in range(WINDOW_START.year, AS_OF.year + 1):
                pk = str(yr)
                trigger = c["trigger"]
                if trigger == "large_ticket":
                    items = [x for x in big_by_year.get(yr, []) if x >= c.get("min_amount", 0)]
                    latent = float(sum(min(x, c["coverage_cap"]) for x in items))
                    exp_val = (c["event_prob"] * c["expected_payout_frac"] * latent
                               * (1 - c["claim_rate"]))
                elif trigger == "carrier_bill_on_card":
                    if not carrier_on_card:
                        continue
                    latent = float(c["coverage_cap"])
                    exp_val = (c["event_prob"] * c["expected_payout_frac"] * latent
                               * (1 - c["claim_rate"]))
                elif trigger == "flight_delayed":
                    # coverage is gated by an actual delay event, not by spend
                    latent = float(delayed_by_year.get(yr, 0)) * float(c["coverage_cap"])
                    exp_val = (c["event_prob"] * c["expected_payout_frac"] * latent
                               * (1 - c["claim_rate"]))
                else:
                    continue
                if latent <= 0:
                    continue
                truth.append(dict(
                    member_id=member_id, benefit_id=b.id, period_key=pk,
                    family="protection", tier=tier, archetype=arch, segment=segment,
                    cap_eff=0.0, captured=0.0, oncard_eligible=0.0, offcard_eligible=0.0,
                    engaged=True, enrolled=True, gap="awareness", redeemed=False,
                    true_face=0.0, true_reachable=0.0, true_realizable=0.0,
                    latent_coverage=round(latent, 2),
                    expected_protection_value=round(exp_val, 2)))

    # -------- write tables
    df_members = pd.DataFrame(members)
    df_txns = pd.DataFrame(txns)
    df_red = pd.DataFrame(redemptions)
    df_enroll = pd.DataFrame(enrollments)
    df_flights = pd.DataFrame(flights)
    df_lounge = pd.DataFrame(lounge)
    df_truth = pd.DataFrame(truth)

    for df in (df_members, df_txns, df_red, df_enroll, df_flights, df_lounge, df_truth):
        for col in df.columns:
            if df[col].dtype == object and df[col].map(lambda x: isinstance(x, date)).any():
                df[col] = pd.to_datetime(df[col])

    df_members.to_parquet(MEMBERS, index=False)
    df_txns.to_parquet(TRANSACTIONS, index=False)
    df_red.to_parquet(REDEMPTIONS, index=False)
    df_enroll.to_parquet(ENROLLMENTS, index=False)
    df_flights.to_parquet(FLIGHTS, index=False)
    df_lounge.to_parquet(LOUNGE_SWIPES, index=False)
    df_truth.to_parquet(TRUTH, index=False)

    print(f"members={len(df_members):,}  transactions={len(df_txns):,}  "
          f"redemptions={len(df_red):,}  flights={len(df_flights):,}  "
          f"lounge_swipes={len(df_lounge):,}  truth_rows={len(df_truth):,}")
    print(f"  archetype mix: {df_members['archetype'].value_counts().to_dict()}")
    print(f"  tier mix:      {df_members['tier'].value_counts().to_dict()}")
    print(f"  written to {ARTIFACTS}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--members", type=int, default=5000)
    ap.add_argument("--seed", type=int, default=7)
    args = ap.parse_args()
    generate(args.members, args.seed)
