import type {
  AppSettings,
  AppSettingsUpdate,
  Login,
  NetworkDefaults,
} from "@/lib/api/client";

/** What the Settings form edits before Save. Strings stay strings so half typed values survive. */
export interface SettingsDraft {
  profile_name: string;
  profile_initials: string;
  workspace_name: string;
  provider: NetworkDefaults["provider"];
  cidr: string;
  gateway: string;
  dns: string;
  subnet_size: string;
  first_host: string;
  fallback: Login;
  /** Only the types the user changed. */
  by_type: Record<string, Login>;
  generate_strong: boolean;
  /** A new NVD key typed in. Empty means keep what the server has. */
  nvd_input: string;
  nvd_clear: boolean;
}

export type RowSource = "custom" | "builtin" | "fallback";

export function draftFromSettings(s: AppSettings): SettingsDraft {
  return {
    profile_name: s.profile_name,
    profile_initials: s.profile_initials ?? "",
    workspace_name: s.workspace_name,
    provider: s.network_defaults.provider,
    cidr: s.network_defaults.cidr,
    gateway: s.network_defaults.gateway,
    dns: s.network_defaults.dns.join(", "),
    subnet_size: String(s.network_defaults.subnet_size),
    first_host: String(s.network_defaults.first_host),
    fallback: { ...s.credential_defaults.fallback },
    by_type: Object.fromEntries(
      Object.entries(s.credential_defaults.by_type).map(([k, v]) => [
        k,
        { ...v },
      ]),
    ),
    generate_strong: s.credential_defaults.generate_strong === true,
    nvd_input: "",
    nvd_clear: false,
  };
}

export function parseDns(text: string): string[] {
  return text
    .split(/[\s,]+/)
    .map((x) => x.trim())
    .filter(Boolean);
}

const same = (a: Login, b: Login): boolean =>
  a.username === b.username && a.password === b.password;

/** Number of separate edits waiting to be saved. Drives the "N unsaved changes" bar. */
export function countChanges(d: SettingsDraft, s: AppSettings): number {
  const n = s.network_defaults;
  let c = 0;
  if (d.profile_name !== s.profile_name) c++;
  if (d.profile_initials !== (s.profile_initials ?? "")) c++;
  if (d.workspace_name !== s.workspace_name) c++;
  if (d.provider !== n.provider) c++;
  if (d.cidr !== n.cidr) c++;
  if (d.gateway !== n.gateway) c++;
  if (parseDns(d.dns).join(",") !== n.dns.join(",")) c++;
  if (d.subnet_size !== String(n.subnet_size)) c++;
  if (d.first_host !== String(n.first_host)) c++;
  if (!same(d.fallback, s.credential_defaults.fallback)) c++;
  const saved = s.credential_defaults.by_type;
  for (const t of new Set([...Object.keys(d.by_type), ...Object.keys(saved)])) {
    const a = d.by_type[t];
    const b = saved[t];
    if (!a || !b || !same(a, b)) c++;
  }
  if (d.generate_strong !== (s.credential_defaults.generate_strong === true)) c++;
  if (d.nvd_input !== "" || d.nvd_clear) c++;
  return c;
}

export function toUpdate(d: SettingsDraft): AppSettingsUpdate {
  const body: AppSettingsUpdate = {
    profile_name: d.profile_name.trim(),
    profile_initials: d.profile_initials.trim() || null,
    workspace_name: d.workspace_name.trim(),
    network_defaults: {
      provider: d.provider,
      cidr: d.cidr.trim(),
      gateway: d.gateway.trim(),
      dns: parseDns(d.dns),
      subnet_size: Number(d.subnet_size),
      first_host: Number(d.first_host),
    },
    credential_defaults: {
      fallback: d.fallback,
      by_type: d.by_type,
      generate_strong: d.generate_strong,
    },
  };
  if (d.nvd_clear) body.nvd_api_key = "";
  else if (d.nvd_input.trim()) body.nvd_api_key = d.nvd_input.trim();
  return body;
}

/** Custom beats built-in beats fallback. */
export function rowSource(
  type: string,
  d: SettingsDraft,
  builtinByType: Record<string, Login>,
): RowSource {
  if (d.by_type[type]) return "custom";
  return builtinByType[type] ? "builtin" : "fallback";
}

export function rowLogin(
  type: string,
  d: SettingsDraft,
  builtinByType: Record<string, Login>,
): Login {
  return d.by_type[type] ?? builtinByType[type] ?? d.fallback;
}

/** Editing a row makes it custom. Editing it back to the shipped value keeps it custom until Reset. */
export function setRowLogin(
  d: SettingsDraft,
  type: string,
  login: Login,
): SettingsDraft {
  return { ...d, by_type: { ...d.by_type, [type]: login } };
}

/** Reset on a custom row: back to the built-in value if there is one, else the fallback. */
export function resetRow(d: SettingsDraft, type: string): SettingsDraft {
  const { [type]: _removed, ...rest } = d.by_type;
  void _removed;
  return { ...d, by_type: rest };
}

/** Reset on the fallback row restores the shipped value. */
export function resetFallback(d: SettingsDraft, s: AppSettings): SettingsDraft {
  return { ...d, fallback: { ...s.builtin_fallback } };
}

export function resetNetwork(d: SettingsDraft, s: AppSettings): SettingsDraft {
  const b = s.builtin_network_defaults;
  return {
    ...d,
    provider: b.provider,
    cidr: b.cidr,
    gateway: b.gateway,
    dns: b.dns.join(", "),
    subnet_size: String(b.subnet_size),
    first_host: String(b.first_host),
  };
}

/** The address of the first node in the next new lab, or null while the CIDR is not valid. */
export function firstNodeAddress(
  cidr: string,
  firstHost: string,
): string | null {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})\/(\d{1,2})$/.exec(
    cidr.trim(),
  );
  const host = Number(firstHost);
  if (!m || !Number.isInteger(host) || host < 0) return null;
  const parts = m.slice(1, 5).map(Number);
  if (parts.some((p) => p > 255) || Number(m[5]) > 32) return null;
  const base =
    ((parts[0]! << 24) | (parts[1]! << 16) | (parts[2]! << 8) | parts[3]!) >>>
    0;
  const prefix = Number(m[5]);
  const mask = prefix === 0 ? 0 : (0xffffffff << (32 - prefix)) >>> 0;
  const ip = ((base & mask) + host) >>> 0;
  return [ip >>> 24, (ip >>> 16) & 255, (ip >>> 8) & 255, ip & 255].join(".");
}
