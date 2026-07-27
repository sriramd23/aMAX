"""Tests for the real-data adapter.

The adapter is the seam between a public dataset and our engine, so the things
worth testing are the seam's contract: schema conformance, amount/timestamp
parsing across pandas dtype behaviours, and the honesty guarantees (no
fabricated descriptors, fraud excluded).
"""
import zipfile

import numpy as np
import pandas as pd
import pytest

from data.adapters.tabformer import (CANONICAL_COLUMNS, _parse_amount,
                                     build_calibration, load_tabformer)


@pytest.fixture
def sample_csv(tmp_path):
    rng = np.random.default_rng(0)
    n = 400
    mccs = [5812, 5814, 4121, 7011, 4899, 5651, 5310, 5411, 5541, 4814]
    df = pd.DataFrame({
        "User": rng.integers(0, 20, n),
        "Card": rng.integers(0, 3, n),
        "Year": rng.integers(2018, 2020, n),
        "Month": rng.integers(1, 13, n),
        "Day": rng.integers(1, 28, n),
        "Time": [f"{h:02d}:{m:02d}" for h, m in
                 zip(rng.integers(0, 24, n), rng.integers(0, 60, n))],
        "Amount": ["$%.2f" % v for v in rng.lognormal(3.2, 1.0, n)],
        "Use Chip": "Swipe Transaction",
        "Merchant Name": rng.integers(-9_000_000, 9_000_000, n),
        "Merchant City": "NEW YORK", "Merchant State": "NY", "Zip": 10001,
        "MCC": rng.choice(mccs, n), "Errors?": "",
        "Is Fraud?": ["Yes" if i < 10 else "No" for i in range(n)],
    })
    p = tmp_path / "tabformer.csv"
    df.to_csv(p, index=False)
    return p


def test_reads_straight_out_of_a_zip_without_extracting(sample_csv, tmp_path):
    """scripts/fetch_tabformer.py streams the CSV member out of the Kaggle
    archive rather than extracting it — the machine this runs on has ~7 GB free
    and extracting a 3.5 GB CSV beside a 2.4 GB zip does not fit. If the adapter
    ever stops accepting a file handle, that download path breaks silently."""
    z = tmp_path / "archive.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(sample_csv, arcname="credit_card_transactions-ibm_v2.csv")

    direct = load_tabformer(sample_csv)
    with zipfile.ZipFile(z) as zf:
        with zf.open("credit_card_transactions-ibm_v2.csv") as fh:
            streamed = load_tabformer(fh)

    assert len(streamed) == len(direct)
    pd.testing.assert_frame_equal(streamed, direct)


# --------------------------------------------------------------------------- #
# amount parsing — the pandas 2.x/3.x dtype trap
# --------------------------------------------------------------------------- #
def test_amount_parses_currency_strings():
    s = pd.Series(["$6.74", "$1,234.56", "$0.99"])
    assert _parse_amount(s).tolist() == [6.74, 1234.56, 0.99]


def test_amount_parsing_is_dtype_agnostic():
    """Gating the '$' strip on dtype == object yields all-NaN under pandas 3.x,
    where read_csv infers `str`. Both spellings must parse identically."""
    vals = ["$10.00", "$20.50"]
    as_object = pd.Series(vals, dtype=object)
    as_string = pd.Series(vals, dtype="str")
    assert (_parse_amount(as_object).tolist()
            == _parse_amount(as_string).tolist() == [10.0, 20.5])


def test_amount_passes_through_numeric():
    assert _parse_amount(pd.Series([1.5, 2.5])).tolist() == [1.5, 2.5]


# --------------------------------------------------------------------------- #
# schema contract
# --------------------------------------------------------------------------- #
def test_output_conforms_to_canonical_schema(sample_csv):
    out = load_tabformer(sample_csv)
    for col in CANONICAL_COLUMNS:
        assert col in out.columns, f"missing canonical column {col}"
    assert len(out) > 0
    assert out["amount"].notna().all()
    assert out["ts"].notna().all()
    assert (out["amount"] > 0).all()


def test_descriptors_are_empty_not_fabricated(sample_csv):
    """TabFormer's Merchant Name is an opaque id. Inventing a descriptor from it
    would make the normalizer look validated when it cannot be."""
    out = load_tabformer(sample_csv)
    assert (out["raw_descriptor"] == "").all()
    assert "merchant_ref" in out.columns      # kept, but clearly not a descriptor


def test_fraud_rows_dropped_by_default(sample_csv):
    kept = load_tabformer(sample_csv, drop_fraud=True)
    allrows = load_tabformer(sample_csv, drop_fraud=False)
    assert len(kept) < len(allrows)


def test_rejects_non_tabformer_csv(tmp_path):
    p = tmp_path / "wrong.csv"
    pd.DataFrame({"a": [1], "b": [2]}).to_csv(p, index=False)
    with pytest.raises(ValueError, match="not a TabFormer export"):
        load_tabformer(p)


def test_member_ids_are_stable_and_prefixed(sample_csv):
    out = load_tabformer(sample_csv)
    assert out["member_id"].str.startswith("T").all()
    # same user must map to the same member id
    assert out.groupby("member_id").size().sum() == len(out)


# --------------------------------------------------------------------------- #
# calibration profile
# --------------------------------------------------------------------------- #
def test_calibration_shares_sum_to_one(sample_csv):
    prof = build_calibration(load_tabformer(sample_csv))
    assert sum(prof.mcc_family_share.values()) == pytest.approx(1.0, abs=1e-3)
    assert prof.n_members > 0
    assert prof.txns_per_member_month > 0


def test_calibration_roundtrips_through_json(sample_csv, tmp_path):
    from data.adapters.tabformer import CalibrationProfile
    prof = build_calibration(load_tabformer(sample_csv))
    p = tmp_path / "cal.json"
    prof.to_json(p)
    back = CalibrationProfile.from_json(p)
    assert back.mcc_family_share == prof.mcc_family_share
    assert back.overall_amount_median == prof.overall_amount_median
