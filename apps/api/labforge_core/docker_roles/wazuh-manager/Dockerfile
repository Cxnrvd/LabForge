FROM wazuh/wazuh-manager:4.9.0

LABEL org.opencontainers.image.title="labforge wazuh-manager" \
      org.opencontainers.image.description="wazuh-manager with filebeat.yml rewritten to use LABFORGE_PASSWORD, so the manager's shipper actually authenticates against the indexer after wazuh-secadmin rewrote admin's hash"

# The base image copies /wazuh-config-mount over /var/ossec when it starts.
COPY labforge_rules.xml /wazuh-config-mount/etc/rules/labforge_rules.xml
COPY entrypoint.sh /labforge-entrypoint.sh
RUN chmod +x /labforge-entrypoint.sh

ENTRYPOINT ["/labforge-entrypoint.sh"]
