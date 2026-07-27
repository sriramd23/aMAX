"""Three-tier valuation — the anchor of the whole submission.

Per member x benefit x period, three numbers with three different mathematics:

  FACE       = cap_eff - captured                     (deterministic; entitlement lost)
  REACHABLE  = optimal_fill(eligible_spend) - captured (what their OWN behaviour
               could have captured with correct routing / enrollment)
  REALIZABLE = P(redeem | nudge) * REACHABLE           (behaviourally honest;
               P filled by the propensity model in build.py)

Face leakage is further decomposed for the issuer view into:
  awareness gap  — eligible, has behaviour, under-captured
  access gap     — enrollment required and not enrolled
  mismatch       — no eligible behaviour at all (wrong product -> product team)

Three benefit families are valued differently:
  credit     -> the tiers above, using the redemptions ledger + mapped spend
  lounge     -> shadow price: missed eligible lounge visits x day-pass rate
  protection -> contingent: P(event) x E[payout] x P(no claim); reported as
                LATENT ACTIVE COVERAGE (awareness), never as dollars-lost.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from engine.attribution import best_fill, greedy_fill
from engine.catalog import load_catalog
from engine.period import period_bounds, period_key, proration_factor
from engine.window import AS_OF, periods_in_window

DEFAULT_P_REDEEM = 0.5     # placeholder until the propensity model fills p_redeem
# We observe on-card spend fully but only a fraction of off-card ("wrong card")
# spend via enrichment. Reachable is therefore an INFERENCE: we gross up the
# visible off-card signal by an estimated visibility factor. Calibrated to the
# observed-vs-latent off-card ratio; disclosed as an assumption in the deck.
#
# MEASURED (scripts/eval_valuation.py "observability audit"): observed off-card
# eligible spend is 41% of latent, implying a gross-up of 2.43x. We deliberately
# keep the more CONSERVATIVE 2.0x: this factor feeds Reachable -> Realizable ->
# the number shown to a member, and under-promising is the correct direction to
# err. The consequence is quantified rather than hidden — portfolio reachable
# comes in at $1.43M against a true $1.66M (~14% low). Raising this to 2.43
# would close that gap; we keep the conservative prior on purpose.
OFFCARD_VISIBILITY_GROSSUP = 2.0
LARGE_TICKET_MCCS = {5732, 5200, 5999, 5651, 5310, 5300}  # electronics/retail big-buy
DAYPASS = {"JFK": 79, "LAX": 65, "ORD": 59, "ATL": 59, "SFO": 69,
           "DFW": 59, "MIA": 65, "SEA": 55, "BOS": 60, "DEN": 55}


# --------------------------------------------------------------------------- #
# credit family
# --------------------------------------------------------------------------- #
def _as_date(x):
    return x.date() if hasattr(x, "date") else x


def _pk_series(dates, rule, enroll_dates):
    return [period_key(rule, _as_date(d), _as_date(e))
            for d, e in zip(dates, enroll_dates)]


def value_credits(mapped, members, redemptions, enrollments, catalog):
    cat = catalog
    enroll_date = members.set_index("member_id")["enroll_date"]
    tier_of = members.set_index("member_id")["tier"].to_dict()
    credit_ids = {b.id for b in cat.benefits if b.family == "credit"}

    # ---- eligible spend per member x benefit x period, split by tender
    mc = mapped[mapped["benefit_id"].isin(credit_ids)].copy()
    mc["enroll_date"] = mc["member_id"].map(enroll_date)
    parts = []
    for bid, grp in mc.groupby("benefit_id"):
        rule = cat.by_id(bid).reset_rule
        grp = grp.copy()
        grp["period_key"] = _pk_series(grp["ts"], rule, grp["enroll_date"])
        parts.append(grp[["member_id", "benefit_id", "period_key", "amount",
                          "tender_on_card"]])
    elig = (pd.concat(parts) if parts else
            pd.DataFrame(columns=["member_id", "benefit_id", "period_key",
                                  "amount", "tender_on_card"]))
    on = elig[elig["tender_on_card"]].groupby(
        ["member_id", "benefit_id", "period_key"])["amount"].apply(list)
    off = elig[~elig["tender_on_card"]].groupby(
        ["member_id", "benefit_id", "period_key"])["amount"].apply(list)

    # has_eligible per member x benefit (any period, either tender)
    has_elig = set(map(tuple, elig[["member_id", "benefit_id"]].drop_duplicates().values))

    # ---- captured per member x benefit x period (from redemptions ledger)
    rd = redemptions[redemptions["benefit_id"].isin(credit_ids)].copy()
    if len(rd):
        rd["enroll_date"] = rd["member_id"].map(enroll_date)
        cap_parts = []
        for bid, grp in rd.groupby("benefit_id"):
            rule = cat.by_id(bid).reset_rule
            grp = grp.copy()
            grp["period_key"] = _pk_series(grp["ts"], rule, grp["enroll_date"])
            cap_parts.append(grp[["member_id", "benefit_id", "period_key", "amount"]])
        captured = (pd.concat(cap_parts)
                    .groupby(["member_id", "benefit_id", "period_key"])["amount"].sum())
    else:
        captured = pd.Series(dtype=float)

    enrolled_of = {(m, b): e for m, b, e in
                   enrollments[["member_id", "benefit_id", "enrolled"]].values}
    required_of = {b.id: b.enrollment_required for b in cat.benefits}

    # ---- enumerate the authoritative period grid per member x credit benefit
    rows = []
    for member_id, edate in enroll_date.items():
        tier = tier_of[member_id]
        edate_d = edate.date() if hasattr(edate, "date") else edate
        for b in cat.for_tier(tier):
            if b.family != "credit":
                continue
            he = (member_id, b.id) in has_elig
            enr = bool(enrolled_of.get((member_id, b.id), not b.enrollment_required))
            if not he:
                gap = "mismatch"
            elif b.enrollment_required and not enr:
                gap = "access"
            else:
                gap = "awareness"
            for pk, pstart, pend, rep in periods_in_window(b.reset_rule, edate_d):
                cap_eff = float(b.amount_cap) * proration_factor(
                    b.reset_rule, edate_d, rep)
                if cap_eff <= 0:
                    continue
                on_amts = on.get((member_id, b.id, pk), [])
                off_amts = off.get((member_id, b.id, pk), [])
                cap_amt = float(captured.get((member_id, b.id, pk), 0.0))
                cap_amt = min(cap_amt, cap_eff)
                face = max(0.0, cap_eff - cap_amt)
                # REACHABLE is a soft inference of latent behaviour -> divisible:
                # on-card seen fully, off-card grossed up for invisible spend.
                est_total = sum(on_amts) + OFFCARD_VISIBILITY_GROSSUP * sum(off_amts)
                reach = float(np.clip(min(est_total, cap_eff) - cap_amt, 0.0, face))
                # attribution metric: indivisible knapsack on the REAL on-card
                # eligible transactions -> dollars naive greedy would strand.
                stranded = round(best_fill(on_amts, cap_eff)
                                 - greedy_fill(on_amts, cap_eff), 2)
                rows.append(dict(
                    member_id=member_id, benefit_id=b.id, period_key=pk,
                    period_start=pstart, period_end=pend,
                    family="credit", tier=tier, cap_eff=round(cap_eff, 2),
                    captured=round(cap_amt, 2),
                    eligible_spend=round(sum(on_amts) + sum(off_amts), 2),
                    # split evidence: a "wrong card" nudge may ONLY be triggered by
                    # observed OFF-card eligible spend, never by combined spend.
                    oncard_eligible=round(sum(on_amts), 2),
                    offcard_eligible=round(sum(off_amts), 2),
                    face=round(face, 2), reachable=round(reach, 2),
                    greedy_stranded=stranded, gap=gap, enrolled=enr,
                    has_eligible=he, latent_coverage=0.0,
                    expected_protection_value=0.0))
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# lounge family (shadow price)
# --------------------------------------------------------------------------- #
def value_lounge(members, flights, lounge_swipes, catalog, enrollments=None):
    cat = catalog
    lounge_benefits = [b for b in cat.benefits if b.family == "lounge"]
    if not lounge_benefits or flights.empty:
        return pd.DataFrame()
    enroll_date = members.set_index("member_id")["enroll_date"].to_dict()
    tier_of = members.set_index("member_id")["tier"].to_dict()
    # lounge programs can require activation (Priority Pass Select). An
    # unenrolled member's missed visits are still lost value, but the CAUSE is
    # an access gap, not an awareness gap -> different owner, different fix.
    enrolled_of = ({(m, b): bool(e) for m, b, e in
                    enrollments[["member_id", "benefit_id", "enrolled"]].values}
                   if enrollments is not None else {})

    fl = flights.copy()
    fl["airport"] = fl["origin"]
    swipes_by_member = {m: g for m, g in lounge_swipes.groupby("member_id")} \
        if len(lounge_swipes) else {}

    rows = []
    for member_id, mf in fl.groupby("member_id"):
        tier = tier_of.get(member_id)
        edate = enroll_date[member_id]
        edate_d = edate.date() if hasattr(edate, "date") else edate
        sw = swipes_by_member.get(member_id)
        for b in cat.benefits:
            if b.family != "lounge" or b.tier != tier:
                continue
            prog = b.lounge.get("program")
            elig = mf[(mf["layover_min"] >= 90) & (mf["origin"].isin(DAYPASS))]
            if prog == "delta_skyclub":
                elig = elig[elig["airline"] == "delta_air"]
            if elig.empty:
                continue
            per_visit = b.lounge.get("value_per_visit")
            visits_cap = b.lounge.get("visits_cap")
            enr = bool(enrolled_of.get((member_id, b.id),
                                       not b.enrollment_required))
            elig = elig.copy()
            elig["period_key"] = [period_key(b.reset_rule, _as_date(t), edate_d)
                                  for t in elig["ts"]]
            for pk, grp in elig.groupby("period_key"):
                n_opp = len(grp)
                # a hard visit cap (e.g. 10 Sky Club visits per Medallion year)
                # bounds ENTITLEMENT: opportunities beyond it were never owed.
                if visits_cap is not None:
                    n_opp = min(n_opp, int(visits_cap))
                n_used = 0
                if sw is not None:
                    sw_p = sw[sw["program"] == prog]
                    used_keys = [period_key(b.reset_rule, _as_date(t), edate_d)
                                 for t in sw_p["ts"]]
                    n_used = sum(1 for k in used_keys if k == pk)
                missed = max(0, n_opp - n_used)
                if missed == 0:
                    continue
                val = per_visit if per_visit else float(grp["origin"].map(DAYPASS).mean())
                missed_value = missed * val
                pstart, pend = period_bounds(b.reset_rule,
                                             _as_date(grp["ts"].min()), edate_d)
                rows.append(dict(
                    member_id=member_id, benefit_id=b.id, period_key=pk,
                    period_start=pstart, period_end=pend,
                    family="lounge", tier=tier, cap_eff=0.0, captured=float(n_used),
                    eligible_spend=0.0, oncard_eligible=0.0, offcard_eligible=0.0,
                    face=round(missed_value, 2),
                    reachable=round(missed_value, 2), greedy_stranded=0.0,
                    gap="awareness" if enr else "access", enrolled=enr,
                    has_eligible=True,
                    latent_coverage=0.0, expected_protection_value=0.0))
    return pd.DataFrame(rows)


# --------------------------------------------------------------------------- #
# protection family (contingent; reported as latent coverage / awareness)
# --------------------------------------------------------------------------- #
def value_protection(members, transactions, catalog, flights=None):
    cat = catalog
    prot = [b for b in cat.benefits if b.family == "protection"]
    if not prot:
        return pd.DataFrame()
    tier_of = members.set_index("member_id")["tier"].to_dict()
    carrier_of = (members.set_index("member_id")["carrier_on_card"].to_dict()
                  if "carrier_on_card" in members else {})
    tx = transactions.copy()
    tx["year"] = pd.to_datetime(tx["ts"]).dt.year
    big = tx[(tx["amount"] >= 200) & (tx["mcc"].isin(LARGE_TICKET_MCCS))]
    big_by = {(m, y): g["amount"].tolist()
              for (m, y), g in big.groupby(["member_id", "year"])}
    years = sorted(tx["year"].unique())

    # trip-delay coverage is gated by an ACTUAL delayed-flight event, not by
    # spend. Count delayed flights per member x year from the flights table.
    delayed_by: dict[tuple, int] = {}
    if flights is not None and len(flights) and "delayed" in flights:
        fl = flights.copy()
        fl["year"] = pd.to_datetime(fl["ts"]).dt.year
        delayed_by = {(m, y): int(g["delayed"].sum())
                      for (m, y), g in fl[fl["delayed"]].groupby(
                          ["member_id", "year"])}

    rows = []
    for member_id in members["member_id"]:
        tier = tier_of[member_id]
        carrier_on = bool(carrier_of.get(member_id, False))
        for b in prot:
            if b.tier != tier:
                continue
            c = b.contingent
            for yr in years:
                if c["trigger"] == "large_ticket":
                    items = [x for x in big_by.get((member_id, yr), [])
                             if x >= c.get("min_amount", 0)]
                    latent = float(sum(min(x, c["coverage_cap"]) for x in items))
                elif c["trigger"] == "carrier_bill_on_card":
                    latent = float(c["coverage_cap"]) if carrier_on else 0.0
                elif c["trigger"] == "flight_delayed":
                    n_delayed = delayed_by.get((member_id, yr), 0)
                    latent = float(n_delayed) * float(c["coverage_cap"])
                else:
                    latent = 0.0
                if latent <= 0:
                    continue
                exp = (c["event_prob"] * c["expected_payout_frac"] * latent
                       * (1 - c["claim_rate"]))
                rows.append(dict(
                    member_id=member_id, benefit_id=b.id, period_key=str(yr),
                    period_start=pd.Timestamp(yr, 1, 1).date(),
                    period_end=pd.Timestamp(yr + 1, 1, 1).date(),
                    family="protection", tier=tier, cap_eff=0.0, captured=0.0,
                    eligible_spend=0.0, oncard_eligible=0.0, offcard_eligible=0.0,
                    face=0.0, reachable=0.0, greedy_stranded=0.0,
                    gap="awareness", enrolled=True, has_eligible=True,
                    latent_coverage=round(latent, 2),
                    expected_protection_value=round(exp, 2)))
    return pd.DataFrame(rows)


def value_all(mapped, members, redemptions, enrollments, transactions,
              flights, lounge_swipes, catalog=None):
    cat = catalog or load_catalog()
    credit = value_credits(mapped, members, redemptions, enrollments, cat)
    lounge = value_lounge(members, flights, lounge_swipes, cat, enrollments)
    prot = value_protection(members, transactions, cat, flights)
    state = pd.concat([d for d in (credit, lounge, prot) if not d.empty],
                      ignore_index=True)
    # default realizable until the propensity model fills p_redeem
    state["p_redeem"] = DEFAULT_P_REDEEM
    state["realizable"] = (state["reachable"] * state["p_redeem"]).round(2)
    return state
