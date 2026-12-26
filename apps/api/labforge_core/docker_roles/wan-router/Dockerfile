FROM quay.io/frrouting/frr:9.1.1

LABEL org.opencontainers.image.title="labforge wan-router" \
      org.opencontainers.image.description="FRRouting 9.1.1 with OSPF on, for labs with several real networks"

COPY daemons frr.conf vtysh.conf /etc/frr/

USER root
RUN chown frr:frr /etc/frr/daemons /etc/frr/frr.conf /etc/frr/vtysh.conf \
    && chmod 640 /etc/frr/daemons /etc/frr/frr.conf /etc/frr/vtysh.conf
