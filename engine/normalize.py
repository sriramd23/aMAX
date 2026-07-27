"""Descriptor normalization — a real pipeline, not a single regex.

    "UBER *EATS 8005992 CA"  ->  {token: uber_eats, mcc_family: dining,
                                  confidence: 0.94, ambiguous: False}

Steps:
  1. CLEAN  — upper-case, strip processor prefixes (SQ*, TST*, PP*), store
     numbers, trailing geo/state tokens, punctuation noise.
  2. RESOLVE — fuzzy-match the cleaned string against the merchant catalog's
     clean aliases (rapidfuzz.token_set_ratio); take the best match.
  3. CROSS-CHECK — reconcile the fuzzy merchant against the transaction MCC.
     Agreement boosts confidence; conflict flags ambiguity (AMZN + grocery MCC
     -> Whole Foods, not retail Amazon).
  4. EMIT confidence. Below threshold -> abstain (never guess).
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz import fuzz, process

from engine.merchants import BY_TOKEN, alias_index

# TRUE payment-processor / wallet prefixes (no merchant signal). Merchant
# identifiers like AMZN / WM / DNKN are NOT stripped — they name the merchant.
_PREFIXES = re.compile(r"^(SQ|TST|PP|PY|PAYPAL|SP|TOAST|POS)\s*\*?\s*", re.I)
_STORE_NUM = re.compile(r"[#*]?\d[\d\-]{2,}")            # store / auth numbers
_HELPURL = re.compile(r"\bHELP\.[A-Z0-9.]+", re.I)       # pure URL noise -> drop
_DOTCOM = re.compile(r"\.COM(?:/[A-Z]+)?", re.I)         # keep brand, drop domain
_STATE = re.compile(r"\s+(?:NY|CA|IL|TX|FL|WA|MA|GA|CO|AZ)\s*$", re.I)
_NONWORD = re.compile(r"[^A-Z0-9 &]+")

# merchant-abbreviation expansion so fuzzy matching sees the clean brand name
_ABBREV = {
    "UBR": "UBER", "AMZN": "AMAZON", "WM": "WALMART", "DNKN": "DUNKIN",
    "SBUX": "STARBUCKS", "VZ": "VERIZON", "VZWRLSS": "VERIZON", "GH": "GRUBHUB",
    "WHOLEFDS": "WHOLE FOODS", "FCTY": "FACTORY", "WRLS": "WIRELESS",
    "MKTP": "MARKETPLACE", "CHK": "CHECK", "NYCT": "", "PAYGO": "",
    "FA": "", "US": "", "BILL": "",
}

RESOLVE_THRESHOLD = 78      # below this the mapper abstains
AMBIGUITY_MARGIN = 6        # top-2 within this margin -> ambiguous
RERANK_MARGIN = 10          # MCC cross-check re-ranks candidates within this band

# mcc "family" grouping for the cross-check (coarser than raw mcc)
MCC_FAMILY = {
    5812: "dining", 5813: "dining", 5814: "dining",
    4121: "rideshare", 4111: "transit", 4131: "transit",
    7011: "hotel", 3501: "hotel", 3502: "hotel", 3503: "hotel",
    3000: "travel", 3001: "travel", 3006: "travel", 3058: "travel",
    4511: "travel", 7399: "travel", 9399: "travel", 4789: "travel",
    4899: "streaming", 5815: "streaming",
    5651: "retail", 5691: "retail", 5311: "retail", 5310: "retail",
    5300: "retail", 5200: "retail", 5999: "retail", 5732: "electronics",
    5411: "grocery", 5541: "gas", 5912: "pharmacy", 4814: "wireless",
}


@dataclass(frozen=True)
class NormResult:
    token: str | None          # resolved canonical merchant token (None = abstain)
    mcc_family: str
    confidence: float          # 0..1
    ambiguous: bool
    cleaned: str
    candidates: tuple          # top (token, score) for explainability


def clean_descriptor(raw: str) -> str:
    s = str(raw).upper()
    s = _HELPURL.sub(" ", s)
    s = _DOTCOM.sub(" ", s)        # SAKS.COM -> SAKS (keep the brand token)
    s = _PREFIXES.sub("", s)
    s = _STATE.sub("", s)
    s = _STORE_NUM.sub(" ", s)
    s = _NONWORD.sub(" ", s)
    # expand merchant abbreviations token-wise
    toks = [_ABBREV.get(t, t) for t in s.split()]
    s = " ".join(t for t in toks if t)
    return re.sub(r"\s+", " ", s).strip()


@lru_cache(maxsize=1)
def _alias_choices():
    idx = alias_index()                       # (alias, token, mcc)
    choices = [a.upper() for a, _, _ in idx]
    meta = [(t, m) for _, t, m in idx]
    return choices, meta


def normalize(raw: str, mcc: int | None = None) -> NormResult:
    """Public entry: clean then resolve (resolution is cached on cleaned+mcc)."""
    return _resolve(clean_descriptor(raw), mcc)


@lru_cache(maxsize=200_000)
def _resolve(cleaned: str, mcc: int | None) -> NormResult:
    choices, meta = _alias_choices()
    mcc_fam = MCC_FAMILY.get(mcc, "unknown") if mcc is not None else "unknown"

    if not cleaned:
        return NormResult(None, mcc_fam, 0.0, False, cleaned, ())

    # top-k fuzzy matches against clean aliases
    matches = process.extract(cleaned, choices, scorer=fuzz.token_set_ratio, limit=5)
    # collapse alias hits to best-per-token
    best_by_token: dict[str, float] = {}
    for _, score, i in matches:
        tok = meta[i][0]
        best_by_token[tok] = max(best_by_token.get(tok, 0), score)
    ranked = sorted(best_by_token.items(), key=lambda kv: kv[1], reverse=True)
    if not ranked:
        return NormResult(None, mcc_fam, 0.0, False, cleaned, ())

    top_tok, top_score = ranked[0]
    second_score = ranked[1][1] if len(ranked) > 1 else 0

    # --- MCC cross-check re-ranking: among candidates close to the top score,
    # prefer the merchant whose category matches the MCC family. This is what
    # disambiguates Uber Eats (dining) from Uber Trip (rideshare), and Amazon
    # retail from Prime Video / Whole Foods — same brand string, different MCC.
    conf = top_score / 100.0
    mcc_used = False
    if mcc is not None and mcc_fam != "unknown":
        band = [(t, s) for t, s in ranked if top_score - s <= RERANK_MARGIN]
        matched = [(t, s) for t, s in band
                   if BY_TOKEN.get(t) and BY_TOKEN[t].category == mcc_fam]
        if matched:
            top_tok, chosen_score = matched[0]
            # confidence reflects the MCC-consistent choice, with a small boost
            conf = min(1.0, chosen_score / 100.0 + 0.06)
            mcc_used = (top_tok != ranked[0][0])
        else:
            # no candidate agrees with the MCC -> genuine conflict, damp conf
            conf = max(0.0, conf - 0.12)

    merch = BY_TOKEN.get(top_tok)
    ambiguous = ((top_score - second_score) < AMBIGUITY_MARGIN
                 or bool(merch and merch.ambiguous_tokens) or mcc_used)

    token = top_tok if (conf * 100) >= RESOLVE_THRESHOLD else None
    return NormResult(token, mcc_fam, round(conf, 3), ambiguous, cleaned,
                      tuple(ranked[:3]))


if __name__ == "__main__":
    tests = [
        ("UBER *EATS 8005992 CA", 5812),
        ("TST* MARLOW OSTERIA NY", 5812),
        ("AMZN Mktp US*2A3B9", 5999),
        ("AMZN WHOLEFOODS 4471", 5411),      # ambiguity via MCC
        ("DISNEY PLUS 8881234", 4899),
        ("DELTA BAG FEE 33012", 3058),
        ("SHELL OIL 44 TX", 5541),
        ("ZZZ UNKNOWN MERCHANT 9", 5999),    # should abstain
    ]
    for raw, mcc in tests:
        r = normalize(raw, mcc)
        print(f"{raw:32s} mcc={mcc} -> token={str(r.token):14s} "
              f"conf={r.confidence:.2f} amb={r.ambiguous} clean={r.cleaned!r}")
