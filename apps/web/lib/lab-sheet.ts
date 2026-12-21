import type { LabSheetData } from "@/lib/api/client";

type Conn = LabSheetData["connections"][number];

/**
 * Lines of machines for the diagram, following the allowed connections: each line is a chain
 * (kali, web01, db01), then any machine with no connection stands alone.
 */
export function diagramChains(machines: string[], connections: Conn[]): string[][] {
  const out = new Map<string, string[]>();
  const hasIn = new Set<string>();
  for (const c of connections) {
    if (c.from === c.to) continue;
    out.set(c.from, [...(out.get(c.from) ?? []), c.to]);
    hasIn.add(c.to);
  }
  const used = new Set<string>();
  const chains: string[][] = [];
  const starts = [...out.keys()].filter((h) => !hasIn.has(h));
  const walk = (start: string): void => {
    const chain = [start];
    used.add(start);
    let cur = start;
    for (;;) {
      const next = (out.get(cur) ?? []).find((n) => !used.has(n));
      if (!next) break;
      chain.push(next);
      used.add(next);
      cur = next;
    }
    chains.push(chain);
  };
  for (const s of starts) {
    while ((out.get(s) ?? []).some((n) => !used.has(n)) || !used.has(s)) {
      walk(s);
      if (used.has(s) && !(out.get(s) ?? []).some((n) => !used.has(n))) break;
    }
  }
  // Cycles and leftovers: start from any machine that has a connection and is not drawn yet.
  for (const h of out.keys()) if (!used.has(h)) walk(h);
  const drawnEdges = new Set<string>();
  for (const ch of chains) for (let i = 0; i < ch.length - 1; i++) drawnEdges.add(`${ch[i]}>${ch[i + 1]}`);
  for (const c of connections) {
    const key = `${c.from}>${c.to}`;
    if (c.from !== c.to && !drawnEdges.has(key)) {
      chains.push([c.from, c.to]);
      drawnEdges.add(key);
    }
  }
  for (const m of machines) if (!used.has(m) && !chains.some((c) => c.includes(m))) chains.push([m]);
  return chains;
}

/** "kali to web01 on 80, web01 to db01 on 3306". */
export function connectionCaption(connections: Conn[]): string {
  if (connections.length === 0) return "";
  const parts = connections.map((c) => `${c.from} to ${c.to}${c.port ? ` on ${c.port}` : ""}`);
  return `Arrows show allowed connections: ${parts.join(", ")}.`;
}
