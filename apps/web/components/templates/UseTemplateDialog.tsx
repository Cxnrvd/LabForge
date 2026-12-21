"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { api, type ApiError } from "@/lib/api/client";
import { useTopologyStore } from "@/lib/store/topology-store";

/** "Use template": set the template's size, see what it needs, then open it on the canvas or go to Launch. */
export function UseTemplateDialog({ templateId, name, onClose }: { templateId: string | null; name: string; onClose: () => void }): React.ReactElement {
  const router = useRouter();
  const params = useQuery({ queryKey: ["template-params", templateId], queryFn: () => api.templateParams(templateId!), enabled: !!templateId, retry: 0 });
  const [values, setValues] = React.useState<Record<string, number | boolean>>({});
  const [text, setText] = React.useState<Record<string, string>>({});
  React.useEffect(() => {
    if (!params.data) return;
    setValues(Object.fromEntries(params.data.params.map((p) => [p.id, p.default])));
    setText({});
  }, [params.data]);
  const ready = !!params.data && Object.keys(values).length === params.data.params.length;
  const view = useQuery({
    queryKey: ["template-render", templateId, values],
    queryFn: () => api.renderTemplate(templateId!, values),
    enabled: !!templateId && ready,
    retry: 0,
    placeholderData: (prev) => prev,
  });
  const err = view.error as ApiError | null;
  const t = view.data?.topology;
  const est = view.data?.estimate;
  const go = (path: string) => {
    if (!t) return;
    useTopologyStore.getState().loadTopology(t);
    onClose();
    router.push(path);
  };
  return (
    <Dialog open={!!templateId} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-xl">
        <DialogHeader><DialogTitle>Use template: {name}</DialogTitle><DialogDescription>Set the size, then open it on the canvas or launch it.</DialogDescription></DialogHeader>
        <div className="grid gap-4">
          {params.data?.params.length === 0 && <p className="text-sm text-muted-foreground">This template has no settings. It is used as it is.</p>}
          {params.data?.params.map((p) => p.kind === "number" ? (
            <div key={p.id} className="grid gap-1">
              <Label htmlFor={`tp-${p.id}`}>{p.label}</Label>
              <Input id={`tp-${p.id}`} className="w-28" inputMode="numeric" aria-describedby={`tp-${p.id}-h`} value={text[p.id] ?? String(values[p.id] ?? "")}
                onChange={(e) => { setText({ ...text, [p.id]: e.target.value }); const n = Number(e.target.value); if (Number.isInteger(n) && n >= (p.min ?? 0) && n <= (p.max ?? 1e9)) setValues({ ...values, [p.id]: n }); }} />
              <span id={`tp-${p.id}-h`} className="text-xs text-muted-foreground">{p.hint}</span>
            </div>
          ) : (
            <label key={p.id} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!values[p.id]} onChange={(e) => setValues({ ...values, [p.id]: e.target.checked })} />{p.label}</label>
          ))}
          {t && (
            <section aria-label="Preview">
              <h3 className="text-sm font-medium">Preview</h3>
              <p className="mt-1 flex flex-wrap gap-1 font-mono text-xs">{t.nodes.map((n) => <span key={n.id} className="rounded border border-line px-1.5 py-0.5">{n.config.hostname}</span>)}</p>
            </section>
          )}
          {est && (
            <section aria-label="Resources">
              <h3 className="text-sm font-medium">Resources</h3>
              <p className="text-sm text-muted-foreground">{est.machines.length} machines · {(est.ram_mb / 1024).toFixed(0)} GB RAM · about {est.disk_gb.toFixed(0)} GB disk</p>
              {est.over_capacity && <Callout tone="warn" title="More than this computer has free">{est.suggestions.join(". ") || "Use fewer machines."}</Callout>}
            </section>
          )}
          {err && <Callout tone="bad">{err.detail}</Callout>}
        </div>
        <DialogFooter>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button variant="secondary" disabled={!t} onClick={() => go("/build")}>Open in canvas</Button>
          <Button disabled={!t || !!est?.over_capacity} onClick={() => go("/build/generate")}>Launch</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
