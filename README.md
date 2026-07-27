# aMAX — Benefit Under-Utilisation Engine

**Card members leave money on the table. This measures exactly how much is genuinely recoverable — and proves the number.**

[![Python](https://img.shields.io/badge/python-3.12-blue)](https://www.python.org/)
[![Tests](https://img.shields.io/badge/tests-68%20passing-brightgreen)]()
[![Install](https://img.shields.io/badge/install-one%20command-orange)]()
[![Reproducible](https://img.shields.io/badge/seed-7%20·%20deterministic-lightgrey)]()

A backend analytics engine that quantifies, in dollars, the card benefits each member never claims, separates the part that is actually reachable from the part that is fantasy, and turns only the reachable part into ranked, guardrailed messages.

📐 [API spec](docs/BACKEND_SPEC.md) · 🔧 [Install guide](docs/INSTALL.md)

> All figures in this README are live output from `artifacts/portfolio_summary.json` — 5,000 members, seed 7, `as_of` 2026-07-26. The dataset ships with this repo, and is reproducible byte-for-byte: see [Rebuilding from scratch](#rebuilding-from-scratch).

---

## Contents

- [Quickstart](#quickstart)
- [The dashboard](#the-dashboard)
- [The problem](#the-problem)
- [Three-tier valuation](#three-tier-valuation)
- [Validation](#validation)
- [Rebuilding from scratch](#rebuilding-from-scratch)
- [What's in the build](#whats-in-the-build)
- [Commands](#commands)
- [API](#api)
- [Design decisions](#design-decisions)
- [Known limitations](#known-limitations)

---

## Quickstart

**Nothing needs to be installed first** — no Python, no pip, no admin rights. Only an internet connection.

```bash
git clone https://github.com/<you>/benefit-under-utilisation.git
cd benefit-under-utilisation
./install.sh --serve
```

<details>
<summary>Windows (PowerShell)</summary>

```powershell
git clone https://github.com/<you>/benefit-under-utilisation.git
cd benefit-under-utilisation
powershell -ExecutionPolicy Bypass -File .\install.ps1 -Serve
```

`-ExecutionPolicy Bypass` is not optional: unsigned scripts are blocked by default. It applies to this invocation only and changes no machine setting.
</details>

That is the whole thing. The installer fetches its own private Python 3.12, creates `.venv`, installs pinned dependencies, runs the 68 tests, and opens the dashboard at `localhost:8000`. **Roughly 3–4 minutes**, nearly all of it download.

**The dataset ships with the repo** (`artifacts/`, ~45 MB), so there is no data build to wait through. The install script verifies it arrived intact — every featured member must have a payload on disk — and only regenerates if something is missing.

Full flag reference and troubleshooting: [docs/INSTALL.md](docs/INSTALL.md).

---

## The dashboard

| Landing | Sign-in |
|---|---|
| ![Landing page](docs/screenshots/home-amax.png) | ![Sign-in](docs/screenshots/signin.png) |

Three member states, one for each cause of unclaimed value:

| Awareness | Dormant | Mismatch |
|---|---|---|
| ![Awareness](docs/screenshots/dashboard-awareness.png) | ![Dormant](docs/screenshots/dashboard-dormant.png) | ![Mismatch](docs/screenshots/dashboard-mismatch.png) |
| Has the spending habit, didn't know the benefit existed. A message moves this. | Claims nothing at all — 11.8% of the book. | No eligible behaviour on the card. **Suppressed from messaging entirely**, routed to the product team. |

The mismatch view is the one worth pausing on. It shows a large unclaimed figure and near-zero recoverable value, and the engine deliberately sends this member nothing.

### What to look at when it's running

1. **Issuer view** — the waterfall. $7.90M of "unclaimed benefits" collapses to $0.33M of realistically recoverable value. That collapse is the thesis.
2. **Member view** — switch through the featured accounts using the account switcher.
3. **Model health strip** — mapping F1 0.985, AUC 0.880, Brier 0.132, all scored against a known generative truth.

---

## The problem

Every card-benefit "value leakage" number you've seen is `cap − used`, summed across the book. It is enormous, technically true, and useless:

- It counts a $200 airline credit as "lost" for a member who hasn't flown in three years.
- It counts value no realistic behaviour change could have captured.
- Shown to a member, it reads as an accusation.

The $7.90M is real. The part a message could actually move is **4.1% of it**.

## Three-tier valuation

| Tier | Definition | Portfolio (5,000 members) | Who it's for |
|------|------------|---------------------------|--------------|
| **Face** | Entitled value never redeemed (`cap − captured`) | **$7.90M** | Issuer only — never shown to a member |
| **Reachable** | What the member's *own observed behaviour* could have captured with correct routing or enrollment | **$1.24M** | The credible number |
| **Realizable** | `P(redeem \| message) × reachable` | **$0.33M** | **The number a member sees** |

Portfolio entitled is $10.30M, captured $2.40M — a book-wide capture rate of 23%. **11.8% of members claim nothing at all**; the median member captures 16% of what they're entitled to.

Lounge is tracked separately because its unit is visits, not dollars: face $269K, reachable $269K, realizable $156K.

### Split by cause

| Cause | Amount | Meaning | Owner |
|---|---|---|---|
| **Awareness** | $4.29M | Has the habit, didn't know the benefit existed | → messaging |
| **Access** | $1.63M | Needed enrollment, never clicked | → one-tap product fix |
| **Mismatch** | $2.25M | No eligible behaviour at all | → **product team, never a message** |

> Decomposition totals $8.17M because it spans credit **and** lounge; `portfolio.face` is credit-only. $8.17M − $7.90M = $269K = lounge face.

Suppressing mismatch from the member feed isn't a nicety — it's 28% of the headline, and every dollar of it would be an irritating message.

### Why one number per benefit isn't enough

| Benefit | Face | Reachable | % reachable | Breakage |
|---|---|---|---|---|
| Fine Hotels & Resorts | $1.08M | $64K | **6%** | 78.8% |
| Saks Fifth Avenue | $191K | $112K | **59%** | 83.7% |
| Digital entertainment | $319K | $74K | 23% | 80.7% |
| CLEAR Plus | $316K | $22K | 7% | 73.2% |

Near-identical breakage rates, completely different actions. Digital entertainment and CLEAR Plus leave almost exactly the same amount unclaimed and are not the same problem at all. One is a campaign; the other is a benefit that isn't working for the people holding it.

### Three families, three different mathematics

- **Credit** — deterministic. `cap − captured`, discounted by reachability.
- **Lounge** — shadow price. Missed eligible visits × airport day-pass rate. `captured` is a *visit count* (1,639 Priority Pass swipes, 107 Sky Club).
- **Protection** — contingent. `P(event) × E[payout] × P(no claim)`, reported as **latent active coverage**: $8.05M latent, $1.19M expected value. Never as dollars lost.

---

## Validation

The data is synthetic **with a known generative truth** (`artifacts/truth.parquet`), so we measure our own estimator's error rather than assert it.

| Metric | Result | Reading |
|--------|--------|---------|
| Entitlement mapping macro-F1 | **0.985** (precision 0.999) | Counts wrong matches and missed ones alike |
| Face-leakage MAE vs truth | **$0.00 / member** | Exact — it's arithmetic |
| Reachable MAE vs truth | **$86 / member** (bias −$53) | Off-card visibility 41%; gross-up kept conservative |
| Protection latent-coverage MAE | **$0.00 / member** | Exact |
| Propensity AUC / PR-AUC | **0.880 / 0.756** | Temporal split |
| Brier (raw → calibrated) | **0.1318 → 0.1316** | Isotonic; test positive rate 35.1% |
| Train / val / test rows | **158,706 / 50,736 / 58,445** | Split by time, not by member |
| Mapper coverage / abstention | **42.3% / 57.7%** | Rules 41.7%, classifier 0.6% |
| Greedy attribution strands | **$2,054.95** | Value the knapsack optimizer recovers |

Reproduce the scoring yourself:

```bash
python run.py eval
```

**On the 57.7% abstention** — reported, not hidden. A descriptor the normalizer can't resolve confidently produces no entitlement claim rather than a wrong one, because a wrong claim becomes a wrong dollar figure shown to a customer.

**On the AUC** — the split is temporal, never random. Random splits leak across the benefit reset boundary and inflate AUC into the tell-tale 0.95+ range that signals a bug, not a model. Same-period `eligible_spend` is excluded because it mechanically determines the label.

**On the classifier** — it fires on 0.6% of rows. The rule engine does essentially all the work, and we report its share rather than implying a learned system.

---

## Rebuilding from scratch

The committed dataset is not something you have to trust. Delete it and rebuild:

```bash
python run.py demo      # data + build + featured, ~4–5 min
```

Deterministic from **seed 7**. Every figure in this README, in [docs/BACKEND_SPEC.md](docs/BACKEND_SPEC.md), and in the deck comes out identical on any machine. Verify:

```bash
python -c "import json; d=json.load(open('artifacts/portfolio_summary.json')); print(d['portfolio']['face'])"
# expected: 7901120.92
```

<details>
<summary>Smaller book, or a different seed</summary>

```bash
./install.sh --members 1000        # faster rebuild, identical code path
./install.sh --seed 42             # different draw
```

Any change to members or seed produces different figures than the ones published here. Seed 7 at 5,000 members is the published configuration.
</details>

<details>
<summary>What the build writes</summary>

```
artifacts/
  *.parquet              transactions, enrollments, redemptions, flights,
                         lounge swipes, mapped transactions, member state,
                         nudges, truth
  members/               5,000 per-member JSON payloads
  portfolio_summary.json the issuer view
  featured_members.json  the dashboard's case studies
  reliability.json       calibration curve
  eval_*                 charts exported for the deck
```

`python run.py data` writes the parquet layer only; `build` produces everything downstream; `featured` reads the build's output and must run after it. `demo` chains all three in that order.
</details>

---

## What's in the build

<details open>
<summary><b>Configuration &amp; data</b></summary>

| Path | What it does |
|---|---|
| `config/benefits.yaml` | Benefit DSL — 22 benefits × 3 tiers, predicates and reset rules. Adding a benefit is a config edit. |
| `data/generate.py` | Seeded synthetic generator + `truth.parquet`. Tested to 25k+ members. |
| `data/adapters/` | IBM TabFormer → canonical schema |
| `data/calibration.py` | Generator hook: empirical spend profile when fitted, documented defaults otherwise |
</details>

<details open>
<summary><b>Engine</b></summary>

| Module | Responsibility |
|---|---|
| `engine/merchants.py` | Shared merchant catalog (generator ↔ normalizer) |
| `engine/period.py` | Reset-period accrual — monthly, semiannual, calendar year, medallion year, 4-year rolling |
| `engine/window.py` | Simulation window + active-period enumeration |
| `engine/catalog.py` | DSL loader and validation |
| `engine/normalize.py` | Descriptor normalizer: clean → fuzzy resolve → MCC cross-check → **abstain** |
| `engine/mapper.py` | Compiled predicate engine with TF-IDF/logreg classifier fallback |
| `engine/attribution.py` | Indivisible-credit knapsack (optimal vs greedy) + assignment |
| `engine/valuation.py` | Three-tier valuation across all families |
| `engine/propensity.py` | LightGBM, temporal split, isotonic calibration |
| `engine/decisioner.py` | Message ranking, fatigue-budget knapsack, guardrails |
| `engine/build.py` | Pipeline orchestration + materialization |
</details>

<details>
<summary><b>Serving, evaluation, interface</b></summary>

| Path | What it does |
|---|---|
| `api/main.py` | FastAPI serving layer — reads precomputed JSON, sub-100ms |
| `web/` | aMAX frontend — landing, account switcher, member dashboard |
| `eval/build_notebook.py` | Authors *and* executes `eval/eval.ipynb`; exports every deck chart |
| `scripts/fetch_tabformer.py` | Downloads IBM TabFormer from Kaggle, fits the spend profile |
| `scripts/featured_members.py` | Picks the five case-study members the dashboard switches between |
| `scripts/` | Ground-truth scoring, calibration, single-member trace |
| `tests/` | 68 tests — period arithmetic, attribution, config-honouring, adapter, member-payload invariants, temporal split |
</details>

---

## Commands

After install there is deliberately **no `python` on the system PATH**. Call the venv interpreter directly — `.venv\Scripts\python` on Windows, `.venv/bin/python` elsewhere. `run.py` re-launches itself into `.venv`, so the venv never needs activating.

| Command | What happens |
|---|---|
| `python run.py serve` | Start the FastAPI serving layer on `:8000` |
| `python run.py demo` | data + build + featured — rebuilds everything the demo needs |
| `python run.py data` | Generate seeded synthetic data + ground truth |
| `python run.py build` | Run the analytics pipeline |
| `python run.py featured` | Pick the dashboard's case-study members |
| `python run.py test` | 68 unit tests |
| `python run.py eval` | Score mapping + valuation vs ground truth |
| `python run.py member` | End-to-end trace for one member |
| `python run.py notebook` | Build + execute `eval/eval.ipynb`, export deck charts |
| `python run.py calibrate` | Compare synthetic spend to a fitted real profile |
| `python run.py calibrate --real <csv>` | Fit the profile from a CSV you already have |

`make demo`, `make test` etc. also work where GNU Make is installed.

<details>
<summary><b>Optional: calibrating against real transaction data</b></summary>

```bash
kaggle auth login                       # or set KAGGLE_API_TOKEN
python -m scripts.fetch_tabformer       # download IBM TabFormer + fit the profile
python run.py calibrate                 # report the synthetic-vs-real gap
python run.py demo                      # regenerate against fitted distributions
```

`fetch_tabformer` streams the CSV out of the Kaggle zip rather than extracting it — the archive is ~2.4 GB and the CSV inside ~3.5 GB.

**Stated plainly:** the adapter is built and tested, but until you run the above there is no `config/calibration.json` and the generator uses documented defaults. **Every figure in this README comes from uncalibrated synthetic data.** Calibration fits the input spend distribution only; redemptions, enrollments and entitlements exist in no public dataset, so ground truth stays synthetic either way.

`engine/normalize.py:MCC_FAMILY` covers 32 MCCs and pools the rest as `other`. On a real feed that residual is large, and `fetch_tabformer` prints the exact share.
</details>

---

## API

Base URL `http://localhost:8000`. All responses precomputed JSON. Full schemas, real payloads and UI gotchas: **[docs/BACKEND_SPEC.md](docs/BACKEND_SPEC.md)**.

| Endpoint | Returns |
|----------|---------|
| `GET /health` | liveness |
| `GET /members?limit=50` | member index (`M000000` … `M004999`) |
| `GET /portfolio/summary` | issuer waterfall, gap decomposition, breakage, mapping + model metrics |
| `GET /portfolio/benefits` | per-benefit breakage table (16 rows) |
| `GET /member/{id}/leakage` | three-tier summary + per-benefit breakdown + coverage |
| `GET /member/{id}/nudges` | ranked messages with display-ready reasons |

---

## Design decisions

- **Entitlements are not hard-coded.** Every benefit is a YAML predicate the mapper compiles. A test enumerates every rule in `benefits.yaml` and asserts the engine implements it, so a benefit can never be silently valued at zero.
- **The mapper abstains rather than guesses.** Coverage and abstention are reported metrics.
- **Attribution is an optimizer, not greedy.** Per-transaction credits are indivisible units against a cap — a 0/1 knapsack. Naive greedy strands $2,054.95 the optimizer recovers; see `engine/attribution.worked_example`.
- **Calibration beats ranking.** The probability is multiplied into a dollar figure a customer reads, so we isotonic-calibrate and report Brier, not just AUC.
- **"Wrong card" is an evidence claim.** The state table splits `oncard_eligible` from `offcard_eligible`. That message fires only on *observed* off-card spend.
- **A message's dollars and its deadline refer to the same period.** Closed periods are excluded — that value is realized breakage, not a recoverable opportunity.
- **Guardrails live in code, not in a policy doc.** Never recommend incremental spend exceeding the benefit's value. Suppress mismatch members entirely. Fatigue is a budget (max 3), not a penalty. Protection is awareness, never a loss figure.

## Known limitations

Deliberate, for a prototype:

- Data is synthetic, and the generator and mapper share `engine/merchants.py` — mapping F1 measures internal consistency, not external validation.
- Uplift is heuristic (`propensity × urgency × novelty`), not causal. No experiment has been run.
- The API has no authentication and CORS is open. Local demo only.

## Repo map

```
config/      benefit DSL
data/        generator, adapters, calibration hook
engine/      the analytics pipeline (11 modules)
api/         FastAPI serving layer
web/         aMAX frontend
eval/        notebook builder + ground-truth scoring
scripts/     fetch, calibrate, featured members, single-member trace
tests/       68 tests
docs/        BACKEND_SPEC.md, INSTALL.md, screenshots/
artifacts/   the built dataset — committed, ~45 MB, rebuildable from seed 7
```
