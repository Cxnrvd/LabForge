#!/bin/bash
# opensearch_dashboards.yml ships with opensearch.hosts hardcoded to https://localhost:9200,
# which only works when the dashboard and indexer are the same host/container. Repoint it at
# this lab's actual indexer hostname before handing off to the image's own entrypoint.
set -euo pipefail

CONF=/usr/share/wazuh-dashboard/config/opensearch_dashboards.yml
sed -i "s#https://localhost:9200#${INDEXER_URL:-https://wazuh-indexer:9200}#" "$CONF"

# If the indexer stalls during the dashboard's first start, .kibana_1 can be left half made: the
# index is there but the .kibana alias is not. The dashboard then waits forever for "another
# instance" to finish. A lab has only one dashboard, so remove that index and start again.
URL="${INDEXER_URL:-https://wazuh-indexer:9200}"
code() {
  curl -sk -o /dev/null -m 10 -w '%{http_code}' \
    -u "${DASHBOARD_USERNAME:-kibanaserver}:${DASHBOARD_PASSWORD:-kibanaserver}" "$@" || true
}
half_made() { [ "$(code "$URL/_alias/.kibana")" = 404 ] && [ "$(code "$URL/.kibana_1")" = 200 ]; }

set -m   # the dashboard gets its own process group, so it can be stopped as a whole
child=0
trap 'kill -TERM -- "-$child" 2>/dev/null; wait "$child"; exit 143' TERM INT
repairs=0
crashes=0
while true; do
  /entrypoint.sh "$@" &
  child=$!
  stuck=0
  while kill -0 "$child" 2>/dev/null; do
    sleep 10 & wait $! || true
    [ "$repairs" -lt 10 ] || continue
    if half_made; then stuck=$((stuck + 1)); else stuck=0; fi
    if [ "$stuck" -ge 6 ]; then
      repairs=$((repairs + 1))
      echo "[labforge] the first start left a half-made index; removing it and starting again ($repairs)"
      kill -TERM -- "-$child" 2>/dev/null || true
      wait "$child" || true
      half_made && code -X DELETE "$URL/.kibana_1" && echo
      continue 2
    fi
  done
  rc=0; wait "$child" || rc=$?
  # Compose ends the whole build the moment a container exits, even if it would come back
  # healthy, so start a crashed dashboard again in here.
  crashes=$((crashes + 1))
  if [ "$rc" -eq 0 ] || [ "$crashes" -gt 3 ]; then exit "$rc"; fi
  echo "[labforge] the dashboard stopped with exit code $rc; starting it again ($crashes)"
  sleep 5 & wait $! || true
done
