#!/usr/bin/env bash
# 1.0.0: Run the private stream health collector without overlapping samples.
set -euo pipefail
SCRIPT_VERSION=1.0.0
if [[ $# -ne 1 ]]; then
    printf 'Usage: collect-stream-health.sh APP_DIRECTORY (v%s)\n' "$SCRIPT_VERSION" >&2
    exit 2
fi
app=${1%/}
if [[ ! -d "$app/telemetry" ]]; then
    exit 0
fi

exec flock -n "$app/telemetry/collect.lock" timeout 40s python3 -B \
    "$app/collect_stream_health.py" --output "$app/telemetry/snapshot.json" --group 65532
