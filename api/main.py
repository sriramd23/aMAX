"""FastAPI serving layer — reads precomputed JSON, zero model calls at request time.

    GET /health
    GET /portfolio/summary                 issuer-view aggregates
    GET /portfolio/benefits                per-benefit breakage table
    GET /members                           list a sample of member ids
    GET /members/featured                  the demo's seven case-study members
    GET /member/{id}/leakage               member-view three-tier summary + benefits
    GET /member/{id}/nudges                ranked nudges for the member

The response shapes are documented, with real payloads, in BACKEND_SPEC.md.

Vocabulary note: the keys this module serves are the engine's own — `face`,
`reachable`, `realizable`, `awareness`, `access`, `mismatch`, and the route name
`/leakage` itself. They are deliberately not renamed; the parquet schema, the
tests and the deck all use them. Everything a cardholder reads is translated at
the presentation layer instead — `face` renders as "Not claimed", `reachable` as
"You can claim", `realizable` as "Likely". The full table is BACKEND_SPEC.md §2,
and the implementation is in web/dashboard.html.

Run:  python run.py serve
      .venv/Scripts/python.exe -m uvicorn api.main:app --port 8000   (Windows, direct)
      .venv/bin/python -m uvicorn api.main:app --port 8000           (POSIX, direct)
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from engine.paths import ARTIFACTS, MEMBERS_DIR, PORTFOLIO_SUMMARY

FEATURED_MEMBERS = ARTIFACTS / "featured_members.json"

WEB_DIR = Path(__file__).resolve().parent.parent / "web"

app = FastAPI(title="Benefit Under-Utilisation Engine", version="0.1.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"],
                   allow_headers=["*"])


def _load_member(mid: str) -> dict:
    path = MEMBERS_DIR / f"{mid}.json"
    if not path.exists():
        raise HTTPException(404, f"member {mid} not found — run `python run.py build`")
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _load_summary() -> dict:
    if not PORTFOLIO_SUMMARY.exists():
        raise HTTPException(503, "portfolio summary missing — run `python run.py build`")
    with open(PORTFOLIO_SUMMARY, encoding="utf-8") as fh:
        return json.load(fh)


@app.get("/health")
def health():
    return {"status": "ok", "members_dir": MEMBERS_DIR.exists()}


@app.get("/portfolio/summary")
def portfolio_summary():
    return _load_summary()


@app.get("/portfolio/benefits")
def portfolio_benefits():
    return _load_summary().get("by_benefit", [])


@app.get("/members")
def members(limit: int = 50):
    ids = sorted(p.stem for p in MEMBERS_DIR.glob("*.json"))
    return {"count": len(ids), "sample": ids[:limit]}


@app.get("/members/featured")
def members_featured():
    """The demo's case studies — top-scoring example of each gap pattern.

    Seven members: the five gap patterns (awareness, access, mismatch,
    optimizer, dormant) plus one Gold and one Everyday account, so the
    switcher also shows tier variety.

    Derived by `python -m scripts.featured_members`, not hand-picked, so the
    dashboard's member switcher opens on a member whose story is legible
    instead of on whichever id sorts first. The ids are not stable across a
    regenerate — re-run that script after every `python run.py build`.
    """
    if not FEATURED_MEMBERS.exists():
        raise HTTPException(503, "featured members missing — run "
                                 "`python -m scripts.featured_members`")
    with open(FEATURED_MEMBERS, encoding="utf-8") as fh:
        return json.load(fh)


@app.get("/member/{mid}/leakage")
def member_leakage(mid: str):
    m = _load_member(mid)
    return {"member_id": m["member_id"], "tier": m["tier"],
            "annual_fee": m["annual_fee"], "as_of": m["as_of"],
            "summary": m["summary"], "benefits": m["benefits"],
            "coverage": m["coverage"]}


@app.get("/member/{mid}/nudges")
def member_nudges(mid: str):
    m = _load_member(mid)
    return {"member_id": m["member_id"], "top_nudges": m["top_nudges"]}


# --- Static frontend (aMAX homepage + sign-in + dashboard, from Claude Design) ---
# Mounted last so the API routes above take precedence. `html=True` serves
# web/index.html at "/" and resolves "/dashboard.html" directly.
if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
