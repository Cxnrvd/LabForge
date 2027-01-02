#!/bin/bash
# WORKSHOP_PART says which machine this is: registry, runner or developer.
set -euo pipefail

start_wazuh_agent() {
    [ -n "${WAZUH_MANAGER_IP:-}" ] || return 0
    sed -i "s/<address>.*<\/address>/<address>${WAZUH_MANAGER_IP}<\/address>/" /var/ossec/etc/ossec.conf
    # Once only: this script also runs when the machine is started again, and a second copy of these
    # settings would make the agent read every line twice.
    if ! grep -q 'Settings of this lab' /var/ossec/etc/ossec.conf; then
        cat >> /var/ossec/etc/ossec.conf <<'CONF'

<!-- Settings of this lab -->
<ossec_config>
  <syscheck>
    <directories realtime="yes" check_all="yes">/home,/root,/tmp</directories>
    <ignore type="sregex">/_logs/|/_cacache/|/work.</ignore>
  </syscheck>
  <localfile>
    <log_format>syslog</log_format>
    <location>/var/log/auth.log</location>
    <!-- The agent restarts once after it first reaches the manager. Read what came in meanwhile. -->
    <only-future-events>no</only-future-events>
  </localfile>
  <localfile>
    <log_format>json</log_format>
    <location>/var/log/verdaccio.log</location>
    <!-- The agent restarts once after it first reaches the manager. Read what came in meanwhile. -->
    <only-future-events>no</only-future-events>
  </localfile>
  <localfile>
    <log_format>json</log_format>
    <location>/var/log/build-runner.log</location>
    <!-- The agent restarts once after it first reaches the manager. Read what came in meanwhile. -->
    <only-future-events>no</only-future-events>
  </localfile>
</ossec_config>
CONF
    fi
    for _ in $(seq 1 30); do
        if /var/ossec/bin/agent-auth -m "$WAZUH_MANAGER_IP"; then break; fi
        sleep 2
    done
    /var/ossec/bin/wazuh-control start
    # Only a file that the first scan has seen can be reported as changed.
    for _ in $(seq 1 60); do
        if grep -q 'File integrity monitoring scan ended' /var/ossec/logs/ossec.log; then break; fi
        sleep 1
    done
}

# This lab is about a program that spreads by itself. Without a default route nothing in these
# machines reaches the internet. The network of the lab still works.
ip route del default 2>/dev/null || true

# The log must exist before the Wazuh agent starts: the agent looks for a missing file only about
# once a minute, and logins until then would never reach Wazuh.
[ -e /var/log/auth.log ] || install -g adm -m 0640 /dev/null /var/log/auth.log
touch /var/log/verdaccio.log /var/log/build-runner.log
rm -f /run/rsyslogd.pid
/usr/sbin/rsyslogd

registry="http://${REGISTRY_HOST}:4873"
until_up() { until curl -fsS -m 5 -o /dev/null "$1"; do sleep 2; done; }
# A login of the registry: makes the account and prints its token.
registry_token() {  # name, password
    curl -fsS -m 10 -X PUT -H 'Content-Type: application/json' \
        -d "{\"name\":\"$1\",\"password\":\"$2\"}" "$registry/-/user/org.couchdb.user:$1" | jq -r .token
}

case "$WORKSHOP_PART" in
registry)
    install -d -o node /var/lib/verdaccio
    chown node /var/log/verdaccio.log
    start_wazuh_agent
    exec su node -s /bin/bash -c 'exec verdaccio --config /opt/labforge/verdaccio.yaml --listen 0.0.0.0:4873'
    ;;
runner)
    id -u builder >/dev/null 2>&1 || useradd -m -s /bin/bash builder
    echo "registry=$registry/" > /home/builder/.npmrc
    chown builder: /home/builder/.npmrc /var/log/build-runner.log
    until_up "$registry/-/ping"
    until_up "http://$GIT_HOST:3000/api/healthz"
    if [ ! -s /home/builder/npm-token ]; then
        registry_token builder "$LABFORGE_PASSWORD" > /home/builder/npm-token
        chown builder: /home/builder/npm-token; chmod 600 /home/builder/npm-token
    fi
    start_wazuh_agent
    exec su builder -s /bin/bash -c "GIT_HOST=$GIT_HOST exec /opt/labforge/build-runner.sh"
    ;;
developer)
    dev="$LABFORGE_USER"
    id -u "$dev" >/dev/null 2>&1 || useradd -m -s /bin/bash "$dev"
    echo "${dev}:${LABFORGE_PASSWORD}" | chpasswd
    home="/home/$dev"
    until_up "$registry/-/ping"
    until_up "http://$GIT_HOST:3000/api/healthz"
    until curl -fsS -m 5 -o /dev/null "http://$GIT_HOST:3000/api/v1/users/$dev"; do sleep 2; done
    if [ ! -e "$home/.ready" ]; then
        token=$(registry_token "$dev" "$LABFORGE_PASSWORD")
        printf 'registry=%s/\n//%s:4873/:_authToken=%s\n' "$registry" "$REGISTRY_HOST" "$token" > "$home/.npmrc"
        # Bait. The Amazon key is the example from Amazon's own documentation and opens nothing.
        install -d -m 700 "$home/.aws" "$home/code"
        printf '[default]\naws_access_key_id = AKIAIOSFODNN7EXAMPLE\naws_secret_access_key = lab-only-not-a-real-key\n' > "$home/.aws/credentials"
        printf 'http://%s:%s@%s:3000\n' "$dev" "$LABFORGE_PASSWORD" "$GIT_HOST" > "$home/.git-credentials"
        cp -r /opt/labforge/packages/* "$home/code/"
        chown -R "$dev": "$home"
        chmod 600 "$home/.npmrc" "$home/.aws/credentials" "$home/.git-credentials"
        as_dev() { su "$dev" -s /bin/bash -c "cd ~ && export GIT_HOST=$GIT_HOST && $1"; }
        as_dev 'git config --global credential.helper store; git config --global user.name "$USER"; git config --global user.email "$USER@workshop.example"; git config --global init.defaultBranch main'
        for p in tidy-date price-tag; do as_dev "cd code/$p && (npm view $p version >/dev/null 2>&1 || npm publish)"; done
        for p in tidy-date price-tag shop-page; do
            curl -fsS -m 10 -o /dev/null -u "$dev:$LABFORGE_PASSWORD" -H 'Content-Type: application/json' \
                -d "{\"name\":\"$p\"}" "http://$GIT_HOST:3000/api/v1/user/repos" || true
            as_dev "cd code/$p && git init -q && echo node_modules > .gitignore && git add -A && git commit -qm 'First version' && git remote add origin http://$GIT_HOST:3000/$dev/$p.git && git push -qu origin main"
        done
        as_dev 'cd code/shop-page && npm install --no-audit --no-fund && npm test'
        touch "$home/.ready"
    fi
    start_wazuh_agent
    touch /run/labforge-ready
    exec /usr/sbin/sshd -D
    ;;
*) echo "unknown WORKSHOP_PART: $WORKSHOP_PART" >&2; exit 1 ;;
esac
