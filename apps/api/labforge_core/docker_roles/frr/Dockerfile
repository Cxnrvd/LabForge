FROM quay.io/frrouting/frr:9.1.1

LABEL org.opencontainers.image.title="labforge frr" \
      org.opencontainers.image.description="FRRouting 9.1.1 (from quay.io; the same tag on Docker Hub is missing) with zebra + staticd enabled and empty frr.conf / vtysh.conf, so vtysh opens cleanly on first boot. Dynamic routing daemons stay off until an operator flips them in /etc/frr/daemons."

COPY daemons frr.conf vtysh.conf /etc/frr/

# frr runs as the frr user; the stock image already chowns /etc/frr but the three files we
# just overwrote inherited root. Put them back so the daemons can read them.
USER root
RUN chown frr:frr /etc/frr/daemons /etc/frr/frr.conf /etc/frr/vtysh.conf \
    && chmod 640 /etc/frr/daemons /etc/frr/frr.conf /etc/frr/vtysh.conf
