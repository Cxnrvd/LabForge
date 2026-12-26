FROM frangoteam/fuxa:1.3.6

LABEL org.opencontainers.image.title="labforge fuxa-hmi" \
      org.opencontainers.image.description="FUXA control screen with a ready-made page for a boiler and a conveyor controller"

USER root
RUN if command -v apk >/dev/null; then apk add --no-cache iproute2 curl; \
    else apt-get update && apt-get install -y --no-install-recommends iproute2 curl && rm -rf /var/lib/apt/lists/*; fi

# FUXA downloads its Modbus driver only when someone adds a controller by hand.
RUN cd /usr/src/app/FUXA/server && npm install --no-save --no-audit --no-fund modbus-serial@8.0.19

COPY project.js /opt/labforge/project.js
COPY entrypoint.sh /usr/local/bin/labforge-entrypoint.sh
RUN chmod +x /usr/local/bin/labforge-entrypoint.sh

ENTRYPOINT ["/usr/local/bin/labforge-entrypoint.sh"]
