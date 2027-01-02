FROM wordpress:6.6.2-php8.2-apache

LABEL org.opencontainers.image.title="labforge wordpress-site" \
      org.opencontainers.image.description="WordPress with a few posts, a clean backup of its files and a Wazuh agent that watches them"

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl gnupg ca-certificates less procps cron \
    && rm -rf /var/lib/apt/lists/* \
    # Wazuh's apt repo, pinned to the 4.x line the manager/indexer/dashboard roles use.
    && curl -fsSL https://packages.wazuh.com/key/GPG-KEY-WAZUH | gpg --dearmor -o /usr/share/keyrings/wazuh.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" \
       > /etc/apt/sources.list.d/wazuh.list \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends wazuh-agent=4.9.0-1 \
    && rm -rf /var/lib/apt/lists/* \
    && curl -fsSL -o /usr/local/bin/wp https://github.com/wp-cli/wp-cli/releases/download/v2.11.0/wp-cli-2.11.0.phar \
    && chmod +x /usr/local/bin/wp \
    # The base image sends the logs to the screen. Wazuh needs files.
    && rm -f /var/log/apache2/access.log /var/log/apache2/error.log \
    && touch /var/log/apache2/access.log /var/log/apache2/error.log

COPY entrypoint.sh /usr/local/bin/labforge-entrypoint.sh
RUN chmod +x /usr/local/bin/labforge-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/labforge-entrypoint.sh"]
