"""Portable task runner (no `make` needed on Windows).

    python run.py demo     data + build + featured — everything the demo needs
    python run.py data     generate seeded synthetic data + ground truth
    python run.py build    run the analytics pipeline
    python run.py featured pick the dashboard's case-study members
    python run.py test     unit tests
    python run.py eval     score mapping + valuation vs ground truth
    python run.py serve    start the FastAPI serving layer
    python run.py member   end-to-end trace for one member
    python run.py notebook build + execute eval/eval.ipynb (exports deck charts)
    python run.py calibrate    compare synthetic spend to a fitted real profile
    python run.py calibrate --real <tabformer.csv>   fit the profile from real data

`featured` reads the build's output, so it runs after `build`, never before —
`demo` chains all three in that order.
"""
import subprocess
import sys
from pathlib import Path

PY = str(Path(".venv/Scripts/python.exe") if sys.platform == "win32"
         else Path(".venv/bin/python"))
if not Path(PY).exists():
    PY = sys.executable

TASKS = {
    "data":  [PY, "-m", "data.generate"],
    "build": [PY, "-m", "engine.build"],
    "featured": [PY, "-m", "scripts.featured_members"],
    "test":  [PY, "-m", "pytest", "-q"],
    "serve": [PY, "-m", "uvicorn", "api.main:app", "--reload", "--port", "8000"],
    "member": [PY, "-m", "scripts.demo_member"],
    "notebook": [PY, "-m", "eval.build_notebook"],
    "calibrate": [PY, "-m", "scripts.calibrate"],
}


def run(cmd):
    print(">", " ".join(cmd))
    return subprocess.call(cmd)


def main():
    task = sys.argv[1] if len(sys.argv) > 1 else "demo"
    extra = sys.argv[2:]
    if task == "demo":
        # Stop at the first failure. Chaining past a broken generate just
        # produces a pipeline error thirty seconds later that points at the
        # wrong stage.
        for stage in ("data", "build", "featured"):
            if run(TASKS[stage]) != 0:
                sys.exit(1)
    elif task == "eval":
        run([PY, "-m", "scripts.eval_mapper"])
        run([PY, "-m", "scripts.eval_valuation"])
    elif task in TASKS:
        run(TASKS[task] + extra)
    else:
        print(__doc__)
        sys.exit(1)


if __name__ == "__main__":
    main()
