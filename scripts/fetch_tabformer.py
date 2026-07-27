"""Download IBM's TabFormer transactions from Kaggle and fit the generator to it.

    python -m scripts.fetch_tabformer                 # download + calibrate
    python -m scripts.fetch_tabformer --nrows 500000  # smaller sample
    python -m scripts.fetch_tabformer --cleanup       # delete the zip afterwards

Prerequisites (kaggle >= 2.2, which is what is installed here)
--------------------------------------------------------------
1. A Kaggle account.
2. Authenticate, either way:
     kaggle auth login                     # OAuth in the browser, nothing to store
     set KAGGLE_API_TOKEN=<token>          # or a token from kaggle.com/settings/api
   The older `kaggle.json` file is still read if you already have one.
3. Open the dataset page once and accept its terms:
   https://www.kaggle.com/datasets/ealtman2019/credit-card-transactions
   The API returns 403 until you have done this, whatever your credentials are.

Why this streams instead of extracting
--------------------------------------
The archive is ~2.4 GB and the CSV inside it is ~3.5 GB, so extracting doubles
the footprint. We read the CSV member straight out of the zip with a row limit,
which keeps peak disk at the size of the zip alone. Calibration only needs
distributional summaries, so a few million rows is plenty — the full 24.4 M rows
change the medians in the third decimal place.

What this does NOT do
---------------------
It fits the INPUT spend distribution: MCC-family mix, per-family amount median
and p90, transactions per member per month, month-of-year seasonality. It does
not make the benefit labels real. Redemptions, enrolments and entitlements are
issuer-proprietary and appear in no public dataset, so ground truth stays
synthetic (PROPOSAL.md 5.4). This raises input realism; it is not external
validation of the engine's output.
"""
from __future__ import annotations

import argparse
import shutil
import sys
import zipfile
from pathlib import Path

DATASET = "ealtman2019/credit-card-transactions"
RAW_DIR = Path("data/raw")
ZIP_PATH = RAW_DIR / "credit-card-transactions.zip"
PROFILE_PATH = Path("config/calibration.json")

# rough figures so the disk check can warn before a 20-minute download fails
ZIP_GB = 2.4
NEED_GB = 3.2


def _free_gb(path: Path) -> float:
    p = path
    while not p.exists():
        p = p.parent
    return shutil.disk_usage(p).free / 1e9


def download() -> Path:
    if ZIP_PATH.exists():
        print(f"  already downloaded: {ZIP_PATH} "
              f"({ZIP_PATH.stat().st_size / 1e9:.2f} GB)")
        return ZIP_PATH

    free = _free_gb(RAW_DIR)
    if free < NEED_GB:
        sys.exit(f"only {free:.1f} GB free where {RAW_DIR} lives; the download "
                 f"needs about {NEED_GB} GB. Free some space or point RAW_DIR at "
                 "another drive.")

    try:
        from kaggle.api.kaggle_api_extended import KaggleApi
    except ImportError:
        sys.exit("kaggle is not installed — `uv pip install kaggle`")

    api = KaggleApi()
    try:
        api.authenticate()
    except Exception as exc:
        sys.exit(f"\nKaggle auth failed ({exc}).\n"
                 "  Run `kaggle auth login` (opens a browser), or set "
                 "KAGGLE_API_TOKEN from kaggle.com/settings/api.\n"
                 "  Then open the dataset page once and accept its terms:\n"
                 f"  https://www.kaggle.com/datasets/{DATASET}")

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    print(f"  downloading {DATASET} (~{ZIP_GB} GB) -> {RAW_DIR} ...")
    api.dataset_download_files(DATASET, path=str(RAW_DIR), quiet=False)

    zips = sorted(RAW_DIR.glob("*.zip"))
    if not zips:
        sys.exit(f"download finished but no .zip landed in {RAW_DIR}")
    if zips[0] != ZIP_PATH:
        zips[0].rename(ZIP_PATH)
    return ZIP_PATH


def csv_member(zf: zipfile.ZipFile) -> str:
    names = [n for n in zf.namelist() if n.lower().endswith(".csv")]
    if not names:
        sys.exit(f"no CSV inside the archive; members: {zf.namelist()}")
    # the transactions file is by far the largest member
    return max(names, key=lambda n: zf.getinfo(n).file_size)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nrows", type=int, default=2_000_000,
                    help="rows to read from the CSV (default 2,000,000)")
    ap.add_argument("--cleanup", action="store_true",
                    help="delete the zip once the profile is written")
    args = ap.parse_args()

    from data.adapters.tabformer import build_calibration, load_tabformer

    print("1. dataset")
    path = download()

    print("\n2. reading (streamed from the zip, nothing extracted)")
    with zipfile.ZipFile(path) as zf:
        member = csv_member(zf)
        print(f"  member: {member} "
              f"({zf.getinfo(member).file_size / 1e9:.2f} GB uncompressed)")
        with zf.open(member) as fh:
            df = load_tabformer(fh, nrows=args.nrows)
    print(f"  {len(df):,} usable transactions, {df['member_id'].nunique():,} users")
    print(f"  {df['ts'].min().date()} .. {df['ts'].max().date()}")

    print("\n3. fitting the calibration profile")
    prof = build_calibration(df, source=f"tabformer:{DATASET}")
    PROFILE_PATH.parent.mkdir(parents=True, exist_ok=True)
    prof.to_json(PROFILE_PATH)
    print(f"  wrote {PROFILE_PATH}")
    print(f"  median ${prof.overall_amount_median}  p90 ${prof.overall_amount_p90}  "
          f"{prof.txns_per_member_month} txns/member/month")
    print("\n  MCC family mix:")
    for k, v in sorted(prof.mcc_family_share.items(), key=lambda kv: -kv[1])[:14]:
        print(f"    {k:12s} {v:6.2%}")

    other = prof.mcc_family_share.get("other", 0.0)
    if other > 0.25:
        print(f"\n  WARNING: {other:.0%} of real transactions fall outside "
              "engine/normalize.py:MCC_FAMILY and are pooled as 'other'.\n"
              "  The fitted amounts and shares only describe the mapped remainder. "
              "Widening MCC_FAMILY will change mapping F1 — re-run the eval "
              "notebook and compare before trusting the new figures.")

    if args.cleanup:
        path.unlink()
        print(f"\n  removed {path}")

    print("\nNext:")
    print("  python -m scripts.calibrate --compare   # synthetic vs real, as a number")
    print("  python run.py demo                      # regenerate fitted to the profile")


if __name__ == "__main__":
    main()
