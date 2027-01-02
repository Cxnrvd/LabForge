import { z } from "zod";

export const NodeType = z.enum([
  "workstation",
  "server",
  "domain_controller",
  "router",
  "firewall",
  "attacker",
  "target",
  "database",
  "ics_plc",
  "ics_hmi",
  "camera",
  "internet",
]);
export type NodeType = z.infer<typeof NodeType>;

export const OsType = z.enum([
  // Windows desktop
  "windows_10",
  "windows_11",
  // Windows server
  "windows_server_2019",
  "windows_server_2022",
  // Mainstream Linux server
  "ubuntu_2204",
  "ubuntu_2404",
  "debian_12",
  "centos_stream_9",
  "rhel_9",
  "fedora_40",
  "opensuse_tumbleweed",
  "arch_rolling",
  "alpine_latest",
  // BSDs
  "freebsd_14",
  // macOS
  "macos_sonoma",
  "macos_sequoia",
  // Offensive / privacy
  "kali_rolling",
  "parrot_security",
  "blackarch_rolling",
  "tails_6",
  "whonix_17",
  // Router / switch OS
  "openwrt_23",
  "vyos_1_4",
  "routeros_7",
  "cisco_ios_xe",
  "juniper_junos_22",
  // Firewall appliance OS
  "pfsense_2_7",
  "opnsense_24",
  "fortios_7",
  "panos_11",
  "sophos_xg_19",
  // Embedded / ICS
  "vxworks_7",
  "siemens_simatic",
  "schneider_modicon",
  "raspbian_12",
  "qnx_neutrino",
  // Camera
  "ip_camera_firmware",
]);
export type OsType = z.infer<typeof OsType>;

export const Protocol = z.enum([
  "tcp",
  "udp",
  "icmp",
  "http",
  "https",
  "ssh",
  "rdp",
  "smb",
  "ldap",
  "kerberos",
  "modbus",
  "dnp3",
  "opcua",
  "rtsp",
  "mqtt",
  "mysql",
  "syslog",
  "dns",
  "custom",
]);
export type Protocol = z.infer<typeof Protocol>;

export const Provider = z.enum(["virtualbox", "vmware", "libvirt", "docker"]);
export type Provider = z.infer<typeof Provider>;

/**
 * The 14 MITRE ATT&CK enterprise tactics. Used to tag nodes and edges
 * by attack phase so the canvas can colour or filter by intent. The set
 * here is a closed enum because we colour-code each one in the UI.
 */
export const AttackTactic = z.enum([
  "reconnaissance",
  "resource_development",
  "initial_access",
  "execution",
  "persistence",
  "privilege_escalation",
  "defense_evasion",
  "credential_access",
  "discovery",
  "lateral_movement",
  "collection",
  "command_and_control",
  "exfiltration",
  "impact",
]);
export type AttackTactic = z.infer<typeof AttackTactic>;

const techniqueRegex = /^T\d{4}(\.\d{3})?$/;

export const AttackTag = z.object({
  tactic: AttackTactic,
  technique: z
    .string()
    .max(16)
    .regex(techniqueRegex, "Technique must look like T1234 or T1234.001")
    .nullable()
    .optional(),
  note: z.string().max(256).nullable().optional(),
});
export type AttackTag = z.infer<typeof AttackTag>;

export const ATTACK_TACTIC_LABELS: Record<AttackTactic, string> = {
  reconnaissance: "Reconnaissance",
  resource_development: "Resource Development",
  initial_access: "Initial Access",
  execution: "Execution",
  persistence: "Persistence",
  privilege_escalation: "Privilege Escalation",
  defense_evasion: "Defense Evasion",
  credential_access: "Credential Access",
  discovery: "Discovery",
  lateral_movement: "Lateral Movement",
  collection: "Collection",
  command_and_control: "Command & Control",
  exfiltration: "Exfiltration",
  impact: "Impact",
};

/** Hex colours so dashboards and the canvas share one source of truth. */
export const ATTACK_TACTIC_COLORS: Record<AttackTactic, string> = {
  reconnaissance: "#8b5cf6",
  resource_development: "#a855f7",
  initial_access: "#ef4444",
  execution: "#f97316",
  persistence: "#f59e0b",
  privilege_escalation: "#eab308",
  defense_evasion: "#84cc16",
  credential_access: "#10b981",
  discovery: "#14b8a6",
  lateral_movement: "#06b6d4",
  collection: "#0ea5e9",
  command_and_control: "#3b82f6",
  exfiltration: "#6366f1",
  impact: "#dc2626",
};

const ipv4Regex =
  /^(?:(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d?\d)$/;
const cveRegex = /^CVE-\d{4}-\d{4,7}$/i;
const cidrRegex =
  /^(?:(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|[01]?\d?\d)\/(3[0-2]|[12]?\d)$/;
const hostnameRegex = /^[a-zA-Z0-9]([a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?$/;

// Defence-in-depth alongside the shlex.quote/ps_q escaping in the generator:
// reject the shell metacharacters that would otherwise let a password
// break out of a bash double-quoted string, a PowerShell SecureString
// argument, or a SQL string literal nested inside one of those.
const passwordRegex = /^[^"'`$;\\\r\n]+$/;

// topology.name lands in Vagrantfile string literals, generated
// filenames, slugs, and lab labels. Restrict to printable ASCII minus
// quoting and Ruby-interpolation metas so the value is safe across
// every downstream consumer.
const topologyNameRegex = /^[A-Za-z0-9 \-_.,!?():]+$/;

// Defence-in-depth, same reasoning as passwordRegex: a role string reaches a provisioner
// script's shell/PowerShell text (the bare role name and a free-text "@version" suffix, e.g.
// "siemens-simatic@TIA Portal V19") and must not be able to break out of the double-quoted lines
// it's spliced into. Version suffixes in the bundled templates use spaces (vendor/product
// names), so those stay allowed; shell and PowerShell metacharacters do not.
const roleRegex = /^[A-Za-z0-9][A-Za-z0-9._-]*(@[A-Za-z0-9][A-Za-z0-9._ -]*)?$/;
const customIsoRoleRegex = /^custom-iso@[^\x00-\x1f"'`$;&|<>*?]+$/;

export const Credentials = z.object({
  username: z.string().min(1).max(64),
  password: z
    .string()
    .min(1)
    .max(128)
    .regex(passwordRegex, "Password must not contain shell metacharacters: \" ' ` $ ; \\ or newlines"),
});
export type Credentials = z.infer<typeof Credentials>;

// An extra network leg: this machine also sits in a separate-network zone at this address.
export const NodeInterface = z.object({
  zone_id: z.string().min(1),
  ip: z.string().regex(ipv4Regex, "Must be a valid IPv4 address"),
});
export type NodeInterface = z.infer<typeof NodeInterface>;

// A Vulnerability Pack attached to a node. Params are checked against the pack's own spec
// when the lab is generated; here only their shape is bounded.
export const PackRef = z.object({
  id: z.string().min(1).max(64).regex(/^[a-z0-9][a-z0-9._-]{0,63}$/, "Invalid pack id"),
  params: z.record(z.string(), z.any()).default({}),
});
export type PackRef = z.infer<typeof PackRef>;

export const NodeConfig = z.object({
  os: OsType,
  ip: z.string().regex(ipv4Regex, "Must be a valid IPv4 address"),
  hostname: z
    .string()
    .min(1)
    .max(63)
    .regex(hostnameRegex, "Invalid hostname"),
  cves: z.array(z.string().regex(cveRegex, "Must be CVE-YYYY-NNNN")).default([]),
  roles: z.array(z.string().refine((r) => roleRegex.test(r) || customIsoRoleRegex.test(r), "Invalid role: use letters, digits, '.', '_', '-', and an optional '@version'")).default([]),
  packs: z.array(PackRef).max(32).default([]),
  memory_mb: z.number().int().min(256).max(65536).default(2048),
  cpus: z.number().int().min(1).max(32).default(2),
  credentials: Credentials,
  vlan: z.number().int().min(1).max(4094).nullable().default(null),
  gateway: z
    .string()
    .regex(ipv4Regex)
    .nullable()
    .default(null),
  // Extra legs, one per separate-network zone this machine routes for (a router has several).
  interfaces: z.array(NodeInterface).max(16).default([]),
  // The address was chosen by LabForge (from the zone or the lab network) and is kept up to date for you.
  ip_auto: z.boolean().default(false),
  // Start order: machines this one waits for, and what it waits for (up, healthy, or a fixed delay).
  start_after: z.array(z.string().min(1).max(63)).max(16).default([]),
  start_wait: z.enum(["up", "healthy", "delay"]).default("up"),
  start_delay_seconds: z.number().int().min(0).max(600).default(30),
  // Optional Docker image hint used by the docker-compose generator.
  // When set, the compose target runs the node as a container.
  compose_image: z.string().max(256).nullable().optional(),
  // Optional host USB device to pass through to this VM (VirtualBox only).
  // Four hex digits each, as reported by GET /api/v1/host/usb-devices or
  // lsusb/Device Manager. Identifies the device only — no attack tooling
  // or network config is implied by setting this.
  usb_vendor_id: z.string().regex(/^[0-9a-fA-F]{4}$/).nullable().optional(),
  usb_product_id: z.string().regex(/^[0-9a-fA-F]{4}$/).nullable().optional(),
  // Boot this VM with a visible VirtualBox window instead of headless.
  // Only meaningful alongside a desktop environment (e.g. the
  // "desktop-xfce" role) — on its own it just shows an empty console.
  gui: z.boolean().default(false),
  // Scenario Story hooks. attack_stage pins this node to a stage in the lab's
  // narrative; the compose generator exports it as LABFORGE_STAGE=N and staged
  // roles key off it at boot. attack_role is a semantic hint for the ATT&CK
  // overlay (victim, attacker, c2, observer).
  attack_stage: z.number().int().min(0).max(32).nullable().optional(),
  attack_role: z.enum(["victim", "attacker", "c2", "observer"]).nullable().optional(),
});
export type NodeConfig = z.infer<typeof NodeConfig>;

export const WalkthroughStep = z.object({
  title: z.string().min(1).max(120),
  body: z.string().max(2048).default(""),
  command: z.string().max(2048).default(""),
  on_node: z.string().max(96).default(""),
  verify: z.record(z.string(), z.unknown()).default({}),
  hint: z.string().max(1024).default(""),
});
export type WalkthroughStep = z.infer<typeof WalkthroughStep>;

export const WalkthroughArtefact = z.object({
  path: z.string().min(1).max(512),
  on_node: z.string().max(96).default(""),
  description: z.string().max(512).default(""),
});
export type WalkthroughArtefact = z.infer<typeof WalkthroughArtefact>;

export const ScenarioStage = z.object({
  index: z.number().int().min(0).max(32),
  title: z.string().min(1).max(96),
  narrative: z.string().max(1024).default(""),
  techniques: z.array(z.string().regex(/^T\d{4}(\.\d{3})?$/)).max(16).default([]),
  detect_hint: z.string().max(512).default(""),
  expect: z.array(z.string()).max(16).default([]),
  steps: z.array(WalkthroughStep).max(32).default([]),
  artefacts: z.array(WalkthroughArtefact).max(16).default([]),
});
export type ScenarioStage = z.infer<typeof ScenarioStage>;

export const ScenarioStory = z.object({
  slug: z.string().min(1).max(64).regex(/^[a-z0-9][a-z0-9-]*$/),
  headline: z.string().min(1).max(120),
  stages: z.array(ScenarioStage).min(1).max(16),
  source_url: z.string().max(512).default(""),
  source_title: z.string().max(256).default(""),
  authors: z.array(z.string()).max(16).default([]),
  prerequisites: z.array(z.string()).max(16).default([]),
});
export type ScenarioStory = z.infer<typeof ScenarioStory>;

export const Position = z.object({
  x: z.number(),
  y: z.number(),
});
export type Position = z.infer<typeof Position>;

export const TopologyNode = z.object({
  id: z.string().min(1),
  type: NodeType,
  label: z.string().min(1).max(64),
  position: Position,
  config: NodeConfig,
  attack_tags: z.array(AttackTag).default([]),
  // A machine the person brings along (see the Python model). Set at launch.
  own_machine: z.boolean().optional(),
});
export type TopologyNode = z.infer<typeof TopologyNode>;

export const TopologyEdge = z.object({
  id: z.string().min(1),
  source: z.string().min(1),
  target: z.string().min(1),
  protocol: Protocol.default("tcp"),
  // Further protocols on this same connection; `protocol` stays the main one and owns `port`.
  extra_protocols: z.array(Protocol).max(16).default([]),
  port: z.number().int().min(1).max(65535).nullable().default(null),
  label: z.string().max(64).nullable().default(null),
  attack_tags: z.array(AttackTag).default([]),
  // Canvas annotations. Optional so older files load unchanged. `rule` documents intent, and
  // becomes a real firewall rule on VMs when the lab sets `enforce_edges`.
  source_port: z.number().int().min(1).max(65535).nullable().optional(),
  rule: z.enum(["allow", "deny"]).nullable().optional(),
  bidirectional: z.boolean().default(false),
  dashed: z.boolean().default(false),
});
export type TopologyEdge = z.infer<typeof TopologyEdge>;

export const ZoneShape = z.enum(["rectangle", "ellipse", "triangle", "cloud"]);
export type ZoneShape = z.infer<typeof ZoneShape>;

export const ZoneKind = z.enum(["external", "corporate", "security", "subnet"]);
export type ZoneKind = z.infer<typeof ZoneKind>;

export const Zone = z.object({
  id: z.string().min(1),
  label: z.string().max(64).default(""),
  shape: ZoneShape,
  position: Position,
  size: z.object({
    width: z.number().min(40),
    height: z.number().min(40),
  }),
  color: z.string().min(1).default("#fbbf24"),
  opacity: z.number().min(0).max(1).default(0.15),
  // Optional. `kind` picks the tint, `cidr` is the subnet this zone owns.
  kind: ZoneKind.nullable().optional(),
  cidr: z.string().regex(cidrRegex, "Invalid CIDR notation").nullable().optional(),
  // A real subnet: machines inside get addresses from `cidr` and reach other real zones via a router.
  separate_network: z.boolean().default(false),
  gateway: z.string().regex(ipv4Regex, "Must be a valid IPv4 address").nullable().optional(),
  // The router machine for this zone (it needs an interface here). null: no router yet.
  router_id: z.string().min(1).nullable().optional(),
});
export type Zone = z.infer<typeof Zone>;

const domainRegex = /^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}$/;

export const DnsZoneKind = z.enum(["internal", "lookalike", "fake-internet"]);
export type DnsZoneKind = z.infer<typeof DnsZoneKind>;

export const DnsRecordType = z.enum(["A", "CNAME", "MX", "TXT"]);
export type DnsRecordType = z.infer<typeof DnsRecordType>;

export const DnsZone = z.object({
  id: z.string().min(1),
  domain: z.string().max(253).regex(domainRegex),
  kind: DnsZoneKind.default("internal"),
  // Hostname of the machine that answers for this zone. Null or missing: the lab DNS machine.
  server: z.string().min(1).max(63).nullable().optional(),
});
export type DnsZone = z.infer<typeof DnsZone>;

export const DnsRecord = z
  .object({
    id: z.string().min(1),
    zone_id: z.string().min(1),
    name: z.string().min(1).max(63).regex(/^(@|[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)$/),
    type: DnsRecordType.default("A"),
    value: z.string().min(1).max(255),
    node_id: z.string().min(1).nullable().optional(),
  })
  .superRefine((r, ctx) => {
    if (r.type === "A" && !ipv4Regex.test(r.value)) ctx.addIssue({ code: "custom", message: "An A record needs an IPv4 address" });
    if ((r.type === "CNAME" || r.type === "MX") && !domainRegex.test(r.value.replace(/\.$/, ""))) ctx.addIssue({ code: "custom", message: `A ${r.type} record needs a domain name` });
    if (/["\\\n\r\0]/.test(r.value)) ctx.addIssue({ code: "custom", message: "The value has characters that are not allowed" });
  });
export type DnsRecord = z.infer<typeof DnsRecord>;

export const DnsConfig = z.object({
  zones: z.array(DnsZone).max(50).default([]),
  records: z.array(DnsRecord).max(500).default([]),
  // Every machine asks the lab DNS machine first.
  point_all_at_lab_dns: z.boolean().default(true),
});
export type DnsConfig = z.infer<typeof DnsConfig>;

export const LabConfig = z.object({
  id: z.string().min(1).default(() => crypto.randomUUID()),
  name: z
    .string()
    .min(1)
    .max(128)
    .regex(
      topologyNameRegex,
      "Name must be ASCII-safe (letters, digits, spaces, and -_.,!?():)",
    ),
  description: z.string().max(2048).default(""),
  network_cidr: z.string().regex(cidrRegex, "Invalid CIDR notation"),
  provider: Provider.default("virtualbox"),
  // Upper bound is a safety net for the generator (memory, build time);
  // 500 nodes is well past anything a single host can actually `vagrant up`.
  nodes: z.array(TopologyNode).min(1).max(500),
  edges: z.array(TopologyEdge).default([]),
  zones: z.array(Zone).default([]),
  // Lab domains, records and DNS options (see the Python model).
  dns: DnsConfig.default({ zones: [], records: [], point_all_at_lab_dns: true }),
  // Turn edges into real firewall rules on each VM (see the Python model). Off by default.
  enforce_edges: z.boolean().default(false),
  /** SIEM wiring at victim nodes: null/undefined keeps the historical Wazuh behaviour. */
  siem: z.enum(["wazuh", "splunk", "elastic", "none"]).nullable().optional(),
  version: z.literal("1.0").default("1.0"),
  // Optional catalog metadata for the Templates gallery.
  category: z.string().max(64).nullable().optional(),
  difficulty: z.enum(["beginner", "intermediate", "advanced"]).nullable().optional(),
  // Experimental: template may not build or survive "Prove it" without manual steps.
  // Optional so existing TS LabConfig literals (sample-topology.ts etc.) don't
  // need the field; treat undefined as false. The Python schema defaults to false.
  experimental: z.boolean().optional(),
  experimental_reason: z.string().max(512).nullable().optional(),
  // Scenario Story: the staged narrative over the top of the topology. See
  // docs/design/canvas-attack-paths.md for the composer UX.
  story: ScenarioStory.nullable().optional(),
});
export type LabConfig = z.infer<typeof LabConfig>;

export const TopologySchema = LabConfig;
export type TopologySchema = LabConfig;

export const ValidationFix = z.object({
  kind: z.string().regex(/^(add_edge|add_role)$/),
  label: z.string().min(1),
  source: z.string().min(1).nullable().optional(),
  target: z.string().min(1).nullable().optional(),
  port: z.number().int().min(1).max(65535).nullable().optional(),
  role: z.string().min(1).nullable().optional(),
});
export type ValidationFix = z.infer<typeof ValidationFix>;

export const ValidationIssue = z.object({
  node_id: z.string().nullable(),
  edge_id: z.string().nullable(),
  field: z.string().nullable(),
  message: z.string(),
  severity: z.enum(["error", "warning"]),
  fix: ValidationFix.nullable().optional(),
});
export type ValidationIssue = z.infer<typeof ValidationIssue>;

export const ValidationResult = z.object({
  valid: z.boolean(),
  issues: z.array(ValidationIssue),
});
export type ValidationResult = z.infer<typeof ValidationResult>;

export const CVEEntry = z.object({
  id: z.string(),
  description: z.string(),
  severity: z.enum(["CRITICAL", "HIGH", "MEDIUM", "LOW", "NONE"]),
  cvss_score: z.number().nullable(),
  published: z.string().nullable(),
  affected_products: z.array(z.string()).default([]),
  references: z.array(z.string()).default([]),
});
export type CVEEntry = z.infer<typeof CVEEntry>;

export const NODE_TYPE_ACCENT: Record<NodeType, string> = {
  workstation: "blue",
  server: "slate",
  domain_controller: "purple",
  router: "orange",
  firewall: "red",
  attacker: "rose",
  target: "amber",
  database: "green",
  ics_plc: "yellow",
  ics_hmi: "teal",
  camera: "violet",
  internet: "sky",
};

export const DEFAULT_OS_PER_NODE_TYPE: Record<NodeType, OsType> = {
  workstation: "windows_10",
  server: "ubuntu_2204",
  domain_controller: "windows_server_2019",
  router: "openwrt_23",
  firewall: "pfsense_2_7",
  attacker: "kali_rolling",
  target: "ubuntu_2204",
  database: "ubuntu_2204",
  ics_plc: "siemens_simatic",
  ics_hmi: "windows_10",
  camera: "ip_camera_firmware",
  internet: "ubuntu_2204",
};

export const OS_LABELS: Record<OsType, string> = {
  windows_10: "Windows 10",
  windows_11: "Windows 11",
  windows_server_2019: "Windows Server 2019",
  windows_server_2022: "Windows Server 2022",
  ubuntu_2204: "Ubuntu 22.04 LTS",
  ubuntu_2404: "Ubuntu 24.04 LTS",
  debian_12: "Debian 12",
  centos_stream_9: "CentOS Stream 9",
  rhel_9: "Red Hat Enterprise Linux 9",
  fedora_40: "Fedora 40",
  opensuse_tumbleweed: "openSUSE Tumbleweed",
  arch_rolling: "Arch Linux",
  alpine_latest: "Alpine Linux",
  freebsd_14: "FreeBSD 14",
  macos_sonoma: "macOS 14 Sonoma",
  macos_sequoia: "macOS 15 Sequoia",
  kali_rolling: "Kali Linux Rolling",
  parrot_security: "Parrot Security OS",
  blackarch_rolling: "BlackArch Linux",
  tails_6: "Tails 6",
  whonix_17: "Whonix 17",
  openwrt_23: "OpenWrt 23.05",
  vyos_1_4: "VyOS 1.4",
  routeros_7: "MikroTik RouterOS 7",
  cisco_ios_xe: "Cisco IOS-XE",
  juniper_junos_22: "Juniper Junos 22",
  pfsense_2_7: "pfSense 2.7 CE",
  opnsense_24: "OPNsense 24",
  fortios_7: "Fortinet FortiOS 7",
  panos_11: "Palo Alto PAN-OS 11",
  sophos_xg_19: "Sophos XG 19",
  vxworks_7: "VxWorks 7",
  siemens_simatic: "Siemens SIMATIC (S7)",
  schneider_modicon: "Schneider Modicon",
  raspbian_12: "Raspberry Pi OS 12",
  qnx_neutrino: "QNX Neutrino RTOS",
  ip_camera_firmware: "IP Camera Firmware",
};

export const NODE_TYPE_LABELS: Record<NodeType, string> = {
  workstation: "Workstation",
  server: "Server",
  domain_controller: "Domain Controller",
  router: "Router",
  firewall: "Firewall",
  attacker: "Attacker",
  target: "Target",
  database: "Database",
  ics_plc: "PLC",
  ics_hmi: "HMI / SCADA",
  camera: "IP Camera",
  internet: "Internet",
};
