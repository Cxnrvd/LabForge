"use client";

import * as React from "react";

import type { LabSheetData } from "@/lib/api/client";
import { connectionCaption, diagramChains } from "@/lib/lab-sheet";
import { OS_LABELS, type OsType } from "@labforge/schema";

function prettyDate(iso: string): string {
  const d = new Date(`${iso}T00:00:00`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

function Foot({ data, page }: { data: LabSheetData; page: number }): React.ReactElement {
  return (
    <div className="ls-foot">
      <span>{data.name}</span>
      <span>{prettyDate(data.date)}</span>
      <span>Page {page} of 2</span>
    </div>
  );
}

/**
 * The two A4 pages of the lab sheet: black on white, whatever the app theme.
 * Page 1: title, diagram, network. Page 2: credentials, service URLs, briefing.
 */
export function LabSheetPages({ data }: { data: LabSheetData }): React.ReactElement {
  const hosts = data.machines.map((m) => m.hostname);
  const chains = diagramChains(hosts, data.connections);
  const caption = connectionCaption(data.connections);
  return (
    <div className="lab-sheets">
      <section className="ls-sheet" aria-label="Lab sheet page 1">
        <h1>{data.name}</h1>
        <div className="ls-mute">
          {data.description ? `${data.description} · ` : ""}
          {data.network_cidr}
        </div>
        <h2>Diagram</h2>
        <div className="ls-diagram">
          {chains.map((chain) => (
            <div key={chain.join(">")} className="ls-chain">
              {chain.map((h, i) => (
                <React.Fragment key={`${h}-${i}`}>
                  {i > 0 && <span aria-hidden="true">→</span>}
                  <span className="ls-box">{h}</span>
                </React.Fragment>
              ))}
            </div>
          ))}
        </div>
        {caption && <div className="ls-note">{caption}</div>}
        <h2>Network</h2>
        <table>
          <thead>
            <tr>
              <th>Hostname</th>
              <th>IP</th>
              <th>OS</th>
              <th>Role</th>
            </tr>
          </thead>
          <tbody>
            {data.machines.map((m) => (
              <tr key={m.hostname}>
                <td className="ls-mono">{m.hostname}</td>
                <td className="ls-mono">{m.ip}</td>
                <td>{OS_LABELS[m.os as OsType] ?? m.os}</td>
                <td>{m.role}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <Foot data={data} page={1} />
      </section>

      <section className="ls-sheet" aria-label="Lab sheet page 2">
        <h1>{data.name}</h1>
        <h2>Credentials</h2>
        {data.hide_passwords && (
          <div className="ls-note">Passwords are left out of this copy.</div>
        )}
        <table>
          <thead>
            <tr>
              <th>Machine</th>
              <th>User</th>
              <th>Password</th>
            </tr>
          </thead>
          <tbody>
            {data.machines.map((m) => (
              <tr key={m.hostname}>
                <td className="ls-mono">{m.hostname}</td>
                <td className="ls-mono">{m.username}</td>
                <td className="ls-mono">{m.password ?? ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <h2>Service URLs</h2>
        {data.service_urls.length === 0 ? (
          <p>No service addresses are published on this computer.</p>
        ) : (
          <table>
            <tbody>
              {data.service_urls.map((u) => (
                <tr key={`${u.label}-${u.url}`}>
                  <td>{u.label}</td>
                  <td className="ls-mono">{u.url}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <h2>Briefing</h2>
        {data.scenario?.briefing ? (
          <p>{data.scenario.briefing}</p>
        ) : (
          <p>No scenario briefing. Run a scenario on this lab to add one.</p>
        )}
        <Foot data={data} page={2} />
      </section>
    </div>
  );
}

/** Paper styles. The sheet is white with black text in every theme, and prints without the app around it. */
export const LAB_SHEET_CSS = `
.lab-sheets{display:flex;flex-direction:column;gap:20px;align-items:center}
.ls-sheet{width:794px;max-width:100%;min-height:1123px;background:#fff;color:#111;padding:56px 56px 72px;position:relative;box-shadow:0 1px 8px rgba(0,0,0,.25);font:13px/1.5 var(--font-sans, system-ui, sans-serif);box-sizing:border-box}
.ls-sheet h1{font-size:22px;margin:0 0 4px;color:#111}
.ls-sheet h2{font-size:14px;margin:20px 0 8px;color:#111}
.ls-sheet p{margin:0;color:#111}
.ls-sheet table{width:100%;border-collapse:collapse}
.ls-sheet th,.ls-sheet td{border:1px solid #bbb;padding:6px 8px;text-align:left;font-size:12px;color:#111}
.ls-sheet th{background:#f1f1f1}
.ls-mono{font-family:var(--font-mono, ui-monospace, monospace)}
.ls-mute,.ls-note{color:#555;font-size:12px}
.ls-note{font-size:11px;margin:4px 0 6px}
.ls-diagram{border:1px solid #bbb;padding:16px 20px;display:flex;flex-direction:column;gap:10px}
.ls-chain{display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.ls-box{border:1px solid #111;border-radius:4px;padding:6px 10px;display:inline-block;font:12px var(--font-mono, ui-monospace, monospace);background:#fff;color:#111}
.ls-foot{position:absolute;left:56px;right:56px;bottom:28px;display:flex;justify-content:space-between;font-size:11px;color:#555;border-top:1px solid #bbb;padding-top:8px}
@media (max-width:860px){.ls-sheet{padding:28px 20px 64px;min-height:0}.ls-foot{left:20px;right:20px}.ls-sheet table{display:block;overflow-x:auto}}
@media print{
  @page{size:A4;margin:0}
  html,body{background:#fff!important;height:auto!important;overflow:visible!important}
  body>*:not(#lab-sheet-print){display:none!important}
  #lab-sheet-print{display:block!important}
  #lab-sheet-print .lab-sheets{display:block}
  #lab-sheet-print .ls-sheet{width:210mm;min-height:297mm;max-width:none;box-shadow:none;margin:0;padding:15mm 15mm 22mm;break-after:page;page-break-after:always;-webkit-print-color-adjust:exact;print-color-adjust:exact}
  #lab-sheet-print .ls-sheet:last-child{break-after:auto;page-break-after:auto}
  #lab-sheet-print .ls-foot{left:15mm;right:15mm;bottom:8mm}
  #lab-sheet-print .ls-sheet table{display:table}
}
`;
