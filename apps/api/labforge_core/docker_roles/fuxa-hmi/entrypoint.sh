#!/bin/sh
# Starts FUXA and, on the first start, loads the factory page into it.
set -eu
[ -z "${LABFORGE_GATEWAY:-}" ] || ip route replace default via "$LABFORGE_GATEWAY"

if [ ! -f /opt/labforge/loaded ]; then
    (
        node /opt/labforge/project.js > /tmp/project.json
        until curl -fsS -m 10 -o /dev/null -H 'Content-Type: application/json' \
            --data-binary @/tmp/project.json http://127.0.0.1:1881/api/project; do sleep 2; done
        touch /opt/labforge/loaded
    ) &
fi
exec node main.js
