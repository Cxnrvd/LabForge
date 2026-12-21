"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type ApiError, type AppSettings, type AppSettingsUpdate } from "@/lib/api/client";
import type { LabConfig } from "@labforge/schema";

export function useTemplates() {
  return useQuery({
    queryKey: ["templates"],
    queryFn: () => api.listTemplates(),
  });
}

export function useVendors() {
  return useQuery({
    queryKey: ["vendors"],
    queryFn: () => api.listVendors(),
    staleTime: 60_000,
  });
}

export function useTemplate(id: string | null) {
  return useQuery({
    queryKey: ["template", id],
    queryFn: () => api.getTemplate(id!),
    enabled: !!id,
  });
}

export function useCveSearch(query: string) {
  return useQuery({
    queryKey: ["cve-search", query],
    queryFn: () => api.searchCves(query),
    enabled: query.length >= 4,
    staleTime: 60_000,
  });
}

/**
 * CVEs associated with a specific role string (e.g. `apache@2.4.49`).
 * Only fires when the role carries an `@version` suffix — generic roles
 * like `apache` would flood NVD with broad matches.
 */
export function useRoleCves(role: string, enabled: boolean) {
  const at = role.indexOf("@");
  const id = at < 0 ? role : role.slice(0, at);
  const version = at < 0 ? "" : role.slice(at + 1);
  const query = `${id} ${version}`.trim();
  return useQuery({
    queryKey: ["role-cves", id, version],
    queryFn: () => api.searchCves(query, 5),
    enabled: enabled && version.length > 0,
    staleTime: 60 * 60_000, // 1 hour — NVD data doesn't shift on the minute
    retry: 0,
  });
}

/**
 * CVEs LabForge actually has a provisioner for, keyed by id. Rarely changes (it's the set of
 * .sh files in the repo), so cache it for the session.
 */
export function useCuratedCves() {
  return useQuery({
    queryKey: ["cves-curated"],
    queryFn: () => api.curatedCves(),
    staleTime: Infinity,
    retry: 1,
  });
}

export function useValidateTopology() {
  return useMutation<
    Awaited<ReturnType<typeof api.validateTopology>>,
    ApiError,
    LabConfig
  >({
    mutationFn: (topology) => api.validateTopology(topology),
  });
}

export function useGenerateZip() {
  return useMutation<Blob, ApiError, LabConfig>({
    mutationFn: (topology) => api.generateZip(topology),
  });
}

/** Server side profile and defaults. Long stale time, the save below updates the cache directly. */
export function useSettings() {
  return useQuery({
    queryKey: ["app-settings"],
    queryFn: () => api.getSettings(),
    staleTime: 5 * 60_000,
  });
}

export function useSaveSettings() {
  const qc = useQueryClient();
  return useMutation<AppSettings, ApiError, AppSettingsUpdate, { previous?: AppSettings }>({
    mutationFn: (body) => api.putSettings(body),
    onMutate: async (body) => {
      await qc.cancelQueries({ queryKey: ["app-settings"] });
      const previous = qc.getQueryData<AppSettings>(["app-settings"]);
      if (previous) qc.setQueryData<AppSettings>(["app-settings"], { ...previous, ...body, nvd_key_set: previous.nvd_key_set });
      return { previous };
    },
    onError: (_err, _body, ctx) => {
      if (ctx?.previous) qc.setQueryData(["app-settings"], ctx.previous);
    },
    onSuccess: (saved) => qc.setQueryData(["app-settings"], saved),
  });
}

/** Counts for the sidebar badges and Home tiles. */
export function useSummary() {
  return useQuery({
    queryKey: ["summary"],
    queryFn: () => api.getSummary(),
    staleTime: 10_000,
    refetchInterval: 15_000,
  });
}

/** Every Vulnerability Pack the API has loaded. Changes only when packs are added or reloaded. */
export function usePacks() {
  return useQuery({
    queryKey: ["packs"],
    queryFn: () => api.listPacks(),
    staleTime: 5 * 60_000,
  });
}

/** Packs that can put a machine into the vulnerable state for this CVE (exact, then NVD CPE). */
export function usePackSuggestions(cve: string | null) {
  return useQuery({
    queryKey: ["pack-suggest", cve],
    queryFn: () => api.suggestPacks(cve!),
    enabled: !!cve,
    staleTime: 60 * 60_000,
    retry: 0,
  });
}

/** Where each pack is used: saved labs and bundled templates. */
export function usePackUsage() {
  return useQuery({
    queryKey: ["pack-usage"],
    queryFn: () => api.packUsage(),
    staleTime: 30_000,
  });
}

/** One pack with its checks, requirements and artifacts. Loaded when its drawer opens. */
export function usePackDetail(id: string | null) {
  return useQuery({
    queryKey: ["pack", id],
    queryFn: () => api.getPack(id!),
    enabled: !!id,
    staleTime: 5 * 60_000,
  });
}

export function usePackFiles(id: string | null, enabled: boolean) {
  return useQuery({
    queryKey: ["pack-files", id],
    queryFn: () => api.packFiles(id!),
    enabled: !!id && enabled,
    staleTime: 5 * 60_000,
  });
}

export function usePackFile(id: string | null, path: string | null) {
  return useQuery({
    queryKey: ["pack-file", id, path],
    queryFn: () => api.packFile(id!, path!),
    enabled: !!id && !!path,
    staleTime: 5 * 60_000,
  });
}

/** Firewall rules for the lab on the canvas. Reruns only when something the rules depend on changes. */
export function useFirewallRules(topology: LabConfig, key: string, enabled = true) {
  return useQuery({
    queryKey: ["firewall-rules", key],
    queryFn: () => api.firewallRules(topology),
    enabled,
    placeholderData: (prev) => prev,
    staleTime: 30_000,
  });
}

/** Every CVE LabForge knows, with how far each can be built. Works offline. */
export function useCveCoverage() {
  return useQuery({ queryKey: ["cves-coverage"], queryFn: () => api.cveCoverage(), staleTime: 60_000 });
}
