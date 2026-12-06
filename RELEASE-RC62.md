# RC62 makes releases curl-installable on every platform

- `scripts/install.sh` and `scripts/install.ps1` are rewritten agy-style: by default they resolve the latest published release (or `--version`/`CODELABOON_VERSION`), download the wheel plus `SHA256SUMS` from the GitHub release, verify the SHA-256 checksum, and install through `codelaboon install --wheel` — no git clone required. Python 3.11+ is located across `python3.11`–`3.13`, Homebrew locations, and the Windows `py` launcher, with OS-specific guidance when only an older/stub Python exists.
- `--source` keeps the historical checkout flow (clone or update `~/.local/share/codelaboon/source`, optionally checking out the requested tag, then install). Remaining arguments forward to `codelaboon install`.
- The release workflow now stages `install.sh`/`install.ps1` as release assets next to the wheel, source archive, engine bundles and checksums, so a pinned installer is available per version: `curl -fsSL https://github.com/zGabrielR1/codelaboon/releases/download/v1.0.0-rc.62/install.sh | bash` (Windows: `irm …/install.ps1 | iex`).

RC60, RC61 and RC62 are published from their own tags; each release builds and publishes independently through the existing workflow.
