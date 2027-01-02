#!/bin/bash
# Starts Gitea and, on the first start, makes the administrator and the team's developers.
# GIT_USERS holds "name:password" pairs, separated by spaces.
set -euo pipefail
# No way to the internet, like the other machines of this team.
ip route del default 2>/dev/null || true
export GITEA__security__INSTALL_LOCK=true GITEA__service__DISABLE_REGISTRATION=true \
    GITEA__server__ROOT_URL="http://$(hostname):3000/" GITEA__server__DISABLE_SSH=true \
    GITEA__server__OFFLINE_MODE=true GITEA__actions__ENABLED=false GITEA__log__LEVEL=Info
(
    until curl -fsS -m 3 -o /dev/null http://127.0.0.1:3000/api/healthz; do sleep 2; done
    add() { su git -c "gitea admin user create --username '$1' --password '$2' --email '$1@workshop.example' --must-change-password=false $3" || true; }
    if [ ! -e /data/labforge-users ]; then
        add "$LABFORGE_USER" "$LABFORGE_PASSWORD" --admin
        for pair in ${GIT_USERS:-}; do add "${pair%%:*}" "${pair#*:}" ""; done
        touch /data/labforge-users
    fi
) &
exec /usr/bin/entrypoint /bin/s6-svscan /etc/s6
