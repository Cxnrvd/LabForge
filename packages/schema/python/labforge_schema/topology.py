"""Canonical LabForge topology schema in Pydantic v2.

This module mirrors `packages/schema/src/index.ts`. Any change here must be
reflected in the TypeScript module and vice versa.
"""

from __future__ import annotations

import re
import uuid
from enum import Enum
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, ValidationInfo, field_validator, model_validator


class NodeType(str, Enum):
    WORKSTATION = "workstation"
    SERVER = "server"
    DOMAIN_CONTROLLER = "domain_controller"
    ROUTER = "router"
    FIREWALL = "firewall"
    ATTACKER = "attacker"
    TARGET = "target"
    DATABASE = "database"
    ICS_PLC = "ics_plc"
    ICS_HMI = "ics_hmi"
    CAMERA = "camera"
    INTERNET = "internet"


class OsType(str, Enum):
    WINDOWS_10 = "windows_10"
    WINDOWS_11 = "windows_11"
    WINDOWS_SERVER_2019 = "windows_server_2019"
    WINDOWS_SERVER_2022 = "windows_server_2022"
    UBUNTU_2204 = "ubuntu_2204"
    UBUNTU_2404 = "ubuntu_2404"
    DEBIAN_12 = "debian_12"
    CENTOS_STREAM_9 = "centos_stream_9"
    RHEL_9 = "rhel_9"
    FEDORA_40 = "fedora_40"
    OPENSUSE_TUMBLEWEED = "opensuse_tumbleweed"
    ARCH_ROLLING = "arch_rolling"
    ALPINE_LATEST = "alpine_latest"
    FREEBSD_14 = "freebsd_14"
    MACOS_SONOMA = "macos_sonoma"
    MACOS_SEQUOIA = "macos_sequoia"
    KALI_ROLLING = "kali_rolling"
    PARROT_SECURITY = "parrot_security"
    BLACKARCH_ROLLING = "blackarch_rolling"
    TAILS_6 = "tails_6"
    WHONIX_17 = "whonix_17"
    OPENWRT_23 = "openwrt_23"
    VYOS_1_4 = "vyos_1_4"
    ROUTEROS_7 = "routeros_7"
    CISCO_IOS_XE = "cisco_ios_xe"
    JUNIPER_JUNOS_22 = "juniper_junos_22"
    PFSENSE_2_7 = "pfsense_2_7"
    OPNSENSE_24 = "opnsense_24"
    FORTIOS_7 = "fortios_7"
    PANOS_11 = "panos_11"
    SOPHOS_XG_19 = "sophos_xg_19"
    VXWORKS_7 = "vxworks_7"
    SIEMENS_SIMATIC = "siemens_simatic"
    SCHNEIDER_MODICON = "schneider_modicon"
    RASPBIAN_12 = "raspbian_12"
    QNX_NEUTRINO = "qnx_neutrino"
    IP_CAMERA_FIRMWARE = "ip_camera_firmware"


class Protocol(str, Enum):
    TCP = "tcp"
    UDP = "udp"
    ICMP = "icmp"
    HTTP = "http"
    HTTPS = "https"
    SSH = "ssh"
    RDP = "rdp"
    SMB = "smb"
    LDAP = "ldap"
    KERBEROS = "kerberos"
    MODBUS = "modbus"
    DNP3 = "dnp3"
    OPCUA = "opcua"
    RTSP = "rtsp"
    MQTT = "mqtt"
    MYSQL = "mysql"
    SYSLOG = "syslog"
    DNS = "dns"
    CUSTOM = "custom"


class Provider(str, Enum):
    VIRTUALBOX = "virtualbox"
    VMWARE = "vmware"
    LIBVIRT = "libvirt"
    # Container runtime: the lab is rendered to a docker-compose project and
    # started with ``docker compose up`` instead of ``vagrant up``.
    DOCKER = "docker"


class AttackTactic(str, Enum):
    """MITRE ATT&CK tactic identifiers (the 14 enterprise tactics).

    Used to colour and filter the canvas by attack phase. Optional —
    legacy topologies without tags are still valid.
    """

    RECONNAISSANCE = "reconnaissance"
    RESOURCE_DEVELOPMENT = "resource_development"
    INITIAL_ACCESS = "initial_access"
    EXECUTION = "execution"
    PERSISTENCE = "persistence"
    PRIVILEGE_ESCALATION = "privilege_escalation"
    DEFENSE_EVASION = "defense_evasion"
    CREDENTIAL_ACCESS = "credential_access"
    DISCOVERY = "discovery"
    LATERAL_MOVEMENT = "lateral_movement"
    COLLECTION = "collection"
    COMMAND_AND_CONTROL = "command_and_control"
    EXFILTRATION = "exfiltration"
    IMPACT = "impact"


class Severity(str, Enum):
    CRITICAL = "CRITICAL"
    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    NONE = "NONE"


class ZoneKind(str, Enum):
    EXTERNAL = "external"
    CORPORATE = "corporate"
    SECURITY = "security"
    SUBNET = "subnet"


class ZoneShape(str, Enum):
    RECTANGLE = "rectangle"
    ELLIPSE = "ellipse"
    TRIANGLE = "triangle"
    CLOUD = "cloud"


_IPV4_RE = re.compile(
    r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d?\d)$"
)
_CVE_RE = re.compile(r"^CVE-\d{4}-\d{4,7}$", re.IGNORECASE)
_CIDR_RE = re.compile(
    r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d?\d)"
    r"/(?:3[0-2]|[12]?\d)$"
)
_HOSTNAME_RE = re.compile(r"^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")
_TECHNIQUE_RE = re.compile(r"^T\d{4}(\.\d{3})?$")
# Defence-in-depth alongside the bash_q / ps_q escaping in the generator:
# reject the shell metacharacters that would otherwise let a password
# break out of a bash double-quoted string, a PowerShell SecureString
# argument, or a SQL string literal nested inside one of those.
_PASSWORD_RE = re.compile(r"^[^\"'`$;\\\r\n]+$")
# topology.name lands in Vagrantfile string literals, generated
# filenames, slugs, and lab labels. Restrict to printable ASCII minus
# quoting and Ruby-interpolation metas so the value is safe across
# every downstream consumer.
_TOPOLOGY_NAME_RE = re.compile(r"^[A-Za-z0-9 \-_.,!?():]+$")
# Defence-in-depth alongside the bash_q / ps_q escaping in the generator, same reasoning as
# _PASSWORD_RE: a role string reaches a provisioner script's shell/PowerShell text (both the
# bare role name and the free-text "@version" suffix, e.g. "siemens-simatic@TIA Portal V19") and
# must not be able to break out of the double-quoted lines it's spliced into. Version suffixes in
# the bundled templates use spaces (vendor/product names), so those stay allowed; shell and
# PowerShell metacharacters do not.
_ROLE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*(@[A-Za-z0-9][A-Za-z0-9._ -]*)?$")
# custom-iso@<path to an ISO on this computer>: a path has slashes, colons and spaces, but no shell or markup characters.
_CUSTOM_ISO_ROLE_RE = re.compile(r"^custom-iso@[^\x00-\x1f\"'`$;&|<>*?]+$")


class NodeInterface(BaseModel):
    """An extra network leg: this machine also sits in a separate-network zone at this address."""
    model_config = ConfigDict(extra="forbid")
    zone_id: str = Field(min_length=1)
    ip: str = Field(pattern=r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d?\d)$")

    @field_validator("ip")
    @classmethod
    def _validate_ip(cls, v: str) -> str:
        if not _IPV4_RE.match(v):
            raise ValueError(f"Invalid IPv4 address: {v}")
        return v


class Credentials(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128, pattern=r"""^[^"'`$;\\\r\n]+$""")

    @field_validator("password")
    @classmethod
    def _validate_password(cls, v: str) -> str:
        if not _PASSWORD_RE.match(v):
            raise ValueError(
                "Password must not contain shell metacharacters: \" ' ` $ ; \\ or newlines"
            )
        return v


class Position(BaseModel):
    model_config = ConfigDict(extra="forbid")
    x: float
    y: float


class Size(BaseModel):
    model_config = ConfigDict(extra="forbid")
    width: float = Field(ge=40)
    height: float = Field(ge=40)


_PACK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")


class PackRef(BaseModel):
    """A Vulnerability Pack attached to a node (see apps/api/labforge_core/packs).

    ``params`` are checked against the pack's own parameter spec when the lab is
    generated; the schema only bounds their shape.
    """

    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]{0,63}$")
    params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("id")
    @classmethod
    def _validate_id(cls, v: str) -> str:
        if not _PACK_ID_RE.match(v):
            raise ValueError(f"Invalid pack id {v!r}: lowercase letters, digits, '.', '_', '-'")
        return v


class NodeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    os: OsType
    ip: str = Field(pattern=r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d?\d)$")
    hostname: str = Field(min_length=1, max_length=63, pattern=r"^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$")
    cves: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)
    # Vulnerability Packs: pinned, parameterised software states (a product at a
    # version, a misconfiguration, a CVE). ``cves`` stays as shorthand and is
    # resolved to packs by the generator.
    packs: list[PackRef] = Field(default_factory=list, max_length=32)
    memory_mb: int = Field(default=2048, ge=256, le=65536)
    cpus: int = Field(default=2, ge=1, le=32)
    credentials: Credentials
    vlan: Optional[int] = Field(default=None, ge=1, le=4094)
    gateway: Optional[str] = None
    # Extra legs, one per separate-network zone this machine routes for (a router has several).
    interfaces: list[NodeInterface] = Field(default_factory=list, max_length=16)
    # The address was chosen by LabForge (from the zone or the lab network) and is kept up to date for you.
    ip_auto: bool = False
    # Start order: machines this one waits for, and what it waits for (up, healthy, or a fixed delay).
    start_after: list[str] = Field(default_factory=list, max_length=16)
    start_wait: Literal["up", "healthy", "delay"] = "up"
    start_delay_seconds: int = Field(default=30, ge=0, le=600)
    # Optional Docker image hint used by the docker-compose generator.
    # When set, the compose target runs the node as a container instead
    # of a VM (where the OS/role mix allows it).
    compose_image: Optional[str] = Field(default=None, max_length=256)
    # Optional host USB device to pass through to this VM (VirtualBox only).
    # Four hex digits each, as reported by the host adapter-listing endpoint
    # or `lsusb`/Device Manager. Both must be set together to take effect —
    # see docker_roles.py / generator.py for the "what this does and doesn't
    # do" note; this field only identifies the device, it carries no
    # attack tooling or network configuration of its own.
    usb_vendor_id: Optional[str] = Field(default=None, pattern=r"^[0-9a-fA-F]{4}$")
    usb_product_id: Optional[str] = Field(default=None, pattern=r"^[0-9a-fA-F]{4}$")
    # Boot this VM with a visible VirtualBox window instead of headless.
    # Only meaningful alongside a desktop environment (e.g. the
    # "desktop-xfce" role) — on its own it just shows an empty console.
    gui: bool = Field(default=False)
    # Scenario Story hooks: pin this node to a stage in the lab's narrative. A
    # staged role reads LABFORGE_STAGE at boot (and on every /var/ossec/labforge-stage
    # file write) to decide which artifacts to plant, which processes to spawn and
    # which detections to make visible. ``attack_role`` is a semantic hint only; the
    # ATT&CK overlay uses it to colour the node (victim, attacker, c2, observer).
    attack_stage: Optional[int] = Field(default=None, ge=0, le=32)
    attack_role: Optional[Literal["victim", "attacker", "c2", "observer"]] = None

    @field_validator("ip")
    @classmethod
    def _validate_ip(cls, v: str) -> str:
        if not _IPV4_RE.match(v):
            raise ValueError(f"Invalid IPv4 address: {v}")
        return v

    @field_validator("gateway")
    @classmethod
    def _validate_gateway(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _IPV4_RE.match(v):
            raise ValueError(f"Invalid IPv4 gateway: {v}")
        return v

    @field_validator("hostname")
    @classmethod
    def _validate_hostname(cls, v: str) -> str:
        if not _HOSTNAME_RE.match(v):
            raise ValueError(f"Invalid hostname: {v}")
        return v

    @field_validator("cves")
    @classmethod
    def _validate_cves(cls, v: list[str]) -> list[str]:
        normalized: list[str] = []
        for cve in v:
            if not _CVE_RE.match(cve):
                raise ValueError(f"Invalid CVE id (expected CVE-YYYY-NNNN): {cve}")
            normalized.append(cve.upper())
        return normalized

    @field_validator("roles")
    @classmethod
    def _validate_roles(cls, v: list[str]) -> list[str]:
        for role in v:
            if not (_ROLE_RE.match(role) or _CUSTOM_ISO_ROLE_RE.match(role)):
                raise ValueError(
                    f"Invalid role {role!r}: use letters, digits, '.', '_', '-', and an "
                    "optional '@version' (spaces allowed in the version only)"
                )
        return v


class AttackTag(BaseModel):
    """A single MITRE ATT&CK annotation on a node or edge.

    ``tactic`` is required; ``technique`` is optional and must match the
    ``T1234`` / ``T1234.001`` pattern when present. ``note`` is a free-form
    human comment used in tooltips and the lab report.
    """

    model_config = ConfigDict(extra="forbid")
    tactic: AttackTactic
    technique: Optional[str] = Field(default=None, max_length=16)
    note: Optional[str] = Field(default=None, max_length=256)

    @field_validator("technique")
    @classmethod
    def _validate_technique(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return v
        if not _TECHNIQUE_RE.match(v):
            raise ValueError(
                f"Technique must look like T1234 or T1234.001 (got {v!r})"
            )
        return v


class TopologyNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    type: NodeType
    label: str = Field(min_length=1, max_length=64)
    position: Position
    config: NodeConfig
    attack_tags: list[AttackTag] = Field(default_factory=list)
    # A machine the person brings along. It has a place on the network, but LabForge does not
    # build it. Set at launch, together with type ``internet``.
    own_machine: bool = False


class TopologyEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    target: str = Field(min_length=1)
    protocol: Protocol = Protocol.TCP
    # Further protocols that use this same connection (``protocol`` stays the main one and owns ``port``).
    extra_protocols: list[Protocol] = Field(default_factory=list, max_length=16)
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    label: Optional[str] = Field(default=None, max_length=64)
    attack_tags: list[AttackTag] = Field(default_factory=list)
    # Canvas annotations, optional so older files load unchanged. ``rule`` documents intent,
    # and becomes a real firewall rule on VMs when the lab sets ``enforce_edges``.
    source_port: Optional[int] = Field(default=None, ge=1, le=65535)
    rule: Optional[Literal["allow", "deny"]] = None
    bidirectional: bool = False
    dashed: bool = False


    @field_validator("extra_protocols")
    @classmethod
    def _extra_protocols_unique(cls, v: list[Protocol], info: ValidationInfo) -> list[Protocol]:
        main = info.data.get("protocol")
        seen: list[Protocol] = []
        for p in v:
            if p != main and p not in seen:
                seen.append(p)
        return seen


class Zone(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    label: str = Field(default="", max_length=64)
    shape: ZoneShape
    position: Position
    size: Size
    color: str = Field(default="#fbbf24", min_length=1)
    opacity: float = Field(default=0.15, ge=0.0, le=1.0)
    # Optional. ``kind`` picks the tint, ``cidr`` is the subnet this zone owns.
    kind: Optional[ZoneKind] = None
    cidr: Optional[str] = Field(default=None, pattern=r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\/(3[0-2]|[12]?\d)$")
    # A real subnet: machines inside get addresses from ``cidr`` and reach other real zones via a router.
    separate_network: bool = False
    gateway: Optional[str] = None
    # The router machine for this zone (it needs an interface here). None: no router yet.
    router_id: Optional[str] = Field(default=None, min_length=1)

    @field_validator("gateway")
    @classmethod
    def _validate_gateway(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and not _IPV4_RE.match(v):
            raise ValueError(f"Invalid IPv4 gateway: {v}")
        return v


_DOMAIN_RE = re.compile(r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")


class DnsZoneKind(str, Enum):
    INTERNAL = "internal"
    LOOKALIKE = "lookalike"
    FAKE_INTERNET = "fake-internet"


class DnsRecordType(str, Enum):
    A = "A"
    CNAME = "CNAME"
    MX = "MX"
    TXT = "TXT"


class DnsZone(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    domain: str = Field(max_length=253, pattern=r"^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$")
    kind: DnsZoneKind = DnsZoneKind.INTERNAL
    # Hostname of the machine that answers for this zone. None: the lab DNS machine.
    server: Optional[str] = Field(default=None, min_length=1, max_length=63)


class DnsRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    zone_id: str = Field(min_length=1)
    # Name inside the zone: "@" for the zone itself, otherwise labels such as "www" or "mail".
    name: str = Field(min_length=1, max_length=63, pattern=r"^(@|[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)$")
    type: DnsRecordType = DnsRecordType.A
    value: str = Field(min_length=1, max_length=255)
    # When set, ``value`` was filled from this machine's address.
    node_id: Optional[str] = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _check_value(self) -> "DnsRecord":
        if self.type == DnsRecordType.A and not _IPV4_RE.match(self.value):
            raise ValueError(f"An A record needs an IPv4 address, not {self.value!r}")
        if self.type in (DnsRecordType.CNAME, DnsRecordType.MX) and not _DOMAIN_RE.match(self.value.rstrip(".")):
            raise ValueError(f"A {self.type.value} record needs a domain name, not {self.value!r}")
        if any(ch in self.value for ch in '"\\\n\r\x00'):
            raise ValueError("The value has characters that are not allowed")
        return self


class DnsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    zones: list[DnsZone] = Field(default_factory=list, max_length=50)
    records: list[DnsRecord] = Field(default_factory=list, max_length=500)
    # Every machine asks the lab DNS machine first.
    point_all_at_lab_dns: bool = True

    @model_validator(mode="after")
    def _check_links(self) -> "DnsConfig":
        zone_ids = {z.id for z in self.zones}
        if len(zone_ids) != len(self.zones):
            raise ValueError("Zone ids must be unique")
        domains = [z.domain for z in self.zones]
        if len(set(domains)) != len(domains):
            raise ValueError("Each domain can appear only once")
        seen: set[tuple[str, str, str]] = set()
        for r in self.records:
            if r.zone_id not in zone_ids:
                raise ValueError(f"Record {r.id} points at a zone that does not exist")
            key = (r.zone_id, r.name, r.type.value if r.type == DnsRecordType.CNAME else f"{r.type.value}:{r.value}")
            if key in seen:
                raise ValueError(f"Record {r.name} {r.type.value} is listed twice")
            seen.add(key)
        return self


class WalkthroughStep(BaseModel):
    """One concrete action in a stage: an instruction, usually with a copyable command
    and a verify check the lab can run to confirm the step landed."""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(default="", max_length=2048)  # markdown, shown as the step's prose
    # Optional shell command the operator runs. The lab can also run it on their behalf via
    # POST /walkthrough/run, but the default is copy + paste so the student sees what ran.
    command: str = Field(default="", max_length=2048)
    # Which node (hostname) the command runs on. Empty means the operator's own machine.
    on_node: str = Field(default="", max_length=96)
    # verify: a check the lab can run. Shape: {"kind": "exec"|"http"|"file"|"log_count",
    # ...kind-specific fields}. Empty means the step is informational only.
    verify: dict[str, Any] = Field(default_factory=dict)
    # Hint shown only when the student asks for it (collapsible in the UI).
    hint: str = Field(default="", max_length=1024)


class WalkthroughArtefact(BaseModel):
    """A file a stage produces on a lab node. The walkthrough can list them so the student
    knows what to look for; the lab API can also fetch them for a side-panel preview."""

    model_config = ConfigDict(extra="forbid")
    path: str = Field(min_length=1, max_length=512)
    on_node: str = Field(default="", max_length=96)
    description: str = Field(default="", max_length=512)


class ScenarioStage(BaseModel):
    """One act of a Scenario Story. Pinned nodes advance when ``index`` goes live.

    The build runner writes ``/var/ossec/labforge-stage`` into each staged container at
    boot; a role's entrypoint reads that file to decide which artifacts to plant. The
    lab API advances the stage via POST /api/v1/labs/{id}/story/advance, which bumps the
    index on every attack_stage node. Techniques are ATT&CK ids; the UI renders them as
    chips on the stage card.
    """

    model_config = ConfigDict(extra="forbid")
    index: int = Field(ge=0, le=32)
    title: str = Field(min_length=1, max_length=96)
    narrative: str = Field(default="", max_length=1024)
    techniques: list[str] = Field(default_factory=list, max_length=16)
    detect_hint: str = Field(default="", max_length=512)
    expect: list[str] = Field(default_factory=list, max_length=16)  # artefacts/files the student should find
    # Walkthrough mode: the ordered steps the student follows for this stage. Empty keeps
    # the stage as a narrative-only Scenario Story (backwards compatible).
    steps: list[WalkthroughStep] = Field(default_factory=list, max_length=32)
    artefacts: list[WalkthroughArtefact] = Field(default_factory=list, max_length=16)

    @field_validator("techniques")
    @classmethod
    def _validate_techniques(cls, v: list[str]) -> list[str]:
        out: list[str] = []
        for t in v:
            if not _TECHNIQUE_RE.match(t):
                raise ValueError(f"Technique must look like T1234 or T1234.001 (got {t!r})")
            out.append(t)
        return out


class ScenarioStory(BaseModel):
    """The staged narrative attached to a LabConfig. One per topology."""

    model_config = ConfigDict(extra="forbid")
    slug: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9-]*$")
    headline: str = Field(min_length=1, max_length=120)
    stages: list[ScenarioStage] = Field(min_length=1, max_length=16)
    # Walkthrough metadata: a story becomes a walkthrough when any stage has steps.
    # These fields describe the source material the walkthrough was built from and the
    # operator-side prerequisites. All optional.
    source_url: str = Field(default="", max_length=512)
    source_title: str = Field(default="", max_length=256)
    authors: list[str] = Field(default_factory=list, max_length=16)
    prerequisites: list[str] = Field(default_factory=list, max_length=16)

    @field_validator("stages")
    @classmethod
    def _unique_indices(cls, v: list["ScenarioStage"]) -> list["ScenarioStage"]:
        seen: set[int] = set()
        for s in v:
            if s.index in seen:
                raise ValueError(f"Duplicate stage index {s.index}")
            seen.add(s.index)
        return v


class LabConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9 \-_.,!?():]+$")
    description: str = Field(default="", max_length=2048)
    network_cidr: str = Field(pattern=r"^(?:(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\/(3[0-2]|[12]?\d)$")
    provider: Provider = Provider.VIRTUALBOX
    # Upper bound is a safety net for the generator (memory, build time);
    # 500 nodes is well past anything a single host can actually `vagrant up`.
    nodes: list[TopologyNode] = Field(min_length=1, max_length=500)
    edges: list[TopologyEdge] = Field(default_factory=list)
    zones: list[Zone] = Field(default_factory=list)
    # Lab domains, records and the DNS options (see DnsConfig).
    dns: DnsConfig = Field(default_factory=DnsConfig)
    # Turn edges into real firewall rules on each VM: lab traffic a machine receives is allowed
    # only from peers with an edge to it (and denied for ``rule: deny`` edges). Off by default,
    # so existing labs keep their flat network.
    enforce_edges: bool = False
    # Which SIEM the lab wires the victim nodes to. None keeps the historical behaviour
    # (ssh-victim and phantom-victim enrol with Wazuh at boot, which is what every existing
    # template expects). When set to "splunk" / "elastic" / "none", the victim entrypoint
    # skips Wazuh enrolment and the operator is expected to add a shipper sidecar
    # (splunk-forwarder, elastic-agent, etc.) to the topology. "wazuh" is the explicit
    # equivalent of leaving it unset; it exists so a Launch dialog can hand it in.
    siem: Optional[Literal["wazuh", "splunk", "elastic", "none"]] = None
    version: str = "1.0"
    # Optional catalog metadata used by the Templates gallery. Old files without
    # these fields still load unchanged.
    category: Optional[str] = Field(default=None, max_length=64)
    difficulty: Optional[Literal["beginner", "intermediate", "advanced"]] = None
    # When true, the template is shipped as experimental: it may not build or
    # survive "Prove it" without manual steps. The reason is user-visible.
    experimental: bool = False
    experimental_reason: Optional[str] = Field(default=None, max_length=512)
    # Scenario Story: the staged narrative over the top of the topology. Pins
    # attack_stage'd nodes to a timeline of reveals (plant the preload file, inject the
    # library, beacon to C2), each stage carrying the ATT&CK techniques it realises and
    # the hints the UI shows the student. Empty on topologies without a story.
    story: Optional["ScenarioStory"] = None

    @field_validator("network_cidr")
    @classmethod
    def _validate_cidr(cls, v: str) -> str:
        if not _CIDR_RE.match(v):
            raise ValueError(f"Invalid CIDR: {v}")
        return v

    @field_validator("name")
    @classmethod
    def _validate_name(cls, v: str) -> str:
        if not _TOPOLOGY_NAME_RE.match(v):
            raise ValueError(
                "Name must be ASCII-safe (letters, digits, spaces, and -_.,!?():)"
            )
        return v


TopologySchema = LabConfig


class ValidationFix(BaseModel):
    """A change the page can make for you: add a link, or add a role to a machine."""

    model_config = ConfigDict(extra="forbid")
    kind: str = Field(pattern="^(add_edge|add_role)$")
    label: str = Field(min_length=1)
    source: Optional[str] = Field(default=None, min_length=1)
    target: Optional[str] = Field(default=None, min_length=1)
    port: Optional[int] = Field(default=None, ge=1, le=65535)
    role: Optional[str] = Field(default=None, min_length=1)


class ValidationIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    node_id: Optional[str] = None
    edge_id: Optional[str] = None
    field: Optional[str] = None
    message: str
    severity: str = "error"
    fix: Optional[ValidationFix] = None


class ValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    valid: bool
    issues: list[ValidationIssue] = Field(default_factory=list)


class CVEEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    description: str
    severity: Severity
    cvss_score: Optional[float] = None
    published: Optional[str] = None
    affected_products: list[str] = Field(default_factory=list)
    references: list[str] = Field(default_factory=list)


DEFAULT_OS_PER_NODE_TYPE: dict[NodeType, OsType] = {
    NodeType.WORKSTATION: OsType.WINDOWS_10,
    NodeType.SERVER: OsType.UBUNTU_2204,
    NodeType.DOMAIN_CONTROLLER: OsType.WINDOWS_SERVER_2019,
    NodeType.ROUTER: OsType.OPENWRT_23,
    NodeType.FIREWALL: OsType.PFSENSE_2_7,
    NodeType.ATTACKER: OsType.KALI_ROLLING,
    NodeType.TARGET: OsType.UBUNTU_2204,
    NodeType.DATABASE: OsType.UBUNTU_2204,
    NodeType.ICS_PLC: OsType.SIEMENS_SIMATIC,
    NodeType.ICS_HMI: OsType.WINDOWS_10,
    NodeType.CAMERA: OsType.IP_CAMERA_FIRMWARE,
    NodeType.INTERNET: OsType.UBUNTU_2204,
}

NODE_TYPE_LABELS: dict[NodeType, str] = {
    NodeType.WORKSTATION: "Workstation",
    NodeType.SERVER: "Server",
    NodeType.DOMAIN_CONTROLLER: "Domain Controller",
    NodeType.ROUTER: "Router",
    NodeType.FIREWALL: "Firewall",
    NodeType.ATTACKER: "Attacker",
    NodeType.TARGET: "Target",
    NodeType.DATABASE: "Database",
    NodeType.ICS_PLC: "PLC",
    NodeType.ICS_HMI: "HMI / SCADA",
    NodeType.CAMERA: "IP Camera",
    NodeType.INTERNET: "Internet",
}

OS_LABELS: dict[OsType, str] = {
    OsType.WINDOWS_10: "Windows 10",
    OsType.WINDOWS_11: "Windows 11",
    OsType.WINDOWS_SERVER_2019: "Windows Server 2019",
    OsType.WINDOWS_SERVER_2022: "Windows Server 2022",
    OsType.UBUNTU_2204: "Ubuntu 22.04 LTS",
    OsType.UBUNTU_2404: "Ubuntu 24.04 LTS",
    OsType.DEBIAN_12: "Debian 12",
    OsType.CENTOS_STREAM_9: "CentOS Stream 9",
    OsType.RHEL_9: "Red Hat Enterprise Linux 9",
    OsType.FEDORA_40: "Fedora 40",
    OsType.OPENSUSE_TUMBLEWEED: "openSUSE Tumbleweed",
    OsType.ARCH_ROLLING: "Arch Linux",
    OsType.ALPINE_LATEST: "Alpine Linux",
    OsType.FREEBSD_14: "FreeBSD 14",
    OsType.MACOS_SONOMA: "macOS 14 Sonoma",
    OsType.MACOS_SEQUOIA: "macOS 15 Sequoia",
    OsType.KALI_ROLLING: "Kali Linux Rolling",
    OsType.PARROT_SECURITY: "Parrot Security OS",
    OsType.BLACKARCH_ROLLING: "BlackArch Linux",
    OsType.TAILS_6: "Tails 6",
    OsType.WHONIX_17: "Whonix 17",
    OsType.OPENWRT_23: "OpenWrt 23.05",
    OsType.VYOS_1_4: "VyOS 1.4",
    OsType.ROUTEROS_7: "MikroTik RouterOS 7",
    OsType.CISCO_IOS_XE: "Cisco IOS-XE",
    OsType.JUNIPER_JUNOS_22: "Juniper Junos 22",
    OsType.PFSENSE_2_7: "pfSense 2.7 CE",
    OsType.OPNSENSE_24: "OPNsense 24",
    OsType.FORTIOS_7: "Fortinet FortiOS 7",
    OsType.PANOS_11: "Palo Alto PAN-OS 11",
    OsType.SOPHOS_XG_19: "Sophos XG 19",
    OsType.VXWORKS_7: "VxWorks 7",
    OsType.SIEMENS_SIMATIC: "Siemens SIMATIC (S7)",
    OsType.SCHNEIDER_MODICON: "Schneider Modicon",
    OsType.RASPBIAN_12: "Raspberry Pi OS 12",
    OsType.QNX_NEUTRINO: "QNX Neutrino RTOS",
    OsType.IP_CAMERA_FIRMWARE: "IP Camera Firmware",
}
