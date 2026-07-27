"""Calibration hook for the generator.

If `config/calibration.json` exists (produced by `scripts/calibrate.py --real`
from a public dataset such as IBM TabFormer), the generator draws its noise
volume, category mix and amounts from those EMPIRICAL distributions instead of
hand-chosen constants. If it does not exist, the documented defaults apply and
the generator behaves exactly as before.

Scope, stated honestly: this calibrates the INPUT spend distribution only. The
benefit labels — redemptions, enrolments, entitlements — remain synthetic,
because no public dataset contains them (PROPOSAL.md §5.4). Fitting this profile
raises input realism; it is not external validation of the engine's output.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from engine.merchants import CATALOG

PROFILE_PATH = Path("config/calibration.json")

# ---- documented fallbacks (the pre-calibration behaviour) ------------------ #
DEFAULT_NOISE_PER_MONTH = 3.0
DEFAULT_AMOUNT_RANGE = (8.0, 140.0)
NOISE_CATEGORIES = ("grocery", "gas", "pharmacy", "electronics", "retail")


class Calibration:
    """Empirical draws when a profile is loaded; documented defaults otherwise."""

    def __init__(self, profile=None):
        self.profile = profile
        self._amt = getattr(profile, "amount_by_family", {}) or {}
        self._season = {int(k): float(v)
                        for k, v in (getattr(profile, "month_seasonality", {})
                                     or {}).items()}
        self._share = getattr(profile, "mcc_family_share", {}) or {}
        self.per_month = (float(getattr(profile, "txns_per_member_month", 0)) or
                          DEFAULT_NOISE_PER_MONTH) if profile else DEFAULT_NOISE_PER_MONTH
        # a real feed's per-member volume covers ALL spend; our benefit-eligible
        # transactions are generated separately, so scale the noise share down
        # rather than double-counting total volume.
        if profile:
            self.per_month = min(self.per_month * 0.6, 12.0)

    # -- volume ------------------------------------------------------------- #
    def noise_count(self, rng, month: int) -> int:
        lam = self.per_month * self._season.get(month, 1.0)
        return int(rng.poisson(max(lam, 0.1)))

    # -- category mix ------------------------------------------------------- #
    def noise_tokens(self) -> list[str]:
        return [m.token for m in CATALOG if m.category in NOISE_CATEGORIES]

    def pick_noise_token(self, rng, tokens: list[str]) -> str:
        if not self._share:
            return str(rng.choice(tokens))
        by_tok = {m.token: m.category for m in CATALOG}
        w = np.array([self._share.get(by_tok.get(t, ""), 0.0) for t in tokens],
                     dtype=float)
        if w.sum() <= 0:
            return str(rng.choice(tokens))
        return str(rng.choice(tokens, p=w / w.sum()))

    # -- amounts ------------------------------------------------------------ #
    def amount(self, rng, category: str) -> float:
        """Lognormal fitted to the family's (median, p90); else uniform default."""
        pair = self._amt.get(category)
        if not pair:
            return round(float(rng.uniform(*DEFAULT_AMOUNT_RANGE)), 2)
        median, p90 = float(pair[0]), float(pair[1])
        if median <= 0 or p90 <= median:
            return round(float(rng.uniform(*DEFAULT_AMOUNT_RANGE)), 2)
        # lognormal: median = exp(mu); p90 = exp(mu + 1.2816 sigma)
        mu = np.log(median)
        sigma = (np.log(p90) - mu) / 1.2816
        return round(float(np.clip(rng.lognormal(mu, sigma), 1.0, 5000.0)), 2)


def load() -> Calibration:
    if PROFILE_PATH.exists():
        try:
            from data.adapters.tabformer import CalibrationProfile
            prof = CalibrationProfile.from_json(PROFILE_PATH)
            print(f"  calibration: fitted to {prof.source} "
                  f"({prof.n_transactions:,} txns)")
            return Calibration(prof)
        except Exception as exc:                      # never fail the demo on this
            print(f"  calibration: ignoring unreadable profile ({exc})")
    return Calibration(None)
