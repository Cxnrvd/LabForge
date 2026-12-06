/**
 * System check logic shared by /doctor and the setup guide: one run asks the API for its health, the
 * Docker and host checks and the Vagrant check, then turns the answers into rows.
 */

import { api, getStoredToken, type PreflightReport } from "@/lib/api/client";

export type RowState = "ok" | "warn" | "fail";

export interface Row {
  id: string;
  title: string;
  detail: string;
  state: RowState;
  /** A command or instruction, shown with a copy button. */
  fix?: string | null;
  link?: { label: string; href: string };
}

export interface Health {
  status: string;
  auth_required?: boolean;
  nvd_key_set?: boolean;
}

export interface RunResult {
  at: number;
  tookMs: number;
  health: { ok: boolean; ms: number; data?: Health };
  vagrant?: Awaited<ReturnType<typeof api.buildPreflight>>;
  host?: PreflightReport;
}

export async function runChecks(recheck: boolean): Promise<RunResult> {
  const t0 = performance.now();
  if (recheck) await api.preflight({ recheck: true }).catch(() => undefined);
  const health = (async () => {
    const s = performance.now();
    const res = await fetch("/api/v1/health", { cache: "no-store" });
    if (!res.ok) throw new Error(String(res.status));
    return {
      ms: Math.round(performance.now() - s),
      data: (await res.json()) as Health,
    };
  })();
  const [h, v, d] = await Promise.allSettled([
    health,
    api.buildPreflight(),
    api.preflight({ windowsGuests: 1, memoryMb: 4096 }),
  ]);
  return {
    at: Date.now(),
    tookMs: Math.round(performance.now() - t0),
    health:
      h.status === "fulfilled"
        ? { ok: true, ms: h.value.ms, data: h.value.data }
        : { ok: false, ms: 0 },
    vagrant: v.status === "fulfilled" ? v.value : undefined,
    host: d.status === "fulfilled" ? d.value : undefined,
  };
}

export function buildRows(r: RunResult): Row[] {
  const rows: Row[] = [];
  rows.push(
    r.health.ok
      ? {
          id: "api",
          title: "API server",
          state: "ok",
          detail: `Healthy, answered in ${r.health.ms} ms`,
        }
      : {
          id: "api",
          title: "API server",
          state: "fail",
          detail: "The API did not answer.",
          fix: "pnpm dev",
        },
  );
  if (r.host) {
    for (const c of r.host.checks) {
      rows.push({
        id: c.id,
        title: c.title,
        state: c.status,
        detail: c.detail,
        fix: c.fix,
      });
    }
  } else {
    rows.push({
      id: "host",
      title: "Docker and host checks",
      state: "fail",
      detail: "The API could not run the host checks.",
    });
  }
  rows.push(
    r.vagrant?.vagrant_available
      ? {
          id: "vagrant",
          title: "Vagrant",
          state: "ok",
          detail: `${r.vagrant.vagrant_version ?? "Installed"}${r.vagrant.default_provider ? `, default provider ${r.vagrant.default_provider}` : ""}`,
        }
      : {
          id: "vagrant",
          title: "Vagrant",
          state: "warn",
          detail:
            "Not installed. Vagrant labs cannot be built. Docker labs still work.",
          fix: "Install Vagrant 2.4 or newer from developer.hashicorp.com/vagrant",
        },
  );
  const nvd = r.health.data?.nvd_key_set === true;
  rows.push({
    id: "nvd",
    title: "NVD API key",
    state: nvd ? "ok" : "warn",
    detail: nvd
      ? "A key is saved on the server."
      : "No key set, so NVD lookups are rate limited.",
    link: nvd
      ? undefined
      : { label: "Add one in Settings", href: "/settings#nvd" },
  });
  if (r.health.data?.auth_required) {
    const has = Boolean(getStoredToken());
    rows.push({
      id: "token",
      title: "API token",
      state: has ? "ok" : "warn",
      detail: has
        ? "This browser has a token."
        : "The API requires a token and this browser has none, so changes will be refused.",
      link: has
        ? undefined
        : { label: "Add it in Settings", href: "/settings#api" },
    });
  }
  return rows;
}
