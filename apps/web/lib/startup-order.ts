/** Start order in the browser: the wave a machine falls in, and any loop. Mirrors services/startup_order.py. */

export interface Waiter {
  hostname: string;
  start_after: string[];
}

export function waves(nodes: Waiter[]): { waves: string[][]; loop: string[] | null } {
  const known = new Set(nodes.map((n) => n.hostname));
  const after = new Map(nodes.map((n) => [n.hostname, n.start_after.filter((d) => known.has(d) && d !== n.hostname)]));
  const state = new Map<string, 1 | 2>();
  const stack: string[] = [];
  const visit = (h: string): string[] | null => {
    state.set(h, 1);
    stack.push(h);
    for (const d of after.get(h) ?? []) {
      if (state.get(d) === 1) return [...stack.slice(stack.indexOf(d)), d];
      if (!state.has(d)) {
        const f = visit(d);
        if (f) return f;
      }
    }
    stack.pop();
    state.set(h, 2);
    return null;
  };
  for (const h of after.keys()) {
    if (!state.has(h)) {
      const f = visit(h);
      if (f) return { waves: [], loop: f };
    }
  }
  const level = new Map<string, number>();
  const depth = (h: string): number => {
    if (!level.has(h)) level.set(h, 1 + Math.max(0, ...(after.get(h) ?? []).map(depth)));
    return level.get(h)!;
  };
  const out: string[][] = [];
  for (const n of nodes) (out[depth(n.hostname) - 1] ??= []).push(n.hostname);
  return { waves: out, loop: null };
}

export function loopMessage(loop: string[]): string {
  const parts = loop.slice(0, -1).map((a, i) => `${a} waits for ${loop[i + 1]}`);
  return `Start order loops: ${parts.join(" and ")}. Remove one of them.`;
}
