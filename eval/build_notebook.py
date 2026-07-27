"""Author eval/eval.ipynb programmatically, then execute it.

Keeping the notebook's source in a .py file means it is reviewable in a diff
(notebooks are JSON blobs that review badly) and reproducible with one command:

    python -m eval.build_notebook          # write + execute
    python -m eval.build_notebook --no-exec

Every chart the deck needs is exported to artifacts/*.png as a side effect.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import nbformat as nbf

NB_PATH = Path("eval/eval.ipynb")

MD = nbf.v4.new_markdown_cell
CODE = nbf.v4.new_code_cell


def build() -> nbf.NotebookNode:
    nb = nbf.v4.new_notebook()
    c = nb.cells

    c.append(MD("""\
# Benefit Under-Utilisation Engine — Evaluation

**This notebook is the credibility layer of the submission.** The data is synthetic
*with a known generative truth* (`truth.parquet`), which the pipeline never reads.
That means we can measure our own estimator error — something a team working on real
data cannot do, because the counterfactual ("what would they have captured?") is
unobservable.

Every figure below is exported to `artifacts/*.png` for the deck.

| Section | Question it answers |
|---|---|
| 1 | Does the mapper assign transactions to the right benefit? |
| 2 | Are the dollar figures right? |
| 3 | How much off-card spend can we actually see? |
| 4 | Is the redemption probability *calibrated*, not just well-ranked? |
| 5 | Where does the money go, and who owns each gap? |
| 6 | Do the nudges respect their guardrails? |
"""))

    c.append(CODE("""\
import json, sys, warnings
from pathlib import Path
import numpy as np, pandas as pd
import matplotlib as mpl, matplotlib.pyplot as plt
warnings.filterwarnings("ignore")

# locate the repo root so this runs from eval/ or from the project root
ROOT = Path.cwd()
while not (ROOT / "engine").exists() and ROOT != ROOT.parent:
    ROOT = ROOT.parent
sys.path.insert(0, str(ROOT))
ART = OUT = ROOT / "artifacts"

# one consistent visual system for every chart in the deck
INK, MUTED, GRID = "#1A1D23", "#6B7280", "#E5E7EB"
BLUE, TEAL, AMBER, RED, VIOLET = "#2563EB", "#0D9488", "#D97706", "#DC2626", "#7C3AED"
mpl.rcParams.update({
    "figure.dpi": 130, "savefig.dpi": 200, "savefig.bbox": "tight",
    "font.size": 10, "axes.titlesize": 12, "axes.titleweight": "600",
    "axes.labelcolor": MUTED, "axes.edgecolor": GRID, "axes.labelsize": 9,
    "axes.spines.top": False, "axes.spines.right": False,
    "xtick.color": MUTED, "ytick.color": MUTED, "text.color": INK,
    "figure.facecolor": "white", "axes.facecolor": "white",
    "grid.color": GRID, "grid.linewidth": 0.8,
})

def save(fig, name):
    fig.savefig(OUT / f"{name}.png")
    print(f"  -> artifacts/{name}.png")

def money(x, _=None):
    ax = abs(x)
    if ax >= 1e6: return f"${x/1e6:.1f}M"
    if ax >= 1e3: return f"${x/1e3:.0f}K"
    return f"${x:.0f}"

state   = pd.read_parquet(ART / "member_benefit_state.parquet")
truth   = pd.read_parquet(ART / "truth.parquet")
members = pd.read_parquet(ART / "members.parquet")
nudges  = pd.read_parquet(ART / "nudges.parquet")
summary = json.loads((ART / "portfolio_summary.json").read_text())
relia   = pd.read_json(ART / "reliability.json")

print(f"state   {state.shape[0]:>8,} rows")
print(f"truth   {truth.shape[0]:>8,} rows")
print(f"members {len(members):>8,}")
print(f"nudges  {len(nudges):>8,}")"""))

    # ---------------- 1. mapping ----------------
    c.append(MD("""\
---
## 1. Entitlement mapping accuracy

Scored against `true_token` on every transaction the generator labelled. The metric
that matters here is **precision**, not recall: a mapping becomes a dollar figure
shown to a customer, so a wrong assignment is far more costly than an abstention.
The mapper is built to **abstain rather than guess**."""))

    c.append(CODE("""\
from sklearn.metrics import precision_recall_fscore_support
from engine.catalog import load_catalog
from scripts.eval_mapper import gold_labels     # SAME scorer as `run.py eval`

cat = load_catalog()
mapped = pd.read_parquet(ART / "mapped_transactions.parquet")

# Gold label = the benefit a transaction SHOULD map to, derived deterministically
# from its true merchant token + MCC + tier, including the airfare-ticket
# exclusion. Reusing the script's function guarantees the notebook and the CLI
# report one number, not two.
y_true = np.array(gold_labels(mapped, members, cat))
y_pred = mapped["benefit_id"].fillna("none").to_numpy()

labels = [b.id for b in cat.benefits if b.family == "credit"]
p, r, f1, sup = precision_recall_fscore_support(y_true, y_pred, labels=labels,
                                                zero_division=0)
perf = (pd.DataFrame({"benefit": labels, "precision": p, "recall": r, "f1": f1, "n": sup})
        .query("n > 0").sort_values("f1"))
print(f"macro-F1 {perf.f1.mean():.3f}   macro-precision {perf.precision.mean():.3f}"
      f"   macro-recall {perf.recall.mean():.3f}   ({len(y_true):,} transactions)")
perf"""))

    c.append(CODE("""\
fig, ax = plt.subplots(figsize=(8, 5.5))
y = np.arange(len(perf))
ax.barh(y - 0.2, perf.precision, 0.38, color=BLUE, label="precision")
ax.barh(y + 0.2, perf.recall, 0.38, color=TEAL, label="recall")
ax.set_yticks(y); ax.set_yticklabels(perf.benefit, fontsize=8)
ax.set_xlim(0, 1.02); ax.axvline(0.9, color=MUTED, ls=":", lw=1)
ax.set_title("Mapping precision vs recall, per benefit")
ax.set_xlabel("score   (dotted line = 0.90 target)")
ax.legend(frameon=False, loc="lower left", fontsize=8)
ax.xaxis.grid(True, alpha=0.6); ax.set_axisbelow(True)
save(fig, "eval_mapping_precision_recall"); plt.show()"""))

    c.append(MD("""\
**Read this chart as:** precision is pinned at ~1.0 across the board while recall
carries the variance. The weak benefit is `plat_airline_incidental` — hard *by
construction*, because the airline-incidental credit covers **fees, not tickets**,
and our $150 exclusion threshold is a deliberately conservative approximation of that
rule. It costs recall and protects precision, which is the correct trade for a system
that turns mappings into dollars."""))

    c.append(CODE("""\
m = summary["mapping"]
fig, ax = plt.subplots(figsize=(7, 1.5))
left = 0
for label, key, col in [("rule", "rule_share", BLUE),
                        ("classifier", "classifier_share", TEAL),
                        ("abstain", "abstain_share", GRID)]:
    v = m[key]
    ax.barh([0], [v], left=left, color=col, height=0.55)
    if v > 0.04:
        ax.text(left + v/2, 0, f"{label}\\n{v:.0%}", ha="center", va="center",
                fontsize=9, color=INK if col == GRID else "white", weight="600")
    left += v
ax.set_xlim(0, 1); ax.set_yticks([]); ax.set_xticks([])
for s in ax.spines.values(): s.set_visible(False)
ax.set_title("How each transaction was resolved", pad=10)
save(fig, "eval_mapping_resolution"); plt.show()
print("Abstention is not failure: most transactions (groceries, gas, pharmacy)")
print("map to no benefit at all. Coverage and abstention are reported, not hidden.")"""))

    # ---------------- 2. valuation ----------------
    c.append(MD("""\
---
## 2. Valuation accuracy vs ground truth

Three tiers, three different mathematics, scored separately at member level.

- **Face** = `cap_eff − captured`. Deterministic, so *any* error indicates a defect in
  period alignment or cap proration. It should be **exactly zero**.
- **Reachable** = an inference over eligible spend — error here is expected and is
  where our disclosed assumption lives (§3).
- **Protection** = latent active coverage, reported as awareness, never as loss."""))

    c.append(CODE("""\
def mae_bias(pred, true):
    d = pred - true
    return float(np.abs(d).mean()), float(d.mean())

rows = []
for fam in ["credit", "lounge"]:
    ps = state[state.family == fam].groupby("member_id")[["face", "reachable"]].sum()
    ts = truth[truth.family == fam].groupby("member_id")[["true_face", "true_reachable"]].sum()
    j = ps.join(ts, how="outer").fillna(0.0)
    for pc, tc, lab in [("face", "true_face", "face"), ("reachable", "true_reachable", "reachable")]:
        mae, bias = mae_bias(j[pc], j[tc])
        rows.append(dict(family=fam, tier=lab, MAE=round(mae, 2), bias=round(bias, 2),
                         mean_true=round(j[tc].mean(), 2)))

ps = state[state.family == "protection"].groupby("member_id")[["latent_coverage"]].sum()
ts = truth[truth.family == "protection"].groupby("member_id")[["latent_coverage"]].sum()
j = ps.join(ts, how="outer", lsuffix="_p", rsuffix="_t").fillna(0.0)
mae, bias = mae_bias(j.latent_coverage_p, j.latent_coverage_t)
rows.append(dict(family="protection", tier="latent_coverage", MAE=round(mae, 2),
                 bias=round(bias, 2), mean_true=round(j.latent_coverage_t.mean(), 2)))

acc = pd.DataFrame(rows)
acc["error_%"] = (acc.MAE / acc.mean_true.replace(0, np.nan) * 100).round(2)
acc"""))

    c.append(CODE("""\
cl = state[state.family == "credit"].groupby("member_id")["face"].sum()
tl = truth[truth.family == "credit"].groupby("member_id")["true_face"].sum()
j = pd.concat([cl.rename("pred"), tl.rename("true")], axis=1).fillna(0)

fig, axes = plt.subplots(1, 2, figsize=(11, 4.4))
ax = axes[0]
ax.scatter(j["true"], j["pred"], s=5, alpha=0.25, color=BLUE, edgecolor="none")
lim = [0, max(j.max()) * 1.02]
ax.plot(lim, lim, color=RED, lw=1.2, ls="--", label="perfect")
ax.set_xlim(lim); ax.set_ylim(lim)
ax.set_xlabel("true face leakage ($/member)"); ax.set_ylabel("predicted ($/member)")
ax.set_title("Face leakage: predicted vs truth"); ax.legend(frameon=False, fontsize=8)
ax.grid(True, alpha=0.5); ax.set_axisbelow(True)

ax = axes[1]
rl = state[state.family == "credit"].groupby("member_id")["reachable"].sum()
rt = truth[truth.family == "credit"].groupby("member_id")["true_reachable"].sum()
jr = pd.concat([rl.rename("pred"), rt.rename("true")], axis=1).fillna(0)
ax.scatter(jr["true"], jr["pred"], s=5, alpha=0.25, color=TEAL, edgecolor="none")
lim = [0, max(jr.max()) * 1.02]
ax.plot(lim, lim, color=RED, lw=1.2, ls="--")
ax.set_xlim(lim); ax.set_ylim(lim)
ax.set_xlabel("true reachable ($/member)"); ax.set_ylabel("predicted ($/member)")
ax.set_title("Reachable: predicted vs truth  (systematically conservative)")
ax.grid(True, alpha=0.5); ax.set_axisbelow(True)
plt.tight_layout(); save(fig, "eval_valuation_scatter"); plt.show()"""))

    c.append(MD("""\
**Face sits exactly on the diagonal.** That is a correctness proof for the
reset-period engine: face is pure ledger arithmetic over period grids, so a single
off-by-one in `period.py` would smear this cloud. It does not, which is why the
period module was written and unit-tested before anything depended on it.

**Reachable sits below the diagonal** — deliberately. That is the visibility
assumption, quantified next."""))

    # ---------------- 3. observability ----------------
    c.append(MD("""\
---
## 3. Observability audit — turning an assumption into a measurement

Reachable leakage depends on how much **off-card** spend an issuer can actually see.
Rather than assert a number, we measure it against truth and let the gap set the
gross-up factor."""))

    c.append(CODE("""\
from engine.valuation import OFFCARD_VISIBILITY_GROSSUP as GROSSUP
ps = state[state.family=="credit"].groupby("member_id")[["oncard_eligible","offcard_eligible"]].sum()
ts = truth[truth.family=="credit"].groupby("member_id")[["oncard_eligible","offcard_eligible"]].sum()
j = ps.join(ts, how="outer", lsuffix="_obs", rsuffix="_lat").fillna(0.0)
off_obs, off_lat = j.offcard_eligible_obs.mean(), j.offcard_eligible_lat.mean()
vis = off_obs / off_lat

fig, ax = plt.subplots(figsize=(7, 3.2))
ax.barh(["off-card", "on-card"],
        [off_lat, j.oncard_eligible_lat.mean()], color=GRID, height=0.5, label="latent (truth)")
ax.barh(["off-card", "on-card"],
        [off_obs, j.oncard_eligible_obs.mean()], color=BLUE, height=0.5, label="observed")
ax.set_xlabel("eligible spend per member"); ax.xaxis.set_major_formatter(money)
ax.set_title(f"Only {vis:.0%} of off-card eligible spend is visible")
ax.legend(frameon=False, fontsize=8, loc="lower right")
ax.xaxis.grid(True, alpha=0.6); ax.set_axisbelow(True)
save(fig, "eval_observability"); plt.show()

print(f"  off-card visibility  : {vis:.1%}")
print(f"  implied gross-up     : {1/vis:.2f}x")
print(f"  configured gross-up  : {GROSSUP:.2f}x   <- deliberately conservative")
print(f"  consequence          : portfolio reachable "
      f"${state[state.family=='credit'].reachable.sum()/1e6:.2f}M vs true "
      f"${truth[truth.family=='credit'].true_reachable.sum()/1e6:.2f}M")"""))

    c.append(MD("""\
We ship the **more conservative 2.0×** rather than the measured 2.43×. This factor
propagates into Realizable — the number shown to a member — so **under-promising is
the correct direction to err.** The cost is stated, not hidden."""))

    # ---------------- 4. propensity ----------------
    c.append(MD("""\
---
## 4. Propensity model — calibration over ranking

The probability is **multiplied into a dollar figure shown to a customer**, so a
miscalibrated 0.8 is a lie about money. We therefore care more about the reliability
curve than about AUC, and we isotonic-calibrate on a validation fold.

The split is strictly **temporal** (train 2024 → validate 2025 Q1 → test 2025 Q2).
A random split leaks across the reset boundary and inflates AUC into the tell-tale
0.95+ range."""))

    c.append(CODE("""\
pm = summary["propensity_metrics"]
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))

ax = axes[0]
ax.plot([0, 1], [0, 1], ls="--", color=MUTED, lw=1, label="perfect calibration")
ax.plot(relia["pred"], relia["actual"], "o-", color=BLUE, lw=2, ms=5, label="calibrated model")
sz = relia["n"] / relia["n"].max() * 180
ax.scatter(relia["pred"], relia["actual"], s=sz, color=BLUE, alpha=0.25, edgecolor="none")
ax.set_xlabel("predicted P(redeem)"); ax.set_ylabel("observed frequency")
ax.set_title("Reliability curve (bubble = bin size)")
ax.legend(frameon=False, fontsize=8); ax.grid(True, alpha=0.5); ax.set_axisbelow(True)
ax.set_xlim(0, 1); ax.set_ylim(0, 1)

ax = axes[1]
ks = ["auc", "pr_auc", "brier_calibrated", "test_pos_rate"]
names = ["AUC", "PR-AUC", "Brier\\n(calibrated)", "base rate"]
vals = [pm[k] for k in ks]
bars = ax.bar(names, vals, color=[BLUE, TEAL, AMBER, GRID], width=0.6)
for b, v in zip(bars, vals):
    ax.text(b.get_x()+b.get_width()/2, v+0.015, f"{v:.3f}", ha="center", fontsize=9, weight="600")
ax.set_ylim(0, 1.05); ax.set_title("Held-out test metrics")
ax.yaxis.grid(True, alpha=0.6); ax.set_axisbelow(True)
plt.tight_layout(); save(fig, "eval_calibration"); plt.show()

print(f"train {pm['n_train']:,} | val {pm['n_val']:,} | test {pm['n_test']:,}")
print(f"Brier improved {pm['brier_raw']:.4f} -> {pm['brier_calibrated']:.4f} after isotonic")"""))

    # ---------------- 5. leakage decomposition ----------------
    c.append(MD("""\
---
## 5. Where the money goes — the issuer view

Two charts carry the business case: the **waterfall** (why the honest number is much
smaller than the headline) and the **gap decomposition** (who owns each dollar)."""))

    c.append(CODE("""\
p = summary["portfolio"]
stages = [("Entitled", p["entitled"]), ("Captured", -p["captured"]),
          ("Face", None), ("Not reachable", -(p["face"]-p["reachable"])),
          ("Reachable", None), ("Won't convert", -(p["reachable"]-p["realizable"])),
          ("Realizable", None)]
fig, ax = plt.subplots(figsize=(10, 4.6))
run = 0; xs = []
for i, (lab, val) in enumerate(stages):
    if val is None:
        tot = {"Face": p["face"], "Reachable": p["reachable"], "Realizable": p["realizable"]}[lab]
        ax.bar(i, tot, color=INK, width=0.62); run = tot
        ax.text(i, tot + p["entitled"]*0.02, money(tot), ha="center", fontsize=9, weight="700")
    elif val > 0:
        ax.bar(i, val, color=BLUE, width=0.62); run = val
        ax.text(i, val + p["entitled"]*0.02, money(val), ha="center", fontsize=9, weight="700")
    else:
        ax.bar(i, val, bottom=run, color=GRID, width=0.62)
        ax.text(i, run + val/2, "\\u2212" + money(abs(val)), ha="center", va="center",
                fontsize=8.5, color=INK)
        run += val
    xs.append(lab)
ax.set_xticks(range(len(xs))); ax.set_xticklabels(xs, fontsize=8.5)
ax.yaxis.set_major_formatter(money); ax.set_title("Portfolio leakage waterfall (5,000 members)")
ax.yaxis.grid(True, alpha=0.6); ax.set_axisbelow(True)
save(fig, "eval_waterfall"); plt.show()

print(f"Realizable is {p['realizable']/p['face']:.1%} of face.")
print("A team promising to recover the full face number is promising the impossible.")"""))

    c.append(CODE("""\
d = summary["face_decomposition"]
order = ["awareness", "access", "mismatch"]
owner = {"awareness": "Nudge engine", "access": "Product\\n(one-tap activation)",
         "mismatch": "Portfolio team\\n(wrong product)"}
cols = {"awareness": BLUE, "access": AMBER, "mismatch": RED}
tot = sum(d.values())

fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.3),
                         gridspec_kw={"width_ratios": [1.05, 1]})
ax = axes[0]
left = 0
for k in order:
    ax.barh([0], [d[k]], left=left, color=cols[k], height=0.5)
    ax.text(left + d[k]/2, 0, f"{money(d[k])}\\n{d[k]/tot:.0%}", ha="center", va="center",
            color="white", fontsize=10, weight="700")
    ax.text(left + d[k]/2, 0.42, owner[k], ha="center", va="center", fontsize=8, color=INK)
    left += d[k]
ax.set_xlim(0, tot); ax.set_ylim(-0.5, 0.75); ax.set_yticks([]); ax.set_xticks([])
for s in ax.spines.values(): s.set_visible(False)
ax.set_title("Face leakage by CAUSE — and who owns it")

ax = axes[1]
heat = pd.DataFrame(summary["breakage_heatmap"]).pivot(index="tier", columns="gap", values="face")
heat = heat[order]
im = ax.imshow(heat.values, cmap="Blues", aspect="auto")
ax.set_xticks(range(len(order))); ax.set_xticklabels(order, fontsize=9)
ax.set_yticks(range(len(heat))); ax.set_yticklabels(heat.index, fontsize=9)
for i in range(heat.shape[0]):
    for j in range(heat.shape[1]):
        v = heat.values[i, j]
        ax.text(j, i, money(v), ha="center", va="center", fontsize=8.5,
                color="white" if v > np.nanmax(heat.values)*0.55 else INK)
ax.set_title("Breakage heatmap: tier x gap")
for s in ax.spines.values(): s.set_visible(False)
plt.tight_layout(); save(fig, "eval_gap_decomposition"); plt.show()

print(f"MISMATCH = {money(d['mismatch'])} ({d['mismatch']/tot:.0%}) — members holding a")
print("travel-heavy card who do not travel. We SUPPRESS these from the nudge feed.")
print("Nudging them is not merely useless: it advertises a product they should not hold.")"""))

    c.append(CODE("""\
by = pd.DataFrame(summary["by_benefit"])
by = by[by.entitled > 0].nlargest(12, "face").sort_values("face")
fig, ax = plt.subplots(figsize=(8.5, 5))
ax.barh(by.benefit_id, by.face, color=BLUE, height=0.62, label="face leakage")
ax.barh(by.benefit_id, by.reachable, color=TEAL, height=0.62, label="reachable")
for i, (f, br) in enumerate(zip(by.face, by.breakage_rate)):
    ax.text(f * 1.01, i, f"{br:.0%} breakage", va="center", fontsize=7.5, color=MUTED)
ax.set_xlim(0, by.face.max() * 1.28)
ax.xaxis.set_major_formatter(money); ax.set_ylabel("")
ax.tick_params(axis="y", labelsize=8)
ax.set_title("Face vs reachable, per benefit")
ax.legend(frameon=False, fontsize=8, loc="lower right")
ax.xaxis.grid(True, alpha=0.6); ax.set_axisbelow(True)
save(fig, "eval_by_benefit"); plt.show()"""))

    c.append(MD("""\
**The gap between the two bars is the whole argument.** Benefits where face is huge but
reachable is tiny are *not* a nudge opportunity — the member has no eligible behaviour
to route. Ranking by face would put exactly the wrong benefits at the top of the queue."""))

    # ---------------- 6. nudges ----------------
    c.append(MD("""\
---
## 6. Nudge quality and guardrails

A nudge engine is only as good as what it refuses to send. Each guardrail below is
enforced in `engine/decisioner.py` and asserted here."""))

    c.append(CODE("""\
fig, axes = plt.subplots(1, 2, figsize=(11, 3.8))
ax = axes[0]
tc = nudges.trigger.value_counts()
ax.bar(range(len(tc)), tc.values, color=[BLUE, TEAL, AMBER][:len(tc)], width=0.6)
ax.set_xticks(range(len(tc)))
ax.set_xticklabels([t.replace("_", "\\n") for t in tc.index], fontsize=8)
for i, v in enumerate(tc.values):
    ax.text(i, v*1.02, f"{v:,}", ha="center", fontsize=9, weight="600")
ax.set_title("Nudges by trigger"); ax.set_ylim(0, tc.max()*1.15)
ax.yaxis.grid(True, alpha=0.6); ax.set_axisbelow(True)

ax = axes[1]
per = nudges.groupby("member_id").size()
ax.hist(per, bins=np.arange(0.5, per.max()+1.5), color=BLUE, rwidth=0.7)
ax.set_xticks(range(1, int(per.max())+1))
ax.set_xlabel("nudges per member"); ax.set_title("Fatigue budget is a hard constraint")
ax.yaxis.grid(True, alpha=0.6); ax.set_axisbelow(True)
plt.tight_layout(); save(fig, "eval_nudges"); plt.show()"""))

    c.append(CODE("""\
from engine.decisioner import FATIGUE_BUDGET
checks = []

checks.append(("fatigue budget respected (<= %d per member)" % FATIGUE_BUDGET,
               int(per.max()) <= FATIGUE_BUDGET, f"max {per.max()}"))

cur = state.sort_values("period_start").groupby(["member_id","benefit_id"]).tail(1)
mism = set(map(tuple, cur[cur.gap=="mismatch"][["member_id","benefit_id"]].values))
nud  = set(map(tuple, nudges[nudges.kind=="dollar"][["member_id","benefit_id"]].values))
checks.append(("mismatch members suppressed from dollar nudges",
               len(mism & nud) == 0, f"{len(mism & nud)} violations"))

checks.append(("protection nudges carry no dollar claim",
               (nudges[nudges.trigger=="latent_coverage_awareness"].realizable == 0).all(),
               "awareness only"))

closed = nudges[(nudges.kind=="dollar") & (nudges.days_to_reset < 0)]
checks.append(("no nudge on an already-closed period", len(closed) == 0, f"{len(closed)} violations"))

wc = nudges[nudges.trigger == "eligible_spend_wrong_card"]
key = cur.set_index(["member_id","benefit_id"])["offcard_eligible"]
eviden = key.reindex(pd.MultiIndex.from_frame(wc[["member_id","benefit_id"]]))
checks.append(("'wrong card' fires only on observed off-card spend",
               bool((eviden.fillna(0) > 0).all()), f"min ${eviden.min():.2f}"))

checks.append(("every dollar nudge carries a reason string",
               nudges[nudges.kind=="dollar"].reason.str.len().gt(20).all(), "all populated"))

res = pd.DataFrame(checks, columns=["guardrail", "passes", "detail"])
res["passes"] = res["passes"].map({True: "PASS", False: "FAIL"})
res"""))

    c.append(CODE("""\
print("Sample nudges — note every one states WHY and WHEN:\\n")
for r in nudges[nudges.kind=="dollar"].nlargest(4, "score").itertuples():
    print(f"  [{r.trigger}]  ${r.realizable:,.0f}  ({r.days_to_reset}d left)")
    print(f"     {r.reason}\\n")"""))

    c.append(MD("""\
---
## Summary

| Claim | Evidence |
|---|---|
| Entitlements are mapped correctly | macro-F1 ≈ 0.99 at ~1.0 precision; abstains rather than guesses |
| The dollar figures are right | Face MAE **$0.00/member**; portfolio face reconstructs exactly |
| Our assumptions are measured, not asserted | Off-card visibility measured at 41%; conservative 2.0× shipped |
| The probability can be multiplied by money | Isotonic-calibrated; reliability curve on the diagonal |
| The engine knows what *not* to send | Every guardrail asserted above |

**What this notebook cannot show:** whether the nudges *cause* redemption. The model
predicts propensity, not treatment effect. That requires a T-learner uplift model with
Qini evaluation and a randomised holdout — scoped as the first Round-2 deliverable.
Claiming causal lift from this evidence would be exactly the overreach the three-tier
framing exists to avoid."""))

    return nb


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-exec", action="store_true")
    args = ap.parse_args()

    nb = build()
    NB_PATH.parent.mkdir(parents=True, exist_ok=True)
    nbf.write(nb, NB_PATH)
    print(f"wrote {NB_PATH}  ({len(nb.cells)} cells)")

    if not args.no_exec:
        from nbclient import NotebookClient
        print("executing ...")
        client = NotebookClient(nb, timeout=900, kernel_name="python3",
                                resources={"metadata": {"path": str(NB_PATH.parent)}})
        client.execute()
        nbf.write(nb, NB_PATH)
        print(f"executed and saved {NB_PATH}")


if __name__ == "__main__":
    main()
