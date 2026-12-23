# Orion stand-in: a small Python service that imitates the moving parts of a plugin-
# loaded Windows monitoring server (SolarWinds Orion / Nagios XI shape). It listens on
# 17778 for HTTP health probes, loads every *.py file under /opt/orion/plugins in
# alphabetical order on startup, and exposes a GET /plugins endpoint that lists which
# plugins loaded. The Dockerfile ships one benign plugin (plugin_01_inventory.py). The
# walkthrough step drops a second plugin that imitates the Sunburst dormancy + C2
# beacon pattern, then the service is restarted; the second plugin loads, waits for
# DORMANCY_SECONDS, then beacons to C2_HOST:C2_PORT at BEACON_INTERVAL. Everything is
# plain Python; no .NET, no real cryptography.
FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/orion
COPY server.py /opt/orion/server.py
COPY plugins/ /opt/orion/plugins/

EXPOSE 17778
CMD ["python3", "/opt/orion/server.py"]
