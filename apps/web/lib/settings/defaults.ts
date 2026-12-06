import type { AppSettings, Login } from "@/lib/api/client";

/** Shipped values. The API returns the same ones (builtin_*), these cover the time before it answers. */
export const BUILTIN_FALLBACK: Login = {
  username: "vagrant",
  password: "vagrant",
};

export const BUILTIN_BY_TYPE: Record<string, Login> = {
  attacker: { username: "kali", password: "kali" },
  domain_controller: { username: "Administrator", password: "Passw0rd!Lab" },
  ics_plc: { username: "operator", password: "Plc!Lab2025" },
  ics_hmi: { username: "operator", password: "Hmi!Lab2025" },
  camera: { username: "admin", password: "admin" },
};

export const BUILTIN_NETWORK = {
  provider: "docker" as const,
  cidr: "192.168.56.0/24",
  gateway: "192.168.56.1",
  dns: ["1.1.1.1", "9.9.9.9"],
  subnet_size: 24,
  first_host: 10,
};

export type WorkspaceDefaults = Pick<
  AppSettings,
  | "network_defaults"
  | "credential_defaults"
  | "builtin_by_type"
  | "builtin_fallback"
>;

/** Login for a new node: custom for its type, else built-in for its type, else the fallback. */
export function resolveDefaultCreds(
  nodeType: string,
  settings?: WorkspaceDefaults | null,
): Login {
  const byType = settings?.credential_defaults.by_type[nodeType];
  if (byType) return byType;
  const builtin = (settings?.builtin_by_type ?? BUILTIN_BY_TYPE)[nodeType];
  if (builtin) return builtin;
  return settings?.credential_defaults.fallback ?? BUILTIN_FALLBACK;
}

let current: WorkspaceDefaults | null = null;

/** The store is created before settings load, so it reads the latest values from here when it needs them. */
export function setWorkspaceDefaults(s: WorkspaceDefaults | null): void {
  current = s;
}

export function getWorkspaceDefaults(): WorkspaceDefaults | null {
  return current;
}
