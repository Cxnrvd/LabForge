FROM kalilinux/kali-rolling:latest

LABEL org.opencontainers.image.title="labforge kali-attacker" \
      org.opencontainers.image.description="Kali rolling with the attacker toolset LabForge templates expect on a Kali node: impacket, netexec (crackmapexec fork), bloodhound-python, nmap, responder, dnsrecon. The bare kalilinux/kali-rolling image is minimal and ships none of these; installing them at build time means the lab starts with the tools on PATH."

# kali-linux-core ships the minimum shell + kali-utils; the attacker packages below are
# what the three AD / red-team templates (basic-ad, red-team-range, telecom-ad-rts) and the
# Kali-attacker nodes in edge-breach / dfir-lab expect. netexec is the maintained CrackMapExec
# fork; the CrackMapExec package name points at it too.
RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       nmap \
       impacket-scripts \
       python3-impacket \
       bloodhound.py \
       netexec \
       crackmapexec \
       responder \
       dnsrecon \
       sshpass \
       openssh-client \
       smbclient \
       netcat-openbsd \
       ca-certificates \
       curl \
       iproute2 \
       libcap2-bin \
    && rm -rf /var/lib/apt/lists/*

# Kali's nmap is marked with the NET_ADMIN file capability. A container without that right cannot
# start it at all ("Operation not permitted"). Root does not need the mark.
RUN setcap -r /usr/lib/nmap/nmap || true
RUN nmap --version

CMD ["sleep", "infinity"]
