"""Shared merchant catalog — the single source of truth for merchants.

Used two ways:
  * the generator renders *messy* raw descriptors from `descriptor_templates`
    (generator-only: the pipeline never sees these tokens directly);
  * the normalizer resolves a cleaned descriptor back to a `token` by fuzzy-
    matching against `aliases` (the clean, human names) and cross-checking MCC.

`token` is the canonical merchant id that benefits.yaml `merchant_set` entries
reference. `category` drives archetype spend propensities and reachability
inference.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Merchant:
    token: str
    aliases: tuple            # clean names the normalizer fuzzy-matches against
    mcc: int
    category: str
    descriptor_templates: tuple  # messy raw-descriptor patterns ({n}=store no.)
    ambiguous_tokens: tuple = ()  # other tokens this descriptor could resolve to


# {n} -> random store number, {g} -> geo/state suffix injected by the generator
M = Merchant
CATALOG: list[Merchant] = [
    # ---- dining (Resy partners + delivery) ----
    M("resy_partner", ("resy", "resy restaurant", "bistro", "osteria", "brasserie"),
      5812, "dining",
      ("TST* {name} {g}", "SQ *{name}", "RESY {name} NY", "{name} RESTAURANT {g}")),
    M("grubhub", ("grubhub", "grub hub", "seamless"),
      5814, "dining", ("GRUBHUB {n}", "GH*{name} {g}", "SEAMLESS {n}")),
    M("dunkin", ("dunkin", "dunkin donuts", "dunkin'"),
      5814, "dining", ("DUNKIN #{n} {g}", "DUNKIN DONUTS {n}", "DNKN {n}")),
    M("cheesecake", ("cheesecake factory", "the cheesecake factory"),
      5812, "dining", ("CHEESECAKE FCTY {n}", "THE CHEESECAKE {g}")),
    M("goldbelly", ("goldbelly",), 5812, "dining", ("GOLDBELLY.COM", "GOLDBELLY {n}")),

    # ---- rideshare / transit ----
    M("uber_ride", ("uber", "uber trip", "uber ride"),
      4121, "rideshare", ("UBER *TRIP {n} {g}", "UBER TRIP HELP.UBER.COM", "UBER *{n}")),
    M("uber_eats", ("uber eats", "ubereats"),
      5812, "dining", ("UBER *EATS {n} {g}", "UBER EATS HELP.UBER.COM", "UBR* EATS {n}")),
    M("lyft_ride", ("lyft",), 4121, "rideshare", ("LYFT *RIDE {n}", "LYFT   {g}")),
    M("transit_mta", ("mta", "metrocard", "mta nyct"),
      4111, "transit", ("MTA*NYCT PAYGO {n}", "MTA MOVES {g}")),
    M("transit_bart", ("bart", "bay area rapid transit"),
      4111, "transit", ("BART-{g}", "BART CLIPPER {n}")),

    # ---- hotels ----
    M("hotel_fhr", ("fine hotels resorts", "marriott", "ritz carlton", "ritzcarlton", "four seasons"),
      7011, "hotel", ("MARRIOTT {g} {n}", "RITZCARLTON {g}", "FOUR SEASONS {g}")),
    M("hotel_prepaid", ("hotels.com", "hotels", "amex travel", "amextravel", "prepaid hotel"),
      7011, "hotel", ("AMEXTRAVEL {n}", "HOTELS.COM {n}")),

    # ---- airlines (fees vs tickets is the edge case) ----
    M("delta_air", ("delta", "delta air lines"),
      3058, "travel", ("DELTA AIR {n} {g}", "DELTA BAG FEE {n}", "DELTA SEAT {n}")),
    M("united_air", ("united", "united airlines"),
      3000, "travel", ("UNITED {n} {g}", "UNITED BAGGAGE {n}")),
    M("american_air", ("american airlines", "aa.com"),
      3001, "travel", ("AMERICAN AIR {n}", "AA BAG FEE {g}")),
    M("jetblue_air", ("jetblue",), 3006, "travel", ("JETBLUE {n} {g}",)),

    # ---- streaming / digital entertainment ----
    M("disney_plus", ("disney plus", "disney+", "disneyplus"),
      4899, "streaming", ("DISNEY PLUS {n}", "DISNEYPLUS.COM {g}")),
    M("hulu", ("hulu",), 4899, "streaming", ("HULU {n}", "HULU.COM/BILL")),
    M("espn_plus", ("espn plus", "espn+", "espn"), 4899, "streaming", ("ESPN PLUS {n}", "ESPN+ {g}")),
    M("peacock", ("peacock", "peacock tv", "peacocktv"), 4899, "streaming", ("PEACOCK {n}", "PEACOCKTV {g}")),
    M("nytimes", ("nytimes", "new york times", "ny times"),
      5815, "streaming", ("NYTIMES {n}", "NYTIMES*NYT {g}")),
    M("wsj", ("wsj", "wall street journal", "dow jones"),
      5815, "streaming", ("WSJ*WSJ {n}", "DOW JONES WSJ {g}")),

    # ---- retail credits ----
    M("saks", ("saks", "saks fifth avenue", "saks 5th"),
      5651, "retail", ("SAKS FIFTH AVE {n}", "SAKS.COM {g}")),
    M("walmart_plus", ("walmart plus", "walmart+", "walmart"),
      5310, "retail", ("WALMART+ {n}", "WM SUPERCENTER {g}", "WALMART.COM {n}")),

    # ---- travel-services credits ----
    M("clear", ("clear", "clear plus", "clearme", "clearme com"),
      7399, "travel", ("CLEAR {n}", "CLEARME.COM {g}")),
    M("global_entry", ("global entry", "us cbp global entry", "goes", "cbp goes", "us cbp goes"),
      9399, "travel", ("US CBP GOES {n}", "GLOBAL ENTRY {g}")),
    M("tsa_precheck", ("tsa precheck", "tsa pre", "idemia", "idemia tsa"),
      7399, "travel", ("TSA PRECHK {n}", "IDEMIA TSA {g}")),

    # ---- NOISE merchants (not tied to any benefit; force abstain/classify) ----
    M("amazon_retail", ("amazon", "amazon.com", "amzn"),
      5999, "retail", ("AMZN Mktp US*{n}", "AMAZON.COM*{n} {g}", "AMZN MKTP {n}"),
      ambiguous_tokens=("prime_video", "whole_foods")),
    M("prime_video", ("prime video", "amazon prime video"),
      4899, "streaming", ("PRIME VIDEO*{n}", "AMZN PRIME VIDEO {g}"),
      ambiguous_tokens=("amazon_retail",)),
    M("whole_foods", ("whole foods", "whole foods market", "wholefds",
                      "wholefoods", "amazon wholefoods"),
      5411, "grocery", ("WHOLEFDS {g} {n}", "AMZN WHOLEFOODS {n}"),
      ambiguous_tokens=("amazon_retail",)),
    M("starbucks", ("starbucks",), 5814, "dining", ("STARBUCKS {n} {g}", "SBUX {n}")),
    M("netflix", ("netflix",), 4899, "streaming", ("NETFLIX.COM {n}", "NETFLIX {g}")),
    M("spotify", ("spotify",), 4899, "streaming", ("SPOTIFY {n}", "SPOTIFY.COM {g}")),
    M("target", ("target",), 5310, "retail", ("TARGET {n} {g}", "TARGET.COM {n}")),
    M("shell_gas", ("shell", "shell oil"), 5541, "gas", ("SHELL OIL {n} {g}", "SHELL {n}")),
    M("cvs", ("cvs", "cvs pharmacy"), 5912, "pharmacy", ("CVS/PHARMACY {n} {g}", "CVS {n}")),
    M("home_depot", ("home depot", "the home depot"),
      5200, "retail", ("THE HOME DEPOT {n}", "HOMEDEPOT.COM {g}")),
    M("trader_joes", ("trader joes", "trader joe's"),
      5411, "grocery", ("TRADER JOE'S {n} {g}", "TRADERJOES {n}")),
    M("verizon", ("verizon", "verizon wireless"),
      4814, "wireless", ("VERIZON WRLS {n}", "VZWRLSS*APOCC {g}")),
    M("att_wireless", ("at&t", "att", "at&t wireless"),
      4814, "wireless", ("ATT*BILL {n}", "AT&T {g}")),
    M("best_buy", ("best buy", "bestbuy"),
      5732, "electronics", ("BEST BUY {n} {g}", "BESTBUY.COM {n}")),
    M("apple_store", ("apple", "apple store", "apple.com"),
      5732, "electronics", ("APPLE.COM/BILL {n}", "APPLE STORE {g}")),
]

BY_TOKEN: dict[str, Merchant] = {m.token: m for m in CATALOG}
WIRELESS_TOKENS = {"verizon", "att_wireless"}


def merchant(token: str) -> Merchant:
    return BY_TOKEN[token]


# alias -> token index for the normalizer (built once)
def alias_index() -> list[tuple[str, str, int]]:
    """Return (alias, token, mcc) triples for fuzzy matching."""
    out = []
    for m in CATALOG:
        for a in m.aliases:
            out.append((a, m.token, m.mcc))
    return out
