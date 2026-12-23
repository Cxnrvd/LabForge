#!/usr/bin/env bash
# Snapshot every bundled docker template on this host.
#
# For each template under packages/schema/templates/*.json: Build it, wait until the lab
# is running (or partial), call the stage snapshot endpoint (labels the images as
# labforge-snap/*:presentation), pause every container to free CPU, then move on.
#
# Prerequisites:
#   - The LabForge API is up on http://localhost:8100 (pnpm -C apps/desktop start, or the
#     ensure-electron app running).
#   - Docker is running and has room for every image (count on 30-50 GB for everything).
#   - LABFORGE_API_TOKEN set if the server requires one.
#
# Usage:
#   scripts/snapshot-all-templates.sh [--skip pattern]
#
# Templates known to depend on user-provided assets (Windows ISOs, OVAs, etc.) are skipped
# automatically unless --include-skipped is passed; the script prints what it skipped and
# why at the end.

set -euo pipefail

API_BASE="${LABFORGE_API_BASE:-http://localhost:8100}"
AUTH_HEADER=()
if [ -n "${LABFORGE_API_TOKEN:-}" ]; then
    AUTH_HEADER=(-H "Authorization: Bearer $LABFORGE_API_TOKEN")
fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TEMPLATE_DIR="$ROOT/packages/schema/templates"

# Templates that require user-provided assets or are known to not finish on the Windows
# agent (LLM gear and ICS firmware). The user flagged these as acceptable gaps.
SKIP_PATTERNS=(
    "*llm*"
    "*ics*"
    "*scada*"
    "*industrial-*"
    "*solarwinds*"
)

INCLUDE_SKIPPED=0
SKIP_EXTRA=()
while [ "$#" -gt 0 ]; do
    case "$1" in
        --include-skipped) INCLUDE_SKIPPED=1; shift;;
        --skip) SKIP_EXTRA+=("$2"); shift 2;;
        *) echo "unknown arg: $1" >&2; exit 2;;
    esac
done

is_skipped() {
    local name="$1"
    if [ "$INCLUDE_SKIPPED" -eq 1 ]; then
        return 1
    fi
    for pat in "${SKIP_PATTERNS[@]}" "${SKIP_EXTRA[@]}"; do
        case "$name" in
            $pat) return 0;;
        esac
    done
    return 1
}

api() {
    local method="$1" path="$2"
    shift 2
    curl -sS -X "$method" "${AUTH_HEADER[@]}" "$API_BASE$path" "$@"
}

wait_running() {
    local lab_id="$1"
    for _ in $(seq 1 120); do
        local phase
        phase=$(api GET "/labs/$lab_id/build/status" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("phase",""))' 2>/dev/null || echo "")
        case "$phase" in
            succeeded|partial) return 0;;
            failed|aborted) return 1;;
        esac
        sleep 15
    done
    return 1
}

snapshot_one() {
    local template="$1"
    local name
    name=$(basename "$template" .json)
    if is_skipped "$name"; then
        echo "[snap] skip $name (matches a skip pattern)"
        return 0
    fi
    echo "[snap] building $name"
    local payload
    payload=$(python3 - "$template" <<'PY'
import json, sys
with open(sys.argv[1]) as fh:
    topo = json.load(fh)
print(json.dumps({"topology": topo, "replace": True, "publish": "none"}))
PY
    )
    local build_resp lab_id
    build_resp=$(api POST "/labs/build" -H "Content-Type: application/json" -d "$payload")
    lab_id=$(printf '%s' "$build_resp" | python3 -c 'import sys,json;print(json.load(sys.stdin).get("lab_id",""))' 2>/dev/null || echo "")
    if [ -z "$lab_id" ]; then
        echo "[snap] $name: build request rejected: $build_resp" >&2
        return 1
    fi
    if ! wait_running "$lab_id"; then
        echo "[snap] $name: build never finished; see /labs/$lab_id/build/log" >&2
        return 1
    fi
    echo "[snap] $name: snapshotting"
    api POST "/labs/$lab_id/snapshot?label=presentation" >/dev/null
    echo "[snap] $name: pausing"
    api POST "/labs/$lab_id/pause" >/dev/null 2>&1 || true
    echo "[snap] $name: done"
}

shopt -s nullglob
rc=0
for t in "$TEMPLATE_DIR"/*.json; do
    snapshot_one "$t" || rc=1
done
exit "$rc"
