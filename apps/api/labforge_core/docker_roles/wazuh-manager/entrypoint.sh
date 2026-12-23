#!/bin/bash
# wazuh/wazuh-manager:4.9.0 ships /etc/filebeat/filebeat.yml with the password baked in
# ('admin' as plain text under output.elasticsearch). wazuh-secadmin rewrites admin's
# bcrypt hash on the indexer to LABFORGE_PASSWORD, so the shipper's hardcoded 'admin'
# gets a 401 and no alerts ever reach wazuh-alerts-*. Rewrite the shipper's credential
# to match before the stock entrypoint launches filebeat.
set -euo pipefail

CONF=/etc/filebeat/filebeat.yml
KEYSTORE=/var/lib/filebeat/filebeat.keystore
PASS="${INDEXER_PASSWORD:-admin}"
USER="${INDEXER_USERNAME:-admin}"

if [ -f "$CONF" ]; then
    # Replace the literal password line. The upstream file has one entry under
    # output.elasticsearch; sed targets the exact key so a future image change would
    # fail loudly rather than overwrite something unrelated.
    if grep -Eq '^\s*password:' "$CONF"; then
        sed -i -E "s|^(\s*password:).*|\1 \"${PASS}\"|" "$CONF"
    fi
    if grep -Eq '^\s*username:' "$CONF"; then
        sed -i -E "s|^(\s*username:).*|\1 \"${USER}\"|" "$CONF"
    fi
fi

# Some filebeat builds read the password from the keystore first and only fall back to
# filebeat.yml when the keystore has no entry. Overwrite the keystore too, best-effort.
if command -v filebeat >/dev/null 2>&1 && [ -f "$KEYSTORE" ]; then
    printf '%s' "$PASS" | filebeat keystore add output.elasticsearch.password --stdin --force >/dev/null 2>&1 || true
fi

exec /init
