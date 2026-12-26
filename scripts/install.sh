#!/usr/bin/env bash
# Install codelaboon for the current user and add it to PATH.
#
#   curl -fsSL https://raw.githubusercontent.com/zGabrielR1/codelaboon/main/scripts/install.sh | bash
#   curl -fsSL https://github.com/zGabrielR1/codelaboon/releases/download/v1.0.0-rc.62/install.sh | bash
#   CODELABOON_VERSION=1.0.0rc62 bash scripts/install.sh [--prepare-runtime …]
#
# Default mode downloads the checksum-verified release wheel (no git needed).
# --source (or CODELABOON_INSTALL=source) clones/updates a source checkout
# and installs from it, like the historical flow. Remaining arguments are
# forwarded to `codelaboon install`.
set -euo pipefail

REPO="zGabrielR1/codelaboon"
VERSION="${CODELABOON_VERSION:-}"
SOURCE_MODE="${CODELABOON_INSTALL:-}"
FORWARD=()

usage() {
    echo "Usage: install.sh [--version X.Y.Z] [--source] [codelaboon-install-args…]"
    echo "  --version X   release version or tag (default: latest published release)"
    echo "  --source      install from a git checkout instead of the release wheel"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --version)
            [[ $# -ge 2 ]] || { echo "--version needs a value" >&2; exit 2; }
            VERSION="$2"; shift 2 ;;
        --version=*) VERSION="${1#--version=}"; shift ;;
        --source) SOURCE_MODE="source"; shift ;;
        -h|--help) usage; exit 0 ;;
        *) FORWARD+=("$1"); shift ;;
    esac
done

DATA_ROOT="${XDG_DATA_HOME:-$HOME/.local/share}/codelaboon"

find_python() {
    local candidates=("${PYTHON:-}" python3.13 python3.12 python3.11 python3 python
                      /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11
                      /usr/local/bin/python3.12 /usr/local/bin/python3.11)
    local cand
    for cand in "${candidates[@]}"; do
        [[ -n "$cand" ]] || continue
        command -v "$cand" >/dev/null 2>&1 || continue
        if "$cand" -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' 2>/dev/null; then
            echo "$cand"
            return 0
        fi
    done
    echo "error: codelaboon needs Python 3.11 or newer." >&2
    case "$(uname -s)" in
        Darwin) echo "Install one with: brew install python@3.12  (or from https://www.python.org/downloads/)" >&2 ;;
        *) echo "Install one with your package manager, e.g.: sudo apt install python3.12 (or https://www.python.org/downloads/)" >&2 ;;
    esac
    exit 1
}

# Sets TAG (v1.0.0-rc.62) and WHEELVER (1.0.0rc62) from $VERSION.
normalize_version() {
    local v="${VERSION#v}"
    if [[ "$v" =~ ^([0-9]+\.[0-9]+\.[0-9]+)-rc\.([0-9]+)$ ]]; then
        TAG="v$v"; WHEELVER="${BASH_REMATCH[1]}rc${BASH_REMATCH[2]}"
    elif [[ "$v" =~ ^([0-9]+\.[0-9]+\.[0-9]+)rc([0-9]+)$ ]]; then
        TAG="v${BASH_REMATCH[1]}-rc.${BASH_REMATCH[2]}"; WHEELVER="$v"
    else
        TAG="v$v"; WHEELVER="$v"
    fi
}

latest_version() {
    # Highest version, not the first listed: GitHub does not list them newest first.
    # Prereleases are included, because codelaboon releases are prereleases.
    curl -fsSL "https://api.github.com/repos/$REPO/releases?per_page=100" | "$PYTHON" -c '
import json, re, sys
def key(tag):
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:-?rc\.?(\d+))?", tag)
    return m and (int(m[1]), int(m[2]), int(m[3]), m[4] is None, int(m[4] or 0))
tags = [r["tag_name"] for r in json.load(sys.stdin) if not r.get("draft") and key(r["tag_name"])]
if tags:
    print(max(tags, key=key))
'
}

sha256_of() {
    if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1" | awk '{print $1}';
    else shasum -a 256 "$1" | awk '{print $1}'; fi
}

install_release() {
    [[ -n "$VERSION" ]] || VERSION="$(latest_version)"
    [[ -n "$VERSION" ]] || { echo "error: could not resolve the latest codelaboon release; set CODELABOON_VERSION" >&2; exit 1; }
    normalize_version
    local wheel="codelaboon-${WHEELVER}-py3-none-any.whl"
    local base="${CODELABOON_RELEASE_BASE:-https://github.com/$REPO/releases/download}/$TAG"
    local staging="$DATA_ROOT/releases/$TAG"
    mkdir -p "$staging"
    echo "Downloading codelaboon $TAG …"
    curl -fsSL -o "$staging/$wheel" "$base/$wheel"
    curl -fsSL -o "$staging/SHA256SUMS" "$base/SHA256SUMS"
    local expected actual
    expected="$(awk -v f="$wheel" '{n=$2; sub(/^\*/, "", n); if (n == f) print $1}' "$staging/SHA256SUMS")"
    actual="$(sha256_of "$staging/$wheel")"
    if [[ -z "$expected" || "$expected" != "$actual" ]]; then
        echo "error: checksum verification failed for $wheel (expected ${expected:-missing}, got $actual)" >&2
        exit 1
    fi
    echo "Checksum verified."
    rm -rf "$staging/wheel-root"
    mkdir -p "$staging/wheel-root"
    "$PYTHON" -m zipfile -e "$staging/$wheel" "$staging/wheel-root"
    # Run install.py by path, not `-m codelaboon`: importing the package
    # needs requests/PyJWT, which a fresh machine may not have yet
    # (the installer pip-installs them from the wheel below).
    PYTHONPATH="$staging/wheel-root${PYTHONPATH:+:$PYTHONPATH}" \
        "$PYTHON" "$staging/wheel-root/codelaboon/install.py" install --wheel "$staging/$wheel" "${FORWARD[@]}"
}

install_source() {
    command -v git >/dev/null 2>&1 || { echo "error: --source mode needs git; use the default release mode instead" >&2; exit 1; }
    local root=""
    if [[ -n "${BASH_SOURCE[0]:-}" && -f "$(dirname "${BASH_SOURCE[0]}")/../pyproject.toml" ]]; then
        root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
    else
        root="${CODELABOON_SOURCE_DIR:-$DATA_ROOT/source}"
        if [[ ! -d "$root/.git" ]]; then
            git clone "https://github.com/$REPO.git" "$root"
        fi
    fi
    [[ -n "$VERSION" ]] && normalize_version
    cd "$root"
    if [[ -d .git ]]; then
        if [[ -n "$VERSION" ]]; then
            git fetch --tags origin >/dev/null 2>&1 || true
            git checkout "$TAG"
        elif [[ "$root" == "$DATA_ROOT/source" ]]; then
            git pull --ff-only || echo "warning: git pull failed; installing the existing checkout" >&2
        fi
    fi
    exec "$PYTHON" codelaboon/install.py install "${FORWARD[@]}"
}

PYTHON="$(find_python)"
if [[ "$SOURCE_MODE" == "source" ]]; then
    install_source
else
    install_release
fi
