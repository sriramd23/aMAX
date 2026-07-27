"""Invariants on the per-member JSON the dashboard reads.

These exist because the member view shows the summary totals in the hero and the
per-benefit rows in the table directly below them. If the two disagree, nobody
gets an exception — the page just prints two numbers that contradict each other,
in front of whoever is watching the demo.

The shadowing guard is not hypothetical: `face` was once both the member's
summary total and a per-benefit loop variable in `write_member_payloads`, so the
headline face leakage silently became the last benefit's face.
"""
from __future__ import annotations

import json

import pytest

from engine.paths import MEMBERS_DIR

REQUIRED_BENEFIT_KEYS = {
    "benefit_id", "label", "family", "cap", "captured", "face", "reachable",
    "realizable", "gap", "enrolled", "offcard_eligible", "reset",
    "days_to_reset", "evidence",
}
VALID_GAPS = {"awareness", "access", "mismatch", "none"}


def _sample(n=40):
    paths = sorted(MEMBERS_DIR.glob("*.json"))
    if not paths:
        pytest.skip("no member payloads — run `python run.py build` first")
    step = max(1, len(paths) // n)
    return paths[::step][:n]


@pytest.fixture(scope="module")
def payloads():
    return [json.loads(p.read_text(encoding="utf-8")) for p in _sample()]


def test_summary_totals_match_the_benefit_rows(payloads):
    """The hero figures must be the sum of the table beneath them."""
    for m in payloads:
        s, bens = m["summary"], m["benefits"]
        for key, field in (("face_leakage", "face"), ("reachable", "reachable"),
                           ("realizable", "realizable")):
            rows = round(sum(b[field] for b in bens), 2)
            assert rows == pytest.approx(s[key], abs=0.02), (
                f"{m['member_id']}: summary.{key}={s[key]} but the benefit rows "
                f"sum to {rows} — a summary total was probably shadowed")


def test_three_tiers_are_ordered(payloads):
    """Realizable <= reachable <= face, per row and in the summary."""
    for m in payloads:
        s = m["summary"]
        assert s["realizable"] <= s["reachable"] + 0.02, m["member_id"]
        assert s["reachable"] <= s["face_leakage"] + 0.02, m["member_id"]
        for b in m["benefits"]:
            assert b["realizable"] <= b["reachable"] + 0.02, (m["member_id"], b["benefit_id"])
            assert b["reachable"] <= b["face"] + 0.02, (m["member_id"], b["benefit_id"])


def test_credit_only_block_is_a_monotone_waterfall(payloads):
    """The member view draws Entitled -> Captured -> Face -> Reachable ->
    Realisable as descending bars. Lounge access has no dollar cap, so mixing it
    in makes Face exceed Entitled and the chart steps up instead of down."""
    for m in payloads:
        c = m["summary"]["credit"]
        assert c["face"] <= c["entitled"] + 0.02, m["member_id"]
        assert c["reachable"] <= c["face"] + 0.02, m["member_id"]
        assert c["realizable"] <= c["reachable"] + 0.02, m["member_id"]
        assert c["captured"] <= c["entitled"] + 0.02, m["member_id"]


def test_credit_and_lounge_split_reconciles_to_the_totals(payloads):
    for m in payloads:
        s = m["summary"]
        for key, field in (("face_leakage", "face"), ("reachable", "reachable"),
                           ("realizable", "realizable")):
            parts = round(s["credit"][field] + s["lounge"][field], 2)
            assert parts == pytest.approx(s[key], abs=0.02), (m["member_id"], key)


def test_benefit_rows_carry_every_field_the_dashboard_reads(payloads):
    for m in payloads:
        for b in m["benefits"]:
            missing = REQUIRED_BENEFIT_KEYS - set(b)
            assert not missing, f"{m['member_id']}/{b.get('benefit_id')}: missing {missing}"
            assert b["gap"] in VALID_GAPS, b["gap"]


def test_fully_drawn_rows_are_labelled_none_not_a_gap(payloads):
    """A benefit with nothing left has no cause — colouring it as a gap would
    put a red dot next to a row the member actually got right."""
    for m in payloads:
        for b in m["benefits"]:
            if b["face"] <= 0.005:
                assert b["gap"] == "none", (m["member_id"], b["benefit_id"], b["gap"])


def test_wrong_card_claim_only_appears_with_observed_offcard_spend(payloads):
    """The 'settled on another card' sentence is an evidence claim. It may only
    appear when off-card eligible spend was actually observed."""
    for m in payloads:
        for b in m["benefits"]:
            if "settled on another card" in b["evidence"]:
                assert b["offcard_eligible"] > 0, (m["member_id"], b["benefit_id"])


def test_evidence_never_uses_loss_language(payloads):
    """Tone rule, enforced where the string is built rather than in the frontend."""
    banned = ("wasted", "you lost", "lost value", "forfeited", "squandered")
    for m in payloads:
        for b in m["benefits"]:
            low = b["evidence"].lower()
            for word in banned:
                assert word not in low, (m["member_id"], b["benefit_id"], word)


def test_nudges_are_capped_by_the_fatigue_budget(payloads):
    for m in payloads:
        assert len(m["top_nudges"]) <= 3, m["member_id"]


def test_mismatch_members_are_not_nudged(payloads):
    """Mismatch routes to the product team, never to the member's feed."""
    for m in payloads:
        mismatched = {b["benefit_id"] for b in m["benefits"] if b["gap"] == "mismatch"}
        nudged = {n["benefit_id"] for n in m["top_nudges"]}
        assert not (mismatched & nudged), (m["member_id"], mismatched & nudged)
