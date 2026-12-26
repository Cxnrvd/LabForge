#!/bin/bash
# opensearch.yml hardcodes its SSL cert paths at /etc/wazuh-indexer/certs, which sits outside
# this image's OPENSEARCH_PATH_CONF (/usr/share/wazuh-indexer — see the entrypoint's own
# `export OPENSEARCH_PATH_CONF=${INSTALLATION_DIR}`). The security plugin's SecurityManager
# policy only grants file reads under path.conf, so anything outside it throws
# AccessControlException reading indexer.pem even though plain Unix permissions are fine.
# Moving the certs under path.conf itself sidesteps that without touching the plugin's policy.
set -euo pipefail

CONF=/usr/share/wazuh-indexer/opensearch.yml
sed -i 's#/etc/wazuh-indexer/certs#/usr/share/wazuh-indexer/certs#g' "$CONF"

# The seccomp filter cannot be installed when this amd64 image runs under emulation (Docker on an
# Apple Silicon Mac), and OpenSearch then refuses to start. A throwaway lab does not need it.
grep -q '^bootstrap.system_call_filter' "$CONF" || printf '\nbootstrap.system_call_filter: false\n' >> "$CONF"

# When the user's disk is above the watermark (default 90% used), the indexer refuses to create
# new indexes, and the dashboard waits forever for .kibana_1. A throwaway lab's disk use is small
# and bounded, so turn that guard off.
grep -q '^cluster.routing.allocation.disk.threshold_enabled' "$CONF" || printf '\ncluster.routing.allocation.disk.threshold_enabled: false\n' >> "$CONF"

exec /entrypoint.sh "$@"
