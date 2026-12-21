"use client";

import * as React from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Chip } from "@/components/ui/chip";
import { formatSize, useImageActions, type ImageEntry } from "@/lib/api/images";

const OS_LABEL: Record<string, string> = { "windows-10": "Windows 10", "windows-11": "Windows 11", "windows-2019": "Windows Server 2019", "windows-2022": "Windows Server 2022" };

/** Golden images: saved copies of a set-up Windows machine, kept on this computer. */
export function GoldenTab({ images, building, onBuildClose, onBuildOpen }: { images: ImageEntry[]; building: boolean; onBuildClose: () => void; onBuildOpen: () => void }): React.ReactElement {
  const { remove, golden } = useImageActions();
  const list = images.filter((i) => i.kind === "golden");
  const bases = images.filter((i) => i.kind === "windows-base" && i.status === "ready");
  const [source, setSource] = React.useState("");
  const [name, setName] = React.useState("");
  React.useEffect(() => { if (building) { setSource(bases[0]?.id ?? ""); setName(""); } }, [building]); // eslint-disable-line react-hooks/exhaustive-deps
  const chosen = bases.find((b) => b.id === source);
  const fail = (e: Error) => void toast.error("That did not work", { description: e.message });
  return (
    <>
      {list.length === 0 ? (
        <EmptyState title="No golden images yet" description="A golden image is a saved copy of a Windows machine after setup. Later labs start from it in minutes. Build one from a Windows image that is already downloaded." action={{ label: "Build image…", onClick: onBuildOpen }} />
      ) : (
        <ul className="grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(320px,1fr))]">
          {list.map((g) => (
            <li key={g.id} className="rounded-xl border border-line bg-elev p-4">
              <div className="flex items-center gap-2"><span className="font-medium">{g.name}</span>
                <Chip>{g.status === "ready" ? "Ready" : g.status === "pulling" ? "Saving" : "Not saved"}</Chip>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">{g.os ? (OS_LABEL[g.os] ?? g.os) : "Windows"}</p>
              <p className="mt-2 text-xs text-muted-foreground">{g.updated_at ? `Built ${g.updated_at.slice(0, 10)} · ` : ""}{formatSize(g.size_mb)}</p>
              <p className="mt-1 text-xs text-muted-foreground">{g.note}</p>
              <div className="mt-3 flex justify-end">
                <Button variant="outline" size="sm" className="text-destructive hover:bg-destructive/10" disabled={g.status === "pulling"} onClick={() => remove.mutate(g.id, { onError: fail })}>Delete</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      <Dialog open={building} onOpenChange={(o) => !o && onBuildClose()}>
        <DialogContent>
          <DialogHeader><DialogTitle>Build golden image</DialogTitle><DialogDescription>Saves a copy of a Windows image that is already on this computer.</DialogDescription></DialogHeader>
          {bases.length === 0 ? (
            <Callout tone="warn">No Windows image is downloaded yet. Download one on the Images tab first.</Callout>
          ) : (
            <div className="grid gap-3">
              <div className="grid gap-1"><Label htmlFor="gi-src">Operating system</Label>
                <select id="gi-src" className="h-9 rounded-md border border-line bg-bg-1 px-2 text-sm" value={source} onChange={(e) => setSource(e.target.value)}>{bases.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}</select></div>
              <div className="grid gap-1"><Label htmlFor="gi-name">Name</Label><Input id="gi-name" value={name} placeholder={chosen ? `${chosen.name} golden` : ""} onChange={(e) => setName(e.target.value)} /></div>
              {chosen && <p className="text-sm text-muted-foreground">Estimate: {formatSize(chosen.size_mb)} on disk. The time is a disk copy, usually a few minutes.</p>}
              <p className="text-xs text-muted-foreground">Packs cannot be baked in yet. The copy is the image as it is.</p>
            </div>
          )}
          <DialogFooter>
            <Button variant="secondary" onClick={onBuildClose}>Cancel</Button>
            <Button disabled={!chosen || golden.isPending} onClick={() => golden.mutate({ source_id: source, name: (name || `${chosen?.name} golden`).slice(0, 80) }, { onSuccess: () => { toast.success("Saving a golden image"); onBuildClose(); }, onError: fail })}>Build image</Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
