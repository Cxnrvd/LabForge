"use client";

/** Settings → Downloads and mirror: the pinned files packs download, kept locally, and air-gapped mode. */

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Download, ShieldCheck } from "lucide-react";

import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { ProgressRow } from "@/components/ui/progress";
import { Skeleton } from "@/components/ui/skeleton";
import { DataTable, Td, Th } from "@/components/ui/table";
import { SwitchRow } from "@/components/ui/switch";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type ArtifactVerify, type PackArtifactRow } from "@/lib/api/client";
import { KIND_LABEL, STATE_LABEL, fmtBytes, mirrorFraction, mirrorState, shortHash, type MirrorState } from "@/lib/mirror";

const STATE_TONE: Record<MirrorState, "ok" | "mute" | "err" | "warn"> = { verified: "ok", mirrored: "ok", missing: "mute", mismatch: "err", unpinned: "warn" };

function CopyHash({ sha }: { sha: string }): React.ReactElement {
  const [done, setDone] = React.useState(false);
  return (
    <Button
      variant="ghost"
      size="iconSm"
      aria-label={done ? "Copied" : "Copy hash"}
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(sha);
          setDone(true);
          window.setTimeout(() => setDone(false), 1500);
        } catch {
          notify.error("Could not copy", { description: "The browser blocked clipboard access." });
        }
      }}
    >
      {done ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
    </Button>
  );
}

export default function MirrorPage(): React.ReactElement {
  const qc = useQueryClient();
  const status = useQuery({
    queryKey: ["pack-artifacts"],
    queryFn: () => api.packArtifacts(),
    refetchInterval: (q) => (q.state.data?.fetch.running ? 2000 : false),
  });
  const [verified, setVerified] = React.useState<Record<string, ArtifactVerify>>({});
  const [downloadOpen, setDownloadOpen] = React.useState(false);
  const [removing, setRemoving] = React.useState<PackArtifactRow | null>(null);
  const refresh = (): Promise<void> => qc.invalidateQueries({ queryKey: ["pack-artifacts"] });

  const verifyOne = useMutation<ArtifactVerify, ApiError, string>({
    mutationFn: (name) => api.verifyPackArtifact(name),
    onSuccess: (r) => setVerified((v) => ({ ...v, [r.name]: r })),
    onError: (e) => notify.error("Could not verify", { description: e.detail }),
  });
  const verifyAll = useMutation<{ results: ArtifactVerify[] }, ApiError>({
    mutationFn: () => api.verifyAllPackArtifacts(),
    onSuccess: (r) => {
      setVerified(Object.fromEntries(r.results.map((x) => [x.name, x])));
      const bad = r.results.filter((x) => x.status === "mismatch").length;
      if (bad) notify.warning(`${bad} file${bad === 1 ? "" : "s"} changed since pinning`);
      else notify.success(`Checked ${r.results.length} file${r.results.length === 1 ? "" : "s"}: all match`);
    },
    onError: (e) => notify.error("Could not verify", { description: e.detail }),
  });
  const download = useMutation<unknown, ApiError, string[]>({
    mutationFn: (names) => api.fetchPackArtifacts(names),
    onSuccess: () => {
      setDownloadOpen(false);
      void refresh();
    },
    onError: (e) => notify.error("Could not start the download", { description: e.detail }),
  });
  const remove = useMutation<unknown, ApiError, string>({
    mutationFn: (name) => api.removePackArtifact(name),
    onSuccess: (_r, name) => {
      setVerified((v) => {
        const { [name]: _gone, ...rest } = v;
        return rest;
      });
      setRemoving(null);
      void refresh();
    },
    onError: (e) => notify.error("Could not remove the file", { description: e.detail }),
  });
  const airGap = useMutation<unknown, ApiError, boolean>({
    mutationFn: (on) => api.setAirGapped(on),
    onSuccess: () => void refresh(),
    onError: (e) => notify.error("Could not change air-gapped mode", { description: e.detail }),
  });

  const data = status.data;
  const rows = data?.artifacts ?? [];
  const missing = rows.filter((r) => r.in_lock && !r.mirrored);
  const missingBytes = missing.reduce((n, r) => n + (r.size ?? 0), 0);
  const mismatched = rows.filter((r) => mirrorState(r, verified[r.name]) === "mismatch");
  const running = data?.fetch.running ?? false;
  const packsInvolved = Array.from(new Set(missing.flatMap((r) => r.packs))).sort();

  return (
    <div className="px-6 pb-8 pt-4">
      <PageHead
        title="Downloads and mirror"
        description="Where LabForge keeps the files packs download, and how it checks them."
        actions={
          <>
            <Button variant="secondary" loading={verifyAll.isPending} loadingLabel="Checking" onClick={() => verifyAll.mutate()} disabled={!rows.some((r) => r.mirrored)}>
              <ShieldCheck aria-hidden="true" /> Verify all
            </Button>
            <Button onClick={() => setDownloadOpen(true)} disabled={data?.air_gapped || running || missing.length === 0}>
              <Download aria-hidden="true" /> {running ? "Downloading…" : "Download all missing"}
            </Button>
          </>
        }
      />

      {data?.air_gapped && (
        <Callout tone="warn" title="Air-gapped mode is on" className="mb-4" action={<Button size="sm" variant="secondary" onClick={() => airGap.mutate(false)}>Turn off air-gapped mode</Button>}>
          LabForge makes no downloads and no NVD calls. Builds use only what the mirror holds, and anything missing is listed, never fetched.
        </Callout>
      )}
      {mismatched.map((r) => (
        <Callout
          key={r.name}
          tone="bad"
          className="mb-4"
          title={`${r.name} does not match its pinned hash`}
          action={
            <Button size="sm" variant="secondary" onClick={() => setRemoving(r)}>
              Remove it
            </Button>
          }
        >
          This file changed since it was pinned, so LabForge won&apos;t use it. Delete it and download it again.
        </Callout>
      ))}
      {data?.fetch.error && (
        <Callout tone="bad" title="The last download failed" className="mb-4">
          {data.fetch.error}
        </Callout>
      )}

      <section className="mb-4 rounded-lg border border-line bg-bg-1 p-4" aria-labelledby="mirror-card">
        <h2 id="mirror-card" className="text-sm font-semibold">
          Offline mirror
        </h2>
        <p className="mb-3 text-xs text-ink-mute">Keeps every pinned file on this machine so labs build without internet.</p>
        {status.isPending ? (
          <Skeleton className="h-10" />
        ) : status.isError ? (
          <Callout tone="bad" title="Could not read the mirror">
            Is the API running? Reload the page to try again.
          </Callout>
        ) : (
          <>
            <ProgressRow
              aria-label="Mirror disk use"
              value={mirrorFraction(data!.used_bytes, data!.free_bytes) * 100}
              caption={`${fmtBytes(data!.used_bytes)} used, ${fmtBytes(data!.free_bytes)} free`}
            />
            <div className="mt-3 text-xs text-ink-mute">Mirror folder</div>
            <code className="mt-1 block max-w-full truncate rounded-md border border-line bg-bg-2 px-2.5 py-1.5 font-mono text-xs" title={data!.mirror_dir}>
              {data!.mirror_dir}
            </code>
            <p className="mt-1 text-[11px] text-ink-mute">
              To move it, set <code className="font-mono">LABFORGE_ARTIFACT_MIRROR_DIR</code> and restart the API.
            </p>
          </>
        )}
      </section>

      <section className="mb-4 rounded-lg border border-line bg-bg-1 p-4" aria-labelledby="air-gap-card">
        <h2 id="air-gap-card" className="mb-2 text-sm font-semibold">
          Air-gapped mode
        </h2>
        <SwitchRow
          label="Block all network access"
          hint="Use this on a lab network with no internet. Missing items are listed, never fetched."
          checked={!!data?.air_gapped}
          disabled={!data || airGap.isPending}
          onCheckedChange={(on) => airGap.mutate(on)}
        />
      </section>

      <section aria-labelledby="pinned-heading">
        <div className="mb-2 flex items-center gap-2">
          <h2 id="pinned-heading" className="text-sm font-semibold">
            Pinned artifacts
          </h2>
          <Chip className="ml-auto">{rows.length} item{rows.length === 1 ? "" : "s"}</Chip>
        </div>
        {status.isPending ? (
          <Skeleton className="h-40" />
        ) : (
          <DataTable twoLine>
            <thead>
              <tr>
                <Th>Artifact</Th>
                <Th align="right">Size</Th>
                <Th>Pinned hash</Th>
                <Th>Status</Th>
                <Th align="right">Actions</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => {
                const state = mirrorState(r, verified[r.name]);
                const busy = download.isPending || running;
                return (
                  <tr key={r.name} aria-selected={state === "mismatch" || undefined}>
                    <Td>
                      <div className="font-medium">{r.name}</div>
                      <div className="text-[11px] text-ink-mute">
                        {KIND_LABEL[r.kind]}
                        {r.packs.length > 0 && ` · used by ${r.packs.length} pack${r.packs.length === 1 ? "" : "s"}`}
                      </div>
                    </Td>
                    <Td num>{fmtBytes(r.size)}</Td>
                    <Td mono>
                      <span className="inline-flex items-center gap-1">
                        {shortHash(r.sha256)}
                        {r.sha256 && <CopyHash sha={r.sha256} />}
                      </span>
                    </Td>
                    <Td>
                      <Chip tone={STATE_TONE[state]}>{STATE_LABEL[state]}</Chip>
                    </Td>
                    <Td actions>
                      <span className="inline-flex items-center gap-1">
                        {state === "missing" || state === "mismatch" ? (
                          <Button size="sm" variant="secondary" disabled={data?.air_gapped || busy || !r.in_lock} onClick={() => download.mutate([r.name])}>
                            {state === "mismatch" ? "Download again" : "Download"}
                          </Button>
                        ) : (
                          <Button size="sm" variant="ghost" disabled={!r.on_disk} loading={verifyOne.isPending && verifyOne.variables === r.name} loadingLabel="Checking" onClick={() => verifyOne.mutate(r.name)}>
                            Verify
                          </Button>
                        )}
                        {r.on_disk && (
                          <Button size="sm" variant="ghost" onClick={() => setRemoving(r)}>
                            Remove
                          </Button>
                        )}
                      </span>
                    </Td>
                  </tr>
                );
              })}
              {rows.length === 0 && (
                <tr>
                  <Td colSpan={5} className="text-ink-mute">
                    No pack downloads a file yet.
                  </Td>
                </tr>
              )}
            </tbody>
          </DataTable>
        )}
      </section>
      <p className="mt-4 text-xs text-ink-mute">
        Looking for a pack? <Link href="/packs" className="text-info-fg hover:underline">Open the pack library</Link>.
      </p>

      <Dialog open={downloadOpen} onOpenChange={setDownloadOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Download {missing.length} missing file{missing.length === 1 ? "" : "s"}?</DialogTitle>
            <DialogDescription>
              About {fmtBytes(missingBytes)} in all. Each file is checked against its pinned hash, and one that doesn&apos;t match is deleted.
            </DialogDescription>
          </DialogHeader>
          {packsInvolved.length > 0 && (
            <p className="text-xs text-ink-mute">
              Packs involved: <span className="font-mono">{packsInvolved.join(", ")}</span>
            </p>
          )}
          <ul className="m-0 max-h-48 list-none space-y-1 overflow-auto p-0 font-mono text-xs">
            {missing.map((r) => (
              <li key={r.name} className="flex justify-between gap-3">
                <span className="truncate">{r.name}</span>
                <span className="text-ink-mute">{fmtBytes(r.size)}</span>
              </li>
            ))}
          </ul>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDownloadOpen(false)}>
              Cancel
            </Button>
            <Button loading={download.isPending} loadingLabel="Starting" onClick={() => download.mutate(missing.map((r) => r.name))}>
              Download
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>

      <Dialog open={!!removing} onOpenChange={(o) => !o && setRemoving(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Remove {removing?.name} from the mirror?</DialogTitle>
            <DialogDescription>
              The file is deleted from this machine. Its pin stays, so you can download it again{data?.air_gapped ? ", but not while air-gapped mode is on" : ""}.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRemoving(null)}>
              Cancel
            </Button>
            <Button variant="dangerSolid" loading={remove.isPending} loadingLabel="Removing" onClick={() => removing && remove.mutate(removing.name)}>
              Remove file
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
