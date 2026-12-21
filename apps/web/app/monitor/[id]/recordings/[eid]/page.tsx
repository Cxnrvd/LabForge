"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import type { Terminal as XTerm } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { api } from "@/lib/api/client";

const SPEEDS = [0.5, 1, 2, 4];

/** Plays back a recorded terminal session. */
export default function RecordingPage(): React.ReactElement {
  const { id, eid } = useParams<{ id: string; eid: string }>();
  const labId = Number(id);
  const q = useQuery({ queryKey: ["cast", labId, eid], queryFn: () => api.castOf(labId, eid), retry: 0 });
  const host = React.useRef<HTMLDivElement>(null);
  const term = React.useRef<XTerm | null>(null);
  const [pos, setPos] = React.useState(0); // seconds
  const [playing, setPlaying] = React.useState(false);
  const [speed, setSpeed] = React.useState(1);
  const [search, setSearch] = React.useState("");
  const events = q.data?.events ?? [];
  const total = events.length ? events[events.length - 1]![0] : 0;
  const shown = React.useRef(0); // events already written

  React.useEffect(() => {
    if (!q.data || !host.current) return;
    let dead = false;
    void import("@xterm/xterm").then(({ Terminal }) => {
      if (dead || !host.current) return;
      const t = new Terminal({ cols: q.data.width, rows: q.data.height, fontSize: 12, disableStdin: true, theme: { background: "#0a0a0a", foreground: "#e6e6e6" } });
      t.open(host.current);
      term.current = t;
      shown.current = 0;
    });
    return () => { dead = true; term.current?.dispose(); term.current = null; };
  }, [q.data]);

  const seek = React.useCallback((to: number) => {
    const t = term.current;
    if (!t) return;
    if (to < pos || shown.current > events.length) { t.reset(); shown.current = 0; }
    while (shown.current < events.length && events[shown.current]![0] <= to) t.write(events[shown.current++]![2]);
    setPos(to);
  }, [events, pos]);

  React.useEffect(() => {
    if (!playing) return;
    const tick = setInterval(() => {
      setPos((p) => {
        const next = Math.min(total, p + 0.1 * speed);
        const t = term.current;
        if (t) while (shown.current < events.length && events[shown.current]![0] <= next) t.write(events[shown.current++]![2]);
        if (next >= total) setPlaying(false);
        return next;
      });
    }, 100);
    return () => clearInterval(tick);
  }, [playing, speed, total, events]);

  const hits = search ? events.filter((e) => e[2].toLowerCase().includes(search.toLowerCase())) : [];
  return (
    <main className="mx-auto w-full max-w-[1100px] space-y-3 p-4">
      <div className="flex flex-wrap items-center gap-3">
        <Link className="btn sm" href={`/monitor/${id}?view=evidence`}>Back to evidence</Link>
        <h1 className="text-base font-semibold">Recording of <span className="font-mono">{q.data?.host ?? "…"}</span></h1>
      </div>
      {q.isError && <p role="alert" className="text-sm">That recording could not be opened.</p>}
      {q.data && (
        <>
          <div ref={host} className="overflow-auto rounded-md bg-[#0a0a0a] p-2" style={{ minHeight: 120 }} />
          <div className="flex flex-wrap items-center gap-3 text-xs">
            <button type="button" className="btn sm primary" onClick={() => { if (pos >= total) seek(0); setPlaying((p) => !p); }}>{playing ? "Pause" : pos >= total && total > 0 ? "Replay" : "Play"}</button>
            <input type="range" aria-label="Position" min={0} max={Math.max(total, 0.1)} step={0.1} value={pos} onChange={(e) => seek(Number(e.target.value))} className="min-w-[200px] flex-1" />
            <span className="font-mono">{pos.toFixed(1)} / {total.toFixed(1)} s</span>
            <label>Speed <select className="input" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>{SPEEDS.map((s) => <option key={s} value={s}>{s}×</option>)}</select></label>
          </div>
          <label className="block text-xs">Search the output
            <input className="input mt-1 block w-full max-w-sm" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="nmap" />
          </label>
          {search && (hits.length === 0 ? <p className="text-xs text-muted-foreground">No matches.</p> : (
            <ul className="space-y-1 text-xs">{hits.slice(0, 30).map((h, i) => <li key={i}><button type="button" className="btn sm" onClick={() => { seek(h[0]); }}>{h[0].toFixed(1)} s</button> <span className="font-mono">{h[2].replace(/\s+/g, " ").slice(0, 100)}</span></li>)}</ul>
          ))}
        </>
      )}
    </main>
  );
}
