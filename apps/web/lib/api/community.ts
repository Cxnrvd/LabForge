"use client";

/**
 * Templates from local Git source folders (set up in Settings).
 *   GET /api/v1/sources/templates                        valid templates from every enabled source
 *   GET /api/v1/sources/templates/{source_id}/{id}       the full template
 */

import { useQuery } from "@tanstack/react-query";
import { z } from "zod";

export const communityTemplateSchema = z.object({
  id: z.string(),
  ref: z.string(),
  source_id: z.number(),
  source_name: z.string(),
  name: z.string(),
  description: z.string().optional().default(""),
  category: z.string().optional().default(""),
  difficulty: z.string().optional().default(""),
  machines: z.number().optional(),
  provider: z.string().optional().default(""),
  signature: z.string(),
  signer: z.string().optional().default(""),
});
export type CommunityTemplate = z.infer<typeof communityTemplateSchema>;

const listSchema = z.object({ templates: z.array(communityTemplateSchema) });

export function useCommunityTemplates() {
  return useQuery({
    queryKey: ["community-templates"],
    queryFn: async () => {
      const res = await fetch("/api/v1/sources/templates", { cache: "no-store" });
      if (!res.ok) throw new Error(`The sources list answered ${res.status}`);
      return listSchema.parse(await res.json()).templates;
    },
    retry: 0,
  });
}

export async function fetchCommunityTemplate(t: Pick<CommunityTemplate, "source_id" | "id">): Promise<unknown> {
  const res = await fetch(`/api/v1/sources/templates/${t.source_id}/${encodeURIComponent(t.id)}`, { cache: "no-store" });
  if (!res.ok) {
    const body = (await res.json().catch(() => null)) as { detail?: { detail?: string } | string } | null;
    const d = body?.detail;
    throw new Error(typeof d === "string" ? d : (d?.detail ?? `The template answered ${res.status}`));
  }
  return res.json();
}

/** Honest wording for the Git signature of a source's last commit. */
export function signatureLabel(sig: string): { text: string; tone: "ok" | "warn" | "neutral" } {
  if (sig === "signed") return { text: "Signed", tone: "ok" };
  if (sig === "unsigned") return { text: "Unsigned", tone: "warn" };
  return { text: "Not checked", tone: "neutral" };
}
