/** Settings sub-pages: sources, API tokens and webhooks, limits, notifications, storage, providers. */
import { apiRequest as request } from "@/lib/api/client";

export type Signature = "none" | "unsigned" | "signed" | "bad";
export interface SourceCounts {
  templates: number;
  roles: number;
  scenarios: number;
  packs: number;
}
export interface LocalSource {
  id: number;
  name: string;
  path: string;
  branch: string;
  enabled: boolean;
  require_signed: boolean;
  signature: Signature;
  signer: string;
  state: "ok" | "bad" | "unsigned_blocked" | "missing";
  problem: string;
  loaded: boolean;
  counts: SourceCounts;
  last_sync_at: string | null;
}

export interface TokenRow {
  id: number;
  name: string;
  hint: string;
  scopes: string[];
  state: "active" | "revoked" | "expired";
  created_at: string | null;
  last_used_at: string | null;
  expires_at: string | null;
}
export interface TokenList {
  tokens: TokenRow[];
  scopes: { id: string; label: string }[];
  expiries: string[];
  enforced: boolean;
}
export interface Delivery {
  id: number;
  at: string;
  event: string;
  status: number | null;
  ok: boolean;
  error: string;
  duration_ms: number;
  request: string;
  response: string;
}
export interface WebhookRow {
  id: number;
  url: string;
  events: string[];
  enabled: boolean;
  last_delivery: Delivery | null;
}
export interface EventItem {
  id: number;
  at: string;
  event: string;
  title: string;
  detail: string;
  lab_id: number | null;
  link: string;
  read: boolean;
}

export interface Quota {
  max_labs: number | null;
  max_machines: number | null;
  max_cpu: number | null;
  max_ram_gb: number | null;
  max_disk_gb: number | null;
}
export interface Limits {
  idle: { enabled: boolean; minutes: number; delete_stopped_days: number | null; exclude_lab_ids: number[] };
  quota: Quota;
}
export interface LimitsResponse extends Limits {
  labs: { id: number; name: string }[];
}

export type Matrix = Record<string, Record<"in_app" | "desktop" | "webhook" | "email", boolean>>;
export interface NotificationsResponse {
  items: EventItem[];
  unread: number;
  matrix: Matrix;
  events: { key: string; label: string; event: string; emitted: boolean }[];
}

export interface StorageItem {
  id: string;
  name: string;
  size_bytes: number;
  last_used: string | null;
  in_use_by: string[];
  removable: boolean;
  manage: string | null;
}
export interface StorageCategory {
  id: string;
  label: string;
  size_bytes: number;
  items: StorageItem[];
}
export interface StorageReport {
  used_bytes: number;
  disk_total_bytes: number;
  categories: StorageCategory[];
}
export interface RemoveResult {
  removed: string[];
  failed: { id: string; error: string }[];
  freed_bytes: number;
}

export interface ProviderRow {
  id: string;
  name: string;
  kind: "local" | "remote";
  status: "installed" | "not_found" | "not_built";
  version: string;
}

/** Deleted LabForge machines that VMware Workstation still lists. */
export interface VmwareList {
  supported: boolean;
  open: boolean;
  total: number;
  dead: number;
}

const json = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const hub = {
  sources: () => request<{ sources: LocalSource[] }>("/sources"),
  addSource: (b: { path: string; name?: string; require_signed: boolean }) => request<LocalSource>("/sources", json(b)),
  editSource: (id: number, b: Partial<Pick<LocalSource, "name" | "enabled" | "require_signed">>) =>
    request<LocalSource>(`/sources/${id}`, { method: "PATCH", body: JSON.stringify(b) }),
  syncSource: (id: number) => request<LocalSource>(`/sources/${id}/sync`, json(null)),
  removeSource: (id: number) => request<void>(`/sources/${id}`, { method: "DELETE" }),

  tokens: () => request<TokenList>("/api-access/tokens"),
  createToken: (b: { name: string; scopes: string[]; expires: string }) =>
    request<TokenRow & { token: string }>("/api-access/tokens", json(b)),
  revokeToken: (id: number) => request<TokenRow>(`/api-access/tokens/${id}`, { method: "DELETE" }),
  webhooks: () => request<{ webhooks: WebhookRow[]; events: string[]; emitted: string[] }>("/api-access/webhooks"),
  addWebhook: (b: { url: string; events: string[] }) => request<WebhookRow>("/api-access/webhooks", json(b)),
  editWebhook: (id: number, b: { enabled?: boolean; events?: string[] }) =>
    request<WebhookRow>(`/api-access/webhooks/${id}`, { method: "PATCH", body: JSON.stringify(b) }),
  deleteWebhook: (id: number) => request<void>(`/api-access/webhooks/${id}`, { method: "DELETE" }),
  testWebhook: (id: number) => request<Delivery>(`/api-access/webhooks/${id}/test`, json(null)),
  deliveries: (id: number) => request<{ deliveries: Delivery[] }>(`/api-access/webhooks/${id}/deliveries`),
  events: (limit = 50) => request<{ events: EventItem[] }>(`/events?limit=${limit}`),

  limits: () => request<LimitsResponse>("/limits"),
  saveLimits: (b: Limits) => request<Limits>("/limits", { method: "PUT", body: JSON.stringify(b) }),

  notifications: () => request<NotificationsResponse>("/notifications"),
  markRead: () => request<{ marked: number }>("/notifications/read", json(null)),
  saveMatrix: (matrix: Matrix) =>
    request<{ matrix: Matrix }>("/notifications/settings", { method: "PUT", body: JSON.stringify({ matrix }) }),

  storage: () => request<StorageReport>("/storage"),
  removeStorage: (ids: string[]) => request<RemoveResult>("/storage/remove", json({ ids })),

  vmwareList: () => request<VmwareList>("/providers/vmware/list"),
  cleanVmwareList: () => request<{ removed: number; folder: string }>("/providers/vmware/list/clean", json(null)),
  providers: () => request<{ providers: ProviderRow[] }>("/providers"),
  testProvider: (id: string) => request<{ id: string; ok: boolean; message: string }>(`/providers/${id}/test`, json(null)),
};
