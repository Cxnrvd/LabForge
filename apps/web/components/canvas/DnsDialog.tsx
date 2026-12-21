"use client";

import * as React from "react";
import { DnsConfig, type DnsRecord, type DnsZone, type TopologyNode } from "@labforge/schema";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { CertificatesTab } from "@/components/canvas/CertificatesTab";
import { Switch } from "@/components/ui/switch";
import { useTopologyStore } from "@/lib/store/topology-store";
import { cn } from "@/lib/utils/cn";

const EMPTY: DnsConfig = { zones: [], records: [], point_all_at_lab_dns: true };
const KINDS: Array<[DnsZone["kind"], string]> = [["internal", "Internal"], ["lookalike", "Lookalike"], ["fake-internet", "Fake internet"]];
const sel = "h-9 rounded-md border border-line bg-bg-1 px-2 text-sm";
const rid = () => Math.random().toString(36).slice(2, 10);

/** Lab domains and records. Machines in a Docker lab are pointed at a small DNS machine that answers them. */
export function DnsDialog({ open, onClose }: { open: boolean; onClose: () => void }): React.ReactElement {
  const meta = useTopologyStore((s) => s.meta);
  const setMeta = useTopologyStore((s) => s.setMeta);
  const nodes = useTopologyStore((s) => s.nodes);
  const machines: TopologyNode[] = nodes.flatMap((n) => ("topologyNode" in n.data ? [n.data.topologyNode as TopologyNode] : []));
  const [tab, setTab] = React.useState<"zones" | "records" | "certs">("zones");
  const [draft, setDraft] = React.useState<DnsConfig>(meta.dns ?? EMPTY);
  const [domain, setDomain] = React.useState("");
  const [kind, setKind] = React.useState<DnsZone["kind"]>("internal");
  const [rec, setRec] = React.useState({ zone_id: "", name: "", type: "A" as DnsRecord["type"], value: "", node_id: "" });
  const [error, setError] = React.useState<string | null>(null);
  React.useEffect(() => { if (open) { setDraft(meta.dns ?? EMPTY); setError(null); } }, [open, meta.dns]);

  const check = (next: DnsConfig): boolean => {
    const r = DnsConfig.safeParse(next);
    if (!r.success) { setError(r.error.issues[0]?.message ?? "That is not valid"); return false; }
    setError(null);
    setDraft(next);
    return true;
  };
  const addZone = () => {
    const d = domain.trim().toLowerCase();
    if (!d) return;
    if (draft.zones.some((z) => z.domain === d)) return setError(`${d} is already listed`);
    if (check({ ...draft, zones: [...draft.zones, { id: `z-${rid()}`, domain: d, kind }] })) setDomain("");
  };
  const addRecord = () => {
    const zone = rec.zone_id || draft.zones[0]?.id;
    if (!zone) return setError("Add a domain first");
    const node = machines.find((m) => m.id === rec.node_id);
    const value = (rec.type === "A" && node ? node.config.ip : rec.value).trim();
    if (check({ ...draft, records: [...draft.records, { id: `r-${rid()}`, zone_id: zone, name: rec.name.trim().toLowerCase() || "@", type: rec.type, value, node_id: node?.id ?? null }] }))
      setRec({ ...rec, name: "", value: "", node_id: "" });
  };
  const save = () => { setMeta({ dns: draft }); onClose(); };
  const zoneName = (id: string) => draft.zones.find((z) => z.id === id)?.domain ?? "?";
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-[640px]">
        <DialogHeader>
          <DialogTitle>DNS and certificates</DialogTitle>
          <DialogDescription>Fake domains for phishing and web scenarios. Docker labs get a small DNS machine that answers them; VM labs do not serve these yet.</DialogDescription>
        </DialogHeader>
        <div role="tablist" aria-label="DNS" className="flex gap-1">
          {([["zones", "Zones"], ["records", "Records"], ["certs", "Certificates"]] as const).map(([k, l]) => (
            <Button key={k} role="tab" aria-selected={tab === k} size="sm" variant={tab === k ? "default" : "secondary"} onClick={() => setTab(k)}>{l}</Button>
          ))}
        </div>
        {error && <p role="alert" className="text-sm text-danger-fg">{error}</p>}
        {tab === "zones" ? (
          <div className="space-y-3">
            {draft.zones.length === 0 && <p className="text-sm text-muted-foreground">No lab domains yet. Add one so phishing and web scenarios use real-looking names.</p>}
            <ul className="space-y-1">
              {draft.zones.map((z) => (
                <li key={z.id} className="flex items-center gap-2 text-sm">
                  <span className="font-mono">{z.domain}</span>
                  <span className={cn("rounded-full border px-2 text-[11px]", z.kind === "lookalike" && "border-warning text-warning-fg")}>{KINDS.find(([k]) => k === z.kind)?.[1]}</span>
                  <span className="grow" />
                  <Button size="sm" variant="ghost" aria-label={`Remove ${z.domain}`} onClick={() => check({ zones: draft.zones.filter((x) => x.id !== z.id), records: draft.records.filter((r) => r.zone_id !== z.id), point_all_at_lab_dns: draft.point_all_at_lab_dns })}>Remove</Button>
                </li>
              ))}
            </ul>
            <div className="flex flex-wrap items-end gap-2">
              <div className="grid gap-1"><Label htmlFor="dns-domain">Domain</Label><Input id="dns-domain" value={domain} onChange={(e) => setDomain(e.target.value)} placeholder="acme.lab" className="font-mono" /></div>
              <div className="grid gap-1"><Label htmlFor="dns-kind">Type</Label><select id="dns-kind" className={sel} value={kind} onChange={(e) => setKind(e.target.value as DnsZone["kind"])}>{KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></div>
              <Button size="sm" onClick={addZone}>Add domain</Button>
            </div>
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="dns-all" className="text-sm">Point every machine at lab DNS</Label>
              <Switch id="dns-all" checked={draft.point_all_at_lab_dns} onCheckedChange={(v) => setDraft({ ...draft, point_all_at_lab_dns: v })} />
            </div>
          </div>
        ) : tab === "certs" ? (
          <CertificatesTab domains={draft.records.filter((r) => r.type === "A" || r.type === "CNAME").map((r) => ({ domain: `${r.name === "@" ? "" : `${r.name}.`}${zoneName(r.zone_id)}`, machine: machines.find((m) => m.id === r.node_id)?.config.hostname ?? null }))} />
        ) : (
          <div className="space-y-3">
            {draft.records.length === 0 ? <p className="text-sm text-muted-foreground">No records yet.</p> : (
              <table className="w-full text-sm"><thead><tr className="text-left text-xs text-muted-foreground"><th>Name</th><th>Type</th><th>Value</th><th /></tr></thead>
                <tbody>{draft.records.map((r) => (
                  <tr key={r.id}><td className="font-mono">{r.name === "@" ? zoneName(r.zone_id) : `${r.name}.${zoneName(r.zone_id)}`}</td><td>{r.type}</td><td className="font-mono">{r.value}</td>
                    <td><Button size="sm" variant="ghost" aria-label={`Remove ${r.name} ${r.type}`} onClick={() => check({ ...draft, records: draft.records.filter((x) => x.id !== r.id) })}>Remove</Button></td></tr>
                ))}</tbody></table>
            )}
            <div className="flex flex-wrap items-end gap-2">
              <div className="grid gap-1"><Label htmlFor="rec-zone">Domain</Label><select id="rec-zone" className={sel} value={rec.zone_id || draft.zones[0]?.id || ""} onChange={(e) => setRec({ ...rec, zone_id: e.target.value })}>{draft.zones.map((z) => <option key={z.id} value={z.id}>{z.domain}</option>)}</select></div>
              <div className="grid gap-1"><Label htmlFor="rec-name">Name</Label><Input id="rec-name" className="w-28 font-mono" value={rec.name} onChange={(e) => setRec({ ...rec, name: e.target.value })} placeholder="www or @" /></div>
              <div className="grid gap-1"><Label htmlFor="rec-type">Type</Label><select id="rec-type" className={sel} value={rec.type} onChange={(e) => setRec({ ...rec, type: e.target.value as DnsRecord["type"] })}>{["A", "CNAME", "MX", "TXT"].map((t) => <option key={t}>{t}</option>)}</select></div>
              {rec.type === "A" && (
                <div className="grid gap-1"><Label htmlFor="rec-node">Machine</Label><select id="rec-node" className={sel} value={rec.node_id} onChange={(e) => setRec({ ...rec, node_id: e.target.value })}><option value="">Type an address</option>{machines.map((m) => <option key={m.id} value={m.id}>{m.config.hostname} ({m.config.ip})</option>)}</select></div>
              )}
              {!(rec.type === "A" && rec.node_id) && <div className="grid gap-1"><Label htmlFor="rec-value">Value</Label><Input id="rec-value" className="w-44 font-mono" value={rec.value} onChange={(e) => setRec({ ...rec, value: e.target.value })} placeholder={rec.type === "A" ? "10.0.0.5" : rec.type === "TXT" ? "v=spf1 -all" : "mail.acme.lab"} /></div>}
              <Button size="sm" onClick={addRecord} disabled={draft.zones.length === 0}>Add record</Button>
            </div>
          </div>
        )}
        <DialogFooter><Button variant="secondary" onClick={onClose}>Cancel</Button><Button onClick={save}>Save</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
