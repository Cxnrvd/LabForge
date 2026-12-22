"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError } from "@/lib/api/client";
import { clashSummary, planImport, type ImportedMachine } from "@/lib/import-plan";
import { useTopologyStore, type FlowNode } from "@/lib/store/topology-store";

const TYPES: Array<[string, string]> = [
  ["server", "Server"], ["workstation", "Workstation"], ["domain_controller", "Domain controller"], ["database", "Database"],
  ["attacker", "Attacker"], ["router", "Router"], ["firewall", "Firewall"], ["unknown", "Unknown"],
];
const OSES: Array<[string, string]> = [
  ["ubuntu_2204", "Ubuntu 22.04"], ["ubuntu_2404", "Ubuntu 24.04"], ["debian_12", "Debian 12"], ["windows_server_2022", "Windows Server 2022"],
  ["windows_server_2019", "Windows Server 2019"], ["windows_10", "Windows 10"], ["windows_11", "Windows 11"], ["kali_rolling", "Kali"],
];
const KIND: Record<string, string> = { vagrant: "Vagrantfile", compose: "docker-compose.yml", nmap: "nmap XML" };
const sel = "h-8 rounded-md border border-line bg-bg-1 px-1 text-sm";

const SCAN_LABEL: Record<string, { text: string; cls: string }> = {
  reproducible: { text: "Rebuilds as scanned", cls: "text-ok-fg" },
  approximate: { text: "Close match", cls: "text-warn-fg" },
  stub: { text: "No pack yet", cls: "text-warn-fg" },
  unknown: { text: "Service not identified", cls: "text-ink-mute" },
};

function ScanBadge({ row, onToggle }: { row: ImportedMachine; onToggle: (v: boolean) => void }): React.ReactElement {
  const label = SCAN_LABEL[row.scan_status ?? "unknown"]!;
  const has = (row.packs?.length ?? 0) > 0;
  return (
    <span className="mt-0.5 block">
      <span className={`font-medium ${label.cls}`}>{label.text}</span>
      {row.services?.filter((s) => s.note).map((s) => (
        <span key={s.port} className="block text-muted-foreground">{s.port}: {s.note}</span>
      ))}
      {has && (
        <label className="mt-0.5 flex items-center gap-1.5">
          <input type="checkbox" checked={row.attach_packs !== false} onChange={(e) => onToggle(e.target.checked)} aria-label={`Attach packs to ${row.host}`} />
          Attach {row.packs!.map((p) => p.id).join(", ")}
        </label>
      )}
    </span>
  );
}

/** Import into canvas: drop or paste a Vagrantfile, docker-compose.yml or nmap XML, map the machines, add them. */
export function ImportDialog({ open, onClose }: { open: boolean; onClose: () => void }): React.ReactElement {
  const [text, setText] = React.useState("");
  const [fileName, setFileName] = React.useState("");
  const [kind, setKind] = React.useState<string | null>(null);
  const [rows, setRows] = React.useState<ImportedMachine[]>([]);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [target, setTarget] = React.useState<"new" | "merge">("merge");
  const labName = useTopologyStore((s) => s.meta.name);
  const hasNodes = useTopologyStore((s) => s.nodes.length > 0);

  React.useEffect(() => {
    if (open) {
      setText(""); setFileName(""); setKind(null); setRows([]); setError(null);
      setTarget(useTopologyStore.getState().nodes.length > 0 ? "merge" : "new");
    }
  }, [open]);

  const readFile = async (f: File | undefined) => {
    if (!f) return;
    setFileName(f.name);
    setText(await f.text());
  };
  const next = async () => {
    setBusy(true); setError(null);
    try {
      const r = await api.importParse(text);
      if (r.machines.length === 0) { setError("No machines were found in that file."); return; }
      setKind(r.kind); setRows(r.machines);
    } catch (e) { setError((e as ApiError).detail ?? "That file could not be read."); }
    finally { setBusy(false); }
  };
  const setRow = (i: number, p: Partial<ImportedMachine>) => setRows(rows.map((r, k) => (k === i ? { ...r, ...p, needs_choice: p.type ? p.type === "unknown" : r.needs_choice } : r)));
  const blocked = rows.some((r) => r.type === "unknown");

  const create = () => {
    const s = useTopologyStore.getState();
    if (target === "new") s.reset();
    const st = useTopologyStore.getState();
    const flow = st.nodes.filter((n): n is FlowNode => n.type !== "zone");
    const used = new Set(flow.map((n) => n.data.topologyNode.config.ip));
    const [a, b, c] = st.meta.network_cidr.split("/")[0]!.split(".").map(Number);
    const alloc = (u: Set<string>): string => { for (let i = 100; i < 254; i++) { const ip = `${a}.${b}.${c}.${i}`; if (!u.has(ip)) return ip; } return `${a}.${b}.${c}.254`; };
    const plan = planImport(rows, flow.map((n) => n.data.topologyNode.config.hostname), used, st.meta.network_cidr, alloc);
    st.importMachines(plan.machines);
    notify.success(clashSummary(plan.machines.length, plan.renamed, plan.renumbered));
    onClose();
  };

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="w-[min(920px,95vw)] max-w-none sm:max-w-none">
        <DialogHeader>
          <DialogTitle>Import into canvas</DialogTitle>
          <DialogDescription>Machines are read from the text. Nothing in it is run.</DialogDescription>
        </DialogHeader>
        {!kind ? (
          <div className="grid gap-3">
            <label
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => { e.preventDefault(); void readFile(e.dataTransfer.files[0]); }}
              className="flex flex-col items-center gap-2 rounded-lg border border-dashed border-line p-6 text-sm"
            >
              <span>Drop a Vagrantfile, docker-compose.yml or nmap XML here</span>
              <span className="text-muted-foreground">or choose a file</span>
              <input type="file" className="sr-only" aria-label="Choose a file" onChange={(e) => void readFile(e.target.files?.[0])} />
              <span className="rounded-md border border-line px-3 py-1">Choose a file</span>
              {fileName && <span className="font-mono text-xs">{fileName}</span>}
            </label>
            <div className="grid gap-1">
              <label htmlFor="imp-text" className="text-sm">Or paste the text</label>
              <textarea id="imp-text" className="min-h-32 w-full rounded-md border border-line bg-bg-1 p-2 font-mono text-xs" value={text} onChange={(e) => setText(e.target.value)} />
            </div>
            {error && <Callout tone="bad">{error}</Callout>}
          </div>
        ) : (
          <div className="grid gap-3">
            <p className="text-sm">Found {rows.length} {rows.length === 1 ? "machine" : "machines"} in {KIND[kind] ?? kind}.{blocked ? " Rows in amber need a choice." : ""}</p>
            <div className="max-h-[50vh] overflow-auto">
              <table className="w-full text-sm">
                <thead><tr className="text-left text-xs text-muted-foreground"><th className="p-1">Host</th><th className="p-1">IP</th><th className="p-1">Machine type</th><th className="p-1">OS</th><th className="p-1">Roles guessed</th></tr></thead>
                <tbody>
                  {rows.map((r, i) => (
                    <tr key={i} className={r.type === "unknown" ? "bg-amber-500/15" : ""}>
                      <td className="p-1 font-mono">{r.host}{r.type === "unknown" && <span className="block font-sans text-xs">Choose a type</span>}</td>
                      <td className="p-1 font-mono">{r.ip ?? "next free"}</td>
                      <td className="p-1"><select aria-label={`Machine type for ${r.host}`} className={sel} value={r.type} onChange={(e) => setRow(i, { type: e.target.value })}>{TYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></td>
                      <td className="p-1"><select aria-label={`OS for ${r.host}`} className={sel} value={r.os ?? "ubuntu_2204"} onChange={(e) => setRow(i, { os: e.target.value })}>{OSES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></td>
                      <td className="p-1 text-xs">
                        {r.roles.length ? r.roles.join(", ") : "Unknown role"}
                        {r.open_ports && <span className="block text-muted-foreground">Open: {r.open_ports.join(", ")}</span>}
                        {r.scan_status && <ScanBadge row={r} onToggle={(v) => setRow(i, { attach_packs: v })} />}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <fieldset className="flex flex-wrap items-center gap-4 text-sm">
              <legend className="sr-only">Create in</legend>
              <span>Create in</span>
              <label className="flex items-center gap-1"><input type="radio" name="imp-target" checked={target === "new"} onChange={() => setTarget("new")} />New lab</label>
              <label className="flex items-center gap-1"><input type="radio" name="imp-target" checked={target === "merge"} disabled={!hasNodes} onChange={() => setTarget("merge")} />Merge into {labName}</label>
            </fieldset>
            {target === "new" && hasNodes && <Callout tone="warn">New lab clears what is on the canvas now.</Callout>}
          </div>
        )}
        <DialogFooter>
          <Button variant="secondary" onClick={kind ? () => setKind(null) : onClose}>{kind ? "Back" : "Cancel"}</Button>
          {kind ? <Button disabled={blocked} onClick={create}>Create canvas</Button> : <Button disabled={!text.trim() || busy} loading={busy} onClick={() => void next()}>Next</Button>}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
