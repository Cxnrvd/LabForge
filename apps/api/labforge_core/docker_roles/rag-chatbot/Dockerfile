FROM ubuntu:22.04

LABEL org.opencontainers.image.title="labforge rag-chatbot" \
      org.opencontainers.image.description="Shop support chatbot: looks up company documents in Qdrant, answers with a local model, logs every chat for Wazuh"

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       python3 curl gnupg ca-certificates \
    && curl -fsSL https://packages.wazuh.com/key/GPG-KEY-WAZUH | gpg --dearmor -o /usr/share/keyrings/wazuh.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" \
       > /etc/apt/sources.list.d/wazuh.list \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends wazuh-agent=4.9.0-1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --no-create-home chatbot

COPY app.py documents.json index.html /opt/chatbot/
COPY entrypoint.sh /usr/local/bin/labforge-entrypoint.sh
RUN chmod +x /usr/local/bin/labforge-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/labforge-entrypoint.sh"]
