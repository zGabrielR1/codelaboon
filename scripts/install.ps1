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
# NOTE: no param() block on purpose. The documented install command pipes
# this file into Invoke-Expression (`irm ... | iex`), and PowerShell
# cannot parse a [CmdletBinding()]/param() header in that context
# ("unexpected attribute"). Arguments are parsed manually below instead,
# which works identically for `irm | iex`, `-File`, and in-repo runs.
$Version = $env:CODELABOON_VERSION
$Source = $false
$ForwardArgs = @()
for ($i = 0; $i -lt $args.Count; $i++) {
    $arg = $args[$i]
    if ($arg -eq "-Version" -and $i + 1 -lt $args.Count) { $Version = $args[++$i] }
    elseif ($arg -like "-Version=*") { $Version = $arg.Substring(9) }
    elseif ($arg -eq "-Source") { $Source = $true }
    else { $ForwardArgs += $arg }
}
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

# Highest version, not the first listed: GitHub does not list them newest first.
function Select-NewestTag($Releases) {
    $pattern = '^v?(\d+)\.(\d+)\.(\d+)(?:-?rc\.?(\d+))?$'
    $Releases | Where-Object { -not $_.draft -and $_.tag_name -match $pattern } |
        Sort-Object -Property {
            $null = $_.tag_name -match $pattern
            '{0:D9}.{1:D9}.{2:D9}.{3}.{4:D9}' -f [int]$Matches[1], [int]$Matches[2], [int]$Matches[3], [int](-not $Matches[4]), [int]$Matches[4]
        } |
        Select-Object -Last 1 -ExpandProperty tag_name
}

function Install-Release([string]$Python) {
    if (-not $Version) {
        $releases = Invoke-RestMethod "https://api.github.com/repos/$Repo/releases?per_page=100"
        $Version = Select-NewestTag $releases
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
    # Windows PowerShell 5.1 Expand-Archive only accepts .zip files, and
    # a wheel is a zip with the wrong extension: copy it first.
    $wheelZip = Join-Path $staging ($wheel -replace '\.whl$', '.zip')
    Copy-Item (Join-Path $staging $wheel) $wheelZip -Force
    Expand-Archive $wheelZip -DestinationPath $wheelRoot -Force
    Remove-Item $wheelZip -Force -ErrorAction SilentlyContinue
    $previous = $env:PYTHONPATH
    try {
        $env:PYTHONPATH = $wheelRoot + $(if ($previous) { ";$previous" } else { "" })
        # Run install.py by path, not `-m codelaboon`: importing the
        # package pulls in cli.py, which needs requests/PyJWT that a
        # fresh machine does not have yet (pip installs them below).
        & $Python (Join-Path $wheelRoot "codelaboon/install.py") install --wheel (Join-Path $staging $wheel) @ForwardArgs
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
            & $Python "codelaboon/install.py" install @ForwardArgs
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } finally { Pop-Location }
    } else {
        Push-Location (Split-Path -Parent $root)
        try {
            & $Python "codelaboon/install.py" install @ForwardArgs
            if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
        } finally { Pop-Location }
    }
}

$Python = Find-Python
try { Write-Host "Using Python: $Python ($(& $Python --version 2>&1))" } catch {}
if ($Source -or $env:CODELABOON_INSTALL -eq "source") { Install-Source $Python } else { Install-Release $Python }
# The installer updated the user PATH registry, which only new shells
# inherit. Refresh this session too (including the host shell when run
# via irm | iex) so `codelaboon` works immediately after installing.
try {
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($userPath) {
        $current = @($env:PATH -split ";")
        $missing = @($userPath -split ";" | Where-Object { $_ -and $current -notcontains $_ })
        if ($missing) {
            $env:PATH = $env:PATH + ";" + ($missing -join ";")
            Write-Host "PATH refreshed for this terminal: $($missing -join ', ')"
        }
    }
} catch {}
