# Backend Spec — for dashboard design

Base URL `http://localhost:8000` · CORS open · all responses precomputed JSON, <100ms.
Everything here is copied from live output (5,000 members, `as_of` = **2026-07-26**).

Regenerate this file's numbers with `python run.py build` — every figure below is read
straight out of `artifacts/portfolio_summary.json` and `artifacts/members/*.json`.

---

## 1. What the engine actually computes

One row per **member × benefit × period**. Every dollar figure is one of three tiers:

| JSON key | Member-facing label | Meaning | Use in UI |
|---|---|---|---|
| `face` | **Not claimed** | Entitled but never redeemed (`cap − captured`) | Issuer view mostly — the big, alienating number |
| `reachable` | **You can claim** | What their *own* spending could have captured if routed correctly | The credible number |
| `realizable` | **Likely** | `p_redeem × reachable` | **The number shown to a member** |

Face is split by **cause** (`gap`), and each cause has a different owner:

- `awareness` (*Not known about*) — has the habit, didn't know → nudge engine
- `access` (*Sign-up needed*) — needed enrollment, never clicked → one-tap product fix
- `mismatch` (*Not a fit*) — no eligible behaviour at all (travel card, doesn't travel) → **suppressed from member nudges entirely**, routed to product team

---

## 2. Plain-English vocabulary — read this before writing any label

The JSON keys below are the engine's vocabulary. They are precise, they are what the
deck and this document use, and **they never change** — renaming them breaks the
pipeline, the parquet schema and the tests.

No cardholder should have to learn them to read their own balance. So every one has a
member-facing label, and the dashboard renders the label, never the key. The mapping is
defined once, in `web/dashboard.html` (`GAP_WORD` / `GAP_SHORT` / `CASE_LABEL` /
`RESET_WORD` and the waterfall's `label:` fields) — this table mirrors it. If you add a
surface, take the wording from here rather than inventing a synonym.

**Value tiers.** Two registers: the short form labels a chart axis, the long form labels
a row in the hero or the benefit detail.

| JSON key | Short (chart) | Long (hero / detail row) |
|---|---|---|
| `entitled` | Available | Overall benefits available |
| `captured` | Claimed | Claimed till now |
| `face` | Not claimed | Not claimed yet |
| `reachable` | You can claim | Can be claimed, a few steps away |
| `realizable` | Likely | Likely to claim |

**Gap causes** (`gap` on every benefit row):

| JSON value | Short (`GAP_SHORT`) | Long (`GAP_WORD`) |
|---|---|---|
| `awareness` | Not known about | You may not know about this |
| `access` | Sign-up needed | Needs a sign-up step first |
| `mismatch` | Not a fit | Not a fit for how you spend |
| *(fully used)* | All claimed | All claimed |

**Case labels** (`case` on featured members) and **reset periods** (`reset` on benefit rows):

| `case` | Label | | `reset` | Label |
|---|---|---|---|---|
| `awareness` | Did not know | | `monthly` | every month |
| `access` | Never signed up | | `semiannual` | every 6 months |
| `mismatch` | Wrong card | | `calendar year` | every year |
| `optimizer` | Uses it well | | `medallion year` | every Medallion year |
| `dormant` | Barely uses it | | `rolling 4 years` | once every 4 years |
| `gold` / `everyday` | Gold card / Everyday card | | | |

**Tone rules, enforced in code.** "Unused" and "still available", never "wasted" or
"lost". Progress colour runs amber → blue → green; there is deliberately **no red**,
because an unclaimed benefit is money the member still has, and colouring it as an error
contradicts the whole product. Mismatch rows read *"Does not match how you spend — we do
not count it as yours"* rather than being shown as a loss.

Below, prose names the JSON key and gives the label in italics on first use.

---

## 3. Endpoints

```
GET /health                     → {status, members_dir}
GET /members?limit=50           → {count: 5000, sample: ["M000000", ...]}
GET /members/featured           → the 7 demo case-study members
GET /portfolio/summary          → issuer view
GET /portfolio/benefits         → summary.by_benefit (16 rows)
GET /member/{id}/leakage        → member view
GET /member/{id}/nudges         → {member_id, top_nudges}
```

Member IDs are `M000000` … `M004999`.

`web/` is mounted at `/` by the same app, so the API and the frontend are one origin —
`/` serves `index.html`, `/dashboard.html` and `/signin.html` resolve directly. The mount
is registered **after** the routes above, so an API path always wins.

---

## 4. `GET /members/featured`

The member switcher's source. Scored and chosen by `python -m scripts.featured_members`,
not hand-picked, so each tab opens on an account whose story is legible.

```json
{ "as_of": "2026-07-26", "featured": [
  { "member_id": "M000053", "case": "awareness", "tier": "platinum",
    "headline": "...", "why_this_member": "...",
    "capture_rate": 0.472, "face": 1254.45, "realizable": 475.67, "gap_share": 0.71 }
]}
```

**Seven members, not five** — five gap patterns plus one Gold and one Everyday account so
the switcher also shows tier variety:

| `case` | member | tier | capture_rate | face | realizable |
|---|---|---|---|---|---|
| `awareness` | M000053 | platinum | 0.472 | 1254.45 | 475.67 |
| `access` | M000315 | platinum | 0.294 | 1354.07 | 43.27 |
| `mismatch` | M001772 | platinum | 0.008 | 1844.20 | 31.79 |
| `optimizer` | M000042 | platinum | 0.769 | 497.99 | 109.73 |
| `dormant` | M002091 | platinum | 0.038 | 1977.14 | 71.25 |
| `gold` | M003520 | gold | 0.297 | 167.92 | 29.10 |
| `everyday` | M001839 | everyday | 0.082 | 237.79 | 99.13 |

Re-run `scripts.featured_members` after every `run.py build` — the ids are not stable
across a regenerate.

---

## 5. `GET /member/{id}/leakage`

Real response (M000053 — the deck's walkthrough account, trimmed to 3 of 10 benefits):

```json
{
  "member_id": "M000053",
  "tier": "platinum",
  "annual_fee": 895.0,
  "as_of": "2026-07-26",
  "summary": {
    "entitled_ytd": 1659.65,
    "captured_ytd": 783.53,
    "capture_rate": 0.472,
    "face_leakage": 1254.45,
    "reachable": 600.07,
    "realizable": 475.67,
    "credit": { "entitled": 1659.65, "captured": 780.53,
                "face": 879.12, "reachable": 224.74, "realizable": 155.16 },
    "lounge": { "visits": 3, "face": 375.33,
                "reachable": 375.33, "realizable": 320.51 }
  },
  "benefits": [
    { "benefit_id": "plat_lounge_priority_pass",
      "label": "Priority Pass Select lounge access",
      "family": "lounge", "cap": 0.0, "captured": 2.0,
      "face": 257.33, "reachable": 257.33, "realizable": 241.45,
      "gap": "awareness", "enrolled": true, "offcard_eligible": 0.0,
      "reset": "calendar year", "days_to_reset": 159,
      "evidence": "All $257.33 of what is left matches the way you already spend." },

    { "benefit_id": "plat_hotel_fhr",
      "label": "Fine Hotels & Resorts / prepaid hotel credit",
      "family": "credit", "cap": 600.0, "captured": 391.95,
      "face": 208.05, "reachable": 144.52, "realizable": 106.42,
      "gap": "awareness", "enrolled": true, "offcard_eligible": 72.26,
      "reset": "semiannual", "days_to_reset": 159,
      "evidence": "You have used $391.95 of $600.00. $144.52 of the $208.05 left matches the way you already spend. You also spent $72.26 on things this covers, but paid with another card. Putting that spend here would have used this benefit." },

    { "benefit_id": "plat_airline_incidental",
      "label": "Airline incidental fee credit",
      "family": "credit", "cap": 200.0, "captured": 98.27,
      "face": 101.73, "reachable": 42.92, "realizable": 35.34,
      "gap": "awareness", "enrolled": true, "offcard_eligible": 0.0,
      "reset": "calendar year", "days_to_reset": 159,
      "evidence": "You have used $98.27 of $200.00. $42.92 of the $101.73 left matches the way you already spend." }
  ],
  "coverage": [
    { "benefit_id": "plat_trip_delay", "label": "Trip delay insurance",
      "latent_coverage": 500.0, "expected_value": 297.50 },
    { "benefit_id": "plat_cell_protection", "label": "Cell phone protection",
      "latent_coverage": 800.0, "expected_value": 25.60 }
  ]
}
```

### `summary`

The five top-level figures are **credit + lounge combined** — the headline numbers.
`summary.credit` and `summary.lounge` break the same total apart, and you need the split
more often than you'd think:

- The **waterfall must use `summary.credit` only.** Lounge has no dollar cap, so its `face`
  is a shadow price with no `entitled` behind it — include lounge and *Not claimed* comes
  out taller than *Available*, which reads as a bug. The live chart says so in its own
  footnote: *"Statement credits only. Lounge access has no dollar limit, so it is counted
  in visits and shown on its own."*
- `summary.lounge.visits` is a **count of swipes**, not dollars. It is the only integer in
  the block.
- Protection is in neither. It never touches a dollars-lost figure — it lives in `coverage[]`.

`capture_rate` (0.472) is the natural hero ring: *Claimed* against *Available*.
`annual_fee` vs `captured_ytd` is the fee-justification comparison.

The five bars of the "where your benefits go" chart map straight onto this block:
`entitled` → *Available* · `captured` → *Claimed* · `face` → *Not claimed* ·
`reachable` → *You can claim* · `realizable` → *Likely*.

### `benefits[]`

**Sorted by `reachable` desc** — top of the list is the actionable set. `cap`/`captured` are
YTD, summed across all periods (a monthly $30 credit shows `cap: 180` by June).

| field | notes |
|---|---|
| `gap` | `awareness` \| `access` \| `mismatch` — per benefit, not per member. Render as *Not known about* / *Sign-up needed* / *Not a fit* (§2) |
| `enrolled` | `false` is what makes a row an `access` gap. Drives the *Sign-up needed* state |
| `offcard_eligible` | dollars seen on a *competitor* card that this benefit covers. `> 0` is the evidence behind a "wrong card" nudge; `0.0` means don't make that claim |
| `reset` | display string, already plain English: `monthly` \| `semiannual` \| `calendar year` \| `medallion year`. Render via the `RESET_WORD` phrasing — "renews every 6 months", not "semiannual" |
| `days_to_reset` | present **on every benefit row**, not only on nudges |
| `evidence` | display-ready plain-English sentence, generated server-side by `_evidence()` in `engine/build.py`. Render it verbatim — it is already written in the member-facing register |

---

## 6. `GET /member/{id}/nudges`

```json
{ "member_id": "M000053", "top_nudges": [
  { "benefit_id": "plat_lounge_priority_pass",
    "label": "Priority Pass Select lounge access",
    "trigger": "reset_approaching", "realizable": 241.45, "days_to_reset": 159,
    "reason": "$241 Priority Pass Select lounge access still available - resets in 159 days." },
  { "benefit_id": "plat_hotel_fhr",
    "label": "Fine Hotels & Resorts / prepaid hotel credit",
    "trigger": "eligible_spend_wrong_card", "realizable": 106.42, "days_to_reset": 159,
    "reason": "You spent $72 on purchases eligible for your Fine Hotels & Resorts / prepaid hotel credit using another card - routing that here would capture about $106; resets in 159 days." },
  { "benefit_id": "plat_lounge_delta_skyclub",
    "label": "Delta Sky Club visits (Medallion year)",
    "trigger": "reset_approaching", "realizable": 79.06, "days_to_reset": 190,
    "reason": "$79 Delta Sky Club visits (Medallion year) still available - resets in 190 days." }
]}
```

- **Max 3 per member** (fatigue budget), pre-ranked. The distribution across 5,000 members
  is **0 nudges: 958 · 1: 1,714 · 2: 741 · 3: 1,587** — nearly one member in five gets
  nothing, so the empty state is a real screen, not an edge case.
- `reason` is written server-side and is **display-ready**. Don't paraphrase it; the tone
  rules ("still available", never "wasted") are enforced in code.
- `days_to_reset` runs 0 → 524 in the current build. Don't hardcode a ≤365 countdown chip —
  the catalog contains a 4-year cycle (Global Entry) that can exceed 1,000 once it has an
  active period.
- Protection nudges have `realizable: 0.0` — they are awareness cards, **never render them
  as recoverable dollars**.

### `trigger` (3 values — these should look visually distinct)

| value | count | meaning |
|---|---|---|
| `latent_coverage_awareness` | 3,930 | "you already have this coverage" — informational |
| `eligible_spend_wrong_card` | 2,382 | evidence-backed: we *saw* eligible spend go to another card |
| `reset_approaching` | 1,645 | unused value on a closing clock |

---

## 7. `GET /portfolio/summary` (issuer view)

```json
{
  "as_of": "2026-07-26", "n_members": 5000,
  "portfolio": { "entitled": 10300362.80, "captured": 2399241.50,
                 "face": 7901120.92, "reachable": 1235668.67, "realizable": 327174.21 },
  "lounge": { "face": 269091.06, "reachable": 269091.06, "realizable": 155707.61 },
  "face_decomposition": { "awareness": 4286622.13, "access": 1629549.86, "mismatch": 2254039.99 },
  "protection": { "latent_coverage": 8046918.45, "expected_value": 1190518.17 },
  "member_distribution": {
    "n_members": 5000,
    "unclaimed": { "mean": 715.16, "median": 259.00, "p90": 1589.79, "max": 1977.14 },
    "claimed":   { "mean": 201.65, "median": 88.08,  "p90": 658.29,  "max": 1429.99 },
    "claimable": { "mean": 36.20,  "median": 6.05,   "p90": 117.02,  "max": 491.98 },
    "capture_rate": { "mean": 0.2174, "median": 0.1601, "max": 0.9235 },
    "share_claiming_nothing": 0.1182,
    "by_tier": [ { "tier": "platinum", "n_members": 2314, "avg_unclaimed": 1320.16,
                   "max_unclaimed": 1977.14, "avg_claimable": 74.32,
                   "avg_capture_rate": 0.2275 } ]
  },
  "engagement_rate_ge3": 0.5278,
  "attribution_greedy_stranded": 2054.95,
  "by_benefit": [
    { "benefit_id": "plat_hotel_fhr", "label": "Fine Hotels & Resorts / prepaid hotel credit",
      "tier": "platinum", "entitled": 1369708.98, "captured": 290218.17,
      "face": 1079490.81, "reachable": 64354.99, "breakage_rate": 0.788 }
  ],
  "breakage_heatmap": [ { "tier": "platinum", "gap": "awareness", "face": 3632575.82 } ],
  "mapping": { "coverage": 0.4233, "rule_share": 0.4174,
               "classifier_share": 0.0059, "abstain_share": 0.5767 },
  "propensity_metrics": { "auc": 0.8796, "pr_auc": 0.7564, "brier_calibrated": 0.1316,
                          "test_pos_rate": 0.3514, "n_train": 158706,
                          "n_val": 50736, "n_test": 58445 }
}
```

**Five things this supports directly**

1. **Waterfall** — `portfolio`: `entitled → captured → face → reachable → realizable`,
   labelled *Available → Claimed → Not claimed → You can claim → Likely*.
2. **Gap decomposition** — `face_decomposition`, 3 segments (*Not known about* /
   *Sign-up needed* / *Not a fit*). Mismatch (28%) should be visually *othered*: it's the
   only one that isn't a marketing target.
3. **Breakage table** — `by_benefit`, 16 rows, sort by `face`. `breakage_rate` runs
   0.654 – 0.909 across the 14 credit rows. "Breakage" is issuer vocabulary and is fine on
   the issuer view; it must never reach a member-facing surface.
4. **Heatmap** — `breakage_heatmap` is 9 cells: 3 `tier` × 3 `gap`. Platinum × awareness
   ($3.63M) dominates; everything else is under $0.5M, so a linear colour scale washes the
   other eight cells out.
5. **Unauthenticated stats band** — `member_distribution` is the only block safe to render
   before sign-in. It is **aggregates only**: counts, mean, median, p90, max. `max` is a
   distribution statistic, not a record — no id, no name, no single account is reachable
   through it. Nothing else on this endpoint may appear on a public page.

---

## 8. Enums

```
tier          platinum ($895) | gold ($325) | everyday ($150)
family        credit | lounge | protection
gap           awareness | access | mismatch
trigger       reset_approaching | eligible_spend_wrong_card | latent_coverage_awareness
reset kinds   monthly | semiannual | calendar_year | medallion_year | rolling_years
              (API renders these as plain English: "calendar year", "medallion year")
```

**22 benefits: 14 platinum, 5 gold, 3 everyday** — by family, 15 credit, 2 lounge,
5 protection. Labels are already human-readable — render `label`, never `benefit_id`.

`by_benefit` has **16 rows**, not 22: the 5 protection benefits are excluded by design
(they are never dollars-lost), and `plat_global_entry` has no active period inside the
as-of window because it is on a 4-year cycle. That leaves 14 credit + 2 lounge.

---

## 9. Gotchas — read before designing

- **Lounge rows have `cap: 0.0` and `captured` = a visit *count*, not dollars.** M000053
  shows `captured: 2.0` (two swipes) against `face: 257.33`. A generic "$X of $Y used"
  progress bar renders nonsense here. Lounge needs its own treatment: *"2 visits taken ·
  ~$257 of missed access"*.
- **`breakage_rate` is `null` on the two lounge rows** for the same reason — no cap, no
  denominator. Guard the sort and the formatter.
- **There is no `status` or `confidence` field.** Derive state from the numbers (`face == 0`
  → fully used; `reachable == 0 && face > 0` → not reachable) or from `gap` / `enrolled`.
  Mapper confidence exists internally but isn't exposed.
- **`reachable` is often ≪ `face`** — *You can claim* is a small fraction of *Not claimed*
  (M000053: $600 of $1,254; portfolio-wide $1.24M of $7.90M). This is the whole point of
  the product — don't design a layout that only looks right when they're close.
- **The two `summary` sub-blocks are not optional detail.** Anything shaped like a
  cap-vs-used bar must read `summary.credit`; anything counting lounge must read
  `summary.lounge.visits`. See §5.
- Mismatch members are **absent from the nudge feed by design**. Their member view shows
  large `face` and near-zero `realizable` — M001772 is the worked example (capture rate
  0.008, face $1,844, realizable $31.79). Say *Not a fit*, never *wasted*.
- **Never render a raw JSON key as a label.** `face`, `reachable`, `realizable`,
  `awareness`, `access`, `mismatch`, `breakage_rate` and `benefit_id` are all internal.
  §2 has the member-facing word for each.
- **Only one product per member.** All 5,000 accounts hold exactly one tier, so there is no
  "your other cards" view to build. Tier variety comes from switching member.
- Money values are unrounded floats (`1235668.6700000001`) — format on the client.
- A member id that has no payload on disk returns **404**, and a missing
  `portfolio_summary.json` returns **503**. Both mean the pipeline has not been run.

---

## 10. Two screens to build

**Member view** — capture-rate hero (`capture_rate`, `captured_ytd` vs `annual_fee`) ·
up-to-3 nudge cards (`reason` verbatim + `days_to_reset` chip + trigger styling) · benefit
table with the per-row `evidence` sentence · "coverage you already have" panel from
`coverage[]` · reset calendar from `reset` + `days_to_reset`. **Plain-English labels
throughout** — this screen is read by cardholders, so §2 applies to every string on it.

**Issuer view** — waterfall (`summary.credit` / `portfolio`) · gap decomposition with
mismatch called out · `by_benefit` breakage table · tier×gap heatmap · model-health strip
(`propensity_metrics`, `mapping`). This is the one screen where the engine's own
vocabulary — face, reachable, realizable, breakage — is the right register: the audience
is an analyst, and the deck uses the same words.

---

Start the API with `python run.py serve`, or — on a machine installed by `install.ps1` /
`install.sh`, where there is deliberately no system Python — with the venv interpreter
directly:

```
.venv\Scripts\python.exe run.py serve     # Windows
.venv/bin/python run.py serve             # macOS / Linux
```
