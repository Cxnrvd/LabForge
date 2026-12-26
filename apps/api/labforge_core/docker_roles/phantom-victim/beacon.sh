#!/bin/bash
# The masqueraded beacon. It runs a plain shell under the name "/usr/bin/python3 -q" and sends one
# harmless GET to the lab's own benign-c2 container every 30 s. It talks to nothing else.
echo $$ >/var/run/phantom-beacon.pid
exec -a "/usr/bin/python3 -q" sh -c '
    url="http://${C2_HOST:-benign-c2}:${C2_PORT:-80}/beacon?id=$(hostname)"
    while true; do
        if curl -fsS -m 5 -o /dev/null "$url" 2>/dev/null; then result=answered; else result=failed; fi
        echo "$(date -Is) beacon to ${C2_HOST:-benign-c2} $result" >>/var/log/phantom.log
        sleep 30
    done
'
