FROM ubuntu:22.04

LABEL org.opencontainers.image.title="labforge open-redis" \
      org.opencontainers.image.description="Server with a Redis that asks for no password and runs as root, plus SSH, cron and a Wazuh agent"

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       redis-server openssh-server openssh-client cron rsyslog sudo curl wget gnupg ca-certificates procps iproute2 \
    && mkdir -p /run/sshd \
    && rm -rf /var/lib/apt/lists/* \
    # Wazuh's apt repo, pinned to the 4.x line the manager/indexer/dashboard roles use.
    && curl -fsSL https://packages.wazuh.com/key/GPG-KEY-WAZUH | gpg --dearmor -o /usr/share/keyrings/wazuh.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" \
       > /etc/apt/sources.list.d/wazuh.list \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends wazuh-agent=4.9.0-1 \
    && rm -rf /var/lib/apt/lists/* \
    && sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin prohibit-password/' /etc/ssh/sshd_config

COPY entrypoint.sh /usr/local/bin/labforge-entrypoint.sh
COPY shop.sh /usr/local/bin/labforge-shop.sh
RUN chmod +x /usr/local/bin/labforge-entrypoint.sh /usr/local/bin/labforge-shop.sh

ENTRYPOINT ["/usr/local/bin/labforge-entrypoint.sh"]
