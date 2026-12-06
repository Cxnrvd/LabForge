"use client";

import { useQuery } from "@tanstack/react-query";

import { useTopologyStore } from "@/lib/store/topology-store";

export function slugify(name: string): string {
  return name.toLowerCase().replace(/[^a-z0-9-]+/g, "-").replace(/^-+|-+$/g, "") || "topology";
}

/** True while a lab built from the topology on the canvas is running. Drives the LIVE pill on zones. */
export function useLabLive(): boolean {
  const slug = useTopologyStore((s) => slugify(s.meta.name));
  const labs = useQuery<Array<{ topology_slug: string; status: string }>>({
    queryKey: ["labs"],
    queryFn: () => fetch("/api/v1/labs").then((r) => r.json()),
    refetchInterval: 8000,
    staleTime: 4000,
  });
  return (labs.data ?? []).some((l) => l.topology_slug === slug && (l.status === "running" || l.status === "partial"));
}
