"""Container presets for the docker runtime.

A *role* in a LabForge topology (``elastic``, ``kibana``, ``mysql`` ...) maps
to a ``DockerRole`` here: the image to run, the environment variables that
image needs to start, a healthcheck so ``docker compose up --wait`` knows when
the service is actually ready, and how it wires to other nodes in the lab.

Two kinds of role live here:

* **Stock roles** use a pinned public image (``mysql:8.0.40`` ...).
* **Custom roles** ship a Dockerfile under ``labforge_core/docker_roles/<dir>``
  that is copied into the lab workspace and built on first ``up``. These carry
  the scenario content for the bundled labs (log replay, analyst tooling,
  malware analysis, fake internet).

Only roles flagged ``verified=True`` are exercised by the integration tests.
Everything else is best effort and the generator says so in its warnings
instead of failing silently.

Template values
---------------
String values in ``environment`` / ``command`` / ``volumes`` may use:

``{username}`` ``{password}`` ``{hostname}`` ``{ip}``
    The node's own settings.
``{version}``
    The part after ``@`` in a role such as ``log-replay@ransomware-intrusion``.
``{peer:<role>}``
    Hostname of the first node in the topology that has ``<role>``.
``{peer_ip:<role>}``
    IP address of that node.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DockerRole:
    role_id: str
    image: str | None = None
    # Set for an image that exists for one processor type only. On another one (a Mac with an Apple
    # chip) Docker then runs it translated. Without this it refuses to download the image.
    platform: str | None = None
    # Directory under ``labforge_core/docker_roles`` holding a Dockerfile.
    build_dir: str | None = None
    command: tuple[str, ...] | None = None
    environment: Mapping[str, str] = field(default_factory=dict)
    # Container ports. Published to 127.0.0.1 when the build asks for it.
    ports: tuple[int, ...] = ()
    healthcheck: Mapping[str, object] | None = None
    volumes: tuple[str, ...] = ()
    # Roles that must be healthy before this one starts.
    depends_on: tuple[str, ...] = ()
    cap_add: tuple[str, ...] = ()
    security_opt: tuple[str, ...] = ()
    # Full --privileged. Needed for container-in-container runtimes (k3s) where cap_add on its
    # own does not let the container write /dev/kmsg, mount cgroups or adjust OOM scores.
    privileged: bool = False
    # Compose-level `init:` (docker-init as PID 1). On by default to reap zombies cleanly, but
    # a runtime that wants to be PID 1 itself and manage its own cgroups — k3s, systemd-in-a-
    # container — must set this to False, otherwise docker-init blocks the role from moving
    # processes into its own cgroupv2 tree.
    use_init: bool = True
    # Publish `ports` to the host's loopback. On by default so the operator can reach the
    # service from their browser or shell. Lab-internal services only reached by the attacker
    # node from inside the compose network (samba, ssh-victim) set this to False, so two
    # copies of the same lab don't collide on host ports like 139 / 445 / 22.
    publish_to_host: bool = True
    # Compose `entrypoint:` override. None = leave the image's default. A tuple is rendered
    # as the entrypoint list; an empty tuple writes `entrypoint: []` to turn the image's
    # entrypoint off entirely. Needed for images that set ENTRYPOINT to the binary itself
    # (bitnamilegacy/kubectl), which otherwise swallows our shell-wrapped command as an arg.
    entrypoint: tuple[str, ...] | None = None
    # "key=value" pairs for Compose's per-service `sysctls:` — namespaced kernel settings a
    # container may set for itself without --privileged, e.g. net.ipv4.ip_forward for a role that
    # routes or forwards traffic (pfsense/frr stand-ins).
    sysctls: tuple[str, ...] = ()
    tty: bool = False
    # Put the whole lab network offline (no route to the internet).
    isolate_network: bool = False
    # Use the node that has this role as the container's DNS resolver.
    dns_from: str | None = None
    verified: bool = False
    note: str = ""
    # If set, the per-role smoke test skips this role with this reason. Use for roles whose
    # first boot genuinely exceeds a reasonable CI budget (image compiles plugins, waits on
    # a dep's long healthcheck, etc.) so the suite gives an honest verdict instead of a
    # time-exhausted "failure".
    smoke_skip: str = ""
    # Vulnerability Packs: a ready build context (``build/<build_dir>/...`` -> bytes) rendered by
    # labforge_core.packs.render.docker_service, used instead of reading docker_roles/<build_dir>.
    build_files: Mapping[str, bytes] | None = None


def _hc(test: str, *, interval: int = 5, retries: int = 30, start: int = 10, timeout: int = 5) -> dict[str, object]:
    return {
        "test": ["CMD-SHELL", test],
        "interval": f"{interval}s",
        "timeout": f"{timeout}s",
        "retries": retries,
        "start_period": f"{start}s",
    }


# Pin Elastic stack versions together; Kibana refuses to talk to a different
# major/minor of Elasticsearch.
ELASTIC_VERSION = "8.15.3"

_ROLES: tuple[DockerRole, ...] = (
    # ------------------------------------------------------------ stock roles
    DockerRole("apache", image="httpd:2.4.62", ports=(80,)),
    DockerRole("nginx", image="nginx:1.27.2", ports=(80,)),
    DockerRole(
        "mysql",
        image="mysql:8.0.40",
        ports=(3306,),
        environment={"MYSQL_ROOT_PASSWORD": "{password}"},
        healthcheck=_hc('mysqladmin ping -h 127.0.0.1 -uroot -p"$$MYSQL_ROOT_PASSWORD" --silent',
                        interval=5, retries=40, start=20),
    ),
    DockerRole(
        "postgresql",
        image="postgres:16.4",
        ports=(5432,),
        environment={
            "POSTGRES_USER": "{username}",
            "POSTGRES_PASSWORD": "{password}",
            "POSTGRES_DB": "lab",
        },
        healthcheck=_hc('pg_isready -U "$$POSTGRES_USER" -d lab'),
    ),
    DockerRole(
        "mongodb",
        image="mongo:7.0.14",
        ports=(27017,),
        environment={
            "MONGO_INITDB_ROOT_USERNAME": "{username}",
            "MONGO_INITDB_ROOT_PASSWORD": "{password}",
        },
    ),
    DockerRole(
        "redis",
        image="redis:7.4.1",
        ports=(6379,),
        command=("redis-server", "--requirepass", "{password}"),
    ),
    DockerRole(
        "grafana",
        image="grafana/grafana:11.2.0",
        ports=(3000,),
        environment={
            "GF_SECURITY_ADMIN_USER": "{username}",
            "GF_SECURITY_ADMIN_PASSWORD": "{password}",
        },
    ),
    DockerRole("prometheus", image="prom/prometheus:v2.54.1", ports=(9090,)),
    DockerRole(
        "keycloak",
        image="quay.io/keycloak/keycloak:25.0",
        ports=(8080,),
        command=("start-dev",),
        environment={"KEYCLOAK_ADMIN": "{username}", "KEYCLOAK_ADMIN_PASSWORD": "{password}"},
    ),
    DockerRole(
        "vault",
        image="hashicorp/vault:1.18",
        ports=(8200,),
        command=("server", "-dev"),
        environment={
            "VAULT_DEV_ROOT_TOKEN_ID": "{password}",
            "VAULT_DEV_LISTEN_ADDRESS": "0.0.0.0:8200",
        },
        cap_add=("IPC_LOCK",),
    ),
    DockerRole(
        "mqtt",
        image="eclipse-mosquitto:2.0.20",
        ports=(1883, 9001),
        command=(
            "sh",
            "-c",
            "printf 'listener 1883 0.0.0.0\\nallow_anonymous true\\n' > /tmp/m.conf "
            "&& exec mosquitto -c /tmp/m.conf",
        ),
    ),
    DockerRole("ollama", image="ollama/ollama:0.3.14", ports=(11434,)),
    DockerRole("mediamtx", image="bluenviron/mediamtx:1.9.3", ports=(8554, 8889)),
    DockerRole("openplc", image="fdamador/openplc:latest", platform="linux/amd64", ports=(8080, 502),
               note="Community-maintained OpenPLC_v3 image (no official image exists). "
                    "Tag is not pinned upstream."),
    DockerRole(
        "suricata",
        image="jasonish/suricata:7.0.7",
        # The image's ENTRYPOINT is `suricata`. Without a command it prints the
        # usage banner and exits non-zero, which the compose restart policy then
        # loops on. Give it a real interface (eth0 = the container's own vNIC)
        # and `-k none` so it tolerates checksum oddities in a lab. Default
        # ruleset ships inside the image and is enough to prove the process stays
        # up, which is all this role does in a learning lab anyway.
        command=("-i", "eth0", "-k", "none", "--runmode=workers"),
        cap_add=("NET_ADMIN", "NET_RAW", "SYS_NICE"),
        # No in-container HC: jasonish/suricata is a slim Debian image without
        # procps, so a pgrep-style HC stays in `starting`. The smoke's crash-loop
        # fallback (45-s settle + RestartCount == 0) is what judges honesty here
        # — if suricata exits on a bad interface or missing cap, the container
        # cycles and RestartCount climbs.
        note="Watches the container's eth0 inside the lab network. For "
             "production-style host visibility, plug the container into a "
             "mirrored interface or run with network_mode: host at compose level.",
    ),
    DockerRole(
        # Generates every cert the stack needs (wazuh-certs-tool.sh, already bundled in the
        # wazuh-indexer image) into a volume the other three roles below share. Runs once per
        # volume lifetime (its entrypoint no-ops if /certs/.ready already exists) and then sleeps,
        # since this generator's own healthcheck is how wazuh-indexer's depends_on waits for it.
        "wazuh-certgen",
        build_dir="wazuh-certgen",
        environment={
            "INDEXER_IP": "{peer_ip:wazuh-indexer}",
            "MANAGER_IP": "{peer_ip:wazuh-manager}",
            "DASHBOARD_IP": "{peer_ip:wazuh-dashboard}",
        },
        volumes=("./wazuh-certs:/certs",),
        healthcheck=_hc("test -f /certs/.ready", interval=5, retries=60, start=5),
        note="Not integration-tested against a live Docker engine.",
    ),
    DockerRole(
        "wazuh-indexer",
        build_dir="wazuh-indexer",
        ports=(9200,),
        environment={"OPENSEARCH_JAVA_OPTS": "-Xms1g -Xmx1g"},
        # No -f: the security plugin answers (even a 503 before the index is bootstrapped, or a
        # 401 after) as soon as the indexer is actually up, and -f would turn either into a
        # healthcheck failure. This only asserts "TLS is listening", nothing about auth state.
        healthcheck=_hc("curl -sk https://localhost:9200 -o /dev/null", interval=5, retries=60, start=20),
        volumes=("./wazuh-certs:/usr/share/wazuh-indexer/certs:ro", "wazuh-indexer-data:/var/lib/wazuh-indexer"),
        depends_on=("wazuh-certgen",),
        note="TLS certs come from the wazuh-certgen role. Not integration-tested.",
    ),
    DockerRole(
        # securityadmin.sh never runs itself in this image (the single-node install normally runs
        # it by hand, once, after the indexer is up) — this role is that one-time step, loading
        # the demo internal_users/roles bundled in the image (admin/admin, kibanaserver/kibanaserver).
        "wazuh-secadmin",
        build_dir="wazuh-secadmin",
        environment={"INDEXER_HOST": "{peer:wazuh-indexer}", "JAVA_HOME": "/usr/share/wazuh-indexer/jdk"},
        volumes=("./wazuh-certs:/certs",),
        healthcheck=_hc("test -f /certs/.secadmin-ready", interval=5, retries=120, start=5),
        depends_on=("wazuh-indexer", "wazuh-certgen"),
        note="Not integration-tested against a live Docker engine.",
    ),
    DockerRole(
        # Built from docker_roles/wazuh-manager/: the only thing the shim does is rewrite the
        # image's hardcoded filebeat.yml password to {password} before the stock /init launches
        # filebeat. Without this the shipper 401s against the indexer (whose admin hash
        # wazuh-secadmin already moved to {password}) and no alerts ever reach wazuh-alerts-*.
        "wazuh-manager",
        build_dir="wazuh-manager",
        ports=(1514, 1515),
        environment={
            "INDEXER_URL": "https://{peer:wazuh-indexer}:9200",
            "INDEXER_USERNAME": "admin",
            "INDEXER_PASSWORD": "{password}",
            "FILEBEAT_SSL_VERIFICATION_MODE": "none",
        },
        # It waits for the wazuh-db socket (which shows up minutes after authd, and agents that register
        # before it get no group). Besides "authd is up", this puts the 'default' agent group back if wazuh-db lost it
        # (its folder exists but the database has no row, so every agent stays "Unknown" and
        # the manager logs "Unable to find the id of the group 'default'"). It is a no-op when
        # the group is there.
        healthcheck=_hc(
            "test -S /var/ossec/queue/db/wdb && "
            "/var/ossec/bin/wazuh-control status | grep -q 'wazuh-authd is running' && "
            "{ /var/ossec/bin/agent_groups -l 2>/dev/null | grep -qw default || "
            "{ cd /var/ossec/etc/shared && { [ -d default ] && mv default default.lf-old; "
            "/var/ossec/bin/agent_groups -a -g default -q >/dev/null 2>&1; "
            "[ -d default.lf-old ] && cp -an default.lf-old/. default/ 2>/dev/null; "
            "rm -rf default.lf-old; true; }; }; }",
            interval=10, retries=120, start=30, timeout=15,
        ),
        depends_on=("wazuh-indexer", "wazuh-secadmin"),
        verified=True,
        note="Needs a Wazuh indexer and dashboard to be useful; wired to both for the "
             "account-compromise-chain lab. Exercised end to end by the beast and phantom "
             "walkthroughs (agents enrol, alerts reach wazuh-alerts-*).",
    ),
    DockerRole(
        # Custom-built so entrypoint.sh can repoint opensearch_dashboards.yml's hardcoded
        # https://localhost:9200 at this lab's own indexer before handing off to the real image
        # entrypoint (see docker_roles/wazuh-dashboard/).
        "wazuh-dashboard",
        build_dir="wazuh-dashboard",
        ports=(443,),
        environment={
            "INDEXER_URL": "https://{peer:wazuh-indexer}:9200",
            "WAZUH_API_URL": "https://{peer:wazuh-manager}",
        },
        # A plain `curl -sk https://localhost` returns 0 on any HTTP response, including the
        # 503 'server is not ready yet' page the dashboard serves until the OpenSearch init
        # completes. Check for an HTTP 200 or 302 on /app/login instead so the lab stays on
        # 'starting' until the UI is genuinely usable.
        healthcheck=_hc(
            "curl -sk -o /dev/null -w '%{http_code}' https://localhost/app/login | grep -Eq '^(200|302)$'",
            interval=10, retries=120, start=30,
        ),
        volumes=("./wazuh-certs:/etc/wazuh-dashboard/certs:ro",),
        depends_on=("wazuh-indexer", "wazuh-manager", "wazuh-secadmin"),
        note="Login is the lab's own LABFORGE_USER / LABFORGE_PASSWORD (admin and the node's "
             "credentials.password). wazuh-secadmin now rewrites the indexer's demo admin and "
             "kibanaserver hashes to that password before running securityadmin.sh. Not "
             "integration-tested.",
    ),
    # Attacker-node CLI collector. The three templates that reference this role
    # (basic-ad, red-team-range, telecom-ad-rts) list it alongside impacket and
    # crackmapexec, so a collector is what they actually need. For the CE web UI see
    # the bloodhound-ce role plus its postgres and neo4j sidecars below.
    DockerRole("bloodhound", build_dir="bloodhound", publish_to_host=False,
               note="bloodhound-python collector. `docker exec <node> bloodhound-python -d <domain> -u <user> -p <pass> -ns <dc-ip> -c All` writes JSON for the CE web UI to ingest."),
    # BloodHound Community Edition web UI. Pairs with bloodhound-ce-postgres and
    # bloodhound-ce-neo4j in the same template; the envs below assume those two nodes
    # are present and use their hostnames.
    DockerRole(
        "bloodhound-ce",
        image="specterops/bloodhound:latest",
        ports=(8080,),
        environment={
            "bhe_database_connection": "user=bloodhound password=bloodhoundcommunity dbname=bloodhound host=bloodhound-ce-postgres",
            "bhe_neo4j_connection": "neo4j://neo4j:bloodhoundcommunity@bloodhound-ce-neo4j:7687/",
        },
        depends_on=("bloodhound-ce-postgres", "bloodhound-ce-neo4j"),
        note="BloodHound CE web UI (localhost:8080). Template must also include the "
             "bloodhound-ce-postgres and bloodhound-ce-neo4j nodes.",
    ),
    DockerRole(
        "bloodhound-ce-postgres",
        image="postgres:16-alpine",
        environment={
            "POSTGRES_DB": "bloodhound",
            "POSTGRES_USER": "bloodhound",
            "POSTGRES_PASSWORD": "bloodhoundcommunity",
        },
        publish_to_host=False,
        healthcheck=_hc("pg_isready -U bloodhound -d bloodhound",
                        interval=5, retries=12, start=5),
        note="Postgres sidecar for bloodhound-ce. Lab-internal only.",
    ),
    DockerRole(
        "bloodhound-ce-neo4j",
        image="neo4j:4.4-community",
        environment={
            "NEO4J_AUTH": "neo4j/bloodhoundcommunity",
            "NEO4J_dbms_allow__upgrade": "true",
        },
        publish_to_host=False,
        healthcheck=_hc("wget -qO- http://127.0.0.1:7474 >/dev/null 2>&1",
                        interval=10, retries=12, start=20),
        note="Neo4j sidecar for bloodhound-ce. Lab-internal only.",
    ),
    DockerRole("metasploit", image="metasploitframework/metasploit-framework:latest", platform="linux/amd64", tty=True),
    # dperson/samba: a small Alpine image that runs smbd/nmbd with an open 'labshare' share
    # exported from /share. The command bakes a single share into the container at start.
    # Used by edge-breach / qilin templates to stand in for a Linux file server (the 'ESXi
    # target') that an attacker can list, write to and encrypt.
    DockerRole(
        "samba",
        image="dperson/samba:latest",
        ports=(139, 445),
        # Lab-internal only: the attacker node is another container on the same compose
        # network and reaches samba by service name. Two lab copies at once would collide
        # on host 139/445, so don't publish them. Instructors who want to mount from the
        # host can `docker exec` or add a one-off port map by hand.
        publish_to_host=False,
        command=("-s", "labshare;/share;yes;no;no;{username};{username};{username}",
                 "-u", "{username};{password}", "-p"),
        volumes=("./samba-share:/share",),
        healthcheck=_hc("smbclient -L //127.0.0.1 -U {username}%{password} -N 2>/dev/null || smbclient -L //127.0.0.1 -N", retries=40, start=15),
        note="dperson/samba: open 'labshare' at //<host>/labshare for user {username}. Writable; "
             "contents live under ./samba-share on the host. Lab-internal (not published to "
             "host). Not integration-tested against a live Docker engine.",
    ),
    # Single-node k3s in a container. Rancher's k3s image starts the API server, kubelet and a
    # local container runtime inside one container; a learner exec's in and runs `kubectl` from
    # there. Needs privileged mode because k3s itself orchestrates containers inside the
    # container; this is the same as docker-in-docker and is fine for a lab.
    DockerRole(
        "k3s",
        image="rancher/k3s:v1.30.6-k3s1",
        command=("server", "--disable=traefik", "--write-kubeconfig-mode=644",
                 "--tls-san=k3s"),
        # K3S_TOKEN pins the cluster join secret to a known value so the goat-seed node can
        # authenticate without reading /var/lib/rancher/k3s/server/node-token. The admin
        # kubeconfig in /output is still the real credential; this is for internal join only.
        environment={"K3S_TOKEN": "labforge", "K3S_KUBECONFIG_OUTPUT": "/output/kubeconfig.yaml"},
        ports=(6443,),
        # k3s runs containerd inside the container; it writes /dev/kmsg, adjusts OOM scores and
        # mounts cgroups. cap_add on its own is not enough on Docker Desktop / WSL2, so run it
        # as --privileged (same posture as `k3d` and the rancher-desktop docs).
        privileged=True,
        security_opt=("seccomp=unconfined",),
        # k3s moves processes into its own cgroupv2 tree; docker-init as PID 1 refuses that
        # and the container exits "cannot enter cgroupv2 ... invalid state". Turn init off.
        use_init=False,
        # Named volume shared with the kubernetes-goat seeder so it can read the admin
        # kubeconfig. The in-cluster bearer token is not an API credential.
        volumes=("labforge-k3s-kube:/output",),
        healthcheck=_hc("kubectl get --raw=/readyz", interval=10, retries=60, start=30),
        note="Single-node k3s (runs --privileged, same as k3d). Admin kubeconfig written to "
             "/output/kubeconfig.yaml on the 'labforge-k3s-kube' named volume. Exec in with "
             "`docker exec -it <container> kubectl get nodes`. Not integration-tested against "
             "a live Docker engine.",
    ),
    # Falco: syscall-level runtime detection for containers. Ships as a sidecar that reads the
    # host's kernel audit stream. In a lab-on-Docker-Desktop setup it is best-effort because the
    # kernel module path is not always reachable; learners can see the ruleset and alert shape
    # even if the live stream is missing.
    DockerRole(
        "falco",
        image="falcosecurity/falco:0.45.0",
        # SYS_RESOURCE: the BPF probe raises its limit for locked memory.
        cap_add=("SYS_ADMIN", "SYS_PTRACE", "SYS_RESOURCE"),
        volumes=(
            "/var/run/docker.sock:/host/var/run/docker.sock:ro",
            "/proc:/host/proc:ro",
        ),
        environment={"HOST_ROOT": "/host"},
        # No in-container HC: the falco image has no procps/pidof.
        smoke_skip=(
            "Falco's probe has to load into the kernel of the computer. The kernel of the test runner "
            "(7.0) refuses the one of 0.45.0: \"libbpf: prog 'signal_deliver': failed to load: -13\"."
        ),
        note="Container runtime detection. Alerts stream to stdout; `docker logs -f` to read "
             "them. Its probe has to load into the kernel of the computer, and new kernels (seen on "
             "7.0) refuse it: the container then stops. No lab uses it.",
    ),
    # Kubernetes Goat: 22 deliberately misconfigured workloads to attack inside a cluster. The
    # image is just a job that runs kubectl apply against the k3s node that this role is edged
    # to, so the learner points at k3s and ends up with the full Goat catalogue.
    DockerRole(
        "kubernetes-goat",
        # alpine/k8s ships kubectl, helm, bash, wget and tar in one small image. We need
        # helm because setup-kubernetes-goat.sh deploys the scenarios as Helm releases.
        image="alpine/k8s:1.30.6",
        entrypoint=("bash", "-c"),
        command=(
            # 1) Wait for the k3s admin kubeconfig to appear on the shared volume and for the
            #    API server to answer. 2) Rewrite the loopback server address so this pod
            #    can reach k3s by container name. 3) Download Madhu Akula's repo tarball
            #    (its own setup script, not a hand-curated manifest URL that drifts with
            #    upstream) and run setup-kubernetes-goat.sh. 4) Sleep so the container stays
            #    alive for `docker logs` / `kubectl get` after the seeder finishes.
            "export KUBECONFIG=/output/kubeconfig.yaml; "
            # Wait for the file first, THEN rewrite the loopback server, THEN probe the API.
            # Probing before the sed would fail against 127.0.0.1 (which, inside this
            # container, is itself) and the loop would never exit.
            "until [ -f \"$$KUBECONFIG\" ]; do sleep 2; done; "
            "sed -i 's#https://127.0.0.1:6443#https://{peer_ip:k3s}:6443#' \"$$KUBECONFIG\"; "
            "until kubectl get nodes >/dev/null 2>&1; do sleep 5; done; "
            "cd /tmp && wget -qO- https://github.com/madhuakula/kubernetes-goat/archive/723a0db478f050d173d23b4ce5044b65bce0bdd0.tar.gz | tar xz && "
            "cd kubernetes-goat-723a0db478f050d173d23b4ce5044b65bce0bdd0 && bash setup-kubernetes-goat.sh && touch /tmp/goat-applied; "
            "tail -f /dev/null",
        ),
        volumes=("labforge-k3s-kube:/output",),
        depends_on=("k3s",),
        # The setup script only hands the workloads to the cluster, which then still has to pull
        # their images. The lab is running once every one of them is available, not before.
        healthcheck=_hc(
            "test -f /tmp/goat-applied && kubectl --kubeconfig /output/kubeconfig.yaml "
            "wait deployment --all -A --for=condition=Available --timeout=5s",
            interval=10, retries=120, start=60, timeout=15,
        ),
        note="Applies Madhu Akula's kubernetes-goat via the project's own setup script, using "
             "the admin kubeconfig that k3s writes to the shared 'labforge-k3s-kube' volume. "
             "Not integration-tested against a live Docker engine.",
    ),
    # MITRE Caldera: adversary emulation server that an operator talks to from its web UI on
    # 8888 and that drives ATT&CK-mapped operations against agents on target hosts. The agents
    # themselves are downloaded from the server at operation start, so no lab-side bootstrap is
    # needed: a learner adds a `caldera` role to an attacker node, opens the port, then enrolls
    # victims from inside the running lab. Image is MITRE's own, pinned.
    DockerRole(
        "caldera",
        # MITRE no longer tags versioned caldera images on Docker Hub; only 'latest' is
        # published. Pinning :latest is unavoidable here until MITRE resumes versioned tags.
        # The image ships python but not curl, so the healthcheck uses python's urllib
        # instead; curl-based probes exit 127 and leave the service stuck 'unhealthy'.
        # CALDERA_PASSWORD on the env is ignored by the :latest image: it rewrites conf/
        # local.yml with random red/blue credentials at first boot. Operators read them
        # with `docker logs <container> | grep -iE "red|blue"`.
        image="mitre/caldera:latest", platform="linux/amd64",
        ports=(8888,),
        # The :latest image writes its own random red/blue credentials into conf/local.yml
        # at first boot and ignores CALDERA_PASSWORD, so there is nothing to set here.
        # Socket probe: Caldera's login flow returns 401 before magma redirects
        # wire up on first boot, and a urllib.request.urlopen check would raise
        # HTTPError on that and never pass (same bug caldera-lite had). The
        # honest question here is "is :8888 accepting?". First boot of the
        # :latest image compiles stockpile / atomic / training and has been
        # seen at 23+ min on a CI runner; 240 + 240*10 = 44 min HC window
        # matches the per-role pytest-timeout(3000) cap below for caldera.
        healthcheck=_hc(
            "python3 -c 'import socket; socket.create_connection((\"127.0.0.1\", 8888), 2).close()'",
            interval=10, retries=240, start=240,
        ),
        smoke_skip=(
            "first boot compiles stockpile/atomic/training and routinely runs >30 min on "
            "CI; exercise caldera-lite in CI and reserve this role for operators who can "
            "wait. Verified by hand against the running :latest image on a dev box."
        ),
        note="Open http://<host>:8888 to reach the UI. Credentials are generated at first "
             "boot: read them with `docker logs <container> | grep -iE \"red|blue\"`. First "
             "boot of :latest compiles plugins and may hold one CPU at 100%% for several "
             "minutes before the HTTP port opens; on constrained hosts it can exceed 30 min "
             "and the lab will mark this service 'unhealthy'. If that happens, exec in and "
             "check `ps` for `python3 server.py`, or re-run the lab with the caldera node "
             "removed. Not integration-tested against a live Caldera.",
    ),
    # Splunk Enterprise: the free tier (500 MB/day index cap, no auth wall). One container
    # that is indexer, search head and forwarder receiver all at once. Open http://<host>:8000
    # for the web UI; the forwarder receiver listens on 9997 for Universal Forwarders, and the
    # HTTP Event Collector on 8088 for agentless log posts. Credentials: admin + the
    # SPLUNK_PASSWORD env (defaults to LabForge!2026 for the lab). See `splunk-forwarder` for
    # the sidecar that ships a victim host's logs here; a Security Onion stack is a composed
    # template of elastic + kibana + suricata + zeek + friends rather than one role.
    DockerRole(
        "splunk-enterprise",
        image="splunk/splunk:9.3", platform="linux/amd64",
        ports=(8000, 8088, 8089, 9997),
        environment={
            "SPLUNK_START_ARGS": "--accept-license",
            "SPLUNK_PASSWORD": "{password}",
            # Enable the forwarder receiver and HEC at boot without a human clicking through
            # the Web UI. These three keys are read by splunk/splunk's ansible bootstrap.
            "SPLUNK_HEC_TOKEN": "labforge-hec-token",
            "SPLUNK_ENABLE_LISTEN": "9997",
            "SPLUNK_ADD": "tcp 9997",
        },
        healthcheck=_hc(
            "curl -skf -u admin:${SPLUNK_PASSWORD:-LabForge!2026} https://127.0.0.1:8089/services/server/info -o /dev/null",
            interval=15, retries=40, start=120,
        ),
        verified=True,
        note="Splunk Enterprise free tier (500 MB/day indexer cap). Open http://<host>:8000; "
             "admin password is the node's `credentials.password`. Forwarder receiver on 9997, "
             "HEC on 8088 (token labforge-hec-token). First boot pulls ~800 MB and takes 3-5 "
             "min; the start_period reflects that. Exercised end to end by the "
             "splunk-walkthrough-lab template (auth.log via splunk-hec-shipper -> HEC -> "
             "index=main; REST search returns svcuser events).",
    ),
    # Splunk Universal Forwarder: the sidecar that ships a host's logs to splunk-enterprise.
    # Tails /var/log and forwards every line to {peer:splunk-enterprise}:9997. Pair this with
    # ssh-victim or any Linux role when you want the demo to land events in Splunk instead of
    # Wazuh. The forwarder reads the password from the SPLUNK_PASSWORD env so the sidecar can
    # authenticate against the receiver with the same credentials as the Enterprise node.
    DockerRole(
        # Pinned to :9.3.2 after floating :9.3 moved to a build whose ansible bootstrap
        # fails under python 3.13 (environ.py unparseable: "No inventory was parsed").
        # Bump this only after confirming the new tag's ansible works.
        "splunk-forwarder",
        image="splunk/universalforwarder:9.3.2", platform="linux/amd64",
        environment={
            "SPLUNK_START_ARGS": "--accept-license",
            "SPLUNK_PASSWORD": "{password}",
            "SPLUNK_STANDALONE_URL": "",
            # Default deployment: forward every line under /var/log to the Enterprise node.
            "SPLUNK_FORWARD_SERVER": "{peer:splunk-enterprise}:9997",
            "SPLUNK_FORWARD_SERVER_ARGS": "-method clone",
        },
        volumes=("/var/log:/host/var/log:ro",),
        # splunk/universalforwarder boots via ansible (set_splunk_secret,
        # enable_admin_auth, user-seed.conf, configure_mgmt_port, start_splunk)
        # and typically needs 5-7 min on CI before `splunk status` reports
        # splunkd running. Old 60 + 20*15 = 360s window expired mid-ansible and
        # the smoke caught the container in a restart loop. 120 + 50*15 = 870s
        # is honest for CI and still fits the per-role pytest-timeout(1500).
        healthcheck=_hc(
            "/opt/splunkforwarder/bin/splunk status --accept-license --answer-yes | grep -q 'splunkd is running'",
            interval=15, retries=50, start=120,
        ),
        depends_on=("splunk-enterprise",),
        smoke_skip=(
            "waits for splunk-enterprise's 12-min healthcheck before starting its own "
            "5-7-min ansible bootstrap; the total has blown past the per-role shard "
            "budget. Exercised in splunk-walkthrough-lab where the forwarder + "
            "enterprise are built together with the right wall of time."
        ),
        note="Universal Forwarder sidecar: ships /var/log to splunk-enterprise:9997. Deploy "
             "alongside a Linux victim role. Not integration-tested against a live Docker "
             "engine.",
    ),
    # Elastic Agent: the Elastic Stack equivalent of a splunk-forwarder. Ships host logs
    # under /host/var/log to an elastic node (fleet-server-less mode). Image ships with the
    # agent only; the sidecar generator mounts the victim's /var/log at /host/var/log:ro.
    DockerRole(
        "elastic-agent",
        image="docker.elastic.co/beats/elastic-agent:8.14.3",
        environment={
            "FLEET_ENROLL": "0",
            "ELASTIC_HOST": "{peer:elastic}:9200",
            "ELASTIC_USER": "elastic",
            "ELASTIC_PASSWORD": "{password}",
        },
        volumes=("/var/log:/host/var/log:ro",),
        healthcheck=_hc(
            "ls /usr/share/elastic-agent/elastic-agent >/dev/null 2>&1",
            interval=15, retries=20, start=60,
        ),
        depends_on=("elastic",),
        note="Elastic Agent sidecar: tails /host/var/log and ships to the lab's elastic "
             "node. Deploy alongside a Linux victim role. Not integration-tested against a "
             "live Docker engine.",
    ),
    # Zeek (network security monitor): the missing Security Onion piece. Reads packets off a
    # host interface in --listen mode and writes conn.log, dns.log, http.log, ssl.log and the
    # intel/suspicious logs under /opt/zeek/logs. Pair this with an elastic or splunk role to
    # get a full Security Onion style stack: elastic + kibana + suricata + zeek + friends,
    # composed as a template rather than as one role.
    DockerRole(
        "zeek",
        image="zeek/zeek:7.0",
        command=("zeek", "-i", "eth0", "LogAscii::use_json=T"),
        cap_add=("NET_ADMIN", "NET_RAW"),
        healthcheck=_hc(
            "pgrep -f zeek >/dev/null",
            interval=10, retries=20, start=20,
        ),
        note="Zeek NSM reading packets off eth0 inside the lab network. Writes JSON logs under "
             "/opt/zeek/logs; mount that out to persist, or ship them via a splunk-forwarder or "
             "filebeat sidecar. Not integration-tested against a live Docker engine.",
    ),
    # Orion stand-in: a small Python plugin-loaded service that imitates the moving parts
    # of a SolarWinds Orion / Nagios XI shape monitoring server. Loads every *.py under
    # /opt/orion/plugins at startup, serves HTTP on 17778. The walkthrough step drops a
    # Sunburst-shaped plugin into that directory and restarts the service; the plugin
    # waits DORMANCY_SECONDS, then beacons to C2_HOST:C2_PORT at BEACON_INTERVAL. All
    # plain Python; no .NET, no real cryptography.
    DockerRole(
        "orion-standin",
        build_dir="orion-standin",
        ports=(17778,),
        environment={
            "DORMANCY_SECONDS": "30",
            "BEACON_INTERVAL": "15",
            "C2_HOST": "{peer:benign-c2}",
            "C2_PORT": "80",
        },
        healthcheck=_hc(
            "curl -sf http://127.0.0.1:17778/health -o /dev/null",
            interval=5, retries=30, start=10,
        ),
        verified=True,
        note="Orion stand-in for the SolarWinds walkthrough. Open http://<host>:17778/plugins "
             "to see which plugins loaded. Pair with benign-c2 (the attacker's C2 stand-in) "
             "so the backdoored plugin has somewhere to beacon to. Exercised end to end by "
             "the solarwinds-walkthrough-lab template.",
    ),
    # Lighter Caldera: source build, access + sandcat plugins only. First boot skips the
    # stockpile/atomic/training compile step the :latest image is stuck on. Agents enrol
    # and operations run, but the adversary profiles and ability library are empty; the
    # operator loads what they need. Use `caldera-lite` in place of `caldera` on
    # constrained hosts or in CI.
    DockerRole(
        "caldera-lite",
        build_dir="caldera-lite",
        ports=(8888,),
        # A plain socket probe: a urllib check raises HTTPError on 4xx (Caldera's
        # login flow can return 401 before the magma redirect wires up on first
        # boot), so the check never passed and the container sat unhealthy. The
        # socket probe asks the honest question: "is :8888 accepting?". Caldera's
        # first boot on a cold runner (git clone caldera + submodules, pip, npm
        # ci, npm run build, plugin init) often takes 10-15 min, so give it
        # room: start_period 180 + 120 retries * 10s = 21 min before unhealthy.
        healthcheck=_hc(
            "python3 -c 'import socket; socket.create_connection((\"127.0.0.1\", 8888), 2).close()'",
            interval=10, retries=120, start=180,
        ),
        note="Source-built Caldera with only the access and sandcat plugins. Open "
             "http://<host>:8888; the random passwords are made at first boot and kept in "
             "/opt/caldera/conf/local.yml under users. Lighter than the mitre/"
             "caldera:latest image because stockpile, atomic and training are never "
             "pulled, so the adversary profiles and ability library start empty.",
    ),
    # ------------------------------------------------------- Network appliance stand-ins
    #
    # The Vagrant path's 'pfsense'/'opnsense' roles are themselves a stand-in (nftables + dnsmasq
    # on a plain box; no real pfSense box exists for Vagrant either). This is the same stand-in
    # as a container: default-accept IPv4 forwarding plus dnsmasq. It is not a real pfSense/
    # OPNsense configuration surface — there is no web UI, no rule editor — just enough that a
    # firewall/router node in the topology is a real, reachable container instead of silently
    # absent. Not integration-tested against a live Docker engine.
    DockerRole(
        "pfsense",
        build_dir="network-standin",
        cap_add=("NET_ADMIN",),
        sysctls=("net.ipv4.ip_forward=1",),
        command=("sh", "-c", "nft add table inet filter; exec dnsmasq --no-daemon"),
        note="pfSense/OPNsense stand-in: default-accept IPv4 forwarding + dnsmasq. No rule editor, "
             "same as the Vagrant stand-in. Not integration-tested.",
    ),
    DockerRole(
        # Built from docker_roles/frr/: pulls the real FRRouting image (quay.io, since the same
        # tag on Docker Hub is a ghost: frrouting/frr tops out at v8.4.1 there) and drops a
        # minimal /etc/frr/daemons with zebra on, plus stub frr.conf + vtysh.conf so vtysh opens
        # cleanly on first boot. OSPF stays off by default: a lab that wants dynamic routing
        # flips ospfd=yes in daemons and writes an area config into frr.conf.
        "frr",
        build_dir="frr",
        # zebra's privs_init() calls cap_set_proc() with cap_net_admin + cap_net_raw +
        # cap_sys_admin and exits on EPERM if any of them is missing. NET_ADMIN alone used to
        # be enough, but recent zebra (seen since 9.1.1 under Docker Desktop/WSL2) now wants
        # SYS_ADMIN too or it never starts and the daemon loops on "Failed to start zebra!".
        cap_add=("NET_ADMIN", "SYS_ADMIN", "NET_RAW"),
        sysctls=("net.ipv4.ip_forward=1",),
        # vtysh opens before zebra is up; the route of its own network only shows with zebra.
        healthcheck=_hc("vtysh -c 'show ip route' | grep -q 'C>' && pgrep staticd", start=5),
        note="FRRouting with zebra + staticd enabled by default; OSPF/BGP/RIP/ISIS off. Exec in "
             "and run 'vtysh' to configure. 'vtysh -c \"show version\"' and "
             "'vtysh -c \"show ip route\"' both work on first boot.",
    ),
    # The same FRR with OSPF on. Two or more of them in a lab also switch on real branch and
    # link networks (services/branch_networks.py).
    DockerRole(
        "wan-router",
        build_dir="wan-router",
        cap_add=("NET_ADMIN", "SYS_ADMIN", "NET_RAW"),
        sysctls=("net.ipv4.ip_forward=1",),
        healthcheck=_hc("vtysh -c 'show ip ospf' | grep -q 'OSPF Routing Process'", start=5),
        note="FRRouting with OSPF on. Two or more in one lab give every branch its own network. "
             "Exec in and run 'vtysh': 'show ip ospf neighbor' and 'show ip route'.",
    ),
    DockerRole(
        # Needs its own address in every zone; see services/branch_networks.py.
        "zone-firewall",
        build_dir="zone-firewall",
        environment={"WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}"},
        cap_add=("NET_ADMIN", "NET_RAW", "SYS_NICE"),
        sysctls=("net.ipv4.ip_forward=1",),
        depends_on=("wazuh-manager",),
        # Suricata needs its rules loaded before the first packet is worth sending.
        healthcheck=_hc("iptables -S FORWARD | grep -q -- '-P FORWARD DROP' && "
                        "pidof suricata sleep >/dev/null", start=60, retries=60),
        note="Firewall between the zones of a lab. Every /24 in the drawing is its own network, "
             "and only the connections drawn between machines (with a port) get through. "
             "'iptables -S FORWARD' shows the rules. Suricata reports Modbus writes to Wazuh.",
    ),
    DockerRole(
        "openplc-boiler",
        build_dir="openplc",
        environment={"PLC_PROGRAM": "boiler"},
        cap_add=("NET_ADMIN",),
        ports=(8080,),
        healthcheck=_hc("bash -c 'exec 3<>/dev/tcp/127.0.0.1/502' && "
                        "curl -fsS -o /dev/null http://127.0.0.1:8080/login", start=60),
        note="OpenPLC runtime with a boiler program. Modbus TCP on 502, web page on 8080 (login "
             "openplc / openplc). The water temperature is simulated inside the program.",
    ),
    DockerRole(
        "openplc-conveyor",
        build_dir="openplc",
        environment={"PLC_PROGRAM": "conveyor"},
        cap_add=("NET_ADMIN",),
        ports=(8080,),
        healthcheck=_hc("bash -c 'exec 3<>/dev/tcp/127.0.0.1/502' && "
                        "curl -fsS -o /dev/null http://127.0.0.1:8080/login", start=60),
        note="OpenPLC runtime with a conveyor program. Modbus TCP on 502, web page on 8080 (login "
             "openplc / openplc). The belt is simulated inside the program.",
    ),
    DockerRole(
        "openplc-substation",
        build_dir="openplc",
        environment={"PLC_PROGRAM": "substation"},
        cap_add=("NET_ADMIN",),
        ports=(8080,),
        healthcheck=_hc("bash -c 'exec 3<>/dev/tcp/127.0.0.1/502' && "
                        "curl -fsS -o /dev/null http://127.0.0.1:8080/login", start=60),
        note="OpenPLC runtime with a substation program: two breakers and the power of a wind farm. "
             "Modbus TCP on 502, web page on 8080 (login openplc / openplc). Everything is simulated.",
    ),
    DockerRole(
        "fuxa-substations",
        build_dir="fuxa-hmi",
        environment={"SUBSTATIONS": "{peers:openplc-substation}"},
        cap_add=("NET_ADMIN",),
        ports=(1881,),
        depends_on=("openplc-substation",),
        healthcheck=_hc("test -f /opt/labforge/loaded && curl -fsS -o /dev/null http://127.0.0.1:1881/", start=60),
        note="FUXA control screen on 1881 with a page for two wind farms. It asks for no password.",
        smoke_skip="shows two controllers, which this test does not start",
    ),
    DockerRole(
        "fuxa-hmi",
        build_dir="fuxa-hmi",
        environment={"BOILER_PLC": "{peer:openplc-boiler}", "CONVEYOR_PLC": "{peer:openplc-conveyor}"},
        cap_add=("NET_ADMIN",),
        ports=(1881,),
        depends_on=("openplc-boiler", "openplc-conveyor"),
        healthcheck=_hc("test -f /opt/labforge/loaded && curl -fsS -o /dev/null http://127.0.0.1:1881/", start=60),
        note="FUXA control screen on 1881 with a page for the boiler and the conveyor. It asks for "
             "no password, like many screens on a plant floor.",
    ),
    DockerRole(
        "test-camera",
        build_dir="test-camera",
        cap_add=("NET_ADMIN",),
        ports=(8888, 8554),
        healthcheck=_hc("curl -fsS http://127.0.0.1:9997/v3/paths/get/live | grep -q '\"ready\":true'", start=30),
        note="Stand-in for an IP camera. A generated test picture at rtsp://<host>:8554/live, and in "
             "a browser at http://<host>:8888/live.",
    ),
    DockerRole(
        "eng-workstation",
        build_dir="eng-workstation",
        environment={"WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}"},
        cap_add=("NET_ADMIN",),
        ports=(22,),
        publish_to_host=False,
        depends_on=("wazuh-manager",),
        healthcheck=_hc("bash -c 'exec 3<>/dev/tcp/127.0.0.1/22'", start=60),
        note="Engineering workstation: SSH with the node's credentials, and mbpoll to read and write "
             "controllers.",
    ),
    DockerRole(
        "branch-workstation",
        build_dir="branch-host",
        cap_add=("NET_ADMIN", "NET_RAW"),
        note="Linux machine that uses its branch router as gateway. Has traceroute, ping, "
             "smbclient, nmap and tcpdump.",
    ),
    DockerRole(
        "branch-fileserver",
        build_dir="branch-host",
        environment={"BRANCH_SHARE": "yes"},
        cap_add=("NET_ADMIN", "NET_RAW"),
        ports=(445,),
        publish_to_host=False,
        healthcheck=_hc("bash -c 'exec 3<>/dev/tcp/127.0.0.1/445'", start=5),
        note="Samba file server behind a branch router. Share 'branchshare', login is the "
             "node's credentials.",
    ),
    # VyOS has no official Docker image (vyos/vyos on Docker Hub tops out at 1.3-epa2
    # mirrors from a community org, and the real build path is from an ISO via the vyos-
    # build repo). Keep VyOS as a VM-only role: VYOS_1_4 OsType points at the vyos/current
    # Vagrant box when the user has one installed. No DockerRole entry here.
    # Squid: forward proxy with ACLs. Teaching uses: egress filtering labs, SOCKS inspection,
    # cache-poisoning demos. Listens on 3128.
    DockerRole(
        "squid",
        image="ubuntu/squid:6.6-24.04_edge",
        ports=(3128,),
        # ubuntu/squid carries no nc, curl, wget, or python, only bash, so the
        # old `nc -z` check never ran. Use bash's /dev/tcp redirect: opening the
        # fd succeeds iff squid is accepting on 3128.
        healthcheck=_hc(
            "bash -c 'exec 3<>/dev/tcp/127.0.0.1/3128'",
            interval=10, retries=10, start=15,
        ),
        note="Squid forward proxy on 3128 with the image's default allow-local ACL. Point a "
             "client's http_proxy at it for egress-filtering labs. Image comes up healthy; "
             "no end-to-end template yet.",
    ),
    # HAProxy: reverse proxy and load balancer. Built from a build_dir that ships a minimal
    # haproxy.cfg (frontend :80 -> backend "app" at backend:80, plus a stats page on 8404);
    # the official haproxy image ships no config and exits 1 at start without one. Students
    # override by mounting their own haproxy.cfg over /usr/local/etc/haproxy/haproxy.cfg.
    DockerRole(
        "haproxy",
        build_dir="haproxy",
        ports=(80, 8404),
        # haproxy:alpine ships wget (busybox) but not nc; healthcheck via wget -O /dev/null
        # against the stats page proves the proxy is parsing requests and binding :8404.
        healthcheck=_hc(
            "wget -q -O /dev/null http://127.0.0.1:8404/stats || exit 1",
            interval=10, retries=10, start=15,
        ),
        note="HAProxy 2.9 reverse proxy. Minimal config: frontend :80 -> backend 'app' at "
             "backend:80; stats on /:8404/stats, no auth. Override by mounting your own "
             "haproxy.cfg over /usr/local/etc/haproxy/haproxy.cfg.",
    ),
    # Mitmproxy in web-mode: a headless MITM proxy with a browser UI on :8081. Good for the
    # attacker-tool side of a man-in-the-middle teaching lab. CA cert at ~/.mitmproxy in-
    # container.
    DockerRole(
        "mitmproxy",
        image="mitmproxy/mitmproxy:11.0.0",
        ports=(8080, 8081),
        command=("mitmweb", "--web-host", "0.0.0.0", "--set", "web_password="),
        note="mitmproxy in web mode: proxy on 8080, UI on 8081. Trust the generated CA for "
             "TLS inspection. Image comes up healthy; no end-to-end template yet.",
    ),
    # Velociraptor: open-source EDR / DFIR. Server with a web UI on :8889 and a GUI user API
    # on :8001 (client-server traffic). The lab's own agent role (velociraptor-agent, below)
    # enrols against the server's self-signed CA which is baked in at first boot.
    DockerRole(
        "velociraptor-server",
        image="wlambert/velociraptor:0.76.3", platform="linux/amd64",
        ports=(8000, 8001, 8889),
        environment={
            "VELOX_USER": "admin",
            "VELOX_PASSWORD": "{password}",
            "VELOX_ROLE": "administrator",
            # wlambert/velociraptor 0.7x reads these out of /entrypoint to build
            # Frontend.hostname and Client.server_urls in the generated
            # server.config.yaml. Without them the container panics with
            # "Unable to deduce the Frontend.hostname" (what the smoke saw as a
            # restart loop) or "Client.server_urls must end with /".
            "VELOX_FRONTEND_HOSTNAME": "velociraptor-server",
            "VELOX_SERVER_URL": "https://velociraptor-server:8000/",
        },
        # wlambert/velociraptor has bash + curl, no nc or python. The web UI
        # at :8889 is https with a self-signed cert, so curl needs -k. First
        # boot runs `velociraptor config generate` + per-platform client
        # repack, which can take ~90s on CI; widen the window accordingly.
        healthcheck=_hc(
            "curl -skf -o /dev/null https://localhost:8889/",
            interval=10, retries=30, start=90,
        ),
        volumes=("velociraptor-data:/velociraptor",),
        note="Velociraptor server: web UI https://<host>:8889 (admin / lab password). First "
             "boot generates its own CA and repacks the Linux / Mac / Windows clients into "
             "/velociraptor/clients. The wlambert image has no client mode of its own, so "
             "clients enrol by running one of those repacked binaries on a VM, not by "
             "running a second Velociraptor container. Not integration-tested end to end.",
    ),
    # velociraptor-agent used to be a second container of the same wlambert
    # image with VELOX_ROLE=client. The 0.7x entrypoint doesn't branch on role
    # though, so it ran `velociraptor frontend` and panicked for no hostname.
    # There is no second image we can point this at: clients are per-platform
    # binaries repacked by the server at first boot and dropped into
    # /velociraptor/clients, so a VM in the lab runs one of those. Removing the
    # Docker role is honest; keeping it would mislabel the shape.
    # Cowrie: SSH / Telnet honeypot that fakes a shell, records every command and
    # downloads every binary an attacker drops. Listens on 2222 (SSH) and 2223 (Telnet);
    # map those to 22/23 in the compose if you want it on the standard ports. Logs under
    # /cowrie/cowrie-git/var/log/cowrie and TTY recordings under /cowrie/cowrie-git/var/lib.
    DockerRole(
        "cowrie",
        image="cowrie/cowrie:latest",
        ports=(2222, 2223),
        # cowrie/cowrie:latest ships no /bin/sh (distroless-ish). A CMD-SHELL healthcheck
        # fails with "exec: /bin/sh: no such file or directory" and the container shows as
        # unhealthy forever. Run python3 directly as the healthcheck argv, which the image
        # does have.
        healthcheck={
            "test": [
                "CMD",
                "python3",
                "-c",
                "import socket; socket.create_connection(('127.0.0.1', 2222), timeout=2).close()",
            ],
            "interval": "15s",
            "timeout": "5s",
            "retries": 30,
            "start_period": "90s",
        },
        volumes=("cowrie-data:/cowrie/cowrie-git/var",),
        verified=True,
        note="Cowrie SSH/Telnet honeypot. 2222 and 2223 by default; remap to 22/23 in your "
             "topology for a convincing exposure. Logs + TTY recordings persist to cowrie-data. "
             "Exercised end to end by the honeypot-demo-lab template (root/toor login via sshpass).",
    ),
    # Dionaea: low-interaction malware-catcher. Binds the usual malware-attracting ports
    # (SMB, FTP, HTTP, MSSQL etc.) and captures whatever gets uploaded into
    # /opt/dionaea/var/lib/dionaea/binaries.
    DockerRole(
        "dionaea",
        image="dinotools/dionaea:latest", platform="linux/amd64",
        ports=(21, 69, 80, 135, 443, 445, 1433, 3306, 5061, 27017),
        volumes=("dionaea-data:/opt/dionaea/var",),
        verified=True,
        note="Dionaea malware-catcher. Binds a long list of exposure-magnet ports. Captured "
             "binaries under /opt/dionaea/var/lib/dionaea/binaries. Exercised end to end by "
             "the honeypot-demo-lab template (smbclient probe + dionaea.log verify).",
    ),
    # docker-mailserver: Postfix + Dovecot in one container, for phishing walkthroughs.
    # Listens on 25/465/587 (SMTP) and 143/993 (IMAP). A test user is seeded at boot via
    # the entrypoint's setup script; see the image's docs for user management.
    DockerRole(
        "mailserver",
        image="mailserver/docker-mailserver:14.0.0",
        ports=(25, 143, 465, 587, 993),
        environment={
            "OVERRIDE_HOSTNAME": "mail.labforge.local",
            "PERMIT_DOCKER": "network",
            "SSL_TYPE": "",
            "ENABLE_SPAMASSASSIN": "0",
            "ENABLE_CLAMAV": "0",
            "ENABLE_FAIL2BAN": "0",
        },
        volumes=("mail-data:/var/mail", "mail-state:/var/mail-state"),
        # DMS refuses to start Dovecot (and so leaves 25/143/465/587/993 closed)
        # until at least one mailbox exists. Seed one before supervisord takes
        # over: hash the password with the image's own doveadm, write the
        # account file DMS reads at start, then exec the normal CMD. Keeps the
        # upstream ENTRYPOINT (dumb-init --) in place.
        command=(
            "sh", "-c",
            "mkdir -p /tmp/docker-mailserver && "
            "if [ ! -s /tmp/docker-mailserver/postfix-accounts.cf ]; then "
            "printf 'test@mail.labforge.local|%s\\n' "
            "\"$(doveadm pw -s SHA512-CRYPT -p labforge)\" "
            "> /tmp/docker-mailserver/postfix-accounts.cf; fi && "
            "exec supervisord -c /etc/supervisor/supervisord.conf",
        ),
        healthcheck=_hc(
            "nc -z localhost 25",
            interval=15, retries=20, start=30,
        ),
        note="Postfix + Dovecot mail server for phishing teaching. Boots with a seed "
             "mailbox test@mail.labforge.local (password: labforge) so Dovecot actually "
             "starts; add more via 'docker compose exec -it <host> setup email add "
             "user@mail.labforge.local lab'. Not integration-tested end to end.",
    ),
    # OWASP ModSecurity CRS on nginx. In front of a victim web role, catches the usual SQLi
    # and XSS patterns. The blocked log goes to stderr so docker compose logs picks it up.
    DockerRole(
        "modsec-waf",
        image="owasp/modsecurity-crs:nginx",
        # The CRS image's nginx listens on 8080 (HTTP) and 8443 (HTTPS), not
        # 80/443, so the old ports plus an `nc -z localhost 80` check could
        # never pass. nc is not installed either, only curl.
        ports=(8080, 8443),
        environment={
            "BACKEND": "http://{peer:dvwa}:80",
            "PARANOIA": "1",
            "ANOMALY_INBOUND": "5",
            "ANOMALY_OUTBOUND": "4",
            "SERVER_NAME": "waf.labforge.local",
        },
        healthcheck=_hc(
            # -o /dev/null + no -f: nginx returns 502 until the BACKEND peer is
            # up, and a 502 is still proof the WAF is listening. We only want
            # "did the request complete at all?".
            "curl -sS -o /dev/null http://localhost:8080",
            interval=10, retries=20, start=20,
        ),
        note="OWASP ModSecurity CRS on nginx, listening on 8080 (HTTP) and 8443 (HTTPS). "
             "Set BACKEND to a {peer:<role>} URL to front that service. Blocks hit the "
             "container stderr. Not integration-tested.",
    ),
    # Sliver C2 used to be here as a Docker role pointing at
    # ghcr.io/bishopfox/sliver-server:latest, but Bishop Fox never published that
    # image publicly (the manifest is denied). No other public, maintained Sliver
    # server image stands in for it, so the Docker version is gone. To run Sliver
    # in a lab today, install it from the GitHub release by hand on a Linux VM;
    # LabForge does not ship a curated `sliver` installer.
    # ------------------------------------------------------- Elastic stack
    DockerRole(
        "elastic",
        image=f"docker.elastic.co/elasticsearch/elasticsearch:{ELASTIC_VERSION}",
        ports=(9200,),
        environment={
            "discovery.type": "single-node",
            # Lab convenience: no TLS or login in front of the demo cluster.
            "xpack.security.enabled": "false",
            "xpack.ml.enabled": "false",
            "ES_JAVA_OPTS": "-Xms768m -Xmx768m",
            # A nearly full laptop disk must not flip the lab's indices read-only.
            "cluster.routing.allocation.disk.threshold_enabled": "false",
            "action.destructive_requires_name": "false",
        },
        healthcheck=_hc(
            "curl -fs 'http://localhost:9200/_cluster/health?wait_for_status=yellow&timeout=3s' "
            ">/dev/null",
            interval=5, retries=60, start=20,
        ),
        volumes=("elastic-data:/usr/share/elasticsearch/data",),
        verified=True,
    ),
    DockerRole(
        "kibana",
        image=f"docker.elastic.co/kibana/kibana:{ELASTIC_VERSION}",
        ports=(5601,),
        environment={
            "ELASTICSEARCH_HOSTS": "http://{peer:elastic}:9200",
            "TELEMETRY_OPTIN": "false",
            "TELEMETRY_ALLOWCHANGINGOPTINSTATUS": "false",
            "NEWSFEED_ENABLED": "false",
            "XPACK_SECURITY_SHOWINSECURECLUSTERWARNING": "false",
            "XPACK_ENCRYPTEDSAVEDOBJECTS_ENCRYPTIONKEY": "labforge-lab-only-encryption-key-0001",
            "XPACK_REPORTING_ENCRYPTIONKEY": "labforge-lab-only-reporting-key-00001",
            "XPACK_SECURITY_ENCRYPTIONKEY": "labforge-lab-only-security-key-000001",
        },
        healthcheck=_hc(
            "curl -fs http://localhost:5601/api/status | grep -q '\"level\":\"available\"'",
            interval=10, retries=60, start=40,
        ),
        depends_on=("elastic",),
        verified=True,
    ),
    # --------------------------------------------------------- custom roles
    DockerRole(
        "log-replay",
        build_dir="log-replay",
        environment={
            "ES_URL": "http://{peer:elastic}:9200",
            "KIBANA_URL": "http://{peer:kibana}:5601",
            "SCENARIO": "{version}",
            "DATA_DIR": "/data",
        },
        volumes=("scenario-data:/data",),
        healthcheck=_hc("test -f /tmp/labforge-ready", interval=5, retries=360, start=15),
        depends_on=("elastic", "kibana"),
        verified=True,
        note="Generates the scenario's synthetic logs and loads them into Elasticsearch/Kibana.",
    ),
    DockerRole(
        "analyst-workstation",
        build_dir="analyst-workstation",
        command=("sleep", "infinity"),
        environment={"ES_URL": "http://{peer:elastic}:9200", "KIBANA_URL": "http://{peer:kibana}:5601"},
        volumes=("scenario-data:/data:ro",),
        depends_on=("log-replay",),
        tty=True,
        verified=True,
        note="Terminal tooling (jq, ripgrep, python) with the raw logs mounted read-only at /data.",
    ),
    DockerRole(
        "malware-analysis",
        build_dir="malware-analysis",
        command=("sleep", "infinity"),
        cap_add=("SYS_PTRACE", "NET_RAW"),
        security_opt=("no-new-privileges:true",),
        isolate_network=True,
        dns_from="fakenet",
        tty=True,
        verified=True,
        note="Static and dynamic triage toolkit with benign, purpose-built samples in /samples.",
    ),
    DockerRole(
        "log4shell-target",
        build_dir="log4shell-target",
        ports=(8080,),
        verified=False,
        note=(
            "Builds a real CVE-2021-44228 target (Log4j 2.14.1 on a pre-8u191 JDK so remote JNDI "
            "class loading still works). First build compiles from source and takes a minute."
        ),
    ),
    DockerRole(
        "ssh-victim",
        build_dir="ssh-victim",
        environment={"WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}"},
        # Published (on 127.0.0.1) so the instructor's own Kali can reach the SSH port.
        ports=(22,),
        depends_on=("wazuh-manager",),
        verified=True,
        note="SSH brute-force target for the account-compromise-chain lab. The login account is a "
             "local admin (sudo group) with a weak password on purpose, so a brute force leads to "
             "a full compromise and the privilege-escalation step works. No volume is attached "
             "on purpose: 'resetting' this lab for a re-run is `docker compose up -d "
             "--force-recreate ssh-victim`, which starts from this same image, not a saved disk. "
             "Exercised end to end by the beast and splunk walkthrough templates.",
    ),
    DockerRole(
        # Ubuntu victim seeded with the detectable side effects of the Phantom Dropper /
        # libaudit.so kill chain, keyed off LABFORGE_STAGE. Teaching artefacts only; no real
        # malware ships in the image. Reads WAZUH_MANAGER_IP and enrols an agent when a Wazuh
        # manager is on the lab network, so FIM on /etc/ld.so.preload reaches the dashboard.
        "phantom-victim",
        build_dir="phantom-victim",
        environment={"WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}", "C2_HOST": "{peer:benign-c2}"},
        ports=(22,),
        depends_on=("wazuh-manager",),
        verified=True,
        note="Seeded Ubuntu for the linux-kill-chain-phantom workshop. Attack artefacts are "
             "staged by LABFORGE_STAGE on the topology node (1=persistence, 2=+credential hook "
             "source, 3=+masqueraded beacon). Exercised end to end by the "
             "linux-kill-chain-phantom template.",
    ),
    DockerRole(
        # Benign C2 stand-in: a tiny Python HTTP server on 80. Answers every path with the
        # same friendly body and writes every request to /var/log/c2.log as a real file
        # (not a /dev/stdout symlink like the nginx image), so walkthrough verify can grep
        # the log without hanging on a pipe.
        "benign-c2",
        build_dir="benign-c2",
        ports=(80,),
        publish_to_host=False,
        verified=True,
        healthcheck=_hc(
            "python3 -c 'import urllib.request; urllib.request.urlopen(\"http://127.0.0.1/healthz\", timeout=2).read()'",
            interval=5, retries=20, start=5,
        ),
        note="Teaching C2 stand-in for walkthroughs. Benign; logs every request to "
             "/var/log/c2.log in the container. The victim beacons to this service name.",
    ),
    DockerRole(
        "open-redis",
        build_dir="open-redis",
        environment={"SHOP_PART": "carts", "WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}"},
        ports=(6379,),
        publish_to_host=False,
        depends_on=("wazuh-manager",),
        healthcheck=_hc("redis-cli ping | grep -q PONG", start=70),
        note="Server with SSH, cron and a Redis without a password that runs as root. It holds the carts of "
             "a web shop, which keep changing. Not published on this computer, because anyone who reaches it controls the container.",
    ),
    DockerRole(
        "open-redis-sessions",
        build_dir="open-redis",
        environment={"SHOP_PART": "sessions", "WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}"},
        ports=(6379,),
        publish_to_host=False,
        depends_on=("wazuh-manager",),
        healthcheck=_hc("redis-cli ping | grep -q PONG", start=70),
        note="Server with SSH, cron and a Redis without a password that runs as root. It holds the "
             "logged-in customers of a web shop. Not published on this computer, because anyone who reaches it controls the container.",
    ),
    DockerRole(
        "wordpress-site",
        build_dir="wordpress-site",
        environment={
            "WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}",
            "WORDPRESS_DB_HOST": "{peer:mysql}",
            "WORDPRESS_DB_USER": "root",
            "WORDPRESS_DB_PASSWORD": "{password}",
            "WORDPRESS_DB_NAME": "wordpress",
        },
        ports=(80,),
        depends_on=("mysql", "wazuh-manager"),
        healthcheck=_hc("test -f /var/lib/labforge-ready && curl -fsS -o /dev/null http://127.0.0.1/wp-login.php",
                        start=60, retries=60),
        smoke_skip="needs its database, which this test does not start",
        note="WordPress with a few posts. Its login is the node's, and the mysql node needs the same password. "
             "A clean copy of the site is in /var/backups.",
    ),
    # A small software team: a Git server, and three machines from one image.
    DockerRole(
        "git-server",
        build_dir="git-server",
        environment={"GIT_USERS": "{login:npm-developer}"},
        cap_add=("NET_ADMIN",),
        ports=(3000,),
        healthcheck=_hc("test -f /data/labforge-users && curl -fsS -o /dev/null http://127.0.0.1:3000/api/healthz", start=30),
        note="Gitea on 3000. The node's login is the administrator.",
    ),
    DockerRole(
        "npm-registry",
        build_dir="npm-workshop",
        environment={"WORKSHOP_PART": "registry", "REGISTRY_HOST": "{hostname}", "WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}"},
        cap_add=("NET_ADMIN",),
        ports=(4873,),
        depends_on=("wazuh-manager",),
        healthcheck=_hc("curl -fsS -o /dev/null http://127.0.0.1:4873/-/ping", start=70),
        note="Verdaccio, a private npm registry, on 4873. It knows only the packages of this lab.",
    ),
    DockerRole(
        "npm-build-runner",
        build_dir="npm-workshop",
        environment={"WORKSHOP_PART": "runner", "REGISTRY_HOST": "{peer:npm-registry}", "GIT_HOST": "{peer:git-server}",
                     "WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}"},
        cap_add=("NET_ADMIN",),
        depends_on=("npm-registry", "git-server", "wazuh-manager"),
        healthcheck=_hc("pgrep -f build-runner.sh", start=70),
        smoke_skip="needs the Git server and the registry, which this test does not start",
        note="Builds every new commit on the Git server: npm install, then npm test.",
    ),
    DockerRole(
        "npm-developer",
        build_dir="npm-workshop",
        environment={"WORKSHOP_PART": "developer", "REGISTRY_HOST": "{peer:npm-registry}", "GIT_HOST": "{peer:git-server}",
                     "WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}"},
        cap_add=("NET_ADMIN",),
        ports=(22,),
        publish_to_host=False,
        depends_on=("npm-registry", "git-server", "wazuh-manager"),
        healthcheck=_hc("test -f /run/labforge-ready", start=90, retries=60),
        smoke_skip="needs the Git server and the registry, which this test does not start",
        note="A developer's computer with three small projects, and made-up secrets to steal.",
    ),
    # The AI chatbot lab: a local model, a vector database and a shop chatbot on top of both.
    DockerRole(
        "local-llm",
        build_dir="local-llm",
        ports=(11434,),
        publish_to_host=False,
        healthcheck=_hc("ollama list | grep -q '^llama3.2:1b'", start=5),
        note="Ollama with llama3.2:1b and all-minilm inside the image (about 1.4 GB of models, "
             "downloaded once). Runs on the processor, no graphics card or API key needed.",
    ),
    DockerRole(
        "qdrant",
        image="qdrant/qdrant:v1.15.5",
        ports=(6333,),
        healthcheck=_hc("bash -c 'exec 3<>/dev/tcp/127.0.0.1/6333'", start=3),
        note="Qdrant vector database. Dashboard at http://<host>:6333/dashboard.",
    ),
    DockerRole(
        "rag-chatbot",
        build_dir="rag-chatbot",
        environment={
            "LLM_URL": "http://{peer:local-llm}:11434",
            "VECTOR_URL": "http://{peer:qdrant}:6333",
            "WAZUH_MANAGER_IP": "{peer_ip:wazuh-manager}",
        },
        ports=(8080,),
        healthcheck=_hc("curl -fsS http://127.0.0.1:8080/healthz", start=20, retries=60),
        depends_on=("local-llm", "qdrant", "wazuh-manager"),
        note="Shop support chatbot at http://<host>:8080, weak to prompt injection on purpose. "
             "Every chat is logged and sent to Wazuh.",
    ),
    DockerRole(
        "fakenet",
        build_dir="fakenet",
        isolate_network=True,
        healthcheck=_hc("test -f /tmp/fakenet-ready", interval=3, retries=20, start=2),
        verified=True,
        note="Fake internet: answers every DNS query with its own address and logs HTTP requests.",
    ),
)

DOCKER_ROLES: dict[str, DockerRole] = {r.role_id: r for r in _ROLES}

# Role names used by a bundled template that are a more specific name for a role above, same
# reasoning as the Vagrant-side aliases in provisioners/role_installers.py: 'opnsense' and
# 'pfsense-emulator' (telecom-ad-rts's firewall) get the same nftables+dnsmasq stand-in as
# 'pfsense' rather than silently having no Docker role at all.
DOCKER_ROLES["opnsense"] = DOCKER_ROLES["pfsense"]
DOCKER_ROLES["pfsense-emulator"] = DOCKER_ROLES["pfsense"]

# Bare OS container used when a node has no role with an image. These images
# exit immediately without a long-running command, so the generator adds one.
OS_FALLBACK_IMAGE: dict[str, str] = {
    "ubuntu_2204": "ubuntu:22.04",
    "ubuntu_2404": "ubuntu:24.04",
    "debian_12": "debian:bookworm-slim",
    "alpine_latest": "alpine:3.20",
    "kali_rolling": "kalilinux/kali-rolling:latest",
}

# For OS values where the bare image ships no useful tooling (Kali rolling is minimal,
# the attacker packages are not in the base image), ship a Dockerfile under
# labforge_core/docker_roles/<build_dir>/ that extends the bare image. The compose generator
# uses `build:` here instead of `image:`, so the extra layer is built with the lab.
OS_FALLBACK_BUILD: dict[str, str] = {
    # Kali rolling + impacket, netexec, bloodhound.py, nmap, responder, dnsrecon.
    "kali_rolling": "kali-attacker",
}


def parse_role(role: str) -> tuple[str, str | None]:
    """Split ``name@version`` into its parts."""
    name, _, version = role.partition("@")
    return name.strip(), (version.strip() or None)


def lookup(role: str) -> tuple[DockerRole | None, str | None]:
    name, version = parse_role(role)
    return DOCKER_ROLES.get(name), version


_PLACEHOLDER = re.compile(r"\{(username|password|hostname|ip|version|(?:peer|peer_ip|peers|login):[a-z0-9-]+)\}")


def render_template(value: str, values: Mapping[str, str]) -> str:
    """Substitute ``{...}`` placeholders; anything unknown is left alone."""

    def repl(match: re.Match[str]) -> str:
        key = match.group(1)
        return values.get(key, match.group(0))

    return _PLACEHOLDER.sub(repl, value)


def image_platform(image: str) -> str | None:
    """The processor type an image needs, if it exists for one only."""
    return next((r.platform for r in DOCKER_ROLES.values() if r.image == image and r.platform), None)
