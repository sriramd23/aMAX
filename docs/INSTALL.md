# Install guide

Everything the README's quickstart leaves out. If `./install.sh` worked, you don't need this page.

## What you need on the machine

**Nothing.** No Python, no pip, no Git Bash, no admin rights. Only an internet connection and a clone of the repo.

**Windows** — open PowerShell in the repo folder (Shift-right-click → *Open PowerShell window here*):

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

**macOS, Linux, or Windows with Git Bash:**

```bash
./install.sh
```

Add `-Serve` / `--serve` to start the demo the moment it finishes.

Roughly **3–4 minutes**, nearly all of it downloading.

## What the installer actually does

Both scripts do the same six things:

1. Install [`uv`](https://docs.astral.sh/uv/) if missing — one standalone binary with no Python of its own, which is the only way to bootstrap a machine that has no Python.
2. Have `uv` fetch a **private Python 3.12** into its own cache. Whatever Python is or isn't on the laptop is irrelevant, and nothing on the system changes.
3. Create `.venv` and install the exact pins from `requirements.txt`.
4. Detect the dataset in `artifacts/` and skip regenerating it.
5. Run the 68 tests.
6. Print the URLs.

Re-running is safe and quick: an existing `.venv` is reused unless its interpreter is out of range, and the dataset is left alone.

### Why `-ExecutionPolicy Bypass` is not optional on Windows

Unsigned scripts are blocked by default, and a `.ps1` that arrived from the internet is *also* flagged as downloaded. That one flag clears both, and it applies to this invocation only — it changes no machine setting.

### Why Python 3.11/3.12 and not 3.13+

Not every pinned scientific wheel publishes for 3.13, and finding that out three minutes into a resolve is miserable. The scripts sidestep the question by fetching their own 3.12.

### Why the pins are exact

`requirements.txt` pins versions; `pyproject.toml` keeps the loose floors describing what the code needs. The published figures are reproducible claims — the deck quotes a mapping F1 and an AUC to three decimals, and a minor bump in scikit-learn or LightGBM moves them.

## Flags

Same set in both scripts — PowerShell takes `-Flag`, Bash takes `--flag`.

| Flag | Effect |
|------|--------|
| `-Serve` / `--serve` | start the API and open the browser when install finishes |
| `-RebuildData` / `--rebuild-data` | regenerate the dataset from scratch |
| `-Members 1000` / `--members 1000` | smaller book — faster rebuild, identical code path |
| `-SkipTests` / `--skip-tests` | skip the suite |
| `-WithEval` / `--with-eval` | also score against ground truth and build `eval/eval.ipynb` |
| `-Python <exe>` / `--python <exe>` | use a specific interpreter instead of a uv-managed one |
| `-Venv <dir>` / `--venv <dir>` | venv location |
| `-Seed` / `--seed` | generator seed (default 7) |

## The dataset

`artifacts/` (~45 MB, 5,000 member payloads plus parquet tables and eval exports) **is committed to this repository**, so a fresh clone runs the demo with no data build. The installer verifies it arrived intact — every featured member must have a payload on disk — and only generates if something is missing or incomplete. A truncated checkout otherwise surfaces as a 404 in the middle of a demo.

It is generated output, not source, and it is deterministic from seed 7. To rebuild it:

```bash
python run.py demo                 # or: ./install.sh --rebuild-data
```

Then confirm you got the published numbers back:

```bash
python -c "import json; d=json.load(open('artifacts/portfolio_summary.json')); print(d['portfolio']['face'])"
# expected: 7901120.92
```

Changing `--members` or `--seed` produces different figures than the ones published in the README. Seed 7 at 5,000 members is the published configuration.

## Troubleshooting

| Symptom | Cause and fix |
|---------|---------------|
| `install.ps1 cannot be loaded because running scripts is disabled` | you dropped `-ExecutionPolicy Bypass` |
| `could not download uv` | no internet, or a proxy intercepting HTTPS. Install `uv` by hand from its [releases page](https://github.com/astral-sh/uv/releases), put it on `PATH`, re-run |
| `CRYPT_E_NO_REVOCATION_CHECK` under Git Bash | the network blocks the CA's revocation list. `install.sh` detects this, retries, then falls back to PowerShell for the download |
| dashboard loads but every panel is empty | the API isn't running, or it's on a port other than 8000 |
| dashboard loads but one account 404s | the checkout is incomplete. Run `./install.sh --rebuild-data` |
| `python: command not found` after install | expected — there is deliberately no system Python. Use `.venv/bin/python` or `.venv\Scripts\python`, or let `run.py` relaunch itself |

## Packaging a copy to send

Zip the folder **without** `.venv` and `.uvcache` — ~550 MB of machine-specific binaries the install rebuilds anyway. Everything else, including `artifacts/`, should travel. Lands at roughly 50 MB.

```powershell
$exclude = '\\(\.venv|\.uvcache|\.pytest_cache|\.playwright-mcp|__pycache__|\.git)\\'
$src = (Get-Location).Path
$tmp = Join-Path $env:TEMP 'amax-pack'
Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
Get-ChildItem . -Recurse -File -Force |
  Where-Object { $_.FullName -notmatch $exclude } |
  ForEach-Object {
    $rel = $_.FullName.Substring($src.Length + 1)
    $dst = Join-Path $tmp $rel
    New-Item (Split-Path $dst) -ItemType Directory -Force | Out-Null
    Copy-Item $_.FullName $dst
  }
Compress-Archive "$tmp\*" amax.zip -Force
```
