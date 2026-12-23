#!/bin/bash
# One-time bootstrap of wazuh-indexer's security index. Starts from the demo internal_users.yml
# bundled in the wazuh-indexer image, but rewrites admin's and kibanaserver's bcrypt hashes to
# the lab's own LABFORGE_PASSWORD before running securityadmin.sh. Otherwise the indexer keeps
# admin/admin and the dashboard (which Compose feeds the lab password) 401s forever.
set -euo pipefail

CERTS=/certs
OUT="$CERTS/.secadmin-ready"
SEC_DIR=/usr/share/wazuh-indexer/opensearch-security
HASH_SH=/usr/share/wazuh-indexer/plugins/opensearch-security/tools/hash.sh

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

# Rewrite ONLY admin's hash to LABFORGE_PASSWORD so the Wazuh app login works with the lab's
# own password. kibanaserver is deliberately left on its demo hash, because the dashboard's
# own opensearch_dashboards.yml leaves opensearch.username/opensearch.password commented and
# falls back to the image's baked-in keystore (kibanaserver/kibanaserver) for the internal
# dashboard-to-indexer channel; rewriting it broke that channel with 'Authentication finally
# failed for kibanaserver'. hash.sh is a Java wrapper around bcrypt and takes -p verbatim.
if [ -n "${LABFORGE_PASSWORD:-}" ] && [ -x "$HASH_SH" ] && [ -f "$SEC_DIR/internal_users.yml" ]; then
    NEW_HASH=$(bash "$HASH_SH" -p "$LABFORGE_PASSWORD" 2>/dev/null | tail -n 1)
    if [ -n "$NEW_HASH" ]; then
        python3 - <<PY || echo "warn: could not rewrite internal_users.yml admin hash"
import re
p = "$SEC_DIR/internal_users.yml"
h = """$NEW_HASH"""
src = open(p).read()
src = re.sub(
    r'(^admin:\n(?:[ \t]+[^\n]*\n)*?[ \t]+hash:[ \t]+")[^"]*(")',
    r'\g<1>' + h + r'\g<2>',
    src, flags=re.MULTILINE,
)
open(p, 'w').write(src)
print("rewrote admin hash in " + p)
PY
    fi
fi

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
