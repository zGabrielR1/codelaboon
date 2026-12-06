# Install codelaboon for the current user and add it to PATH.
#
#   powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/zGabrielR1/codelaboon/main/scripts/install.ps1 | iex"
#   powershell -ExecutionPolicy Bypass -c "irm https://github.com/zGabrielR1/codelaboon/releases/download/v1.0.0-rc.62/install.ps1 | iex"
#   $env:CODELABOON_VERSION="1.0.0rc62"; .\scripts\install.ps1 -PrepareRuntime
#
# Default mode downloads the checksum-verified release wheel (no git needed)
# and installs it with the Python installer (pip user install or the private
# venv on externally-managed Pythons, plus the user PATH entry). -Source
# clones/updates a git checkout instead. Remaining arguments are forwarded
# to `codelaboon install`.
[CmdletBinding()]
param(
    [string]$Version = $env:CODELABOON_VERSION,
    [switch]$Source,
    [Parameter(ValueFromRemainingArguments=$true)][string[]]$ForwardArgs
)
$ErrorActionPreference = "Stop"

$Repo = "zGabrielR1/codelaboon"
$DataRoot = if ($env:XDG_DATA_HOME) { Join-Path $env:XDG_DATA_HOME "codelaboon" } else { Join-Path $env:LOCALAPPDATA "codelaboon" }

function Test-Python([string]$Candidate) {
    if (-not $Candidate) { return $false }
    try {
        $resolved = Get-Command $Candidate -ErrorAction SilentlyContinue
        if (-not $resolved) { return $false }
        & $Candidate -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

function Find-Python {
    foreach ($candidate in @($env:PYTHON, "python3.13", "python3.12", "python3.11", "python3", "python")) {
        if (Test-Python $candidate) { return $candidate }
    }
    foreach ($v in @("3.13", "3.12", "3.11")) {
        if (Test-Python "py") {
            & py -$v -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
            if ($LASTEXITCODE -eq 0) { return "py -$v" }
        }
    }
    throw "codelaboon needs Python 3.11 or newer. Install one from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then re-run."
}

function Normalize-Version([string]$Raw) {
    $v = $Raw.TrimStart("v")
    if ($v -match '^([0-9]+\.[0-9]+\.[0-9]+)-rc\.([0-9]+)$') {
        return @{ Tag = "v$v"; WheelVer = "$($Matches[1])rc$($Matches[2])" }
    }
    if ($v -match '^([0-9]+\.[0-9]+\.[0-9]+)rc([0-9]+)$') {
        return @{ Tag = "v$($Matches[1])-rc.$($Matches[2])"; WheelVer = $v }
    }
    return @{ Tag = "v$v"; WheelVer = $v }
}

function Install-Release([string]$Python) {
    if (-not $Version) {
        $releases = Invoke-RestMethod "https://api.github.com/repos/$Repo/releases?per_page=20"
        $Version = ($releases | Where-Object { -not $_.draft } | Select-Object -First 1).tag_name
        if (-not $Version) { throw "Could not resolve the latest codelaboon release; set CODELABOON_VERSION." }
    }
    $norm = Normalize-Version $Version
    $wheel = "codelaboon-$($norm.WheelVer)-py3-none-any.whl"
    $releaseBase = if ($env:CODELABOON_RELEASE_BASE) { $env:CODELABOON_RELEASE_BASE } else { "https://github.com/$Repo/releases/download" }
    $base = "$releaseBase/$($norm.Tag)"
    $staging = Join-Path $DataRoot "releases\$($norm.Tag)"
    New-Item -ItemType Directory -Force -Path $staging | Out-Null
    Write-Host "Downloading codelaboon $($norm.Tag) ..."
    Invoke-WebRequest "$base/$wheel" -OutFile (Join-Path $staging $wheel)
    Invoke-WebRequest "$base/SHA256SUMS" -OutFile (Join-Path $staging "SHA256SUMS")
    $expected = (Get-Content (Join-Path $staging "SHA256SUMS") |
        ForEach-Object { if ($_ -match '^([a-fA-F0-9]{64})\s+\*?(.+)$' -and $Matches[2].Trim() -eq $wheel) { $Matches[1].ToLower() } } |
        Select-Object -First 1)
    $actual = (Get-FileHash (Join-Path $staging $wheel) -Algorithm SHA256).Hash.ToLower()
    if (-not $expected -or $expected -ne $actual) {
        throw "Checksum verification failed for $wheel (expected $expected, got $actual)"
    }
    Write-Host "Checksum verified."
    $wheelRoot = Join-Path $staging "wheel-root"
    if (Test-Path $wheelRoot) { Remove-Item $wheelRoot -Recurse -Force }
    Expand-Archive (Join-Path $staging $wheel) -DestinationPath $wheelRoot
    $previous = $env:PYTHONPATH
    try {
        $env:PYTHONPATH = $wheelRoot + $(if ($previous) { ";$previous" } else { "" })
        & $Python -m codelaboon install --wheel (Join-Path $staging $wheel) @ForwardArgs
        if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    } finally {
        $env:PYTHONPATH = $previous
    }
}

function Install-Source([string]$Python) {
    if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
        throw "-Source mode needs git; use the default release mode instead."
    }
    $root = $PSScriptRoot
    if (-not $root -or -not (Test-Path (Join-Path (Split-Path -Parent $root) "pyproject.toml"))) {
        $root = if ($env:CODELABOON_SOURCE_DIR) { $env:CODELABOON_SOURCE_DIR } else { Join-Path $DataRoot "source" }
        if (-not (Test-Path (Join-Path $root ".git"))) {
            & git clone "https://github.com/$Repo.git" $root
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        }
        Push-Location $root
        try {
            if ($Version) {
                $norm = Normalize-Version $Version
                & git fetch --tags origin 2>$null
                & git checkout $norm.Tag
                if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
            } else {
                & git pull --ff-only
                if ($LASTEXITCODE -ne 0) { Write-Warning "git pull failed; installing the existing checkout." }
            }
            & $Python -m codelaboon install @ForwardArgs
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } finally { Pop-Location }
    } else {
        Push-Location (Split-Path -Parent $root)
        try {
            & $Python -m codelaboon install @ForwardArgs
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } finally { Pop-Location }
    }
}

$Python = Find-Python
if ($Source -or $env:CODELABOON_INSTALL -eq "source") { Install-Source $Python } else { Install-Release $Python }
