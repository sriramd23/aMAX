"""Load and validate the benefit DSL (config/benefits.yaml).

Exposes a `Catalog` object the rest of the engine reads. Compilation of
predicates into callables lives in mapper.py; this module is pure data +
light validation so a bad YAML edit fails loudly at load time, not deep in
the pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

import yaml

from engine.paths import BENEFITS_YAML

VALID_FAMILIES = {"credit", "lounge", "protection"}
VALID_RESET_KINDS = {
    "monthly",
    "semiannual",
    "calendar_year",
    "medallion_year",
    "rolling_years",
}
VALID_ANCHORS = {"calendar", "enroll_date"}


@dataclass(frozen=True)
class Benefit:
    id: str
    tier: str
    label: str
    family: str
    reset_rule: dict
    enrollment_required: bool
    priority: int
    predicate: dict = field(default_factory=dict)
    lounge: dict = field(default_factory=dict)
    contingent: dict = field(default_factory=dict)
    exclusions: list = field(default_factory=list)
    notes: str = ""

    @property
    def reset_kind(self) -> str:
        return self.reset_rule["kind"]

    @property
    def reset_anchor(self) -> str:
        return self.reset_rule.get("anchor", "calendar")

    @property
    def amount_cap(self) -> float | None:
        return self.predicate.get("amount_cap")


@dataclass(frozen=True)
class Catalog:
    tiers: dict
    benefits: list[Benefit]

    def by_id(self, benefit_id: str) -> Benefit:
        for b in self.benefits:
            if b.id == benefit_id:
                return b
        raise KeyError(benefit_id)

    def for_tier(self, tier: str) -> list[Benefit]:
        return [b for b in self.benefits if b.tier == tier]

    def by_family(self, family: str) -> list[Benefit]:
        return [b for b in self.benefits if b.family == family]

    def annual_fee(self, tier: str) -> float:
        return float(self.tiers[tier]["annual_fee"])

    @property
    def ids(self) -> list[str]:
        return [b.id for b in self.benefits]


def _validate(benefit: Benefit) -> None:
    if benefit.family not in VALID_FAMILIES:
        raise ValueError(f"{benefit.id}: bad family {benefit.family!r}")
    if benefit.reset_kind not in VALID_RESET_KINDS:
        raise ValueError(f"{benefit.id}: bad reset kind {benefit.reset_kind!r}")
    if benefit.reset_anchor not in VALID_ANCHORS:
        raise ValueError(f"{benefit.id}: bad anchor {benefit.reset_anchor!r}")
    if benefit.reset_kind == "rolling_years" and "n_years" not in benefit.reset_rule:
        raise ValueError(f"{benefit.id}: rolling_years requires n_years")
    if benefit.family == "credit" and benefit.amount_cap is None:
        raise ValueError(f"{benefit.id}: credit benefit needs predicate.amount_cap")
    if benefit.family == "lounge" and not benefit.lounge:
        raise ValueError(f"{benefit.id}: lounge benefit needs a `lounge` block")
    if benefit.family == "protection" and not benefit.contingent:
        raise ValueError(f"{benefit.id}: protection benefit needs a `contingent` block")


@lru_cache(maxsize=1)
def load_catalog() -> Catalog:
    with open(BENEFITS_YAML, "r", encoding="utf-8") as fh:
        raw = yaml.safe_load(fh)

    tiers = raw["tiers"]
    benefits: list[Benefit] = []
    seen: set[str] = set()
    for item in raw["benefits"]:
        b = Benefit(
            id=item["id"],
            tier=item["tier"],
            label=item.get("label", item["id"]),
            family=item["family"],
            reset_rule=item["reset_rule"],
            enrollment_required=bool(item.get("enrollment_required", False)),
            priority=int(item.get("priority", 100)),
            predicate=item.get("predicate", {}) or {},
            lounge=item.get("lounge", {}) or {},
            contingent=item.get("contingent", {}) or {},
            exclusions=item.get("exclusions", []) or [],
            notes=item.get("notes", ""),
        )
        if b.id in seen:
            raise ValueError(f"duplicate benefit id {b.id!r}")
        if b.tier not in tiers:
            raise ValueError(f"{b.id}: unknown tier {b.tier!r}")
        _validate(b)
        seen.add(b.id)
        benefits.append(b)

    return Catalog(tiers=tiers, benefits=benefits)


if __name__ == "__main__":
    cat = load_catalog()
    print(f"Loaded {len(cat.benefits)} benefits across {len(cat.tiers)} tiers")
    for tier in cat.tiers:
        bs = cat.for_tier(tier)
        fams = {}
        for b in bs:
            fams[b.family] = fams.get(b.family, 0) + 1
        print(f"  {tier:10s} fee=${cat.annual_fee(tier):>4.0f}  "
              f"{len(bs):2d} benefits  {fams}")
