#!/bin/bash
# codelaboon offline test runner.
set -euo pipefail
cd "$(dirname "$0")/.."

TMPDIR_CONFIG="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_CONFIG"' EXIT

loopback_bypass="${no_proxy:-${NO_PROXY:-}}"
export no_proxy="${loopback_bypass:+$loopback_bypass,}127.0.0.1,localhost"
export NO_PROXY="$no_proxy"

log="$TMPDIR_CONFIG.log"
status=0
CODELABOON_METRICS=0 CODELABOON_MODEL_CHECKS=0 CODELABOON_UPDATE_CHECK=0 CODELABOON_CONFIG_DIR="$TMPDIR_CONFIG" python3 -m unittest discover -s tests -v > "$log" 2>&1 || status=$?
cat "$log"

# On GitHub, repeat the failures as an annotation: readable without the job log.
if [ "$status" -ne 0 ] && [ -n "${GITHUB_ACTIONS:-}" ]; then
	python3 - "$log" <<'PY'
import re, sys
text = open(sys.argv[1], encoding="utf-8", errors="replace").read()
rows = []
for block in re.split(r"\n={60,}\n", text)[1:]:
    block = re.split(r"\n-{60,}\nRan ", block)[0].strip().splitlines()
    rows.append(block[0] + " | " + block[-1][:200])
print("::error title=Failing tests::" + "%0A".join(row.replace("%", "%25") for row in rows)[:60000])
PY
fi
rm -f "$log"
exit "$status"
