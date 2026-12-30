"use client";

import * as React from "react";
import type { LabConfig } from "@labforge/schema";
import { reachability, type Cell } from "@/lib/reachability";
import { cn } from "@/lib/utils/cn";

/** Short enough for one line in the table: "✓ tcp/80", "✓ 9200", "✕ tcp/445". */
function cellText(c: Cell): string {
  const what = c.text.replace(/^denied | allowed$/g, "").replace(/^custom\//, "");
  return c.kind === "allowed" ? `✓ ${what}` : c.kind === "denied" ? `✕ ${what}` : c.text;
}

export function NetworkTab({ topology, machines }: { topology: LabConfig | undefined; machines: React.ReactNode }) {
  const [tab, setTab] = React.useState<"matrix" | "dns" | "forwards" | "machines">("matrix");
  const [pick, setPick] = React.useState<{ from: string; to: string } | null>(null);
  const r = React.useMemo(() => (topology ? reachability(topology) : null), [topology]);
  if (!topology || !r) return <div className="card s12"><div className="card-b" style={{ color: "var(--ink-mute)", fontSize: 13 }}>Topology not yet available for this lab.</div></div>;
  const enforced = topology.enforce_edges ?? false;
  const picked = pick ? { ...r.cell(pick.from, pick.to), from: r.hosts.find((h) => h.id === pick.from)?.name, to: r.hosts.find((h) => h.id === pick.to)?.name } : null;
  const dns = topology.dns;
  const tabs = [["matrix", "Matrix"], ["dns", "DNS"], ["forwards", "Port forwards"], ["machines", "Machines"]] as const;
  return (
    <div className="card s12">
      <div className="card-h">
        <h3>Reachability</h3>
        <span className={cn("badge", enforced ? "live" : "warn")}><span className="d" />{enforced ? "Rules enforced" : "Rules not enforced"}</span>
        <div className="grow" />
        <div role="tablist" aria-label="Network view" style={{ display: "flex", gap: 4 }}>
          {tabs.map(([k, label]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} className={cn("btn sm", tab === k && "primary")} onClick={() => setTab(k)}>{label}</button>
          ))}
        </div>
      </div>
      {tab === "matrix" && (
        <div className="card-b">
          <p style={{ color: "var(--ink-mute)", fontSize: 13, margin: "0 0 12px" }}>
            {enforced ? "Rows are sources, columns are targets. Select a cell to see which edge made the rule." : "Edges are not turned into firewall rules on this lab, so every machine can reach every other. Cells show the edges you drew."}
          </p>
          <div style={{ overflowX: "auto" }}>
            <table className="mono" style={{ borderCollapse: "collapse", fontSize: 12 }}>
              <thead><tr><th style={{ padding: "6px 10px", textAlign: "left", color: "var(--ink-mute)" }}>From \ To</th>{r.hosts.map((h) => <th key={h.id} scope="col" style={{ padding: "6px 10px", textAlign: "left", whiteSpace: "nowrap", textTransform: "none", letterSpacing: 0 }}>{h.name}</th>)}</tr></thead>
              <tbody>
                {r.hosts.map((row) => (
                  <tr key={row.id} style={{ borderTop: "1px solid var(--line)" }}>
                    <th scope="row" style={{ padding: "6px 10px", textAlign: "left", whiteSpace: "nowrap", textTransform: "none", letterSpacing: 0 }}>{row.name}</th>
                    {r.hosts.map((col) => {
                      const c = r.cell(row.id, col.id);
                      return (
                        <td key={col.id} style={{ padding: 2 }}>
                          {c.kind === "self" ? <span style={{ padding: "4px 8px", color: "var(--ink-mute)" }}>–</span> : (
                            <button type="button" className="btn sm" aria-pressed={pick?.from === row.id && pick?.to === col.id} onClick={() => setPick({ from: row.id, to: col.id })}
                              style={{
                                whiteSpace: "nowrap",
                                color: c.kind === "allowed" ? undefined : "var(--ink-mute)",
                                ...(c.kind === "open" || c.kind === "blocked" ? { borderColor: "transparent", background: "transparent" } : {}),
                              }}>
                              {cellText(c)}
                            </button>
                          )}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {picked && (
            <div role="status" style={{ marginTop: 12, padding: 12, border: "1px solid var(--line)", borderRadius: 8, fontSize: 13 }}>
              <strong>{picked.from} → {picked.to}</strong>
              <div style={{ color: "var(--ink-mute)", marginTop: 4 }}>
                {picked.kind === "allowed" && <>Allowed on {picked.text.replace(" allowed", "")}. Made by edge {picked.edge}.</>}
                {picked.kind === "denied" && <>Denied. Made by edge {picked.edge}.</>}
                {picked.kind === "blocked" && <>Blocked: no edge allows this, and rules are enforced.</>}
                {picked.kind === "open" && <>Open: no edge, and rules are not enforced on this lab.</>}
              </div>
            </div>
          )}
        </div>
      )}
      {tab === "dns" && (
        <div className="card-b">
          {dns.zones.length === 0 ? (
            <p style={{ color: "var(--ink-mute)", fontSize: 13, margin: 0 }}>No lab domains yet. Add one so phishing and web scenarios use real-looking names.</p>
          ) : (
            <table className="mono" style={{ width: "100%", borderCollapse: "collapse", fontSize: 12 }}>
              <thead><tr style={{ textAlign: "left", color: "var(--ink-mute)" }}><th style={{ padding: "6px 10px" }}>Name</th><th style={{ padding: "6px 10px" }}>Type</th><th style={{ padding: "6px 10px" }}>Value</th></tr></thead>
              <tbody>
                {dns.records.map((rec) => {
                  const z = dns.zones.find((x) => x.id === rec.zone_id);
                  return (
                    <tr key={rec.id} style={{ borderTop: "1px solid var(--line)" }}>
                      <td style={{ padding: "6px 10px" }}>{rec.name === "@" ? z?.domain : `${rec.name}.${z?.domain}`}{z?.kind === "lookalike" && <span className="badge warn" style={{ marginLeft: 8 }}>lookalike</span>}</td>
                      <td style={{ padding: "6px 10px" }}>{rec.type}</td>
                      <td style={{ padding: "6px 10px" }}>{rec.value}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          <p style={{ color: "var(--ink-mute)", fontSize: 12, margin: "12px 0 0" }}>Live DNS queries are not recorded yet, so only the configured records are listed.</p>
        </div>
      )}
      {tab === "forwards" && (
        <div className="card-b" style={{ color: "var(--ink-mute)", fontSize: 13 }}>Port forwards are not built yet. Use the service links on each machine to reach its web pages.</div>
      )}
      {tab === "machines" && machines}
    </div>
  );
}
