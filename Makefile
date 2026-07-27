# Benefit Under-Utilisation Engine (aMAX) — one-command demo.
#
# Optional. The supported install is ./install.sh or install.ps1, and the
# portable task runner is `python run.py <task>`, which needs no `make` at all.
# This file exists for people who already have GNU Make and prefer it; every
# target below is the same command run.py would issue.
#
# POSIX venvs put the interpreter in bin/, Windows venvs in Scripts/. Pick
# whichever exists rather than assuming, so `make` works under Git Bash too.
PY := $(if $(wildcard .venv/bin/python),.venv/bin/python,.venv/Scripts/python.exe)
MEMBERS ?= 5000
SEED ?= 7

.PHONY: demo data build featured test eval serve member notebook clean

## full pipeline: generate synthetic data -> run engine -> pick demo members
demo: data build featured
	@echo "Demo ready. Run 'make serve' to start the API."

## generate seeded synthetic data + ground truth
data:
	$(PY) -m data.generate --members $(MEMBERS) --seed $(SEED)

## run the analytics pipeline (map -> value -> propensity -> nudge -> materialize)
build:
	$(PY) -m engine.build

## pick the dashboard's case-study members (reads the build's output)
featured:
	$(PY) -m scripts.featured_members

## unit tests (68 — period arithmetic, attribution, payload invariants)
test:
	$(PY) -m pytest -q

## score the engine against ground truth
eval:
	$(PY) -m scripts.eval_mapper
	$(PY) -m scripts.eval_valuation

## start the FastAPI serving layer (also serves web/ at http://127.0.0.1:8000/)
serve:
	$(PY) -m uvicorn api.main:app --reload --port 8000

## end-to-end trace for one member
member:
	$(PY) -m scripts.demo_member

## build + execute eval/eval.ipynb (exports every deck chart to artifacts/)
notebook:
	$(PY) -m eval.build_notebook

## delete the built dataset — `make demo` regenerates it in 4-5 minutes
clean:
	rm -f artifacts/*.parquet artifacts/*.json
	rm -rf artifacts/members
