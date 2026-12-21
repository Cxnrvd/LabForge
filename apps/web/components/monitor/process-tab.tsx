"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type ApiError, type PlantReading } from "@/lib/api/client";
import { notify } from "@/components/ui/toaster";
import { cn } from "@/lib/utils/cn";

/** The simulated plant: a tank, a pump and a valve, with live values and alarms. */
export function ProcessTab({ labId }: { labId: number }): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery<PlantReading, ApiError>({ queryKey: ["plant", labId], queryFn: () => api.plant(labId), refetchInterval: 2000, retry: 0 });
  const set = (r: PlantReading) => qc.setQueryData(["plant", labId], r);
  const cmd = useMutation<PlantReading, ApiError, { pump?: boolean; valve?: number }>({
    mutationFn: (b) => api.plantCommand(labId, b), onSuccess: set,
    onError: (e) => notify.error("Could not change the plant", { description: e.detail }),
  });
  const reset = useMutation<PlantReading, ApiError>({ mutationFn: () => api.plantReset(labId), onSuccess: set });
  const p = q.data;
  if (q.isError) return <div role="alert" className="card s12"><div className="card-b">Could not read the plant.</div></div>;
  if (!p) return <div className="card s12"><div className="card-b" role="status">Reading the plant…</div></div>;
  const hot = p.alarms.length > 0;
  return (
    <div className="card s12">
      <div className="card-h">
        <h3>Process</h3>
        <span className={cn("badge", p.under_attack ? "err" : "live")}><span className="d" />{p.under_attack ? `Under attack${p.forced_by ? ` (${p.forced_by})` : ""}` : "Normal"}</span>
        <div className="grow" />
        <button type="button" className="btn sm" onClick={() => reset.mutate()} disabled={!p.under_attack && !hot}>Return to automatic</button>
      </div>
      <div className="card-b" style={{ display: "grid", gap: 16 }}>
        <p style={{ color: "var(--ink-mute)", fontSize: 12, margin: 0 }}>This is a simulated plant that runs in LabForge. It is not connected to a controller in the lab.</p>
        <div style={{ display: "flex", gap: 24, flexWrap: "wrap", alignItems: "flex-end" }}>
          <div role="img" aria-label={`Tank level ${p.level} percent`} style={{ width: 90, height: 160, border: "2px solid var(--line)", borderRadius: 6, position: "relative", overflow: "hidden" }}>
            <div style={{ position: "absolute", bottom: 0, left: 0, right: 0, height: `${p.level}%`, background: hot ? "var(--err, #dc2626)" : "var(--info, #2563eb)", opacity: 0.7, transition: "height 1s" }} />
          </div>
          <dl style={{ display: "grid", gridTemplateColumns: "auto auto", gap: "6px 16px", margin: 0 }} className="mono">
            <dt>Level</dt><dd>{p.level} %</dd>
            <dt>Flow out</dt><dd>{p.flow} per min</dd>
            <dt>Pressure</dt><dd>{p.pressure} bar</dd>
            <dt>Pump</dt><dd>{p.pump ? "On" : "Off"}</dd>
            <dt>Valve</dt><dd>{p.valve} % open</dd>
          </dl>
        </div>
        {hot ? <ul role="alert" style={{ margin: 0, paddingLeft: 18 }}>{p.alarms.map((a) => <li key={a}><strong>Alarm:</strong> {a}</li>)}</ul> : <p style={{ margin: 0, fontSize: 13 }}>No alarms.</p>}
        <fieldset style={{ border: "1px solid var(--line)", borderRadius: 8, padding: 12 }}>
          <legend style={{ fontSize: 12, padding: "0 6px" }}>Take manual control (what an attacker at the controller would do)</legend>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button type="button" className="btn sm" disabled={cmd.isPending} onClick={() => cmd.mutate({ pump: !p.pump })}>{p.pump ? "Stop the pump" : "Start the pump"}</button>
            <button type="button" className="btn sm" disabled={cmd.isPending} onClick={() => cmd.mutate({ valve: 0 })}>Close the valve</button>
            <button type="button" className="btn sm" disabled={cmd.isPending} onClick={() => cmd.mutate({ valve: 100 })}>Open the valve fully</button>
          </div>
        </fieldset>
      </div>
    </div>
  );
}
