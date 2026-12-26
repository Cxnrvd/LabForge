#!/bin/bash
# Tail a host log file and POST each line to Splunk HEC as an event.
# Lab-only; no batching. A line that HEC does not accept is sent again until it is, so the
# lines written while Splunk is still starting are not lost.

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

send() {
  curl -skf --max-time 5 -X POST \
    -H "Authorization: Splunk ${SPLUNK_HEC_TOKEN}" \
    -H "Content-Type: text/plain" \
    --data-binary @- \
    "$URL" >/dev/null <<<"$1"
}

# -n +1 = send the whole file at start, then follow. --max-time keeps curl
# from hanging if HEC is unreachable for a line.
tail -n +1 -F "$SOURCE_LOG" | while IFS= read -r line; do
  [[ $line =~ [^[:space:]] ]] || continue
  waiting=""
  until send "$line"; do
    [ -n "$waiting" ] || echo "splunk-hec-shipper: Splunk is not taking events yet, waiting" >&2
    waiting=1
    sleep 3
  done
  [ -z "$waiting" ] || echo "splunk-hec-shipper: Splunk takes events again" >&2
done
