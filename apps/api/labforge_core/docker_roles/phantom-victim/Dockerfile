FROM ubuntu:22.04

LABEL org.opencontainers.image.title="labforge phantom-victim" \
      org.opencontainers.image.description="Ubuntu 22.04 victim seeded with teaching artefacts that mimic the Phantom Dropper / libaudit.so userland rootkit kill chain. No real malware ships in this image; every artefact is a benign stub whose job is to trip Wazuh FIM, auditd and process-name hunts. Ships a Wazuh agent preinstalled so FIM on /etc/ld.so.preload and /usr/local/lib reaches the dashboard."

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        openssh-server rsyslog bash curl ca-certificates gnupg \
        auditd procps iproute2 netcat-openbsd \
        file coreutils less jq gcc libc6-dev \
    && mkdir -p /run/sshd \
    && rm -rf /var/lib/apt/lists/* \
    # Same Wazuh apt repo and version as every other agent role in this project. Installing the
    # agent at build time (rather than at runtime) keeps `docker compose up` quick; enrolment
    # against this lab's own manager happens in the entrypoint.
    && curl -fsSL https://packages.wazuh.com/key/GPG-KEY-WAZUH | gpg --dearmor -o /usr/share/keyrings/wazuh.gpg \
    && echo "deb [signed-by=/usr/share/keyrings/wazuh.gpg] https://packages.wazuh.com/4.x/apt/ stable main" \
       > /etc/apt/sources.list.d/wazuh.list \
    && apt-get update \
    && apt-get install -y --no-install-recommends wazuh-agent=4.9.0-1 \
    && rm -rf /var/lib/apt/lists/*

# Compile a tiny no-op shared object at build time. ld.so.preload points at this at runtime,
# so FIM still fires on /etc/ld.so.preload and on /usr/local/lib/libaudit.so, but the loader
# can map it without spamming "invalid ELF header: ignored" on every shell command. The library
# defines no symbols and runs no constructor; it is a valid ELF and nothing more.
RUN mkdir -p /opt/phantom \
    && printf '%s\n' '/* Teaching stub, not a PAM hook. */' 'void __attribute__((constructor)) _phantom_init(void) { }' > /tmp/phantom.c \
    && gcc -nostartfiles -shared -fPIC -o /opt/phantom/libaudit-noop.so /tmp/phantom.c \
    && rm -f /tmp/phantom.c

RUN useradd -m -s /bin/bash analyst \
    && mkdir -p /artefacts /var/ossec \
    && touch /labforge-stage \
    && sed -i 's/^#\?PasswordAuthentication.*/PasswordAuthentication yes/' /etc/ssh/sshd_config \
    && sed -i 's/^#\?PermitRootLogin.*/PermitRootLogin no/' /etc/ssh/sshd_config

COPY entrypoint.sh /labforge-entrypoint.sh
COPY beacon.sh /opt/phantom/beacon.sh
COPY libaudit.cpp /opt/phantom/libaudit.cpp
COPY process-names.sh /usr/local/sbin/labforge-process-names
COPY stage-1-preload.sh /artefacts/stage-1-preload.sh
COPY stage-2-inject.sh /artefacts/stage-2-inject.sh
COPY stage-3-beacon.sh /artefacts/stage-3-beacon.sh
COPY libaudit.readme.txt /artefacts/libaudit.readme.txt
RUN chmod +x /labforge-entrypoint.sh /artefacts/stage-*.sh /opt/phantom/beacon.sh /usr/local/sbin/labforge-process-names

EXPOSE 22
ENTRYPOINT ["/labforge-entrypoint.sh"]
