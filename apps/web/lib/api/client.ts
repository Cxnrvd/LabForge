import type { ImportedMachine } from "@/lib/import-plan";
import type {
  CVEEntry,
  LabConfig,
  ValidationResult,
} from "@labforge/schema";

export interface CuratedCve {
  cve_id: string;
  description: string;
  fully_provisioned: boolean;
}

export interface CveScript {
  cve_id: string;
  known: boolean;
  fully_provisioned: boolean;
  description: string;
  script: string;
}

export interface TemplateSummary {
  id: string;
  name: string;
  description: string;
  node_count: number;
  edge_count: number;
  category?: string | null;
  difficulty?: "beginner" | "intermediate" | "advanced" | null;
  /** Short labels: Large, Parameters, Docker, Wazuh, OT. */
  chips?: string[];
  /** True when the template has not yet had two clean runs in CI; shown as an "Experimental" badge in the gallery. */
  experimental?: boolean;
  /** Short reason shown next to the Experimental badge. */
  experimental_reason?: string | null;
}

export interface Vendor {
  id: string;
  label: string;
  category: string;
  description: string;
  aliases: string[];
  versions: string[];
  templates: number;
  images: number;
  installers: { linux: boolean; windows: boolean; docker: boolean };
  /** The user hid it in Settings. Still listed so it can be shown again. */
  hidden: boolean;
  /** Container image to use for nodes of this vendor, instead of the one the role picks. */
  pinned_image: string | null;
}

export interface Login {
  username: string;
  password: string;
}

export interface NetworkDefaults {
  provider: "virtualbox" | "vmware" | "libvirt" | "docker";
  cidr: string;
  gateway: string;
  dns: string[];
  subnet_size: number;
  first_host: number;
}

export interface AppSettings {
  profile_name: string;
  profile_initials: string | null;
  workspace_name: string;
  network_defaults: NetworkDefaults;
  credential_defaults: {
    fallback: Login;
    by_type: Record<string, Login>;
    /** Give every new node its own random password. */
    generate_strong: boolean;
  };
  builtin_network_defaults: NetworkDefaults;
  builtin_fallback: Login;
  builtin_by_type: Record<string, Login>;
  nvd_key_set: boolean;
  /** True while nothing was ever saved, which is when "Import from this browser" applies. */
  untouched: boolean;
  created_at: string;
  updated_at: string;
}

/** What PUT /settings accepts. `nvd_api_key`: omit to keep, "" to clear. */
export type AppSettingsUpdate = Pick<
  AppSettings,
  "profile_name" | "profile_initials" | "workspace_name" | "network_defaults" | "credential_defaults"
> & { nvd_api_key?: string };

export interface Summary {
  labs_total: number;
  labs_running: number;
  labs_failed: number;
  templates: number;
  vendors: number;
  images_total: number;
  images_ready: number;
}

export interface ApiError {
  detail: string;
  code: string;
  /** Structured fields of the error body (for example the data found in the old workspace). */
  extra?: Record<string, unknown>;
}

const API_PREFIX = "/api/v1";

export function getStoredToken(): string | null {
  if (typeof window === "undefined") return null;
  try {
    return window.localStorage.getItem("labforge.token");
  } catch {
    return null;
  }
}

function authHeaders(): Record<string, string> {
  const token = getStoredToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_PREFIX}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...authHeaders(),
      ...(init.headers ?? {}),
    },
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    let code = "request_failed";
    let extra: Record<string, unknown> | undefined;
    try {
      const body = (await response.json()) as {
        detail?: string | { detail?: string; code?: string } | Array<{ loc?: unknown[]; msg?: string }>;
        code?: string;
      };
      if (typeof body.detail === "string") {
        detail = body.detail;
      } else if (Array.isArray(body.detail)) {
        // FastAPI's own request-validation 422s, not LabForge's structured error shape — one
        // entry per invalid field (bad IP, bad hostname, a role or CVE id that fails the schema
        // regex, ...). Each entry's msg is usually "Value error, <our message>"; strip that
        // prefix and name the field so a field_validator's message is readable rather than a
        // raw JSON blob.
        detail = body.detail
          .map((e) => {
            const field = Array.isArray(e.loc) ? e.loc.filter((p) => typeof p !== "number").join(".") : "";
            const msg = (e.msg ?? "Invalid value").replace(/^Value error,\s*/, "");
            return field ? `${field}: ${msg}` : msg;
          })
          .join("; ") || detail;
        code = "validation_error";
      } else if (body.detail && typeof body.detail === "object") {
        // The API nests structured errors: {"detail": {"detail": "...", "code": "lab_exists"}}
        if (typeof body.detail.detail === "string") detail = body.detail.detail;
        else detail = JSON.stringify(body.detail);
        if (body.detail.code) code = body.detail.code;
        extra = body.detail as Record<string, unknown>;
      }
      if (body.code) code = body.code;
    } catch {
      // ignore parse failure
    }
    const err: ApiError = { detail, code, extra };
    throw err;
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

async function requestZip(path: string, body: unknown): Promise<Blob> {
  const response = await fetch(`${API_PREFIX}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...authHeaders() },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    let detail = `${response.status} ${response.statusText}`;
    let code = "request_failed";
    try {
      const data = (await response.json()) as { detail?: string | { detail?: string; code?: string }; code?: string };
      if (typeof data.detail === "string") detail = data.detail;
      else if (data.detail?.detail) detail = data.detail.detail;
      if (data.code) code = data.code;
      else if (typeof data.detail === "object" && data.detail?.code) code = data.detail.code;
    } catch {
      // ignore
    }
    throw { detail, code } satisfies ApiError;
  }
  return await response.blob();
}

export interface OwnMachineOptions {
  enabled: boolean;
  /** "loopback", "all", or one address of this computer. */
  bind: string;
  /** One public key line. Empty means LabForge makes a key pair. */
  public_key: string | null;
}

export interface HostAddress {
  ip: string;
  interface: string;
  kind: "vmware" | "virtualbox" | "lan" | "docker";
  label: string;
}

/** How a VM of your own joins a VM lab. */
export interface VmJoinInfo {
  kind: "vm";
  /** The lab's attacker that was left out for your machine, or null when it was built. */
  replaced: string | null;
  /** The left-out attacker's checks can be downloaded as a script. */
  has_checks: boolean;
  /** The lab is attacked over Wi-Fi, so the machine needs a Wi-Fi adapter of its own. */
  wifi: boolean;
  /** What VMware calls the network, such as VMnet2, or null when it is not known yet. */
  network: string | null;
  subnet: string;
  address: string;
  commands: {
    find: string;
    join: string;
    test: string;
    names: string;
    wifi_tools: string | null;
    wifi_test: string | null;
    leave: string;
    windows_find: string;
    windows_join: string;
    windows_domain: string | null;
  };
  hosts: string[];
  notes: string[];
}

export interface GatewayInfo {
  kind: "docker";
  replaced?: string | null;
  callback_port: number;
  user: string;
  address: string | null;
  bind: string;
  port: number;
  subnet: string;
  gateway_ip: string | null;
  has_key: boolean;
  reachable: boolean;
  from_a_vm: boolean;
  clashes: string[];
  commands: { key: string | null; test: string; sshuttle: string; socks: string; receive: string };
  hosts: string[];
  limits: string[];
}

export interface LabProof {
  verdict: "proven" | "partly" | "not_proven" | "nothing_to_check";
  summary: string;
  machines: Array<{
    hostname: string;
    container: string | null;
    container_message: string | null;
    packs: string[];
    checks_ok: number;
    checks_total: number;
    failed: Array<{ pack: string; check: string; detail: string }>;
    error: string | null;
    state: "ok" | "failed" | "error" | "unchecked" | "no_packs";
    up: boolean;
    /** Strongest evidence among this machine's passing checks (C-b). */
    proof_level: "port_open" | "version_confirmed" | "exploit_confirmed" | null;
  }>;
  agents: Array<{ name: string; status: string }>;
}

export interface HostMetrics {
  memory: { total_mb: number | null; used_mb: number | null; percent: number | null };
  cpu: { percent: number | null; cores: number | null };
  disk: {
    /** The folder actually measured (the nearest one that exists). */
    path: string | null;
    /** The workspace folder labs are built in, and where that setting came from. */
    workspace_path?: string | null;
    source?: "settings" | "environment" | "default";
    total_gb: number | null;
    used_gb: number | null;
    free_gb: number | null;
  };
  sampled_at: string;
  engine: {
    docker_daemon: boolean;
    docker_version: string | null;
    compose_version: string | null;
    docker_memory_mb?: number | null;
    docker_disk?: { path: string | null; free_gb: number | null; total_gb: number | null } | null;
    vagrant_version: string | null;
    virtualbox_version: string | null;
    vmware_installed?: boolean;
    hypervisor_present: boolean | null;
  };
}

export interface LabEndpoint {
  host: string;
  label: string;
  url: string | null;
  address: string;
  kind: "web" | "rdp" | "tcp";
  host_port: number;
}

export interface PreflightCheck {
  id: string;
  status: "ok" | "warn" | "fail";
  title: string;
  detail: string;
  fix: string | null;
}

export interface PreflightReport {
  status: "ok" | "warn" | "fail";
  ready: boolean;
  checks: PreflightCheck[];
}

export type WorkspaceState = "ok" | "missing" | "not_writable" | "device_changed";

export interface WorkspaceExisting {
  path: string;
  entries: number;
  labs: number;
  size_mb: number;
  names: string[];
}

export interface WorkspaceStatus {
  path: string;
  source: "settings" | "environment" | "default";
  default_path: string;
  exists: boolean;
  writable: boolean;
  state: WorkspaceState;
  error: string | null;
  free_gb: number | null;
  total_gb: number | null;
  existing?: WorkspaceExisting;
  moved?: { from: string; to: string; entries: number; labs: number } | null;
  /** The SQLite file that holds labs, settings and saved topologies, or null for another database. */
  database?: string | null;
}

export interface WorkspaceValidation {
  ok: boolean;
  path: string | null;
  code: string | null;
  error: string | null;
  writable: boolean;
  free_gb: number | null;
  total_gb: number | null;
  existing: WorkspaceExisting | null;
}

export interface HostUsbDevice {
  vendor_id: string;
  product_id: string;
  name?: string;
  manufacturer?: string;
  state?: string;
}


// ---------------------------------------------------------------- Vulnerability Packs

export type PackFidelity = "real" | "equivalent" | "artifacts-only" | "notes-only";
export type PackKind = "product" | "cve" | "misconfig" | "baseline" | "lure";

export interface PackParamSpec {
  type: "str" | "int" | "bool" | "enum" | "version" | "secret" | "list";
  description: string;
  default: unknown;
  values: unknown[];
  default_from: string | null;
  items: Record<string, "str" | "int" | "bool" | "version">;
  max_items: number;
  required: boolean;
}

export interface PackExposure {
  port: number;
  proto: string;
  path: string;
  label: string;
}

export interface PackSummary {
  id: string;
  version: string;
  kind: PackKind;
  title: string;
  description: string;
  cves: string[];
  fidelity: PackFidelity;
  extends: string | null;
  platforms: { docker: boolean; linux: string[] | null; windows: string[] | null };
  params: Record<string, PackParamSpec>;
  fixed: Record<string, unknown>;
  exposes: PackExposure[];
  attack_tags: { tactic: string; technique: string | null; note: string | null }[];
  telemetry: string[];
  checks: number;
  notes: string;
  tags: string[];
}

export interface PackDetail extends PackSummary {
  verify: Record<string, unknown>[];
  requires: Record<string, unknown>;
  requires_absent: string[];
  provided_by_roles: string[];
  artifacts: string[];
}

export interface PackSuggestion {
  pack_id: string;
  params: Record<string, unknown>;
  how: "exact" | "cpe";
  fidelity: PackFidelity;
  title: string;
  detail: string;
}

export interface PackArtifactRow {
  name: string;
  url: string | null;
  size: number | null;
  sha256: string | null;
  kind: "box" | "archive" | "file";
  in_lock: boolean;
  mirrored: boolean;
  /** A file with this name exists in the mirror, whatever its size or hash. */
  on_disk: boolean;
  used_by_packs: boolean;
  /** Pack ids that download this file. */
  packs: string[];
}

export interface PackArtifactStatus {
  mirror_dir: string;
  artifacts: PackArtifactRow[];
  fetch: { running: boolean; status: Record<string, string>; error: string | null };
  air_gapped: boolean;
  used_bytes: number;
  free_bytes: number;
}

export interface ArtifactVerify {
  name: string;
  status: "ok" | "missing" | "mismatch" | "unpinned";
  sha256: string | null;
}

export interface LabPackRow {
  pack_id: string;
  title: string;
  kind: PackKind;
  fidelity: PackFidelity;
  cves: string[];
  source: "pack" | "cve";
  provided_by_role: string | null;
  params: Record<string, unknown>;
  exposes: PackExposure[];
  telemetry: string[];
  notes: string;
  checks: number;
  /** Names of the checks that will run, so they can be listed before the first run. */
  check_names?: string[];
}

export interface PackCheckResult {
  pack: string;
  check: string;
  status: "ok" | "fail";
  detail: string;
  /** How long the check took. Missing on results saved before timings were kept. */
  ms?: number | null;
  /** Tries a failing check got. */
  tries?: number | null;
  ran_at?: string;
}

export interface PackVerifyHost {
  status: "ok" | "failed" | "error";
  checks: PackCheckResult[];
  error: string | null;
  ran_at?: string;
  took_ms?: number;
}

export interface PackVerifyResults {
  ran_at: string;
  hosts: Record<string, PackVerifyHost>;
}

export interface PackUsageRow {
  id: string | number;
  name: string;
  status?: string;
}

/** Saved labs and bundled templates that attach a pack. */
export interface PackUsage {
  labs: PackUsageRow[];
  templates: PackUsageRow[];
}

export interface PackFileRow {
  path: string;
  size: number;
}

export interface PackFileContent {
  path: string;
  size: number;
  /** Null when the file is binary or too large to show. */
  text: string | null;
  truncated: boolean;
}

export interface PackLibraryCheck {
  packs: number;
  problems: string[];
}

export interface LabPacks {
  packs: Record<string, LabPackRow[]>;
  /** Address and whether checks can run there, by hostname. */
  machines?: Record<string, { ip: string; windows: boolean }>;
  verify: PackVerifyResults | null;
}

/** Whether a pack can run on this node, given the lab provider and the node's OS. */
export function packSupports(pack: PackSummary, provider: string, os: string): boolean {
  if (provider === "docker") return pack.platforms.docker;
  const fits = (list: string[] | null) => list !== null && (list.length === 0 || list.includes(os));
  return fits(pack.platforms.linux) || fits(pack.platforms.windows);
}

// ---------------------------------------------------------------- Scenarios

export interface ScenarioSummary {
  id: string;
  title: string;
  description: string;
  difficulty: "intro" | "intermediate" | "advanced";
  tags: string[];
  duration_seconds: number;
  slots: Record<string, { description: string; types: string[]; pack: string | null; role: string | null; os_family: string | null }>;
  steps: number;
  questions: number;
  points: number;
  techniques: string[];
  /** Tactic ids (recon, initial, exec...) in the order the steps use them. */
  tactics: string[];
  cves: string[];
  needs: { slot: string; text: string }[];
  source: "bundled" | "imported";
  needs_windows: boolean;
}

export interface ScenarioDetail extends ScenarioSummary {
  briefing: string;
  step_list: { at: string; name: string; host: string | null; action: string; technique: string | null; tactic: string | null; command: string }[];
  question_list: { id: string; text: string; points: number; answer: string; hint: string }[];
  slot_list: { slot: string; description: string; needs: string; types: string[]; pack: string | null; role: string | null; os_family: string | null }[];
  param_list: { name: string; kind: string; description: string }[];
}

export interface ScenarioBlock {
  id: string;
  title: string;
  group: string;
  description: string;
  needs: string[];
}

export interface ScenarioFit {
  id: number;
  name: string;
  provider: string;
  status: string;
  machines: number;
  fit: "ok" | "missing" | "none";
  hosts?: string[];
  message?: string;
}

export type ScenarioNoise = "low" | "medium" | "high";

export interface ScenarioRunRequest {
  scenario: string;
  seed?: number | null;
  bindings?: Record<string, string>;
  /** 1 = the scenario's own timing; 0.5 runs twice as fast; 0 skips the waits. */
  time_scale?: number;
  /** Hold on a failed step until it is retried or skipped. */
  pause_on_fail?: boolean;
  noise?: ScenarioNoise | null;
  /** ISO time to set the machines' clocks to before the first step (VM labs only). */
  lab_time?: string | null;
}

export interface ScenarioPlan {
  scenario_id: string;
  title: string;
  seed: number;
  hosts: Record<string, { hostname: string; ip: string }>;
  briefing: string;
  steps: { index: number; name: string; at: number; action: string; host: string | null }[];
  questions: { id: string; text: string; points: number; hint: string }[];
  /** Values this seed draws, for the instructor's setup view. */
  seeded?: { name: string; description: string; value: string }[];
}

export type ScenarioStepStatus = "pending" | "running" | "ok" | "failed" | "skipped";

export interface ScenarioRun extends ScenarioPlan {
  status: "running" | "paused" | "done" | "failed" | "stopped" | "interrupted";
  paused_reason?: "user" | "step_failed" | null;
  time_scale: number;
  started_at: string;
  finished_at: string | null;
  error: string | null;
  options?: { pause_on_fail: boolean; noise: ScenarioNoise | null; lab_time: string | null };
  notes?: string[];
  injects: { at: string; text: string }[];
  results: {
    index: number;
    status: ScenarioStepStatus;
    started_at: string | null;
    finished_at: string | null;
    output: string;
    error: string | null;
    attempts?: number;
  }[];
}

export interface ScenarioDebrief {
  scenario_id: string;
  title: string;
  seed: number;
  status: string | null;
  started_at: string | null;
  finished_at?: string | null;
  duration_seconds?: number | null;
  options?: ScenarioRun["options"];
  notes?: string[];
  hosts: Record<string, { hostname: string; ip: string }>;
  values: Record<string, string>;
  timeline: { index: number; name: string; at: number; host: string | null; action: string; detail: string; technique: string | null; status: string; started_at: string | null }[];
  questions: { id: string; text: string; answer: string; accept: string[]; points: number }[];
  debrief: string;
  /** What the team answered, with the time each answer was last changed. */
  answers?: { id: string; text: string; points: number; given: string | null; correct: boolean; at: string | null }[];
  score?: number;
  total?: number;
}

export interface WalkthroughStep {
  title: string;
  body: string;
  command: string;
  on_node: string;
  verify: Record<string, unknown>;
  hint: string;
}

export interface WalkthroughArtefact {
  path: string;
  on_node: string;
  description: string;
}

export interface WalkthroughStage {
  index: number;
  title: string;
  narrative: string;
  techniques: string[];
  detect_hint: string;
  expect: string[];
  steps: WalkthroughStep[];
  artefacts: WalkthroughArtefact[];
}

export interface WalkthroughStory {
  slug: string;
  headline: string;
  stages: WalkthroughStage[];
  source_url: string;
  source_title: string;
  authors: string[];
  prerequisites: string[];
}

export interface WalkthroughProgressRow {
  stage_index: number;
  step_index: number;
  completed_at: string | null;
  verified_at: string | null;
  note: string;
}

export interface WalkthroughResponse {
  story: WalkthroughStory | Record<string, never>;
  progress: WalkthroughProgressRow[];
}

export interface ScenarioGrade {
  score: number;
  total: number;
  questions: { id: string; given: string; correct: boolean; points: number; at?: string | null; hint?: string }[];
}


export const api = {
  workspace: () => request<WorkspaceStatus>("/settings/workspace"),
  validateWorkspace: (path: string) =>
    request<WorkspaceValidation>("/settings/workspace/validate", {
      method: "POST",
      body: JSON.stringify({ path }),
    }),
  /** `path: null` goes back to the default. `existingData` answers the "move or leave" question. */
  setWorkspace: (path: string | null, existingData?: "move" | "leave") =>
    request<WorkspaceStatus>("/settings/workspace", {
      method: "PUT",
      body: JSON.stringify({ path, existing_data: existingData ?? null }),
    }),
  labEndpoints: (labId: number) => request<LabEndpoint[]>(`/labs/${labId}/endpoints`),
  preflight: (opts: { windowsGuests?: number; memoryMb?: number; recheck?: boolean } = {}) => {
    const q = new URLSearchParams();
    if (opts.windowsGuests) q.set("windows_guests", String(opts.windowsGuests));
    if (opts.memoryMb) q.set("memory_mb", String(opts.memoryMb));
    if (opts.recheck) q.set("recheck", "true");
    const qs = q.toString();
    return request<PreflightReport>(`/host/preflight${qs ? `?${qs}` : ""}`);
  },
  /** Load the KVM kernel modules inside Docker Desktop's VM (user-initiated). */
  enableKvm: () => request<{ ok: boolean; detail: string }>("/host/enable-kvm", { method: "POST" }),
  hostMetrics: () => request<HostMetrics>("/host/metrics"),
  /** USB devices VirtualBox can pass through on this host (for a device picker). Read-only. */
  hostUsbDevices: () => request<{ devices: HostUsbDevice[] }>("/host/usb-devices"),
  getSettings: () => request<AppSettings>("/settings"),
  putSettings: (body: AppSettingsUpdate) =>
    request<AppSettings>("/settings", { method: "PUT", body: JSON.stringify(body) }),
  getSummary: () => request<Summary>("/summary"),
  listVendors: () => request<Vendor[]>("/vendors"),
  putVendorOverride: (id: string, body: { hidden: boolean; pinned_image: string | null }) =>
    request<Vendor>(`/vendors/${encodeURIComponent(id)}/override`, { method: "PUT", body: JSON.stringify(body) }),
  listTemplates: () => request<TemplateSummary[]>("/templates"),
  getTemplate: (id: string) => request<LabConfig>(`/templates/${id}`),
  renumber: (topology: LabConfig) =>
    request<{ addresses: Record<string, string> }>("/topologies/renumber", { method: "POST", body: JSON.stringify(topology) }),
  suggestPacksForNode: (body: { cves: string[]; roles: string[]; attached: string[]; os: string; provider: string }) =>
    request<{ suggestions: NodePackSuggestion[] }>("/packs/suggest-for-node", { method: "POST", body: JSON.stringify(body) }),
  subnetPlan: (topology: LabConfig) =>
    request<SubnetPlan>("/topologies/subnets", { method: "POST", body: JSON.stringify(topology) }),
  firewallRules: (topology: LabConfig) =>
    request<FirewallRules>("/topologies/rules", { method: "POST", body: JSON.stringify(topology) }),
  validateTopology: (topology: LabConfig) =>
    request<ValidationResult>("/topologies/validate", {
      method: "POST",
      body: JSON.stringify(topology),
    }),
  roles: () => request<RolesPayload>("/roles"),
  roleDetail: (id: string) => request<RoleDetail>(`/roles/${encodeURIComponent(id)}`),
  newRole: (body: { name: string; category: string; os: string }) => request<{ id: string; path: string }>("/roles", { method: "POST", body: JSON.stringify(body) }),
  topologyVersions: (slug: string) => request<{ versions: TopologyVersionRow[] }>(`/topologies/${encodeURIComponent(slug)}/versions`),
  topologyVersion: (slug: string, id: number) => request<LabConfig>(`/topologies/${encodeURIComponent(slug)}/versions/${id}`),
  topologyVersionDiff: (slug: string, id: number) => request<LivePlan>(`/topologies/${encodeURIComponent(slug)}/versions/${id}/diff`),
  nameTopologyVersion: (slug: string, id: number, label: string) =>
    request<{ label: string }>(`/topologies/${encodeURIComponent(slug)}/versions/${id}/label`, { method: "PUT", body: JSON.stringify({ label }) }),
  saveTopology: (topology: LabConfig) =>
    request<LabConfig>("/topologies", {
      method: "POST",
      body: JSON.stringify(topology),
    }),
  searchCves: (query: string, limit = 10) =>
    request<CVEEntry[]>(
      `/cves/search?q=${encodeURIComponent(query)}&limit=${limit}`,
    ),
  getCve: (id: string) => request<CVEEntry>(`/cves/${encodeURIComponent(id)}`),
  /**
   * CVEs LabForge actually has a provisioner script for, and whether running it leaves a real
   * vulnerable service reachable on the lab network ("fully_provisioned") or only notes / attacker
   * tooling (today: every Windows CVE, since there is no curated Windows-side provisioner). Any
   * other CVE pinned to a node gets a stub comment, not a working target. This only applies to the
   * Vagrant/VirtualBox build — the Docker build does not read a node's CVE list at all.
   */
  curatedCves: () => request<CuratedCve[]>("/cves/curated"),
  cveCoverage: () => request<CveCoverage[]>("/cves/coverage"),
  listPacks: () => request<{ packs: PackSummary[]; invalid: Record<string, string> }>("/packs"),
  getPack: (id: string) => request<PackDetail>(`/packs/${encodeURIComponent(id)}`),
  packUsage: () => request<{ usage: Record<string, PackUsage> }>("/packs/usage"),
  packFiles: (id: string) => request<{ files: PackFileRow[] }>(`/packs/${encodeURIComponent(id)}/files`),
  packFile: (id: string, path: string) =>
    request<PackFileContent>(`/packs/${encodeURIComponent(id)}/files/${path.split("/").map(encodeURIComponent).join("/")}`),
  checkPackLibrary: (pack?: string) =>
    request<PackLibraryCheck>(`/packs/check${pack ? `?pack=${encodeURIComponent(pack)}` : ""}`, { method: "POST", body: "null" }),
  scanVulhub: (path: string) => request<VulhubScan>("/packs/import/vulhub/scan", { method: "POST", body: JSON.stringify({ path }) }),
  importVulhub: (path: string, selected: string[]) =>
    request<{ imported: string[]; skipped: { path: string; reason: string }[] }>("/packs/import/vulhub", { method: "POST", body: JSON.stringify({ path, selected }) }),
  reloadPacks: () => request<{ count: number; invalid: Record<string, string> }>("/packs/reload", { method: "POST" }),
  suggestPacks: (cve: string, online = true) =>
    request<{ cve: string; suggestions: PackSuggestion[]; nvd_checked: boolean; nvd_error: string | null }>(
      `/packs/suggest?cve=${encodeURIComponent(cve)}&online=${online}`,
    ),
  packArtifacts: () => request<PackArtifactStatus>("/packs/artifacts"),
  fetchPackArtifacts: (names?: string[]) =>
    request<{ started: boolean; fetch: PackArtifactStatus["fetch"] }>("/packs/artifacts/fetch", {
      method: "POST",
      body: JSON.stringify(names ?? null),
    }),
  verifyPackArtifact: (name: string) =>
    request<ArtifactVerify>(`/packs/artifacts/${encodeURIComponent(name)}/verify`, { method: "POST", body: "null" }),
  verifyAllPackArtifacts: () =>
    request<{ results: ArtifactVerify[] }>("/packs/artifacts/verify", { method: "POST", body: "null" }),
  removePackArtifact: (name: string) =>
    request<{ removed: boolean }>(`/packs/artifacts/${encodeURIComponent(name)}`, { method: "DELETE" }),
  setAirGapped: (enabled: boolean) =>
    request<{ air_gapped: boolean }>("/packs/air-gapped", { method: "PUT", body: JSON.stringify({ enabled }) }),
  listScenarios: () => request<{ scenarios: ScenarioSummary[]; invalid: Record<string, string> }>("/scenarios"),
  reloadScenarios: () => request<{ count: number; invalid: Record<string, string> }>("/scenarios/reload", { method: "POST" }),
  getScenario: (id: string) => request<ScenarioDetail>(`/scenarios/${encodeURIComponent(id)}`),
  scenarioBlocks: () => request<{ blocks: ScenarioBlock[] }>("/scenarios/blocks"),
  scenarioFit: (id: string) => request<{ labs: ScenarioFit[] }>(`/scenarios/${encodeURIComponent(id)}/fit`),
  validateScenario: (spec: unknown) => request<{ valid: boolean; problems: string[]; yaml: string | null; duration_seconds?: number }>("/scenarios/validate", { method: "POST", body: JSON.stringify({ spec }) }),
  saveScenario: (spec: unknown) => request<{ saved: boolean; replaces: boolean }>("/scenarios/save", { method: "POST", body: JSON.stringify({ spec }) }),
  scenarioSpec: (id: string) => request<{ spec: unknown; source: string }>(`/scenarios/${encodeURIComponent(id)}/spec`),
  importScenario: (yaml: string, dryRun: boolean) =>
    request<{ scenario: ScenarioSummary; replaces: boolean; saved: boolean }>("/scenarios/import", { method: "POST", body: JSON.stringify({ yaml, dry_run: dryRun }) }),
  removeScenario: (id: string) => request<null>(`/scenarios/${encodeURIComponent(id)}`, { method: "DELETE" }),
  previewScenario: (labId: number, body: ScenarioRunRequest) =>
    request<ScenarioPlan>(`/labs/${labId}/scenario/preview`, { method: "POST", body: JSON.stringify(body) }),
  startScenario: (labId: number, body: ScenarioRunRequest) =>
    request<ScenarioRun>(`/labs/${labId}/scenario/start`, { method: "POST", body: JSON.stringify(body) }),
  stopScenario: (labId: number) => request<ScenarioRun | null>(`/labs/${labId}/scenario/stop`, { method: "POST" }),
  /** Pause or resume the run, run the next step now, or retry the step that failed. */
  controlScenario: (labId: number, action: "pause" | "resume" | "skip" | "retry") =>
    request<ScenarioRun | null>(`/labs/${labId}/scenario/${action}`, { method: "POST" }),
  scenarioState: (labId: number) => request<{ run: ScenarioRun | null }>(`/labs/${labId}/scenario`),
  scenarioDebrief: (labId: number) => request<ScenarioDebrief>(`/labs/${labId}/scenario/debrief`),
  scenarioDebriefMarkdown: async (labId: number): Promise<string> => {
    const r = await fetch(`${API_PREFIX}/labs/${labId}/scenario/debrief?fmt=markdown`, { headers: authHeaders() });
    if (!r.ok) throw { detail: `${r.status} ${r.statusText}`, code: "request_failed" } satisfies ApiError;
    return r.text();
  },
  getWalkthrough: (labId: number) =>
    request<WalkthroughResponse>(`/labs/${labId}/walkthrough`),
  advanceWalkthroughStep: (labId: number, stage_index: number, step_index: number) =>
    request<{ ok: boolean; completed_at: string }>(`/labs/${labId}/walkthrough/advance`, {
      method: "POST",
      body: JSON.stringify({ stage_index, step_index }),
    }),
  verifyWalkthroughStep: (labId: number, stage_index: number, step_index: number) =>
    request<{ ok: boolean; detail: string; output: string }>(`/labs/${labId}/walkthrough/verify`, {
      method: "POST",
      body: JSON.stringify({ stage_index, step_index }),
    }),
  gradeScenario: (labId: number, answers: Record<string, string>) =>
    request<ScenarioGrade>(`/labs/${labId}/scenario/grade`, { method: "POST", body: JSON.stringify({ answers }) }),
  labPacks: (labId: number) => request<LabPacks>(`/labs/${labId}/packs`),
  runLabVerify: (labId: number, hostnames?: string[], only?: { pack: string; check: string }) => {
    const q = new URLSearchParams();
    for (const h of hostnames ?? []) q.append("hostname", h);
    if (only) {
      q.set("pack", only.pack);
      q.set("check", only.check);
    }
    const qs = q.toString();
    return request<PackVerifyResults>(`/labs/${labId}/verify${qs ? `?${qs}` : ""}`, { method: "POST" });
  },
  /**
   * What LabForge actually does with this CVE: the real curated script for a fully-provisioned
   * one, or the honest stub / notes-only script it would write otherwise. Never fabricated.
   */
  getCveScript: (id: string) => request<CveScript>(`/cves/${encodeURIComponent(id)}/script`),
  generateZip: (
    topology: LabConfig,
    options: { target?: "vagrant" | "docker-compose" } = {},
  ) =>
    requestZip(
      options.target ? `/generate?target=${options.target}` : "/generate",
      {
        topology,
        include_readme: true,
        include_hosts_file: true,
      },
    ),
  getLabHeartbeat: (labId: number) =>
    request<{
      lab_status: string;
      vms: { hostname: string; state: string; ip?: string | null }[];
      log_tail: string[];
      flows: { src_ip: string; dst_ip: string; packets: number; bytes_estimate: number; protocol?: string | null }[];
      captured_at?: string | null;
    }>(`/labs/${labId}/heartbeat`),
  getLabLog: (labId: number, lines = 200) =>
    request<string[]>(`/labs/${labId}/log?lines=${lines}`),
  /** Best-effort live `journalctl -u <service>` tail from inside one guest VM. */
  getNodeLog: (labId: number, hostname: string, service = "hostapd", lines = 100) =>
    request<string[]>(
      `/labs/${labId}/node-log/${encodeURIComponent(hostname)}?service=${encodeURIComponent(service)}&lines=${lines}`,
    ),
  /** Reads the Wazuh dashboard admin password straight off the manager VM
   * (live, via SSH) rather than a log search — the install step that
   * generates it only ever runs once on the VM's first boot, so anything
   * depending on build.log retention can't be relied on to still have it. */
  getWazuhPassword: (labId: number, hostname: string) =>
    request<{ ok: boolean; password: string | null; error: string | null }>(
      `/labs/${labId}/wazuh-password/${encodeURIComponent(hostname)}`,
    ),
  /** Switch a hostapd node to a named demo scenario (open/wep/wpa2/wpa3) and restart hostapd. */
  setWifiScenario: (labId: number, hostname: string, scenario: string) =>
    request<{ ok: boolean; message: string }>(
      `/labs/${labId}/wifi-scenario/${encodeURIComponent(hostname)}?scenario=${encodeURIComponent(scenario)}`,
      { method: "POST" },
    ),
  /** URL for downloading an allowlisted file (today: capture.pcap) out of a guest.
   * Kept for reference/links elsewhere, but prefer `fetchNodeFile` for an actual
   * download button: a bare `<a href>` on this endpoint shows the browser's raw
   * error page on a cold guest (502) instead of a toast. */
  nodeFileUrl: (labId: number, hostname: string, file: string) =>
    `/api/v1/labs/${labId}/node-file/${encodeURIComponent(hostname)}?file=${encodeURIComponent(file)}`,
  /** Fetches an allowlisted guest file as a Blob, throwing ApiError on failure
   * (502 when the guest isn't reachable, 400 for an unlisted file) so callers
   * can show a toast instead of letting the browser navigate to a raw error. */
  fetchNodeFile: async (labId: number, hostname: string, file: string): Promise<Blob> => {
    const response = await fetch(
      `${API_PREFIX}/labs/${labId}/node-file/${encodeURIComponent(hostname)}?file=${encodeURIComponent(file)}`,
      { headers: authHeaders() },
    );
    if (!response.ok) {
      let detail = `${response.status} ${response.statusText}`;
      let code = "request_failed";
      try {
        const body = (await response.json()) as { detail?: string; code?: string };
        if (body.detail) detail = body.detail;
        if (body.code) code = body.code;
      } catch {
        // ignore parse failure
      }
      throw { detail, code } satisfies ApiError;
    }
    return await response.blob();
  },
  getRecentActivity: () =>
    request<
      Array<{
        lab_id: number;
        lab_name: string;
        captured_at: string;
        lab_status: string;
        running_vms: number;
        total_vms: number;
        log_snippet: string | null;
      }>
    >("/labs/activity/recent"),
  labInsights: () => request<LabInsight[]>("/lab-insights"),
  setKeepRunning: (labId: number, on: boolean) =>
    request<LabInsight>(`/lab-insights/${labId}/keep-running`, { method: "POST", body: JSON.stringify({ on }) }),
  idlePolicy: () => request<{ pause_after_minutes: number | null }>("/lab-insights/idle-policy"),
  setIdlePolicy: (pause_after_minutes: number | null) =>
    request<{ pause_after_minutes: number | null }>("/lab-insights/idle-policy", {
      method: "PUT",
      body: JSON.stringify({ pause_after_minutes }),
    }),
  templateDiff: (labId: number) => request<TemplateDiff>(`/lab-insights/${labId}/template-diff`),
  labSheet: (labId: number, hidePasswords: boolean) =>
    request<LabSheetData>(`/lab-insights/${labId}/sheet?hide_passwords=${hidePasswords ? "true" : "false"}`),
  exportBundle: (labId: number, body: { scenarios: boolean; password?: string }) =>
    requestZip(`/lab-insights/${labId}/export-bundle`, body),
  importBundle: async (file: File, password?: string) => {
    const response = await fetch(`${API_PREFIX}/lab-insights/import-bundle`, {
      method: "POST",
      headers: {
        "Content-Type": "application/octet-stream",
        ...authHeaders(),
        ...(password ? { "X-Bundle-Password": password } : {}),
      },
      body: file,
    });
    const data = (await response.json().catch(() => ({}))) as {
      slug?: string;
      name?: string;
      detail?: string | { detail?: string };
    };
    if (!response.ok) {
      const d = data.detail;
      throw { detail: typeof d === "string" ? d : (d?.detail ?? "Could not read that bundle"), code: "bad_bundle" } satisfies ApiError;
    }
    return data as { slug: string; name: string };
  },
  evidenceOptions: (labId: number) => request<EvidenceOption[]>(`/lab-insights/${labId}/evidence-options`),
  evidencePack: (labId: number, body: { include: string[]; hash_files: boolean }) =>
    requestZip(`/lab-insights/${labId}/evidence-pack`, body),
  proveLab: (labId: number) => request<LabProof>(`/labs/${labId}/proof`, { method: "POST", body: "null" }),
  hostAddresses: () => request<{ addresses: HostAddress[] }>("/host/addresses"),
  labGateway: (labId: number) => request<GatewayInfo | VmJoinInfo>(`/labs/${labId}/gateway`),
  labGatewayKey: async (labId: number): Promise<Blob> => {
    const response = await fetch(`${API_PREFIX}/labs/${labId}/gateway/key`, { headers: authHeaders() });
    if (!response.ok) throw { detail: "No key was made for this lab.", code: "no_key" } satisfies ApiError;
    return await response.blob();
  },
  labOwnMachineChecks: async (labId: number): Promise<Blob> => {
    const response = await fetch(`${API_PREFIX}/labs/${labId}/gateway/checks`, { headers: authHeaders() });
    if (!response.ok) throw { detail: "This lab has no checks for your own machine.", code: "no_checks" } satisfies ApiError;
    return await response.blob();
  },
  buildLab: (topology: LabConfig, options: { replace?: boolean; ownMachine?: OwnMachineOptions | null } = {}) =>
    request<{ lab_id: number; workspace_path: string; pid: number | null }>(
      "/labs/build",
      {
        method: "POST",
        body: JSON.stringify({
          topology,
          replace: options.replace ?? false,
          ...(options.ownMachine?.enabled
            ? { own_machine: { ...options.ownMachine, public_key: options.ownMachine.public_key?.trim() || null } }
            : {}),
        }),
      },
    ),
  /**
   * Build, and if a lab with the same name is already running ask before
   * tearing it down and starting over (the API answers 409 lab_exists).
   */
  buildLabConfirmed: async (topology: LabConfig, ownMachine: OwnMachineOptions | null = null) => {
    try {
      return await api.buildLab(topology, { ownMachine });
    } catch (err) {
      const e = err as ApiError;
      if (e?.code !== "lab_exists") throw err;
      const ok =
        typeof window !== "undefined" &&
        window.confirm(
          `${e.detail}\n\nReplace it? The running lab, its containers/VMs and its data will be destroyed first.`,
        );
      if (!ok) throw err;
      return await api.buildLab(topology, { replace: true, ownMachine });
    }
  },
  destroyLab: (labId: number, options: { force?: boolean } = {}) =>
    request<void>(`/labs/${labId}${options.force ? "?force=true" : ""}`, {
      method: "DELETE",
    }),
  buildPreflight: (provider?: string) =>
    request<{
      vagrant_available: boolean;
      vagrant_version?: string | null;
      default_provider?: string | null;
      virtualbox_version?: string | null;
      vmware_available?: boolean;
      vmware_plugin?: boolean | null;
      vmware_utility?: boolean | null;
      hypervisor_present?: boolean | null;
      host_os?: string;
      host_arch?: string;
      host_memory_mb?: number | null;
      provider_problem?: { code: string; message: string } | null;
      provider_warnings?: string[];
      docker_available?: boolean;
      docker_daemon?: boolean;
      docker_version?: string | null;
      compose_version?: string | null;
      compose_supported?: boolean;
      detail?: string | null;
    }>(
      provider
        ? `/labs/build/preflight?provider=${encodeURIComponent(provider)}`
        : "/labs/build/preflight",
    ),
  buildLog: (labId: number, since: number) =>
    request<{ lines: string[]; next_offset: number; bytes_total: number }>(
      `/labs/${labId}/build/log?since=${since}`,
    ),
  buildStatus: (labId: number) =>
    request<BuildStatusPayload>(`/labs/${labId}/build/status`),
  buildStop: (labId: number) =>
    request<BuildStatusPayload>(`/labs/${labId}/build/stop`, { method: "POST" }),
  haltLab: (labId: number) =>
    request<{ id: number; status: string; provider: string }>(`/labs/${labId}/halt`, { method: "POST" }),
  /** VM (Vagrant) labs only — suspends to disk, keeping RAM state for a fast resume. */
  pauseLab: (labId: number) =>
    request<{ id: number; status: string; provider: string }>(`/labs/${labId}/pause`, { method: "POST" }),
  resumeLab: (labId: number) =>
    request<{ id: number; status: string; provider: string }>(`/labs/${labId}/resume`, { method: "POST" }),
  /** Run the setup again on every machine, or on one, and create what is missing. Works like a build. */
  rebuildLab: (labId: number, hostname?: string) =>
    request<{ id: number; status: string; provider: string }>(`/labs/${labId}/rebuild${hostname ? `?hostname=${encodeURIComponent(hostname)}` : ""}`, { method: "POST" }),
  /** Restart one machine, or run its setup again. */
  restartNode: (labId: number, hostname: string) =>
    request<{ hostname: string; action: string }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/restart`, { method: "POST" }),
  reprovisionNode: (labId: number, hostname: string) =>
    request<{ hostname: string; action: string }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/reprovision`, { method: "POST" }),
  runOnNode: (labId: number, hostname: string, command: string) =>
    request<{ exit_code: number; output: string }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/run`, { method: "POST", body: JSON.stringify({ command }) }),
  labGuide: (labId: number) => request<{ guide: LabGuide | null }>(`/labs/${labId}/guide`),
  markGuideStep: (labId: number, id: string, done: boolean) =>
    request<{ done: string[] }>(`/labs/${labId}/guide/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify({ done }) }),
  labEvidence: (labId: number) => request<{ items: EvidenceItem[] }>(`/labs/${labId}/evidence`),
  collectEvidence: (labId: number, host: string, kind: string) =>
    request<EvidenceItem>(`/labs/${labId}/evidence`, { method: "POST", body: JSON.stringify({ host, kind }) }),
  evidenceFileUrl: (labId: number, id: string) => `/api/v1/labs/${labId}/evidence/${encodeURIComponent(id)}/file`,
  templateParams: (id: string) => request<{ params: TemplateParam[] }>(`/templates/${encodeURIComponent(id)}/params`),
  renderTemplate: (id: string, values: Record<string, unknown>) =>
    request<{ topology: LabConfig; estimate: LaunchEstimate }>(`/templates/${encodeURIComponent(id)}/render`, { method: "POST", body: JSON.stringify({ values }) }),
  importParse: (text: string) => request<{ kind: string; machines: ImportedMachine[] }>("/import/parse", { method: "POST", body: JSON.stringify({ text }) }),
  certs: () => request<CertsOverview>("/certs"),
  issueCert: (domain: string, machine: string | null) =>
    request<{ certificate: CertRow; ca: CaInfo }>("/certs/issue", { method: "POST", body: JSON.stringify({ domain, machine }) }),
  launchEstimate: (topology: LabConfig) =>
    request<LaunchEstimate>("/generate/estimate", { method: "POST", body: JSON.stringify({ topology }) }),
  liveEditPlan: (labId: number, topology: LabConfig) =>
    request<LivePlan>(`/labs/${labId}/live-edit/plan`, { method: "POST", body: JSON.stringify(topology) }),
  plant: (labId: number) => request<PlantReading>(`/labs/${labId}/plant`),
  plantCommand: (labId: number, body: { pump?: boolean; valve?: number }) => request<PlantReading>(`/labs/${labId}/plant/command`, { method: "POST", body: JSON.stringify(body) }),
  plantReset: (labId: number) => request<PlantReading>(`/labs/${labId}/plant/reset`, { method: "POST" }),
  castOf: (labId: number, id: string) =>
    request<{ host: string; collected: number; width: number; height: number; events: Array<[number, "o", string]> }>(`/labs/${labId}/evidence/${encodeURIComponent(id)}/cast`),
  captureEdge: (labId: number, host: string, body: { filter: string; seconds: number; peer?: string }) =>
    request<EvidenceItem>(`/labs/${labId}/nodes/${encodeURIComponent(host)}/capture`, { method: "POST", body: JSON.stringify(body) }),
  deleteEvidence: (labId: number, id: string) => request<{ deleted: boolean }>(`/labs/${labId}/evidence/${encodeURIComponent(id)}`, { method: "DELETE" }),
  labJournal: (labId: number) => request<{ entries: JournalEntry[] }>(`/labs/${labId}/journal`),
  createJournal: (labId: number, body: JournalDraft) => request<JournalEntry>(`/labs/${labId}/journal`, { method: "POST", body: JSON.stringify(body) }),
  updateJournal: (labId: number, id: string, body: JournalDraft) =>
    request<JournalEntry>(`/labs/${labId}/journal/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(body) }),
  deleteJournal: (labId: number, id: string) => request<{ deleted: boolean }>(`/labs/${labId}/journal/${encodeURIComponent(id)}`, { method: "DELETE" }),
  journalExportUrl: (labId: number) => `/api/v1/labs/${labId}/journal/export`,
  tabletops: () => request<{ tabletops: TabletopSummary[] }>("/tabletops"),
  tabletop: (id: string) => request<Tabletop>(`/tabletops/${id}`),
  createTabletop: (b: TabletopDraft) => request<Tabletop>("/tabletops", { method: "POST", body: JSON.stringify(b) }),
  saveTabletop: (id: string, b: TabletopDraft) => request<Tabletop>(`/tabletops/${id}`, { method: "PUT", body: JSON.stringify(b) }),
  deleteTabletop: (id: string) => request<void>(`/tabletops/${id}`, { method: "DELETE" }),
  startTabletop: (id: string) => request<Tabletop>(`/tabletops/${id}/start`, { method: "POST" }),
  endTabletop: (id: string) => request<Tabletop>(`/tabletops/${id}/end`, { method: "POST" }),
  sendTabletopMessage: (id: string, message_id: string) => request<Tabletop>(`/tabletops/${id}/send`, { method: "POST", body: JSON.stringify({ message_id }) }),
  reorderTabletop: (id: string, order: string[]) => request<Tabletop>(`/tabletops/${id}/reorder`, { method: "POST", body: JSON.stringify({ order }) }),
  addTabletopDecision: (id: string, text: string) => request<Tabletop>(`/tabletops/${id}/decisions`, { method: "POST", body: JSON.stringify({ text }) }),
  tabletopNotesUrl: (id: string) => `/api/v1/tabletops/${id}/notes.md`,
  bundledTabletops: () => request<{ bundled: BundledTabletop[] }>("/tabletops/bundled"),
  cloneBundledTabletop: (slug: string) => request<Tabletop>("/tabletops/bundled/clone", { method: "POST", body: JSON.stringify({ slug }) }),
  bundledWorkshops: () => request<{ bundled: BundledWorkshop[] }>("/workshops/bundled"),
  cloneBundledWorkshop: (slug: string) => request<{ id: string; name: string; items: WorkshopItem[] }>("/workshops/bundled/clone", { method: "POST", body: JSON.stringify({ slug }) }),
  coverage: (p: { lab?: number; scenario?: string }) => {
    const qs = new URLSearchParams();
    if (p.lab) qs.set("lab_id", String(p.lab));
    if (p.scenario) qs.set("scenario", p.scenario);
    return request<CoveragePayload>(`/coverage?${qs.toString()}`);
  },
  labChaos: (labId: number) => request<ChaosPlan>(`/labs/${labId}/chaos`),
  saveChaos: (labId: number, steps: ChaosStepInput[]) => request<ChaosPlan>(`/labs/${labId}/chaos`, { method: "PUT", body: JSON.stringify({ steps }) }),
  startChaos: (labId: number) => request<ChaosPlan>(`/labs/${labId}/chaos/start`, { method: "POST" }),
  stopChaos: (labId: number) => request<ChaosPlan>(`/labs/${labId}/chaos/stop`, { method: "POST" }),
  auditLog: (p: { action?: string; since?: string }) => {
    const qs = new URLSearchParams();
    if (p.action) qs.set("action", p.action);
    if (p.since) qs.set("since", p.since);
    return request<AuditPayload>(`/audit?${qs.toString()}`);
  },
  auditExportUrl: (p: { action?: string; since?: string }) => {
    const qs = new URLSearchParams();
    if (p.action) qs.set("action", p.action);
    if (p.since) qs.set("since", p.since);
    return `/api/v1/audit/export.csv?${qs.toString()}`;
  },
  healthChecks: () => request<HealthOverview>("/health-checks"),
  healthRunAll: () => request<HealthBatch>("/health-checks/run", { method: "POST" }),
  healthRunOne: (templateId: string) =>
    request<HealthBatch>(`/health-checks/templates/${encodeURIComponent(templateId)}/run`, { method: "POST" }),
  healthSchedule: (runAt: string, enabled: boolean) =>
    request<{ run_at: string; enabled: boolean }>("/health-checks/schedule", { method: "PUT", body: JSON.stringify({ run_at: runAt, enabled }) }),
  healthRuns: (templateId: string) => request<{ runs: HealthRun[] }>(`/health-checks/templates/${encodeURIComponent(templateId)}/runs`),
  healthRun: (runId: number) => request<HealthRunDetail>(`/health-checks/runs/${runId}`),
  hostProviders: (recheck = false) => request<{ providers: HostProvider[] }>(`/host/providers${recheck ? "?recheck=true" : ""}`),
  localImages: () =>
    request<{
      root: string;
      exists: boolean;
      count: number;
      total_bytes: number;
      kinds: Record<string, Array<{ kind: string; name: string; path: string; size_bytes: number; size_mb: number; modified: number }>>;
    }>("/images/local"),
  refreshLocalImages: () =>
    request<{
      root: string;
      exists: boolean;
      count: number;
      total_bytes: number;
      kinds: Record<string, Array<{ kind: string; name: string; path: string; size_bytes: number; size_mb: number; modified: number }>>;
    }>("/images/local/refresh", { method: "POST" }),
  labHealthDetail: (labId: number) => request<LabHealthDetail>(`/labs/${labId}/health-detail`),
  cleanupList: () => request<CleanupList>("/cleanup"),
  cleanupRemove: (ids: string[]) =>
    request<{ removed: string[]; skipped: Array<{ id: string; why: string }> }>("/cleanup/remove", { method: "POST", body: JSON.stringify({ ids }) }),
  selftest: () => request<SelfTest>("/selftest"),
  startSelftest: () => request<SelfTest>("/selftest", { method: "POST" }),
  workshops: () => request<{ workshops: WorkshopSummary[] }>("/workshops"),
  workshop: (id: string) => request<Workshop>(`/workshops/${id}`),
  saveWorkshop: (b: WorkshopDraft, id?: string) =>
    request<Workshop>(id ? `/workshops/${id}` : "/workshops", { method: id ? "PUT" : "POST", body: JSON.stringify(b) }),
  deleteWorkshop: (id: string) => request<void>(`/workshops/${id}`, { method: "DELETE" }),
  checkWorkshop: (id: string) => request<WorkshopCheck>(`/workshops/${id}/check`),
  warmWorkshop: (id: string) => request<{ queued: string[] }>(`/workshops/${id}/warm`, { method: "POST" }),
  doctorBackend: () => request<DoctorBackend>("/doctor/backend"),
  doctorMetrics: () => request<DoctorMetrics>("/doctor/metrics"),
  /** Atomic tests that run on a platform. */
  atomicCatalog: (platform: string, q: string) =>
    request<{ tests: AtomicTest[] }>(`/labs/atomics/catalog?platform=${encodeURIComponent(platform)}&q=${encodeURIComponent(q)}`),
  runAtomic: (labId: number, hostname: string, body: { test_id: string; inputs: Record<string, string>; cleanup: boolean }) =>
    request<AtomicRun>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/atomic`, { method: "POST", body: JSON.stringify(body) }),
  atomicHistory: (labId: number, hostname: string) =>
    request<{ runs: AtomicRun[] }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/atomic/history`),
  /** Running processes on one machine, busiest first. */
  nodeProcesses: (labId: number, hostname: string) =>
    request<{ hostname: string; processes: ProcessRow[] }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/processes`),
  nodeTriageUrl: (labId: number, hostname: string) => `/api/v1/labs/${labId}/nodes/${encodeURIComponent(hostname)}/triage`,
  /** Fault kinds you can inject, and the faults running now by machine. */
  labFaults: (labId: number) =>
    request<{ kinds: FaultKind[]; active: Record<string, ActiveFault[]> }>(`/labs/${labId}/faults`),
  injectFault: (labId: number, hostname: string, body: { kind: string; value?: string | null; seconds: number }) =>
    request<ActiveFault>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/faults`, { method: "POST", body: JSON.stringify(body) }),
  undoFaults: (labId: number, hostname: string) =>
    request<{ hostname: string; undone: number }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/faults`, { method: "DELETE" }),
  /** Snapshots of one machine, or of the whole lab when `hostname` is "*". `memory` is true when a snapshot also keeps running memory (VMs). */
  nodeSnapshots: (labId: number, hostname: string) =>
    request<{ snapshots: Array<{ name: string; created: string; machines?: number }>; memory: boolean; total?: number }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/snapshots`),
  compareSnapshots: (labId: number, hostname: string, before: string, after: string) =>
    request<SnapshotDiff>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/snapshots/compare?before=${encodeURIComponent(before)}&after=${encodeURIComponent(after)}`),
  takeSnapshot: (labId: number, hostname: string, name: string) =>
    request<{ name: string }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/snapshots`, { method: "POST", body: JSON.stringify({ name }) }),
  restoreSnapshot: (labId: number, hostname: string, name: string) =>
    request<{ name: string }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/snapshots/restore`, { method: "POST", body: JSON.stringify({ name }) }),
  deleteSnapshot: (labId: number, hostname: string, name: string) =>
    request<{ name: string }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/snapshots/${encodeURIComponent(name)}`, { method: "DELETE" }),
  /** Destroy one machine and take it out of the lab. */
  removeNode: (labId: number, hostname: string) =>
    request<{ hostname: string; action: string }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}`, { method: "DELETE" }),
  /** Put a small file on a machine. */
  uploadNodeFile: (labId: number, hostname: string, body: { directory: string; name: string; content_base64: string }) =>
    request<{ hostname: string; path: string }>(`/labs/${labId}/nodes/${encodeURIComponent(hostname)}/files`, { method: "POST", body: JSON.stringify(body) }),
  nodeDownloadUrl: (labId: number, hostname: string, path: string) =>
    `/api/v1/labs/${labId}/nodes/${encodeURIComponent(hostname)}/file?path=${encodeURIComponent(path)}`,
  labLoad: (labId: number) => request<{ machines: Record<string, { cpu: number; ram: number }>; available: boolean }>(`/labs/${labId}/load`),
  labEvents: (labId: number) => request<{ events: LabEvent[]; restarts: Record<string, number> }>(`/labs/${labId}/events`),
  /** Per-VM lifecycle — Vagrant labs only, one machine at a time, the rest of the lab untouched. */
  startNode: (labId: number, hostname: string) =>
    request<{ hostname: string; action: string }>(
      `/labs/${labId}/nodes/${encodeURIComponent(hostname)}/start`,
      { method: "POST" },
    ),
  stopNode: (labId: number, hostname: string) =>
    request<{ hostname: string; action: string }>(
      `/labs/${labId}/nodes/${encodeURIComponent(hostname)}/stop`,
      { method: "POST" },
    ),
  pauseNode: (labId: number, hostname: string) =>
    request<{ hostname: string; action: string }>(
      `/labs/${labId}/nodes/${encodeURIComponent(hostname)}/pause`,
      { method: "POST" },
    ),
  resumeNode: (labId: number, hostname: string) =>
    request<{ hostname: string; action: string }>(
      `/labs/${labId}/nodes/${encodeURIComponent(hostname)}/resume`,
      { method: "POST" },
    ),
  buildPhases: (labId: number) =>
    request<BuildPhasesPayload>(`/labs/${labId}/build/phases`),
  getLabTopology: (labId: number) =>
    request<LabConfig>(`/labs/${labId}/topology`),
  listStoredTopologies: () =>
    request<
      Array<{ slug: string; name: string; description?: string | null; updated_at: string }>
    >("/topologies"),
  getStoredTopology: (slug: string) =>
    request<LabConfig>(`/topologies/${slug}`),
};

export interface BuildStatusPayload {
  phase: "running" | "succeeded" | "failed" | "aborted" | "unknown";
  exit_code: number | null;
  finished_at: string | null;
  pid: number | null;
}

export type BuildPhase =
  | "defined"
  | "downloading"
  | "importing"
  | "booting"
  | "network"
  | "provisioning"
  | "ready"
  | "failed";

export interface BuildPhasesPayload {
  per_vm: Record<string, BuildPhase>;
  overall: "running" | "succeeded" | "failed" | "aborted" | "unknown";
}

export interface FirewallRuleGroup {
  what: string;
  from: string[];
}

export interface FirewallMachine {
  id: string;
  hostname: string;
  /** enforced: gets rules. open: attacker, left open. off: enforcement is off or unsupported. */
  state: "enforced" | "open" | "off";
  accepts: FirewallRuleGroup[];
  blocks: FirewallRuleGroup[];
  nothing_allowed: boolean;
}

export interface FirewallRules {
  enforce: boolean;
  provider: string;
  machines: FirewallMachine[];
  /** edge id → "db01 accepts tcp/3306 from web01" */
  edges: Record<string, string>;
}

export interface SubnetPlan {
  zones: { zone_id: string; label: string; cidr: string; router: string | null; gateway: string | null }[];
  /** zone id → the next unused address in its CIDR */
  free: Record<string, string | null>;
  /** machine id → the separate-network zone it sits in, if any */
  zone_of: Record<string, string | null>;
  /** The next unused address on the lab network, outside separate zones */
  lab_free: string | null;
}

export interface NodePackSuggestion {
  pack_id: string;
  params: Record<string, unknown>;
  how: "cve" | "role";
  fidelity: PackFidelity;
  title: string;
  detail: string;
}

export type CveCoverageKind = "real" | "equivalent" | "evidence" | "notes" | "none";

export interface CveCoverage {
  cve_id: string;
  title: string;
  coverage: CveCoverageKind;
  packs: {
    id: string;
    title: string;
    version: string;
    fidelity: PackFidelity;
    description: string;
    checks: number;
    telemetry: string[];
  }[];
  templates: string[];
}

export interface LabGuide {
  title: string;
  steps: Array<{ id: string; title: string; body: string; hint: string; commands: Array<{ host: string; command: string }> }>;
  done: string[];
}

export interface EvidenceItem {
  id: string;
  host: string;
  kind: string;
  item: string;
  file: string;
  size: number;
  sha256: string;
  /** Seconds since 1970. */
  collected: number;
  status: "ready";
}

export interface JournalDraft {
  title: string;
  body: string;
  machine: string | null;
  techniques: string[];
}

export interface JournalEntry extends JournalDraft {
  id: string;
  created: number;
  updated: number;
}

export interface AtomicTest {
  id: string;
  technique: string;
  technique_name: string;
  name: string;
  description: string;
  platforms: string[];
  executor: string;
  elevation: boolean;
  inputs: Array<{ name: string; description: string; default: string }>;
  command: string;
  cleanup: string;
}

export interface AtomicRun {
  id: string;
  host: string;
  test_id: string;
  technique: string;
  name: string;
  command: string;
  exit_code: number;
  output: string;
  cleaned_up: boolean | null;
  /** Seconds since 1970. */
  started: number;
  detection: {
    state: "waiting" | "detected" | "not-detected" | "no-source";
    alerts: Array<{ rule_id: string; description: string; level: number }>;
    other_alerts?: number;
    why?: { cause: string; message: string };
  };
}

export interface ProcessRow {
  pid: number;
  ppid: number;
  user: string;
  cpu: number;
  mem: number;
  elapsed: string;
  command: string;
}

export interface FaultKind {
  id: string;
  label: string;
  summary: string;
  param: string | null;
  param_label: string;
  default: string;
}

export interface ActiveFault {
  id: string;
  kind: string;
  label: string;
  param: string;
  /** Seconds since 1970. */
  started: number;
  ends: number;
}

export interface LabEvent {
  at: string;
  kind: "up" | "down" | "healed" | "lab" | "detection";
  machine: string | null;
  title: string;
  detail: string;
}

export interface SnapshotDiff {
  host: string;
  before: string;
  after: string;
  files: { added: string[]; removed: string[]; modified: string[] };
  users: { added: string[]; removed: string[] };
  summary: { added: number; removed: number; modified: number; users_added: number };
  ioc: string;
}

export interface PlantReading {
  level: number;
  flow: number;
  pressure: number;
  pump: boolean;
  valve: number;
  mode: "auto" | "manual";
  alarms: string[];
  under_attack: boolean;
  forced_by: string | null;
}

export interface LivePlan {
  added: Array<{ id: string; hostname: string; action: string }>;
  removed: Array<{ id: string; hostname: string; action: string }>;
  changed: Array<{ id: string; hostname: string; fields: string[]; action: string }>;
  edges: { added: string[]; removed: string[]; changed: string[] };
  edges_need_firewall_update: boolean;
  empty: boolean;
  needs_rebuild: boolean;
}

export interface LaunchEstimate {
  machines: Array<{ hostname: string; os: string; ram_mb: number; download_gb: number; disk_gb: number; minutes: number; golden: string | null }>;
  /** Golden images on this computer that fit machines in the lab, with the machines each would speed up. */
  golden_options: Array<{ name: string; os: string; machines: string[] }>;
  golden_in_use: boolean;
  download_gb: number;
  disk_gb: number;
  ram_mb: number;
  minutes: number;
  host: { ram_total_mb: number | null; disk_free_gb: number | null };
  ram_basis: "installed" | "docker";
  over_capacity: boolean;
  over_ram: boolean;
  over_disk: boolean;
  suggestions: string[];
  cache_checked: boolean;
}

export interface TopologyVersionRow {
  id: number;
  summary: string;
  label: string;
  created_at: string;
}

export interface TabletopMessage {
  id?: string;
  title: string;
  body: string;
  /** Seconds after the exercise starts. */
  at: number;
}

export interface TabletopDraft {
  title: string;
  description: string;
  messages: TabletopMessage[];
  prompts: string[];
}

export interface TabletopSummary {
  id: string;
  title: string;
  description: string;
  messages: number;
  created: number;
  status: "draft" | "running" | "finished";
}

export interface BundledTabletop {
  slug: string;
  title: string;
  description: string;
  messages: number;
  prompts: number;
}

export interface Tabletop {
  id: string;
  title: string;
  description: string;
  prompts: string[];
  messages: Array<TabletopMessage & { id: string }>;
  created: number;
  run: { status: "running" | "finished"; started: number; ended: number | null; sent: Array<{ message: string; at: number }>; decisions: Array<{ at: number; text: string }> } | null;
}

export interface CoverageTechnique {
  technique: string;
  name: string;
  status: "detected" | "missed" | "not-run";
  scenarios: Array<{ id: string; title: string; step: string }>;
  tests: string[];
  rules: Array<{ lab: string; rule_id: string | null; description: string | null; level: number | null }>;
  why?: { cause: string; message: string } | null;
  runs: number;
  last_run: number | null;
}

export interface CoveragePayload {
  columns: Array<{ id: string; label: string; techniques: CoverageTechnique[] }>;
  counts: { detected: number; missed: number; "not-run": number };
  scenarios: Array<{ id: string; title: string }>;
  labs: Array<{ id: number; name: string }>;
}

export interface ChaosStepInput {
  id?: string;
  /** Seconds after the plan starts. */
  at: number;
  host: string;
  kind: string;
  value: string | null;
  /** Undo after this many seconds. */
  seconds: number;
}

export interface ChaosStepState {
  state: "waiting" | "done" | "failed" | "skipped";
  error?: string;
}

export interface ChaosPlan {
  steps: Array<ChaosStepInput & { id: string }>;
  run: { state: "running" | "finished" | "stopped" | "interrupted"; started: number; steps: Record<string, ChaosStepState> } | null;
}

export interface AuditRow {
  id: number;
  at: string;
  action: string;
  label: string;
  target: string;
  details: string;
  lab_id: number | null;
  source_ip: string;
  raw: Record<string, unknown>;
}

export interface AuditPayload {
  events: AuditRow[];
  actions: Array<{ id: string; label: string }>;
}

export type RoleFidelity = "real" | "stand-in" | "label-only";
export interface RoleCard {
  id: string;
  name: string;
  category: string;
  systems: string[];
  source: string;
  description: string;
  templates: number;
  /** How honestly the role delivers what its name claims (C-a): the most
   *  honest level it reaches on any platform it supports. */
  fidelity: RoleFidelity;
  /** Per-platform fidelity: a role can be real on one OS and a marker or
   *  stand-in on another (e.g. AD DS is real on Windows, a marker on Linux). */
  fidelity_by_system: Partial<Record<string, RoleFidelity>>;
}
export interface RolesPayload {
  roles: RoleCard[];
  categories: string[];
  problems: string[];
  folder: string;
}
export interface RoleDetail extends RoleCard {
  parameters: string[];
  files: Array<{ name: string; content: string }>;
  used_in: string[];
  path: string | null;
}

export interface TemplateParam {
  id: string;
  label: string;
  kind: "number" | "boolean";
  min?: number;
  max?: number;
  default: number | boolean;
  hint: string;
}

export interface VulhubEntry {
  path: string;
  product: string;
  cves: string[];
  fidelity: string;
  status: "ready" | "review" | "unsupported";
  reason: string;
  ports: number[];
}
export interface VulhubScan {
  entries: VulhubEntry[];
  counts: { ready: number; review: number; unsupported: number };
}

export interface CaInfo { name: string; expires: string; sha256: string }
export interface CertRow { domain: string; machine: string | null; expires: string; status: "valid" | "expires_soon" | "expired" }
export interface CertsOverview { ca: CaInfo | null; issued: CertRow[] }

export type HealthStatus = "healthy" | "failing" | "slow" | "running";
export interface HealthRun {
  id: number;
  template_id: string;
  template_name: string;
  trigger: string;
  started_at: string;
  finished_at: string | null;
  duration_s: number;
  status: HealthStatus;
  passed: number;
  total: number;
  reason: string;
}
export interface HealthRunDetail extends HealthRun {
  steps: { name: string; state: "done" | "fail" | "skipped"; detail: string; seconds: number }[];
  log: string;
}
export interface HealthBatch {
  running: boolean;
  total?: number;
  done?: number;
  current?: string | null;
}
export interface HealthOverview {
  schedule: { run_at: string; enabled: boolean; next_run: string | null };
  batch: HealthBatch;
  healthy: number;
  checked: number;
  templates: { template_id: string; template_name: string; last: HealthRun | null; history: HealthStatus[] }[];
}
export interface DoctorBackend {
  database: { engine: string; version: string | null; size_bytes: number | null };
  builds: { running: number; queued: number };
  workers: { name: string; seconds_ago: number }[];
}
export interface DoctorMetrics {
  window_s: number;
  requests: number;
  latency_median_ms: number | null;
  latency_p95_ms: number | null;
  error_rate: number | null;
  build_start_ms: number | null;
  uptime_s: number;
  slowest: { at: number; method: string; path: string; status: number; ms: number }[];
}

export interface LabInsight {
  id: number;
  machines: number | null;
  network_cidr: string | null;
  template: {
    id: string;
    name: string;
    version: string;
    latest_version: string;
    update_available: boolean;
  } | null;
  eval_expiry: {
    expires_at: string;
    days_left: number;
    expired: boolean;
    show: boolean;
    machines: { hostname: string; os: string }[];
  } | null;
  keep_running: boolean;
  pauses_in_minutes: number | null;
}
export interface TemplateDiffMachine {
  hostname: string;
  ip: string;
  label: string;
  os: string;
  state: "added" | "changed" | "removed" | null;
}
export interface TemplateDiff {
  lab_id: number;
  lab_name: string;
  template: NonNullable<LabInsight["template"]>;
  old_machines: TemplateDiffMachine[];
  new_machines: TemplateDiffMachine[];
  changes: { machine: string; type: "added" | "changed" | "removed"; text: string }[];
}
export interface LabSheetData {
  name: string;
  description: string;
  network_cidr: string;
  date: string;
  hide_passwords: boolean;
  machines: {
    hostname: string;
    ip: string;
    os: string;
    role: string;
    username: string;
    password: string | null;
  }[];
  connections: { from: string; to: string; port: number | null; protocol: string }[];
  service_urls: { label: string; url: string }[];
  scenario: { id: string; title: string; briefing: string } | null;
}
export interface EvidenceOption {
  id: string;
  label: string;
  count: number;
  size: number;
}
export { request as apiRequest };


export interface HostProvider {
  id: "docker" | "virtualbox" | "vmware" | "libvirt";
  name: string;
  usable: boolean;
  recommended: boolean;
  code: string | null;
  reason: string | null;
  fix: string | null;
}

export interface LabHealthService {
  service: string;
  state: string;
  health: string | null;
  status: "ready" | "starting" | "slow" | "unhealthy" | "stopped" | "paused";
  message: string;
  elapsed_min: number | null;
  usual_min: [number, number] | null;
  remaining_min: number | null;
  logs: string[];
}

export interface LabHealthDetail {
  kind: "docker" | "vm";
  services: LabHealthService[];
  counts: Record<string, number>;
}

export interface CleanupItem {
  id: string;
  kind: "snapshot" | "image" | "workspace";
  label: string;
  detail: string;
  size: string;
  removable: boolean;
  why_not?: string;
}

export interface CleanupList {
  items: CleanupItem[];
  removable: number;
}

export interface SelfTestStep {
  id: string;
  title: string;
  status: "pending" | "ok" | "fail" | "skipped";
  detail: string;
  seconds: number | null;
}

export interface SelfTest {
  running: boolean;
  ok: boolean | null;
  started: number | null;
  finished: number | null;
  steps: SelfTestStep[];
}

export interface WorkshopItem {
  kind: "template" | "topology";
  ref: string;
}

export interface WorkshopDraft {
  name: string;
  items: WorkshopItem[];
}

export interface WorkshopSummary {
  id: string;
  name: string;
  labs: number;
}

export interface BundledWorkshop {
  slug: string;
  name: string;
  description: string;
  labs: number;
}

export interface Workshop extends WorkshopDraft {
  id: string;
}

export interface WorkshopCheck {
  id: string;
  name: string;
  labs: Array<WorkshopItem & { name: string; machines?: number; ram_mb?: number; disk_gb?: number; download_mb?: number; error: string | null }>;
  totals: { machines: number; ram_mb: number; disk_gb: number };
  host: { ram_total_mb?: number | null; disk_free_gb?: number | null };
  ram_basis: "installed" | "docker";
  fits_together: boolean | null;
  fits_one_at_a_time: boolean | null;
  disk_ok: boolean | null;
  engine_known: boolean;
  missing_images: string[];
  download_mb: number;
  has_errors: boolean;
}
