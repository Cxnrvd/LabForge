"use client";

/** /roles: every role a machine can take, built in or kept as a folder. Data from GET /api/v1/roles. */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Search } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type RoleCard, type RoleFidelity } from "@/lib/api/client";

const OS_LABEL: Record<string, string> = { linux: "Linux", windows: "Windows", docker: "Docker" };
const sel = "h-9 rounded-md border border-line bg-bg-1 px-2 text-sm";

const FIDELITY: Record<RoleFidelity, { label: string; title: string; className: string }> = {
  real: { label: "Real", title: "Installs and runs the genuine software this role names.", className: "border-ok/40 text-ok" },
  "stand-in": { label: "Stand-in", title: "Runs a substitute for the named product: real and reachable, but not that product.", className: "border-warn/40 text-warn" },
  "label-only": { label: "Label only", title: "Installs nothing. The node is tagged for CVE matching but no software is present.", className: "border-danger/40 text-danger" },
};

function FidelityBadge({ fidelity }: { fidelity: RoleFidelity }): React.ReactElement {
  const f = FIDELITY[fidelity] ?? FIDELITY.real;
  return (
    <span title={f.title} className={`rounded-full border px-1.5 py-0.5 text-[10px] font-medium ${f.className}`}>
      {f.label}
    </span>
  );
}

/** One OS chip. When the role's fidelity differs across platforms, the chip
 *  carries that platform's own level and colour, so "real on Windows, marker on
 *  Linux" is visible rather than hidden behind a single headline badge. */
function SystemChip({ os, fidelity, mixed }: { os: string; fidelity?: RoleFidelity; mixed: boolean }): React.ReactElement {
  const label = OS_LABEL[os] ?? os;
  if (!mixed || !fidelity) return <Chip>{label}</Chip>;
  const f = FIDELITY[fidelity] ?? FIDELITY.real;
  return (
    <span title={f.title} className={`rounded-full border px-1.5 py-0.5 text-[10px] font-medium ${f.className}`}>
      {label} · {f.label}
    </span>
  );
}

export default function RolesPage(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["roles"], queryFn: api.roles, retry: 0 });
  const [search, setSearch] = React.useState("");
  const [category, setCategory] = React.useState("");
  const [open, setOpen] = React.useState<string | null>(null);
  const [tab, setTab] = React.useState<"overview" | "params" | "files" | "used">("overview");
  const [creating, setCreating] = React.useState(false);
  const [form, setForm] = React.useState({ name: "", category: "Other", os: "linux" });
  const [made, setMade] = React.useState<{ id: string; path: string } | null>(null);
  const detail = useQuery({ queryKey: ["role", open], queryFn: () => api.roleDetail(open!), enabled: !!open, retry: 0 });
  const create = useMutation<{ id: string; path: string }, ApiError>({
    mutationFn: () => api.newRole(form),
    onSuccess: (r) => { setMade(r); void qc.invalidateQueries({ queryKey: ["roles"] }); },
    onError: (e) => notify.error("Could not create the role", { description: e.detail }),
  });
  const roles = (q.data?.roles ?? []).filter((r) => (!category || r.category === category) && (!search || `${r.id} ${r.name} ${r.description}`.toLowerCase().includes(search.toLowerCase())));
  const [file, setFile] = React.useState(0);
  React.useEffect(() => setFile(0), [open]);
  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <div className="mr-2"><h1 className="text-lg font-semibold">Roles</h1><p className="text-xs text-muted-foreground">What a machine can be set up as. Add your own as a folder.</p></div>
          <div className="relative"><Search aria-hidden="true" className="absolute left-2 top-2.5 size-4 text-muted-foreground" /><Input aria-label="Search roles" className="w-64 pl-8" placeholder="Search roles" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
          <select aria-label="Category" className={sel} value={category} onChange={(e) => setCategory(e.target.value)}><option value="">All categories</option>{(q.data?.categories ?? []).map((c) => <option key={c}>{c}</option>)}</select>
          <span className="grow" />
          <Button onClick={() => { setMade(null); setCreating(true); }}>New role</Button>
        </div>
        {q.data?.problems.length ? <Callout tone="warn" title="Some role folders could not be read">{q.data.problems.join(" ")}</Callout> : null}
        {q.isError && <Callout tone="bad">Could not load the roles.</Callout>}
        {q.data && roles.length === 0 && <EmptyState title="No roles match" description="Try another search or category." />}
        <ul className="mt-4 grid gap-3 [grid-template-columns:repeat(auto-fill,minmax(260px,1fr))]">
          {roles.map((r: RoleCard) => (
            <li key={r.id}>
              <button type="button" onClick={() => { setOpen(r.id); setTab("overview"); }} className="h-full w-full rounded-xl border border-line bg-elev p-4 text-left hover:border-info focus-visible:outline focus-visible:outline-2">
                <span className="flex items-center gap-2"><span className="font-medium">{r.name}</span><Chip>{r.category}</Chip><FidelityBadge fidelity={r.fidelity} /></span>
                <span className="mt-1 block font-mono text-[11px] text-muted-foreground">{r.id}</span>
                <span className="mt-2 block text-xs text-muted-foreground">{r.description || "No description yet."}</span>
                <span className="mt-3 flex flex-wrap gap-1 text-[11px]">{(() => { const vals = r.systems.map((s) => r.fidelity_by_system?.[s]); const mixed = new Set(vals).size > 1; return r.systems.map((s) => <SystemChip key={s} os={s} fidelity={r.fidelity_by_system?.[s]} mixed={mixed} />); })()}<Chip>{r.source}</Chip>{r.templates > 0 && <Chip>{r.templates} template{r.templates === 1 ? "" : "s"}</Chip>}</span>
              </button>
            </li>
          ))}
        </ul>
      </div>

      <Sheet open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <SheetContent className="w-[520px] max-w-full overflow-auto">
          <SheetHeader><SheetTitle>{detail.data?.name ?? open}</SheetTitle><SheetDescription>{detail.data ? `${detail.data.category} · ${detail.data.source}` : "Loading"}</SheetDescription></SheetHeader>
          {detail.data && (
            <div className="mt-4 space-y-3 text-sm">
              <div role="tablist" aria-label="Role" className="flex gap-1">
                {([["overview", "Overview"], ["params", "Parameters"], ["files", "Files"], ["used", "Used in"]] as const).map(([k, l]) => <Button key={k} role="tab" aria-selected={tab === k} size="sm" variant={tab === k ? "default" : "secondary"} onClick={() => setTab(k)}>{l}</Button>)}
              </div>
              {tab === "overview" && <div className="space-y-2"><p>{detail.data.description || "No description yet."}</p><p className="text-muted-foreground">Works on: {detail.data.systems.map((s) => OS_LABEL[s] ?? s).join(", ")}</p>{detail.data.path && <p className="font-mono text-xs">{detail.data.path}</p>}</div>}
              {tab === "params" && (detail.data.parameters.length ? <ul className="list-disc pl-5 font-mono text-xs">{detail.data.parameters.map((p) => <li key={p}>{p}</li>)}</ul> : <p className="text-muted-foreground">This role has no parameters.</p>)}
              {tab === "files" && (detail.data.files.length === 0 ? <p className="text-muted-foreground">No files.</p> : (
                <div className="space-y-2">
                  <div className="flex flex-wrap gap-1">{detail.data.files.map((f, i) => <Button key={f.name} size="sm" variant={file === i ? "default" : "secondary"} onClick={() => setFile(i)}>{f.name}</Button>)}</div>
                  <pre tabIndex={0} aria-label={`Contents of ${detail.data.files[file]?.name}`} className="max-h-[50vh] overflow-auto rounded-md bg-bg-2 p-3 text-xs">{detail.data.files[file]?.content}</pre>
                </div>
              ))}
              {tab === "used" && (detail.data.used_in.length ? <ul className="list-disc pl-5">{detail.data.used_in.map((t) => <li key={t}>{t}</li>)}</ul> : <p className="text-muted-foreground">No bundled template uses this role.</p>)}
            </div>
          )}
        </SheetContent>
      </Sheet>

      <Dialog open={creating} onOpenChange={(o) => !o && setCreating(false)}>
        <DialogContent>
          <DialogHeader><DialogTitle>New role</DialogTitle><DialogDescription>Creates a folder with a role.yaml and an install script for you to fill in.</DialogDescription></DialogHeader>
          {made ? (
            <div className="space-y-2 text-sm"><p>Created <span className="font-mono">{made.id}</span>. Edit its install script here:</p><pre className="rounded-md bg-bg-2 p-2 text-xs">{made.path}</pre></div>
          ) : (
            <div className="grid gap-3">
              <div className="grid gap-1"><Label htmlFor="role-name">Name</Label><Input id="role-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Case notes" /></div>
              <div className="flex gap-3">
                <div className="grid gap-1"><Label htmlFor="role-cat">Category</Label><select id="role-cat" className={sel} value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>{(q.data?.categories ?? ["Other"]).map((c) => <option key={c}>{c}</option>)}</select></div>
                <div className="grid gap-1"><Label htmlFor="role-os">System</Label><select id="role-os" className={sel} value={form.os} onChange={(e) => setForm({ ...form, os: e.target.value })}><option value="linux">Linux</option><option value="windows">Windows</option></select></div>
              </div>
            </div>
          )}
          <DialogFooter><Button variant="secondary" onClick={() => setCreating(false)}>{made ? "Done" : "Cancel"}</Button>{!made && <Button loading={create.isPending} onClick={() => create.mutate()} disabled={form.name.trim().length < 2}>Create role</Button>}</DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
