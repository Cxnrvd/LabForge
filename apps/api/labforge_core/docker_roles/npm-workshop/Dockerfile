FROM node:20.18.0-bookworm-slim

LABEL org.opencontainers.image.title="labforge npm-workshop" \
      org.opencontainers.image.description="One of three machines of a small software team: the package registry (Verdaccio), the build runner, or a developer's computer. With a Wazuh agent"

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       git openssh-server rsyslog sudo curl gnupg ca-certificates iproute2 procps jq \
    && mkdir -p /run/sshd \
    && rm -rf /var/lib/apt/lists/* \
    # Wazuh's apt repo, pinned to the 4.x line the manager/indexer/dashboard roles use.
    && curl -fsSL https://packages.wazuh.com/key/GPG-KEY-WAZUH | gpg --dearmor -o /usr/share/keyrings/wazuh.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" \
       > /etc/apt/sources.list.d/wazuh.list \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends wazuh-agent=4.9.0-1 \
    && rm -rf /var/lib/apt/lists/* \
    && npm install -g --no-audit --no-fund verdaccio@5.33.0 \
    && sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config

COPY verdaccio.yaml /opt/labforge/verdaccio.yaml
COPY packages /opt/labforge/packages
COPY build-runner.sh /opt/labforge/build-runner.sh
COPY entrypoint.sh /usr/local/bin/labforge-entrypoint.sh
RUN chmod +x /usr/local/bin/labforge-entrypoint.sh /opt/labforge/build-runner.sh

ENTRYPOINT ["/usr/local/bin/labforge-entrypoint.sh"]
