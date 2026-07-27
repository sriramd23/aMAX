"""Tests for rules that are DECLARED in benefits.yaml being HONOURED by the engine.

Each of these locks in a defect class where the YAML promised something the
valuation code silently ignored — the failure mode is not a crash but a wrong
dollar figure, so only a test catches it.
"""
from datetime import date

import pandas as pd
import pytest

from engine.catalog import load_catalog
from engine.valuation import value_lounge, value_protection
from engine.window import AS_OF


@pytest.fixture(scope="module")
def cat():
    return load_catalog()


def _members(tier="platinum", carrier=True):
    return pd.DataFrame([dict(member_id="M1", tier=tier, tenure_months=24,
                              enroll_date=pd.Timestamp("2023-01-01"),
                              carrier_on_card=carrier, medallion=True)])


def _flights(n, airport="JFK", airline="delta_air", layover=120, delayed=False,
             year=2025):
    return pd.DataFrame([
        dict(member_id="M1", ts=pd.Timestamp(year, 3, 1) + pd.Timedelta(days=i),
             origin=airport, dest="LAX", airline=airline,
             layover_min=layover, delayed=delayed)
        for i in range(n)])


def _enroll(benefit_id, enrolled):
    return pd.DataFrame([dict(member_id="M1", benefit_id=benefit_id,
                              enrolled=enrolled, enrollment_required=True)])


# --------------------------------------------------------------------------- #
# every configured contingent trigger must be implemented
# --------------------------------------------------------------------------- #
def test_every_declared_contingent_trigger_is_implemented(cat):
    """A trigger present in YAML but absent from value_protection() silently
    values that whole benefit at zero. Enumerate rather than hard-code."""
    implemented = {"large_ticket", "carrier_bill_on_card", "flight_delayed"}
    declared = {b.contingent["trigger"] for b in cat.benefits
                if b.family == "protection"}
    assert declared <= implemented, f"unimplemented trigger(s): {declared - implemented}"


def test_trip_delay_scales_with_delayed_flights(cat):
    """plat_trip_delay is gated by an actual delay event, not by spend."""
    txns = pd.DataFrame([dict(member_id="M1", ts=pd.Timestamp("2025-03-01"),
                              mcc=5812, amount=40.0)])
    two = value_protection(_members(), txns, cat,
                           flights=_flights(2, delayed=True))
    row = two[two["benefit_id"] == "plat_trip_delay"]
    assert len(row) == 1
    cap = cat.by_id("plat_trip_delay").contingent["coverage_cap"]
    assert row["latent_coverage"].iloc[0] == pytest.approx(2 * cap)


def test_trip_delay_absent_when_no_flight_was_delayed(cat):
    txns = pd.DataFrame([dict(member_id="M1", ts=pd.Timestamp("2025-03-01"),
                              mcc=5812, amount=40.0)])
    out = value_protection(_members(), txns, cat,
                           flights=_flights(3, delayed=False))
    assert out[out["benefit_id"] == "plat_trip_delay"].empty


# --------------------------------------------------------------------------- #
# lounge: a hard visit cap bounds entitlement
# --------------------------------------------------------------------------- #
def test_lounge_visit_cap_bounds_missed_visits(cat):
    """Delta Sky Club is capped at 10 visits/Medallion year. Opportunity 11+
    was never owed, so it cannot be counted as a missed visit."""
    b = cat.by_id("plat_lounge_delta_skyclub")
    cap = int(b.lounge["visits_cap"])
    swipes = pd.DataFrame(columns=["member_id", "ts", "airport", "program"])
    out = value_lounge(_members(), _flights(cap + 8), swipes, cat)
    row = out[out["benefit_id"] == "plat_lounge_delta_skyclub"]
    assert len(row) == 1
    # face is capped at cap x per-visit value, not (cap + 8) x value
    assert row["face"].iloc[0] == pytest.approx(cap * b.lounge["value_per_visit"])


def test_lounge_used_visits_reduce_missed(cat):
    b = cat.by_id("plat_lounge_delta_skyclub")
    swipes = pd.DataFrame([
        dict(member_id="M1", ts=pd.Timestamp(2025, 3, 1) + pd.Timedelta(days=i),
             airport="JFK", program="delta_skyclub") for i in range(3)])
    out = value_lounge(_members(), _flights(5), swipes, cat)
    row = out[out["benefit_id"] == "plat_lounge_delta_skyclub"]
    assert row["face"].iloc[0] == pytest.approx(2 * b.lounge["value_per_visit"])


# --------------------------------------------------------------------------- #
# lounge: enrollment-required programs produce an ACCESS gap, not awareness
# --------------------------------------------------------------------------- #
def test_unenrolled_lounge_is_an_access_gap(cat):
    swipes = pd.DataFrame(columns=["member_id", "ts", "airport", "program"])
    flights = _flights(2, airline="united_air")     # priority pass, not Delta
    out = value_lounge(_members(), flights, swipes, cat,
                       enrollments=_enroll("plat_lounge_priority_pass", False))
    row = out[out["benefit_id"] == "plat_lounge_priority_pass"]
    assert len(row) == 1
    assert row["gap"].iloc[0] == "access"
    assert not bool(row["enrolled"].iloc[0])
    # the value is still lost — only the CAUSE (and therefore owner) differs
    assert row["face"].iloc[0] > 0


def test_enrolled_lounge_is_an_awareness_gap(cat):
    swipes = pd.DataFrame(columns=["member_id", "ts", "airport", "program"])
    out = value_lounge(_members(), _flights(2, airline="united_air"), swipes, cat,
                       enrollments=_enroll("plat_lounge_priority_pass", True))
    row = out[out["benefit_id"] == "plat_lounge_priority_pass"]
    assert row["gap"].iloc[0] == "awareness"


# --------------------------------------------------------------------------- #
# period/deadline coherence — the state row must carry its own window
# --------------------------------------------------------------------------- #
def test_lounge_rows_carry_their_own_period_end(cat):
    swipes = pd.DataFrame(columns=["member_id", "ts", "airport", "program"])
    out = value_lounge(_members(), _flights(2), swipes, cat)
    assert "period_end" in out.columns
    for r in out.itertuples(index=False):
        assert r.period_end > r.period_start


def test_as_of_is_mid_period_for_every_reset_kind():
    """AS_OF on a period boundary pairs a closed period's dollars with the next
    period's deadline. Every reset kind's newest period must still be open."""
    from engine.window import periods_in_window
    rules = [
        {"kind": "monthly", "anchor": "calendar"},
        {"kind": "calendar_year", "anchor": "calendar"},
        {"kind": "medallion_year", "anchor": "calendar"},
        {"kind": "semiannual", "anchor": "enroll_date"},
    ]
    for rule in rules:
        periods = periods_in_window(rule, date(2023, 3, 1))
        _, _, end, _ = periods[-1]
        assert end > AS_OF, f"{rule['kind']} newest period already closed at AS_OF"
