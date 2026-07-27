"""Central path definitions so every stage reads/writes the same locations."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "config"
ARTIFACTS = ROOT / "artifacts"
MEMBERS_DIR = ARTIFACTS / "members"

BENEFITS_YAML = CONFIG / "benefits.yaml"

# Generated data tables (data/generate.py writes these)
TRANSACTIONS = ARTIFACTS / "transactions.parquet"
MEMBERS = ARTIFACTS / "members.parquet"
REDEMPTIONS = ARTIFACTS / "redemptions.parquet"
ENROLLMENTS = ARTIFACTS / "enrollments.parquet"
FLIGHTS = ARTIFACTS / "flights.parquet"
LOUNGE_SWIPES = ARTIFACTS / "lounge_swipes.parquet"
TRUTH = ARTIFACTS / "truth.parquet"

# Pipeline output (engine/build.py writes these)
MEMBER_BENEFIT_STATE = ARTIFACTS / "member_benefit_state.parquet"
MAPPED_TXNS = ARTIFACTS / "mapped_transactions.parquet"
NUDGES = ARTIFACTS / "nudges.parquet"
PORTFOLIO_SUMMARY = ARTIFACTS / "portfolio_summary.json"


def ensure_dirs() -> None:
    ARTIFACTS.mkdir(exist_ok=True)
    MEMBERS_DIR.mkdir(exist_ok=True)
