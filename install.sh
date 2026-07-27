#!/usr/bin/env sh
#
# Fresh-machine install for the Benefit Under-Utilisation engine (aMAX).
#
# Assumes nothing is on the machine -- no Python, no pip. It fetches uv (a
# single standalone binary), has uv fetch a private Python 3.12, builds the
# venv, installs the pinned dependencies, and runs the tests.
#
# Linux, macOS, and Windows under Git Bash. On Windows with no Git Bash, use
# install.ps1 instead -- same steps, no dependencies beyond PowerShell.
#
#   ./install.sh                    install and verify
#   ./install.sh --serve            ...then start the API and leave it running
#   ./install.sh --rebuild-data     regenerate the dataset instead of using the shipped one
#   ./install.sh --members 1000     smaller book -- faster to rebuild, same code path
#   ./install.sh --skip-tests       skip the 68-test suite
#   ./install.sh --with-eval        also score vs ground truth + build the notebook
#   ./install.sh --python <exe>     use a specific interpreter, not a uv-managed one
#   ./install.sh --venv <dir>       virtualenv location (default .venv)
#   ./install.sh --seed <n>         generator seed (default 7)
#   ./install.sh --help
#
# The dataset ships inside this folder, so the usual run is a few minutes of
# downloads and then the tests. Rebuilding is deterministic from the seed and
# reproduces the same figures, but it costs 4-5 minutes, so it is opt-in.
#
# Nothing is installed system-wide except uv, and nothing is written outside
# this folder and uv's own cache under $HOME.

set -eu

MEMBERS=5000
SEED=7
REBUILD_DATA=0
SKIP_TESTS=0
WITH_EVAL=0
SERVE=0
PYTHON=""
VENV=".venv"

REPO="$(cd "$(dirname "$0")" && pwd)"
cd "$REPO"

if [ -t 1 ]; then B=$(printf '\033[1m'); R=$(printf '\033[0m'); D=$(printf '\033[2m')
else B=""; R=""; D=""; fi

say()  { printf '\n%s==> %s%s\n' "$B" "$*" "$R"; }
note() { printf '%s    %s%s\n' "$D" "$*" "$R"; }
die()  { printf '\n%serror: %s%s\n' "$(printf '\033[31m')" "$*" "$R" >&2; exit 1; }
have() { command -v "$1" >/dev/null 2>&1; }

# Print the header comment as the help text, so usage lives in exactly one
# place and cannot drift from the flags parsed below.
usage() {
  awk 'NR>2 && /^#/ { sub(/^# ?/, ""); print; next } NR>2 { exit }' "$0"
  exit 0
}

while [ $# -gt 0 ]; do
  case "$1" in
    --members)      MEMBERS="${2:?--members needs a number}";      shift 2 ;;
    --seed)         SEED="${2:?--seed needs a number}";            shift 2 ;;
    --python)       PYTHON="${2:?--python needs an interpreter}";  shift 2 ;;
    --venv)         VENV="${2:?--venv needs a path}";              shift 2 ;;
    --rebuild-data) REBUILD_DATA=1; shift ;;
    --skip-tests)   SKIP_TESTS=1;   shift ;;
    --with-eval)    WITH_EVAL=1;    shift ;;
    --serve)        SERVE=1;        shift ;;
    -h|--help)      usage ;;
    *)              die "unknown option: $1  (try --help)" ;;
  esac
done

[ -f requirements.txt ] || die "requirements.txt not found -- run this from inside the project folder"

# uv's cache lives under $HOME while the venv lives here. When those are on
# different filesystems -- an unzipped folder on D:, a USB stick, a mounted
# volume -- uv cannot hardlink and prints a warning that reads like a failure.
# Copying is marginally slower and says nothing alarming.
export UV_LINK_MODE=copy

# ------------------------------------------------------------------ 1. uv --
# uv is the whole bootstrap story: a standalone binary with no Python of its
# own, which is exactly what a machine with no Python needs, and it manages
# interpreters as well as packages.
say "Looking for uv"

# The installer drops uv here and asks you to restart your shell. Nobody
# should have to restart anything, so put it on PATH for this process.
PATH="$HOME/.local/bin:$PATH"

if have uv; then
  note "found $(command -v uv)"
else
  note "not installed -- fetching it from astral.sh (about 30 MB)"
  INSTALLER="$(mktemp)"
  fetched=0

  # Git Bash's curl uses Windows schannel, which fails on some corporate and
  # campus networks with CRYPT_E_NO_REVOCATION_CHECK -- it cannot reach the
  # CA's revocation list, so it refuses a certificate that is otherwise fine.
  # Try the strict fetch first and only relax revocation checking if that is
  # the specific thing standing in the way.
  if have curl; then
    if curl -fsSL https://astral.sh/uv/install.sh -o "$INSTALLER" 2>/dev/null; then
      fetched=1
    elif curl -fsSL --ssl-no-revoke https://astral.sh/uv/install.sh -o "$INSTALLER" 2>/dev/null; then
      note "certificate revocation check unavailable -- retried without it"
      fetched=1
    fi
  fi
  if [ "$fetched" -eq 0 ] && have wget; then
    wget -qO "$INSTALLER" https://astral.sh/uv/install.sh && fetched=1
  fi
  # Last resort on Windows: Git Bash always has PowerShell next door, and it
  # uses the Windows certificate store rather than curl's copy.
  if [ "$fetched" -eq 0 ] && have powershell.exe; then
    note "falling back to PowerShell for the download"
    powershell.exe -NoProfile -Command \
      "[Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; \
       Invoke-RestMethod https://astral.sh/uv/install.sh -UseBasicParsing -OutFile '$(cygpath -w "$INSTALLER" 2>/dev/null || echo "$INSTALLER")'" \
      >/dev/null 2>&1 && fetched=1
  fi

  [ "$fetched" -eq 1 ] || die "could not download uv.
    Most likely no internet, or a proxy intercepting HTTPS. Install uv by hand
    from https://github.com/astral-sh/uv/releases, put it on PATH, and re-run."

  sh "$INSTALLER" >/dev/null 2>&1 || die "the uv installer failed"
  rm -f "$INSTALLER"
  PATH="$HOME/.local/bin:$PATH"
  have uv || die "uv installed but is not on PATH. Open a new terminal and re-run."
  note "installed $(command -v uv)"
fi

# ---------------------------------------------------------- 2. interpreter --
# 3.11 or 3.12. Not 3.13+: the pinned scientific wheels do not all publish for
# it, and discovering that three minutes into a resolve is miserable. Whatever
# Python is already on this laptop is irrelevant -- uv fetches a private 3.12
# into its own cache and touches nothing else on the system.
if [ -n "$PYTHON" ]; then
  say "Using the interpreter you asked for: $PYTHON"
  PY_REQUEST="$PYTHON"
else
  PY_REQUEST="3.12"
  say "Fetching a private Python 3.12 (skipped if uv already has one)"
  uv python install 3.12
fi

# ----------------------------------------------------------------- 3. venv --
# Windows venvs put the interpreter in Scripts/, POSIX ones in bin/. Under Git
# Bash you get the Windows layout from a POSIX shell, so check both.
venv_python() {
  if   [ -x "$1/bin/python" ];         then printf '%s' "$1/bin/python"
  elif [ -x "$1/Scripts/python.exe" ]; then printf '%s' "$1/Scripts/python.exe"
  fi
}

py_ok() {
  [ -n "${1:-}" ] || return 1
  "$1" -c 'import sys; raise SystemExit(0 if (3,11) <= sys.version_info < (3,13) else 1)' \
    >/dev/null 2>&1
}

PY="$(venv_python "$VENV")"
if [ -n "$PY" ] && py_ok "$PY"; then
  say "Reusing $VENV (Python $("$PY" -c 'import platform; print(platform.python_version())'))"
else
  if [ -e "$VENV" ]; then
    # A venv on the wrong Python is worse than no venv: it installs cleanly and
    # then fails somewhere deep in the pipeline.
    note "$VENV exists but is unusable or on the wrong Python -- recreating it"
    rm -rf "$VENV"
  fi
  say "Creating $VENV"
  uv venv --python "$PY_REQUEST" "$VENV"
  PY="$(venv_python "$VENV")"
  [ -n "$PY" ] || die "no interpreter inside $VENV -- venv creation failed"
fi

say "Installing dependencies"
uv pip install --python "$PY" -r requirements.txt

# ----------------------------------------------------------------- 4. data --
# Relative, deliberately. Under Git Bash $REPO is a POSIX path (/g/project),
# which the Windows Python inside the venv cannot resolve. We already cd'd to
# the repo, so a relative path is correct for both shells and both Pythons.
ARTIFACTS="artifacts"
MEMBERS_DIR="$ARTIFACTS/members"

# A zip that was truncated, or unpacked by a tool that quietly dropped files,
# should surface here rather than as a 404 in the middle of the demo -- so
# check that every featured member actually has a payload on disk.
have_dataset() {
  [ -f "$ARTIFACTS/portfolio_summary.json" ] || return 1
  [ -f "$ARTIFACTS/featured_members.json" ]  || return 1
  [ -d "$MEMBERS_DIR" ]                      || return 1
  "$PY" - "$ARTIFACTS" <<'PYEOF' >/dev/null 2>&1
import json, sys
from pathlib import Path
art = Path(sys.argv[1])
doc = json.loads((art / "featured_members.json").read_text(encoding="utf-8"))
featured = doc.get("featured") or []
if not featured:
    raise SystemExit(1)
for m in featured:
    if not (art / "members" / f"{m['member_id']}.json").exists():
        raise SystemExit(1)
PYEOF
}

if [ "$REBUILD_DATA" -eq 1 ] || ! have_dataset; then
  if [ "$REBUILD_DATA" -eq 0 ]; then
    note "no dataset in artifacts/ -- generating one"
  fi
  say "Generating synthetic data ($MEMBERS members, seed $SEED)"
  "$PY" -m data.generate --members "$MEMBERS" --seed "$SEED"

  say "Running the pipeline (map -> value -> propensity -> nudge -> materialize)"
  "$PY" -m engine.build

  say "Picking the demo's featured members"
  "$PY" -m scripts.featured_members
else
  say "Using the dataset shipped in this folder ($(ls -1 "$MEMBERS_DIR" | wc -l | tr -d ' ') member payloads)"
  note "pass --rebuild-data to regenerate it from scratch (4-5 min, same numbers)"
fi

# ---------------------------------------------------------------- 5. tests --
# After the build, never before. Ten of the payload invariants read the member
# JSON the pipeline writes and skip themselves when it is absent -- run them
# first and they pass by not running, which is the least useful kind of green.
if [ "$SKIP_TESTS" -eq 0 ]; then
  say "Running the test suite"
  "$PY" -m pytest -q
fi

if [ "$WITH_EVAL" -eq 1 ]; then
  say "Scoring against ground truth"
  "$PY" -m scripts.eval_mapper
  "$PY" -m scripts.eval_valuation

  say "Building eval/eval.ipynb (exports every deck chart to artifacts/)"
  "$PY" -m eval.build_notebook
fi

# ----------------------------------------------------------------- 6. done --
say "Ready."
cat <<EOF

  Start the API and frontend:

      $PY run.py serve

  Then open:

      http://127.0.0.1:8000/                 landing
      http://127.0.0.1:8000/signin.html      pick an account
      http://127.0.0.1:8000/dashboard.html?member=M000053

  Other tasks:  $PY run.py test | eval | member | notebook

  Use the full path above rather than a bare \`python\` -- this install is
  deliberately self-contained, so there is no python on the system PATH.

  The dashboard pulls React from unpkg.com on first paint, so the browser
  needs internet even though the API is entirely local.
EOF

if [ "$SERVE" -eq 1 ]; then
  say "Starting the API on http://127.0.0.1:8000/  (Ctrl-C to stop)"
  exec "$PY" run.py serve
fi
