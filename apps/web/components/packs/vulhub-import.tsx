"use client";

import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { api, type ApiError, type VulhubScan } from "@/lib/api/client";

const LABEL = { ready: "Ready", review: "Needs review", unsupported: "Unsupported" } as const;

/** Packs > Import > From Vulhub: choose a Vulhub folder on this computer, review what was found, import the ready ones. */
export function VulhubImport({ open, onClose, onRunChecks }: { open: boolean; onClose: () => void; onRunChecks: () => void }): React.ReactElement {
  const qc = useQueryClient();
  const [step, setStep] = React.useState<"source" | "results" | "done">("source");
  const [path, setPath] = React.useState("");
  const [scan, setScan] = React.useState<VulhubScan | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [readyOnly, setReadyOnly] = React.useState(true);
  const [q, setQ] = React.useState("");
  const [picked, setPicked] = React.useState<Set<string>>(new Set());
  const [result, setResult] = React.useState<{ imported: string[]; skipped: { path: string; reason: string }[] } | null>(null);

  React.useEffect(() => {
    if (open) { setStep("source"); setScan(null); setError(null); setPicked(new Set()); setResult(null); setQ(""); setReadyOnly(true); }
  }, [open]);

  const run = async () => {
    setBusy(true); setError(null);
    try {
      const s = await api.scanVulhub(path.trim());
      setScan(s);
      setPicked(new Set(s.entries.filter((e) => e.status === "ready").map((e) => e.path)));
      setStep("results");
    } catch (e) { setError((e as ApiError).detail ?? "Could not read that folder."); }
    finally { setBusy(false); }
  };
  const doImport = async () => {
    setBusy(true); setError(null);
    try {
      setResult(await api.importVulhub(path.trim(), [...picked]));
      void qc.invalidateQueries({ queryKey: ["packs"] });
      setStep("done");
    } catch (e) { setError((e as ApiError).detail ?? "The import failed."); }
    finally { setBusy(false); }
  };

  const rows = (scan?.entries ?? []).filter((e) => (!readyOnly || e.status === "ready") && (!q || `${e.path} ${e.product} ${e.cves.join(" ")}`.toLowerCase().includes(q.toLowerCase())));
  const toggle = (p: string, on: boolean) => setPicked((s) => { const n = new Set(s); if (on) n.add(p); else n.delete(p); return n; });
  const c = scan?.counts;

  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-[860px] max-w-full overflow-auto sm:max-w-[860px]">
        <SheetHeader>
          <SheetTitle>Import from Vulhub</SheetTitle>
          <SheetDescription>Reads a Vulhub folder on this computer and makes a pack from each ready environment.</SheetDescription>
        </SheetHeader>
        <ol className="mt-3 flex gap-3 text-xs text-muted-foreground" aria-label="Steps">
          {([["source", "Source"], ["results", "Results"], ["done", "Done"]] as const).map(([k, l]) => <li key={k} aria-current={step === k ? "step" : undefined} className={step === k ? "font-semibold text-foreground" : ""}>{l}</li>)}
        </ol>
        {error && <Callout tone="bad" className="mt-3">{error}</Callout>}

        {step === "source" && (
          <div className="mt-4 grid gap-3">
            <div className="grid gap-1">
              <Label htmlFor="vh-path">Local folder</Label>
              <Input id="vh-path" className="font-mono" placeholder="/path/to/vulhub" value={path} onChange={(e) => setPath(e.target.value)} />
            </div>
            <Callout tone="info">LabForge does not download from the internet. Clone Vulhub yourself, then choose the folder that holds the product folders.</Callout>
            <div><Button loading={busy} disabled={!path.trim()} onClick={() => void run()}>Scan</Button></div>
          </div>
        )}

        {step === "results" && scan && c && (
          <div className="mt-4 grid gap-3">
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <label className="flex items-center gap-1"><input type="checkbox" checked={readyOnly} onChange={(e) => setReadyOnly(e.target.checked)} />Ready only</label>
              <Input aria-label="Search environments" className="w-56" placeholder="Search" value={q} onChange={(e) => setQ(e.target.value)} />
              <span className="text-muted-foreground">{c.ready} ready · {c.review} need review · {c.unsupported} unsupported</span>
            </div>
            <div className="max-h-[55vh] overflow-auto">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs text-muted-foreground"><th className="p-1"><span className="sr-only">Select</span></th><th className="p-1">Path</th><th className="p-1">Product</th><th className="p-1">CVEs</th><th className="p-1">Fidelity</th><th className="p-1">Status</th></tr></thead>
                <tbody>
                  {rows.map((e) => (
                    <tr key={e.path}>
                      <td className="p-1"><input type="checkbox" aria-label={`Select ${e.path}`} disabled={e.status !== "ready"} checked={picked.has(e.path)} onChange={(ev) => toggle(e.path, ev.target.checked)} /></td>
                      <td className="p-1 font-mono text-xs">{e.path}</td>
                      <td className="p-1">{e.product}</td>
                      <td className="p-1">{e.cves.map((v) => <Chip key={v} mono>{v}</Chip>)}</td>
                      <td className="p-1">Real</td>
                      <td className="p-1">{LABEL[e.status]}{e.reason && <span className="block text-xs text-muted-foreground">{e.reason}</span>}</td>
                    </tr>
                  ))}
                  {rows.length === 0 && <tr><td colSpan={6} className="p-3 text-muted-foreground">Nothing matches.</td></tr>}
                </tbody>
              </table>
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setStep("source")}>Back</Button>
              <Button loading={busy} loadingLabel="Importing" disabled={picked.size === 0} onClick={() => void doImport()}>Import {picked.size} {picked.size === 1 ? "pack" : "packs"}</Button>
            </div>
          </div>
        )}

        {step === "done" && result && (
          <div className="mt-4 grid gap-3">
            <h3 className="font-medium">{result.imported.length} {result.imported.length === 1 ? "pack" : "packs"} imported</h3>
            <p className="text-sm text-muted-foreground">They are in your library now.{result.skipped.length ? ` ${result.skipped.length} could not be imported.` : ""}</p>
            <ul className="max-h-48 list-disc overflow-auto pl-5 text-sm">{result.imported.slice(0, 50).map((id) => <li key={id} className="font-mono text-xs">{id}</li>)}</ul>
            {result.skipped.length > 0 && <ul className="list-disc pl-5 text-xs text-muted-foreground">{result.skipped.slice(0, 10).map((s) => <li key={s.path}>{s.path}: {s.reason}</li>)}</ul>}
            <div className="flex justify-end gap-2"><Button variant="secondary" onClick={onClose}>Close</Button><Button onClick={() => { onClose(); onRunChecks(); }}>Run checks on imported packs</Button></div>
          </div>
        )}
      </SheetContent>
    </Sheet>
  );
}
