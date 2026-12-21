"use client";

/**
 * /images: every Docker image, Windows base image, golden image and Vagrant box the
 * templates need, with status and actions.
 *   GET /api/v1/images, POST pull, DELETE, POST prepare, POST golden
 */

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Progress } from "@/components/ui/progress";
import { StatusBadge } from "@/components/ui/status-badge";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tile } from "@/components/ui/tile";
import { GoldenTab } from "@/components/images/GoldenTab";
import { api } from "@/lib/api/client";
import { useTemplates } from "@/lib/api/hooks";
import {
  formatSize,
  useImageActions,
  useImages,
  type ImageEntry,
  type ImageKind,
  type ImageStatus,
} from "@/lib/api/images";

const KIND_LABEL: Record<ImageKind, string> = {
  docker: "Docker",
  "windows-base": "Windows base",
  golden: "Golden image",
  "vagrant-box": "Vagrant box",
};

const STATUS_FILTERS = [
  { id: "all", label: "All" },
  { id: "ready", label: "Ready" },
  { id: "pulling", label: "Downloading" },
  { id: "missing", label: "Not downloaded" },
  { id: "outdated", label: "Update available" },
] as const;
type StatusFilter = (typeof STATUS_FILTERS)[number]["id"];

const STATUS_TEXT: Record<ImageStatus, { state: string; text: string }> = {
  ready: { state: "ok", text: "Ready" },
  missing: { state: "stopped", text: "Not downloaded" },
  pulling: { state: "building", text: "Downloading" },
  outdated: { state: "warn", text: "Update available" },
};

function ago(iso?: string | null): string {
  if (!iso) return "never";
  const ms = Date.now() - new Date(iso).getTime();
  if (isNaN(ms)) return "n/a";
  const d = Math.floor(ms / 86_400_000);
  if (d >= 1) return `${d}d ago`;
  const h = Math.floor(ms / 3_600_000);
  return h >= 1 ? `${h}h ago` : "just now";
}

export default function ImagesPage(): React.ReactElement {
  const imagesQ = useImages();
  const templatesQ = useTemplates();
  const { pull, remove, prepare, golden } = useImageActions();
  const [status, setStatus] = React.useState<StatusFilter>("all");
  const [tpl, setTpl] = React.useState("");

  const data = imagesQ.data;
  const all = React.useMemo(() => data?.images ?? [], [data]);
  const rows = all.filter((i) => status === "all" || i.status === status);
  const ready = all.filter((i) => i.status === "ready").length;
  const missing = all.filter((i) => i.status === "missing").length;
  const pulling = all.filter((i) => i.status === "pulling").length;
  const sizeOnDisk = all
    .filter((i) => i.status !== "missing")
    .reduce((a, i) => a + i.size_mb, 0);
  const counts: Record<StatusFilter, number> = {
    all: all.length,
    ready,
    pulling,
    missing,
    outdated: all.filter((i) => i.status === "outdated").length,
  };

  const fail = (e: Error): void =>
    void toast.error("That did not work", { description: e.message });
  const [tab, setTab] = React.useState<"images" | "golden">("images");
  const [building, setBuilding] = React.useState(false);
  const tabBar = (
    <div role="tablist" aria-label="Images" className="mb-4 flex gap-1">
      {([["images", "Images"], ["golden", "Golden images"]] as const).map(([k, l]) => (
        <Button key={k} role="tab" aria-selected={tab === k} size="sm" variant={tab === k ? "default" : "secondary"} onClick={() => setTab(k)}>{l}</Button>
      ))}
    </div>
  );
  if (tab === "golden") {
    return (
      <>
        <PageToolbars noTabs noActions />
        <div className="min-h-0 flex-1 overflow-auto p-6">
          <div className="mb-5 flex flex-wrap items-center gap-3">
            <div className="mr-2">
              <h1 className="text-lg font-semibold">Images</h1>
              <p className="text-xs text-muted-foreground">Operating system images and ready-to-use golden images.</p>
            </div>
            <Button className="ml-auto" onClick={() => setBuilding(true)}>Build image…</Button>
          </div>
          {tabBar}
          <GoldenTab images={all} building={building} onBuildOpen={() => setBuilding(true)} onBuildClose={() => setBuilding(false)} />
        </div>
      </>
    );
  }

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <div className="mr-2">
            <h1 className="text-lg font-semibold">Images</h1>
            <p className="text-xs text-muted-foreground">
              Docker images, Windows images and Vagrant boxes the canvas can
              place. Download only what your labs use.
            </p>
          </div>
          <Button
            variant="outline"
            className="ml-auto"
            onClick={() => void imagesQ.refetch()}
            disabled={imagesQ.isFetching}
          >
            <RefreshCw className="h-4 w-4" aria-hidden="true" /> Rescan
          </Button>
        </div>

        {tabBar}
        {data?.unavailable && (
          <Callout
            tone="warn"
            title="Image status is not available"
            className="mb-5"
          >
            Check that the API is running and that Docker is started. This page
            then fills in with what is really on this computer.
          </Callout>
        )}

        <div className="mb-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Tile label="Total" value={all.length} hint="in the catalog" />
          <Tile
            label="Ready"
            value={ready}
            hint="usable now"
            tone={ready ? "ok" : "default"}
          />
          <Tile
            label="Not downloaded"
            value={missing}
            hint={pulling ? `${pulling} downloading` : "nothing downloading"}
          />
          <Tile
            label="On disk"
            value={formatSize(sizeOnDisk)}
            hint={
              data?.disk_free_gb != null
                ? `${Math.round(data.disk_free_gb)} GB free`
                : "free space not reported"
            }
          />
        </div>

        <div className="mb-5 flex flex-wrap items-center gap-3 rounded-lg border border-border bg-card p-4">
          <div className="min-w-48 flex-1">
            <div className="text-sm font-medium">
              Prepare a template ahead of time
            </div>
            <div className="text-xs text-muted-foreground">
              Downloads everything the template needs that is not on this
              computer yet.
            </div>
          </div>
          <select
            value={tpl}
            onChange={(e) => setTpl(e.target.value)}
            aria-label="Template"
            className="h-9 min-w-60 rounded-md border border-border bg-background px-3 text-sm"
          >
            <option value="">Choose a template</option>
            {(templatesQ.data ?? []).map((t) => (
              <option key={t.id} value={t.id}>
                {t.name}
              </option>
            ))}
          </select>
          <Button
            disabled={!tpl || prepare.isPending}
            onClick={() =>
              prepare.mutate(tpl, {
                onSuccess: () =>
                  toast.success("Downloading what is missing", {
                    description: "Watch progress below.",
                  }),
                onError: fail,
              })
            }
          >
            {prepare.isPending ? "Queuing" : "Download missing images"}
          </Button>
        </div>

        <div
          className="mb-3 flex flex-wrap gap-2"
          role="group"
          aria-label="Status"
        >
          {STATUS_FILTERS.filter(
            (f) => f.id === "all" || counts[f.id] > 0 || status === f.id,
          ).map((f) => (
            <Chip
              key={f.id}
              active={status === f.id}
              onClick={() => setStatus(f.id)}
            >
              {f.label} {counts[f.id]}
            </Chip>
          ))}
        </div>

        <DataTable>
          <thead>
            <tr>
              <Th>Image</Th>
              <Th>Type</Th>
              <Th>Size</Th>
              <Th>Status</Th>
              <Th>Used by</Th>
              <Th>Updated</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 && (
              <tr>
                <Td colSpan={7} className="text-muted-foreground">
                  {data?.unavailable
                    ? "No image status to show."
                    : "Nothing here yet."}
                </Td>
              </tr>
            )}
            {rows.map((i: ImageEntry) => {
              const s = STATUS_TEXT[i.status];
              return (
                <tr key={i.id}>
                  <Td>
                    <div className="font-medium">
                      {i.name}
                      {i.tag && (
                        <span className="ml-1.5 font-mono text-xs text-muted-foreground">
                          {i.tag}
                        </span>
                      )}
                    </div>
                    {i.note && (
                      <div className="max-w-sm text-xs text-muted-foreground">
                        {i.note}
                      </div>
                    )}
                  </Td>
                  <Td>{KIND_LABEL[i.kind]}</Td>
                  <Td className="tabular-nums">{formatSize(i.size_mb)}</Td>
                  <Td>
                    <div className="flex flex-col gap-1">
                      <StatusBadge state={s.state} label={s.text} size="sm" />
                      {i.status === "pulling" && i.progress != null && (
                        <Progress
                          value={i.progress}
                          className="w-24"
                          aria-label={`${i.name} download progress`}
                        />
                      )}
                    </div>
                  </Td>
                  <Td className="max-w-56 text-xs text-muted-foreground">
                    {i.used_by.join(", ") || "none"}
                  </Td>
                  <Td className="text-xs text-muted-foreground">
                    {ago(i.updated_at)}
                  </Td>
                  <Td className="whitespace-nowrap text-right">
                    <div className="flex justify-end gap-2">
                      {(i.status === "missing" || i.status === "outdated") && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() => pull.mutate(i.id, { onError: fail })}
                        >
                          {i.status === "missing" ? "Download" : "Update"}
                        </Button>
                      )}
                      {i.kind === "windows-base" && i.status === "ready" && (
                        <Button
                          variant="outline"
                          size="sm"
                          onClick={() =>
                            golden.mutate(
                              { source_id: i.id, name: `${i.name} golden` },
                              {
                                onSuccess: () =>
                                  toast.success("Saving a golden image"),
                                onError: fail,
                              },
                            )
                          }
                        >
                          Save as golden
                        </Button>
                      )}
                      {i.status === "ready" && (
                        <Button
                          variant="outline"
                          size="sm"
                          className="text-destructive hover:bg-destructive/10"
                          onClick={() => remove.mutate(i.id, { onError: fail })}
                        >
                          Remove
                        </Button>
                      )}
                    </div>
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </DataTable>

        <p className="mt-5 max-w-3xl text-xs text-muted-foreground">
          A Windows base image is downloaded from Microsoft the first time a
          Windows machine boots. A golden image is a saved copy of that machine
          after setup, so later labs start in minutes instead of reinstalling.
          Windows images stay on this computer and are not meant to be shared or
          uploaded anywhere.
        </p>
      </div>
    </>
  );
}
