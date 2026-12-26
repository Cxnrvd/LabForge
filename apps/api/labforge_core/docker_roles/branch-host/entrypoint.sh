#!/bin/bash
# A branch office machine. Everything outside its own branch goes through its branch router.
set -euo pipefail

if [ -n "${LABFORGE_GATEWAY:-}" ]; then
    ip route replace default via "$LABFORGE_GATEWAY"
else
    echo "no gateway set for this machine, so it only reaches its own network" >&2
fi

if [ "${BRANCH_SHARE:-no}" = yes ]; then
    id -u "$LABFORGE_USER" >/dev/null 2>&1 || useradd -m -s /bin/bash "$LABFORGE_USER"
    install -d -o "$LABFORGE_USER" /srv/branchshare
    [ -e /srv/branchshare/welcome.txt ] || echo "Files of $(hostname)" > /srv/branchshare/welcome.txt
    printf '%s\n%s\n' "$LABFORGE_PASSWORD" "$LABFORGE_PASSWORD" | smbpasswd -s -a "$LABFORGE_USER" >/dev/null
    exec smbd --foreground --no-process-group --debug-stdout
fi
exec sleep infinity
