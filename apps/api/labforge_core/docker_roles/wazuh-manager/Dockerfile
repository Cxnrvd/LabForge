FROM wazuh/wazuh-manager:4.9.0

LABEL org.opencontainers.image.title="labforge wazuh-manager" \
      org.opencontainers.image.description="wazuh-manager with filebeat.yml rewritten to use LABFORGE_PASSWORD, so the manager's shipper actually authenticates against the indexer after wazuh-secadmin rewrote admin's hash"

COPY entrypoint.sh /labforge-entrypoint.sh
RUN chmod +x /labforge-entrypoint.sh

ENTRYPOINT ["/labforge-entrypoint.sh"]
