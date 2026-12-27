FROM quay.io/frrouting/frr:10.4.1

LABEL org.opencontainers.image.title="labforge wan-router" \
      org.opencontainers.image.description="FRRouting 10.4.1 with OSPF on, for labs with several real networks"

COPY daemons frr.conf vtysh.conf /etc/frr/

USER root
RUN chown frr:frr /etc/frr/daemons /etc/frr/frr.conf /etc/frr/vtysh.conf \
    && chmod 640 /etc/frr/daemons /etc/frr/frr.conf /etc/frr/vtysh.conf

# If a daemon dies while it starts, try again after 5 seconds, not after 60.
RUN sed -i 's|^/usr/lib/frr/watchfrr |&--min-restart-interval 5 |' /usr/lib/frr/docker-start \
    && grep -q 'min-restart-interval 5' /usr/lib/frr/docker-start
