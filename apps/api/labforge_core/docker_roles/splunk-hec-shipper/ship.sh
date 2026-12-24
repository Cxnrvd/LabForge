#!/bin/bash
# Tail a host log file and POST each line to Splunk HEC as an event.
# Lab-only; no retry queue, no batching. If HEC refuses a line we drop it on
# the floor, log the failure to stderr and keep tailing.

set -eu

URL="https://${SPLUNK_HEC_HOST}:${SPLUNK_HEC_PORT}/services/collector/raw?sourcetype=${SPLUNK_SOURCETYPE}&index=${SPLUNK_INDEX}"

echo "splunk-hec-shipper: SOURCE_LOG=${SOURCE_LOG} URL=${URL}" >&2

# The host log mount may not exist for a few seconds after container start.
for _ in $(seq 1 60); do
  [ -f "$SOURCE_LOG" ] && break
  sleep 2
done

if [ ! -f "$SOURCE_LOG" ]; then
  echo "splunk-hec-shipper: ${SOURCE_LOG} did not appear after 120 s, exiting" >&2
  exit 1
fi

# -n +1 = send the whole file at start, then follow. --max-time keeps curl
# from hanging if HEC is unreachable for a line.
tail -n +1 -F "$SOURCE_LOG" | while IFS= read -r line; do
  [ -z "$line" ] && continue
  curl -sk --max-time 5 -X POST \
    -H "Authorization: Splunk ${SPLUNK_HEC_TOKEN}" \
    -H "Content-Type: text/plain" \
    --data-binary "$line" \
    "$URL" >/dev/null || echo "splunk-hec-shipper: POST failed" >&2
done
