#!/usr/bin/env bash
# Moves catalog read traffic by editing the flagd file (flagd reloads it; no restarts, no deploys).
# Steps match load/cutover.js's 6-minute run: shadow, 10%, 50%, 100%, rollback to 0%, 100%.
set -euo pipefail
cd "$(dirname "$0")/.."
set_flag() { # $1 = percent to catalog, $2 = shadow on/off
  python - "$1" "$2" <<'PY'
import json, sys
p = "flags/flags.json"; f = json.load(open(p)); pct = int(sys.argv[1])
f["flags"]["catalog-read"]["targeting"] = {"fractional": [["catalog", pct], ["monolith", 100 - pct]]}
f["flags"]["catalog-shadow"]["defaultVariant"] = sys.argv[2]
json.dump(f, open(p, "w"), indent=2)
PY
  echo "$(date +%T) catalog=$1% shadow=$2"
}
set_flag 0 on;   sleep 60
set_flag 10 off; sleep 60
set_flag 50 off; sleep 60
set_flag 100 off; sleep 60
set_flag 0 off;  sleep 45   # rollback drill
set_flag 100 off
