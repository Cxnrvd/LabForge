FROM ubuntu:22.04

LABEL org.opencontainers.image.title="labforge phantom-victim" \
      org.opencontainers.image.description="Ubuntu 22.04 victim seeded with teaching artefacts that mimic the Phantom Dropper / libaudit.so userland rootkit kill chain. No real malware ships in this image; every artefact is a benign script designed to trip Wazuh FIM, auditd and process-name hunts."

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        openssh-server bash curl ca-certificates auditd procps iproute2 netcat-openbsd \
        file coreutils less jq \
    && rm -rf /var/lib/apt/lists/*

# Service account with a known password so the Wazuh manager can be enrolled by the agent role.
RUN useradd -m -s /bin/bash analyst \
    && mkdir -p /var/run/sshd /artefacts /var/ossec \
    && touch /labforge-stage

COPY entrypoint.sh /labforge-entrypoint.sh
COPY stage-1-preload.sh /artefacts/stage-1-preload.sh
COPY stage-2-inject.sh /artefacts/stage-2-inject.sh
COPY stage-3-beacon.sh /artefacts/stage-3-beacon.sh
COPY libaudit.readme.txt /artefacts/libaudit.readme.txt
RUN chmod +x /labforge-entrypoint.sh /artefacts/stage-*.sh

EXPOSE 22
ENTRYPOINT ["/labforge-entrypoint.sh"]
