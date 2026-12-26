FROM debian:bookworm-slim

LABEL org.opencontainers.image.title="labforge branch-host" \
      org.opencontainers.image.description="Linux machine in a branch office: uses its branch router as gateway, and shares files over SMB when asked to"

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       iproute2 iputils-ping traceroute tcpdump nmap curl ca-certificates samba smbclient \
    && rm -rf /var/lib/apt/lists/*

COPY smb.conf /etc/samba/smb.conf
COPY entrypoint.sh /usr/local/bin/labforge-entrypoint.sh
RUN chmod +x /usr/local/bin/labforge-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/labforge-entrypoint.sh"]
