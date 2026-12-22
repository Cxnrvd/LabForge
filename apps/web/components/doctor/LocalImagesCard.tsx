"use client";

/** System check: the user's own image library at <data_dir>/images. */

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FolderOpen, RefreshCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { CodeBlock } from "@/components/ui/code-block";
import { api } from "@/lib/api/client";

const KIND_LABEL: Record<string, string> = {
  iso: "ISOs",
  vagrant_box: "Vagrant boxes",
  vmware: "VMware",
  virtualbox: "VirtualBox",
  vulnhub: "Vulnhub",
  docker: "Docker saves",
};

function mb(bytes: number): string {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  const m = bytes / (1024 * 1024);
  if (m < 1024) return `${m.toFixed(m < 10 ? 1 : 0)} MB`;
  return `${(m / 1024).toFixed(2)} GB`;
}

export function LocalImagesCard(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["local-images"], queryFn: () => api.localImages(), retry: 0 });
  const [busy, setBusy] = React.useState(false);

  const refresh = async (): Promise<void> => {
    setBusy(true);
    try {
      const fresh = await api.refreshLocalImages();
      qc.setQueryData(["local-images"], fresh);
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="dr-local-images" className="mb-5 rounded-xl border border-border bg-card p-4">
      <div className="flex items-center gap-2">
        <h2 id="dr-local-images" className="text-sm font-semibold">Image library</h2>
        <Button className="ml-auto" variant="outline" size="sm" onClick={() => void refresh()} disabled={busy}>
          <RefreshCw className={busy ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} aria-hidden="true" /> Rescan
        </Button>
      </div>

      <p className="mt-2 text-sm text-muted-foreground">
        Drop ISOs, Vagrant boxes and OVAs into this folder once and LabForge reuses them on every
        build. Point LabForge at another drive by setting <code>LABFORGE_DATA_DIR</code> (for
        example <code>D:\LabForge</code>).
      </p>

      {q.data ? (
        <>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <CodeBlock text={q.data.root} />
            <Chip tone={q.data.exists ? "ok" : "warn"}>
              {q.data.exists ? "Ready" : "Not created yet"}
            </Chip>
            <Chip tone="neutral">
              {q.data.count} file{q.data.count === 1 ? "" : "s"}
              {q.data.total_bytes > 0 ? ` (${mb(q.data.total_bytes)})` : ""}
            </Chip>
          </div>

          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {Object.keys(KIND_LABEL).map((kind) => {
              const files = q.data!.kinds[kind] ?? [];
              return (
                <div key={kind} className="rounded-md border border-border/60 p-2">
                  <div className="flex items-center gap-2">
                    <FolderOpen className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
                    <span className="text-xs font-medium">{KIND_LABEL[kind]}</span>
                    <span className="ml-auto text-xs text-muted-foreground">{files.length}</span>
                  </div>
                  {files.length > 0 ? (
                    <ul className="mt-1 space-y-0.5">
                      {files.slice(0, 4).map((f) => (
                        <li key={f.path} className="truncate text-xs text-foreground" title={f.path}>
                          {f.name} <span className="text-muted-foreground">({mb(f.size_bytes)})</span>
                        </li>
                      ))}
                      {files.length > 4 ? (
                        <li className="text-xs text-muted-foreground">+ {files.length - 4} more</li>
                      ) : null}
                    </ul>
                  ) : (
                    <p className="mt-1 text-xs text-muted-foreground">Nothing dropped here yet.</p>
                  )}
                </div>
              );
            })}
          </div>
        </>
      ) : (
        <p className="mt-3 text-sm text-muted-foreground">
          {q.isLoading ? "Reading the folder..." : "Could not read the image library."}
        </p>
      )}
    </section>
  );
}
