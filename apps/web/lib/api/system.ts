"use client";

/**
 * What this installation is and what this computer can run.
 *   GET /api/v1/system/about   installed version, data folder, and that the update check is not built
 *   GET /api/v1/system/fit     CPU, memory, free disk and which bundled templates fit
 * Both are read from this computer. Nothing is sent anywhere.
 */

import { useQuery } from "@tanstack/react-query";
import { z } from "zod";

export const aboutSchema = z.object({
  version: z.string(),
  python: z.string(),
  platform: z.string(),
  workspace_root: z.string(),
  update_check: z.object({ built: z.boolean(), reason: z.string() }),
});
export type About = z.infer<typeof aboutSchema>;

export const fitSchema = z.object({
  cpu: z.object({ model: z.string().nullable(), cores: z.number().nullable() }),
  ram_total_mb: z.number().nullable(),
  disk_free_gb: z.number().nullable(),
  typical_machine_mb: z.number().nullable(),
  max_machines: z.number().nullable(),
  templates: z.array(
    z.object({
      id: z.string(),
      name: z.string(),
      machines: z.number(),
      ram_mb: z.number(),
      disk_gb: z.number(),
      fits: z.boolean(),
      reason: z.enum(["memory", "disk"]).nullable(),
    }),
  ),
});
export type Fit = z.infer<typeof fitSchema>;

async function get<T>(path: string, schema: z.ZodType<T>): Promise<T> {
  const res = await fetch(`/api/v1${path}`, { cache: "no-store" });
  if (!res.ok) throw new Error(`${path} answered ${res.status}`);
  return schema.parse(await res.json());
}

export function useAbout() {
  return useQuery({ queryKey: ["system-about"], queryFn: () => get("/system/about", aboutSchema), retry: 0 });
}

export function useFit() {
  return useQuery({ queryKey: ["system-fit"], queryFn: () => get("/system/fit", fitSchema), retry: 0, staleTime: 60_000 });
}

export function formatGb(mb: number): string {
  const gb = mb / 1024;
  return `${Number.isInteger(gb) ? gb : gb.toFixed(1)} GB`;
}
