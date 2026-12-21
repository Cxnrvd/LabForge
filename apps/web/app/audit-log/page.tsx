"use client";

/** /audit-log: what was done through the API, newest first. Data from GET /api/v1/audit. */

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Download } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { DataTable, Td, Th } from "@/components/ui/table";
import { EmptyState } from "@/components/ui/empty-state";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { api, type AuditRow } from "@/lib/api/client";

const sel = "h-9 rounded-md border border-line bg-bg-1 px-2 text-sm";
const RANGES = [
  { id: "7d", label: "Last 7 days" },
  { id: "today", label: "Today" },
  { id: "30d", label: "Last 30 days" },
  { id: "", label: "All time" },
] as const;

function when(iso: string): string {
  const d = new Date(iso);
  const today = new Date();
  const yesterday = new Date(today.getTime() - 86_400_000);
  const hm = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: false });
  if (d.toDateString() === today.toDateString()) return hm;
  if (d.toDateString() === yesterday.toDateString()) return `Yesterday ${hm}`;
  return `${d.toLocaleDateString([], { day: "numeric", month: "short" })} ${hm}`;
}

export default function AuditLogPage(): React.ReactElement {
  const [action, setAction] = React.useState("");
  const [since, setSince] = React.useState<string>("7d");
  const [open, setOpen] = React.useState<AuditRow | null>(null);
  const q = useQuery({ queryKey: ["audit", action, since], queryFn: () => api.auditLog({ action, since }), retry: 0, refetchInterval: 15_000 });
  const rows = q.data?.events ?? [];
  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <div className="mr-2">
            <h1 className="text-lg font-semibold">Audit log</h1>
            <p className="text-xs text-muted-foreground">What was done, and when.</p>
          </div>
          <select aria-label="Action" className={sel} value={action} onChange={(e) => setAction(e.target.value)}>
            <option value="">All actions</option>
            {(q.data?.actions ?? []).map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
          </select>
          <select aria-label="Time range" className={sel} value={since} onChange={(e) => setSince(e.target.value)}>
            {RANGES.map((r) => <option key={r.id} value={r.id}>{r.label}</option>)}
          </select>
          <Button asChild variant="outline" size="sm" className="ml-auto">
            <a href={api.auditExportUrl({ action, since })} download="audit-log.csv"><Download className="size-4" aria-hidden="true" />Export CSV</a>
          </Button>
        </div>
        {q.isError && <Callout tone="bad" title="Could not load the audit log">The API did not answer. Check that it is running.</Callout>}
        {q.isSuccess && rows.length === 0 && (
          <EmptyState title="Nothing recorded yet" description="Launching, stopping or changing a lab shows up here. Looking at things does not." />
        )}
        {rows.length > 0 && (
          <DataTable aria-label="Audit log">
            <thead>
              <tr><Th>Time</Th><Th>Action</Th><Th>Target</Th><Th>Details</Th><Th>Source IP</Th></tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} tabIndex={0} className="cursor-pointer" onClick={() => setOpen(r)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); setOpen(r); } }} aria-selected={open?.id === r.id}>
                  <Td className="whitespace-nowrap font-mono text-xs">{when(r.at)}</Td>
                  <Td>{r.label}</Td>
                  <Td>{r.target || <span className="text-muted-foreground">-</span>}</Td>
                  <Td className="max-w-[28rem] truncate text-muted-foreground">{r.details}</Td>
                  <Td className="font-mono text-xs">{r.source_ip}</Td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        )}
        <p className="mt-3 text-xs text-muted-foreground">There are no user accounts yet, so entries show where the request came from rather than who made it. Only changes are logged, not reads.</p>
      </div>
      <Sheet open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <SheetContent className="w-[520px] max-w-full overflow-auto">
          <SheetHeader>
            <SheetTitle>{open ? `${open.label}${open.target ? `: ${open.target}` : ""}` : ""}</SheetTitle>
            <SheetDescription>{open ? new Date(open.at).toLocaleString() : ""}</SheetDescription>
          </SheetHeader>
          <pre className="mt-4 overflow-auto rounded-md border border-line bg-bg-2 p-3 font-mono text-xs" aria-label="Raw entry">{open ? JSON.stringify(open.raw, null, 2) : ""}</pre>
        </SheetContent>
      </Sheet>
    </>
  );
}
