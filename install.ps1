<#
    Fresh-machine install for the Benefit Under-Utilisation engine (aMAX).

    Assumes NOTHING is on the machine. No Python, no pip, no Git, no Git Bash.
    Windows ships PowerShell, and that is the only thing this script needs; it
    fetches uv (a single ~30 MB binary), has uv fetch a private Python 3.12,
    builds the venv, installs the pinned dependencies, and starts the demo.

    Run it from a normal (non-admin) PowerShell window, in this folder:

        powershell -ExecutionPolicy Bypass -File .\install.ps1

    The -ExecutionPolicy Bypass is not optional paranoia: Windows blocks
    unsigned scripts by default, and a .ps1 that arrived inside a zip is also
    marked as downloaded-from-the-internet. That one flag clears both.

    Options:

        -Serve          start the API and open the demo when the install finishes
        -RebuildData    regenerate the dataset instead of using the shipped one
        -Members 1000   smaller book -- faster to rebuild, same code path
        -SkipTests      skip the 68-test suite
        -WithEval       also score against ground truth and build the notebook
        -Python <exe>   use a specific interpreter instead of a uv-managed one
        -Venv <dir>     virtualenv location (default .venv)
        -Seed <n>       generator seed (default 7)

    Nothing is installed system-wide except uv itself, and nothing is written
    outside this folder and uv's own cache under %USERPROFILE%.
#>
[CmdletBinding()]
param(
    [int]    $Members = 5000,
    [int]    $Seed    = 7,
    [string] $Python  = '',
    [string] $Venv    = '.venv',
    [switch] $RebuildData,
    [switch] $SkipTests,
    [switch] $WithEval,
    [switch] $Serve
)

$ErrorActionPreference = 'Stop'

# PowerShell 5.1 still negotiates TLS 1.0 by default, which every download host
# below refuses. Without this line the uv bootstrap fails with an error that
# says nothing about TLS.
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

function Say  { param([string]$m) Write-Host "`n==> $m" -ForegroundColor Cyan }
function Note { param([string]$m) Write-Host "    $m" -ForegroundColor DarkGray }
function Warn { param([string]$m) Write-Host "    $m" -ForegroundColor Yellow }
function Die  { param([string]$m) Write-Host "`nerror: $m" -ForegroundColor Red; exit 1 }

# Native executables do not throw on failure, they set an exit code -- so every
# call goes through here. A pipeline that fails silently in the middle is how
# you end up with a venv full of half the dependencies.
function Step {
    param([string]$Exe, [string[]]$Arguments, [string]$What)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { Die "$What failed (exit $LASTEXITCODE)" }
}

$Repo = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Repo

if (-not (Test-Path (Join-Path $Repo 'requirements.txt'))) {
    Die "requirements.txt not found. Run this script from inside the project folder."
}

# uv's cache lives under %USERPROFILE% while the venv lives here. When those
# are on different drives -- an unzipped folder on D:, a USB stick -- uv cannot
# hardlink and prints a warning that reads like a failure. Copying is
# marginally slower and says nothing alarming.
$env:UV_LINK_MODE = 'copy'

# ---------------------------------------------------------------- 1. uv ----
# uv is the whole bootstrap story. It is a standalone binary with no Python
# dependency of its own, which is exactly what a machine with no Python needs,
# and it can download and manage interpreters as well as packages.
Say 'Looking for uv'

# The installer drops uv here and tells you to restart your shell. We do not
# want to make anyone restart anything, so put it on PATH for this process.
$UvBin = Join-Path $env:USERPROFILE '.local\bin'
if (Test-Path $UvBin) { $env:Path = "$UvBin;$env:Path" }

$uv = Get-Command uv -ErrorAction SilentlyContinue
if ($uv) {
    Note "found $($uv.Source)"
} else {
    Note 'not installed -- fetching it from astral.sh (about 30 MB)'
    try {
        Invoke-RestMethod -Uri 'https://astral.sh/uv/install.ps1' -UseBasicParsing | Invoke-Expression
    } catch {
        Die @"
could not download uv: $($_.Exception.Message)

    Most likely no internet, or a corporate proxy intercepting HTTPS.
    Install uv by hand from https://github.com/astral-sh/uv/releases
    (uv-x86_64-pc-windows-msvc.zip), put uv.exe on PATH, and re-run this script.
"@
    }
    $env:Path = "$UvBin;$env:Path"
    $uv = Get-Command uv -ErrorAction SilentlyContinue
    if (-not $uv) { Die "uv installed but is not on PATH. Open a new terminal and re-run." }
    Note "installed $($uv.Source)"
}

# ------------------------------------------------------- 2. interpreter ----
# 3.11 or 3.12. Not 3.13+: the pinned scientific wheels do not all publish for
# it, and a resolver failure three minutes into an install is a miserable way
# to find that out. Whatever Python happens to be on this laptop is irrelevant
# -- uv fetches a private 3.12 that lives in its own cache and touches nothing
# else on the system.
if ($Python) {
    $PyRequest = $Python
    Say "Using the interpreter you asked for: $Python"
} else {
    $PyRequest = '3.12'
    Say 'Fetching a private Python 3.12 (skipped if uv already has one)'
    Step 'uv' @('python', 'install', '3.12') 'python install'
}

# -------------------------------------------------------------- 3. venv ----
$VenvPy = Join-Path $Venv 'Scripts\python.exe'

function Test-VenvUsable {
    if (-not (Test-Path $VenvPy)) { return $false }
    & $VenvPy -c 'import sys; raise SystemExit(0 if (3,11) <= sys.version_info < (3,13) else 1)'
    return ($LASTEXITCODE -eq 0)
}

if (Test-VenvUsable) {
    $v = & $VenvPy -c 'import platform; print(platform.python_version())'
    Say "Reusing $Venv (Python $v)"
} else {
    if (Test-Path $Venv) {
        # A venv on the wrong Python is worse than no venv at all: it installs
        # cleanly and then fails somewhere deep in the pipeline.
        Warn "$Venv exists but is unusable or on the wrong Python -- recreating it"
        Remove-Item $Venv -Recurse -Force
    }
    Say "Creating $Venv"
    Step 'uv' @('venv', '--python', $PyRequest, $Venv) 'venv creation'
    if (-not (Test-Path $VenvPy)) { Die "no interpreter inside $Venv" }
}

Say 'Installing dependencies'
Step 'uv' @('pip', 'install', '--python', $VenvPy, '-r', 'requirements.txt') 'dependency install'

# --------------------------------------------------------------- 4. data ----
# The dataset ships inside this folder, so the normal case is that there is
# nothing to generate. Rebuilding is deterministic from the seed and produces
# byte-identical output, but it costs 4-5 minutes, so it is opt-in.
$Artifacts = Join-Path $Repo 'artifacts'
$MembersDir = Join-Path $Artifacts 'members'

function Test-Dataset {
    foreach ($f in @('portfolio_summary.json', 'featured_members.json')) {
        if (-not (Test-Path (Join-Path $Artifacts $f))) { return $false }
    }
    if (-not (Test-Path $MembersDir)) { return $false }
    # A zip that was truncated, or unpacked by a tool that quietly dropped
    # files, shows up here rather than as a 404 during the demo.
    try {
        $doc = Get-Content (Join-Path $Artifacts 'featured_members.json') -Raw | ConvertFrom-Json
    } catch { return $false }
    if (-not $doc.featured) { return $false }
    foreach ($m in $doc.featured) {
        if (-not (Test-Path (Join-Path $MembersDir "$($m.member_id).json"))) { return $false }
    }
    return $true
}

$haveData = Test-Dataset

if ($RebuildData -or -not $haveData) {
    if (-not $haveData -and -not $RebuildData) {
        Note 'no dataset in artifacts/ -- generating one'
    }
    Say "Generating synthetic data ($Members members, seed $Seed)"
    Step $VenvPy @('-m', 'data.generate', '--members', "$Members", '--seed', "$Seed") 'data generation'

    Say 'Running the pipeline (map -> value -> propensity -> nudge -> materialize)'
    Step $VenvPy @('-m', 'engine.build') 'pipeline'

    Say "Picking the demo's featured members"
    Step $VenvPy @('-m', 'scripts.featured_members') 'featured members'
} else {
    $n = @(Get-ChildItem $MembersDir -Filter *.json -ErrorAction SilentlyContinue).Count
    Say "Using the dataset shipped in this folder ($n member payloads)"
    Note 'pass -RebuildData to regenerate it from scratch (4-5 min, same numbers)'
}

# -------------------------------------------------------------- 5. tests ----
# After the build, never before. Ten of the payload invariants read the member
# JSON the pipeline writes and skip themselves when it is absent -- run them
# first and they pass by not running, which is the least useful kind of green.
if (-not $SkipTests) {
    Say 'Running the test suite'
    Step $VenvPy @('-m', 'pytest', '-q') 'tests'
}

if ($WithEval) {
    Say 'Scoring against ground truth'
    Step $VenvPy @('-m', 'scripts.eval_mapper') 'mapper eval'
    Step $VenvPy @('-m', 'scripts.eval_valuation') 'valuation eval'

    Say 'Building eval/eval.ipynb (exports every deck chart to artifacts/)'
    Step $VenvPy @('-m', 'eval.build_notebook') 'notebook'
}

# -------------------------------------------------------------- 6. done ----
Write-Host ''
Write-Host '==> Ready.' -ForegroundColor Green
Write-Host @"

  Start the API and frontend:

      $VenvPy run.py serve

  Then open:

      http://127.0.0.1:8000/                 landing
      http://127.0.0.1:8000/signin.html      pick an account
      http://127.0.0.1:8000/dashboard.html?member=M000053

  Other tasks:  $VenvPy run.py test | eval | member | notebook

  Use the full path above rather than a bare 'python' -- this install is
  deliberately self-contained, so there is no python on the system PATH.

  The dashboard pulls React from unpkg.com on first paint, so the browser
  needs internet even though the API is entirely local.
"@

if ($Serve) {
    Say 'Starting the API on http://127.0.0.1:8000/ (Ctrl-C to stop)'
    Start-Process 'http://127.0.0.1:8000/'
    & $VenvPy run.py serve
}
