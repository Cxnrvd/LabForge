#!/bin/bash
# One-time bootstrap of wazuh-indexer's security index from the demo internal_users.yml/roles.yml
# already bundled in the wazuh-indexer image (securityadmin.sh never runs this automatically in
# this image version — the usual single-host deployment runs it once by hand after the indexer
# is up, which is what this container does for every lab run instead).
set -euo pipefail

CERTS=/certs
OUT="$CERTS/.secadmin-ready"

if [ -f "$OUT" ]; then
    echo "security index already bootstrapped, skipping"
    exec sleep infinity
fi

for i in $(seq 1 30); do
    if [ -f "$CERTS/admin.pem" ] && [ -f "$CERTS/root-ca.pem" ]; then
        break
    fi
    sleep 2
done

# The indexer answers on 9200 well before its security plugin accepts a config load, and
# securityadmin exits non-zero until it does. Retry here instead of exiting, because a container
# that exits is restarted by Docker and compose can give up on it as unhealthy in the meantime.
ok=0
for attempt in $(seq 1 90); do
    if bash /usr/share/wazuh-indexer/plugins/opensearch-security/tools/securityadmin.sh \
        -cd /usr/share/wazuh-indexer/opensearch-security/ \
        -nhnv -icl \
        -cacert "$CERTS/root-ca.pem" \
        -cert "$CERTS/admin.pem" \
        -key "$CERTS/admin-key.pem" \
        -h "${INDEXER_HOST:-wazuh-indexer}" \
        -p 9200; then
        ok=1
        break
    fi
    echo "securityadmin attempt $attempt did not succeed yet, retrying in 5 s"
    sleep 5
done
if [ "$ok" != "1" ]; then
    echo "security index could not be bootstrapped after 90 attempts" >&2
    exit 1
fi

touch "$OUT"
echo "security index bootstrapped"
exec sleep infinity
