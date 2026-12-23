FROM python:3.12-slim-bookworm

LABEL org.opencontainers.image.title="labforge bloodhound" \
      org.opencontainers.image.description="BloodHound Python collector (bloodhound-python) in a thin container. Used as an attacker-node CLI alongside impacket and crackmapexec; the templates that reference it expect a collector, not the CE web UI. For the CE web UI pair bloodhound-ce with its postgres and neo4j sidecar roles in a template."

RUN set -eux \
    && apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
       ca-certificates \
    && pip install --no-cache-dir bloodhound==1.7.2 \
    && rm -rf /var/lib/apt/lists/*

# The container needs to stay up so an operator can `docker exec` into it and run
# bloodhound-python against a target DC. Sleeping forever is the standard pattern for
# this kind of "tooling lives here" container.
CMD ["sleep", "infinity"]
