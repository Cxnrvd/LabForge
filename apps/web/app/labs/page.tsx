"use client";

/**
 * /labs: card grid of every lab. Counts, thumbnails and actions all come from the API.
 *   GET /api/v1/labs, GET /api/v1/labs/{id}/topology, POST halt, POST build
 */

import * as React from "react";
import Link from "next/link";
import { useQueries, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api/client";
import { Activity, Plus, RefreshCw, Search, Server } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { IsoIcon } from "@/components/icons/IsoIcon";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Segmented } from "@/components/ui/segmented";
import { StatusBadge } from "@/components/ui/status-badge";
import { useLabActions } from "@/lib/lab-actions";
import { labBucket, thumbnailSymbols, timeSince } from "@/lib/labs";

interface Lab {
  id: number;
  name: string;
  topology_slug: string;
  provider: string;
  status: string;
  workspace_path?: string | null;
  updated_at: string;
}

type Filter = "all" | "running" | "halted" | "failed";

export default function LabsIndex(): React.ReactElement {
  const labsQ = useQuery<Lab[]>({
    queryKey: ["labs"],
    queryFn: () => fetch("/api/v1/labs").then((r) => r.json()),
    refetchInterval: 5000,
  });
  const labs = React.useMemo(
    () => (Array.isArray(labsQ.data) ? labsQ.data : []),
    [labsQ.data],
  );

  const topoQs = useQueries({
    queries: labs.map((l) => ({
      queryKey: ["lab-topology", l.id],
      queryFn: () => api.getLabTopology(l.id),
      staleTime: 60_000,
      retry: 0,
    })),
  });
  const topoById = React.useMemo(
    () => new Map(labs.map((l, i) => [l.id, topoQs[i]?.data] as const)),
    [labs, topoQs],
  );

  const [filter, setFilter] = React.useState<Filter>("all");
  const [search, setSearch] = React.useState("");

  const counts = React.useMemo(() => {
    const c = { all: labs.length, running: 0, halted: 0, failed: 0 };
    for (const l of labs) {
      const b = labBucket(l.status);
      if (b === "running" || b === "provisioning") c.running += 1;
      else c[b] += 1;
    }
    return c;
  }, [labs]);

  const rows = React.useMemo(() => {
    const q = search.trim().toLowerCase();
    return labs.filter((l) => {
      const b = labBucket(l.status);
      if (filter === "running" && b !== "running" && b !== "provisioning")
        return false;
      if (filter === "halted" && b !== "halted") return false;
      if (filter === "failed" && b !== "failed") return false;
      return (
        !q ||
        `${l.name} ${l.topology_slug} ${l.provider}`.toLowerCase().includes(q)
      );
    });
  }, [labs, filter, search]);

  const { stop, start, pause } = useLabActions();

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <div className="mr-2">
            <h1 className="text-lg font-semibold">Labs</h1>
            <p className="text-xs text-muted-foreground">
              Every lab you have built from the canvas. Launch, stop and watch
              them from here.
            </p>
          </div>
          <Segmented
            aria-label="Lab filter"
            value={filter}
            onChange={setFilter}
            options={[
              { value: "all", label: "All", count: counts.all },
              { value: "running", label: "Running", count: counts.running },
              { value: "halted", label: "Stopped", count: counts.halted },
              { value: "failed", label: "Failed", count: counts.failed },
            ]}
          />
          <div className="relative ml-auto w-64">
            <Search
              className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              className="pl-8"
              placeholder="Search labs"
              aria-label="Search labs"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </div>
          <Button
            variant="outline"
            size="icon"
            aria-label="Refresh"
            onClick={() => void labsQ.refetch()}
            disabled={labsQ.isFetching}
          >
            <RefreshCw className="h-4 w-4" />
          </Button>
          <Button asChild>
            <Link href="/build">
              <Plus className="mr-1.5 h-4 w-4" />
              New lab
            </Link>
          </Button>
        </div>

        {labsQ.isLoading ? (
          <p className="text-sm text-muted-foreground">Loading labs</p>
        ) : labs.length === 0 ? (
          <EmptyState
            Icon={Server}
            title="Nothing running here"
            description="Build a topology on the canvas, or start from a template. It takes a minute to get a first lab up."
            action={{ label: "Open canvas", href: "/build" }}
            secondaryAction={{ label: "Browse templates", href: "/templates" }}
          />
        ) : rows.length === 0 ? (
          <EmptyState
            Icon={Search}
            title="No labs match"
            description="Try another filter or clear the search."
          />
        ) : (
          <ul className="grid gap-4 [grid-template-columns:repeat(auto-fill,minmax(300px,1fr))]">
            {rows.map((lab) => {
              const topo = topoById.get(lab.id);
              const symbols = thumbnailSymbols(topo);
              const bucket = labBucket(lab.status);
              const statusLine =
                bucket === "failed"
                  ? `Build failed ${timeSince(lab.updated_at)} ago`
                  : bucket === "provisioning"
                    ? "Building now"
                    : `Changed ${timeSince(lab.updated_at)} ago`;
              return (
                <li
                  key={lab.id}
                  className="flex flex-col rounded-xl border border-border bg-card text-card-foreground"
                >
                  <Link
                    href={`/labs/${lab.id}`}
                    className="flex h-28 items-center justify-center gap-1 rounded-t-xl bg-muted/40 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                    aria-label={`Open ${lab.name}`}
                  >
                    {symbols.length === 0 ? (
                      <Server
                        className="h-8 w-8 text-muted-foreground"
                        aria-hidden="true"
                      />
                    ) : (
                      symbols.map((s) => <IsoIcon key={s} name={s} size={64} />)
                    )}
                  </Link>
                  <div className="flex flex-1 flex-col gap-3 p-4">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h2 className="truncate text-sm font-semibold">
                          {lab.name}
                        </h2>
                        <p className="truncate font-mono text-xs text-muted-foreground">
                          {lab.topology_slug}
                        </p>
                        <p className="text-xs text-muted-foreground">
                          {statusLine}
                        </p>
                      </div>
                      <StatusBadge state={lab.status} size="sm" />
                    </div>
                    <div className="flex flex-wrap gap-1.5 text-xs">
                      <Chip>{lab.provider}</Chip>
                      <Chip>
                        {topo
                          ? `${topo.nodes.length} ${topo.nodes.length === 1 ? "node" : "nodes"}`
                          : "nodes"}
                      </Chip>
                      {topo && <Chip mono>{topo.network_cidr}</Chip>}
                    </div>
                    <div className="mt-auto flex flex-wrap gap-2 pt-1">
                      <Button asChild variant="outline" size="sm">
                        <Link href={`/labs/${lab.id}`}>Open</Link>
                      </Button>
                      {bucket === "running" && (
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={stop.isPending}
                          onClick={() => stop.mutate(lab)}
                        >
                          Stop
                        </Button>
                      )}
                      {bucket === "running" && lab.provider !== "docker" && (
                        <Button
                          variant="outline"
                          size="sm"
                          disabled={pause.isPending}
                          onClick={() => pause.mutate(lab)}
                        >
                          Pause
                        </Button>
                      )}
                      {bucket === "failed" && (
                        <Button
                          size="sm"
                          disabled={start.isPending}
                          onClick={() => start.mutate(lab)}
                        >
                          Retry start
                        </Button>
                      )}
                      {bucket === "halted" && (
                        <Button
                          size="sm"
                          disabled={start.isPending}
                          onClick={() => start.mutate(lab)}
                        >
                          Launch
                        </Button>
                      )}
                      <Button
                        asChild
                        variant="ghost"
                        size="sm"
                        className="ml-auto"
                      >
                        <Link href={`/monitor/${lab.id}`}>
                          <Activity className="mr-1.5 h-3.5 w-3.5" />
                          Monitor
                        </Link>
                      </Button>
                    </div>
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </>
  );
}
