FROM wazuh/wazuh-manager:4.9.0

LABEL org.opencontainers.image.title="labforge wazuh-manager" \
      org.opencontainers.image.description="wazuh-manager with filebeat.yml rewritten to use LABFORGE_PASSWORD, so the manager's shipper actually authenticates against the indexer after wazuh-secadmin rewrote admin's hash"

# The base image copies /wazuh-config-mount over /var/ossec when it starts.
COPY labforge_rules.xml /wazuh-config-mount/etc/rules/labforge_rules.xml
# A machine that is built again comes back with its old name and no key. By default Wazuh turns it away
# for an hour ("Duplicate agent name"), so after "Retry start" it never reported again. Let it take its
# old place. The base image copies this file to /var/ossec/etc on the first start.
RUN CONF=/var/ossec/data_tmp/permanent/var/ossec/etc/ossec.conf \
    && sed -i 's#^    <purge>yes</purge>#&\n    <force>\n      <enabled>yes</enabled>\n      <key_mismatch>yes</key_mismatch>\n      <disconnected_time enabled="no">0</disconnected_time>\n      <after_registration_time>0</after_registration_time>\n    </force>#' "$CONF" \
    && grep -q '<after_registration_time>0<' "$CONF"
COPY entrypoint.sh /labforge-entrypoint.sh
RUN chmod +x /labforge-entrypoint.sh

ENTRYPOINT ["/labforge-entrypoint.sh"]
