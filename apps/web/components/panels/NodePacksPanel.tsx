"use client";

/**
 * Packs tab of the machine panel: attach Vulnerability Packs to a machine and set their params.
 * Everything here is data (pack id + params); the API renders the install deterministically
 * from the pack's files at build time.
 */

import * as React from "react";
import { ChevronDown, ChevronRight, Info, MoreHorizontal, Plus, Search, X } from "lucide-react";
import type { PackRef } from "@labforge/schema";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { FidelityBadge as FidelityMark } from "@/components/ui/status-badge";
import { SwitchRow } from "@/components/ui/switch";
import { SecretField } from "@/components/ui/secret-field";
import { packSupports, type NodePackSuggestion, type PackFidelity, type PackParamSpec, type PackSummary } from "@/lib/api/client";
import { api } from "@/lib/api/client";
import { usePacks } from "@/lib/api/hooks";
import { portClash } from "@/lib/canvas/machine-panel";
import { toFidelity } from "@/lib/packs";
import { cn } from "@/lib/utils/cn";

/** The fidelity mark used wherever a pack is listed. */
export function FidelityBadge({ fidelity }: { fidelity: PackFidelity }): React.ReactElement {
  return <FidelityMark fidelity={toFidelity(fidelity)} />;
}

function ParamField({
  name,
  spec,
  value,
  onChange,
}: {
  name: string;
  spec: PackParamSpec;
  value: unknown;
  onChange: (v: unknown) => void;
}): React.ReactElement | null {
  const shown = value ?? spec.default;
  const id = `param-${name}`;
  if (spec.type === "bool") {
    return <SwitchRow label={name} hint={spec.description} checked={Boolean(shown)} onCheckedChange={(v) => onChange(v)} />;
  }
  const label = (
    <Label htmlFor={id} className="text-xs">
      {name}
    </Label>
  );
  if (spec.type === "enum" || (spec.type === "version" && spec.values.length > 0)) {
    return (
      <div className="grid gap-1.5">
        {label}
        <Select value={String(shown ?? "")} onValueChange={(v) => onChange(v)}>
          <SelectTrigger id={id}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {spec.values.map((v) => (
              <SelectItem key={String(v)} value={String(v)}>
                {String(v)}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        {spec.description && <p className="text-[11px] text-ink-mute">{spec.description}</p>}
      </div>
    );
  }
  if (spec.type === "list") {
    // Lists (plugins and the like) are edited as JSON: rare, and the API validates each item.
    return (
      <div className="grid gap-1.5">
        {label}
        <textarea
          id={id}
          className="min-h-16 rounded-md border border-line bg-bg-2 p-2 font-mono text-[11px]"
          defaultValue={JSON.stringify(shown ?? [], null, 0)}
          onBlur={(e) => {
            try {
              onChange(JSON.parse(e.target.value || "[]"));
            } catch {
              /* keep the last valid value */
            }
          }}
        />
      </div>
    );
  }
  if (spec.type === "secret") {
    const text = value === undefined || value === null ? "" : String(value);
    return (
      <div className="grid gap-1.5">
        {label}
        <div className="flex items-center gap-2">
          <div className="min-w-0 flex-1">
            <SecretField label={name} value={text || String(spec.default ?? "")} />
          </div>
          <Button variant="secondary" onClick={() => onChange(randomSecret())}>
            Generate
          </Button>
        </div>
        {!text && spec.default_from && <p className="text-[11px] text-ink-mute">Uses {spec.default_from} until you set one.</p>}
      </div>
    );
  }
  return (
    <div className="grid gap-1.5">
      {label}
      <Input
        id={id}
        className={spec.type === "int" ? "font-mono" : undefined}
        type={spec.type === "int" ? "number" : "text"}
        placeholder={spec.default_from ? `defaults to ${spec.default_from}` : String(spec.default ?? "")}
        value={value === undefined || value === null ? "" : String(value)}
        onChange={(e) => {
          const raw = e.target.value;
          if (raw === "") onChange(undefined);
          else onChange(spec.type === "int" ? Number(raw) : raw);
        }}
      />
      {spec.description && <p className="text-[11px] text-ink-mute">{spec.description}</p>}
    </div>
  );
}

/** A password with no shell metacharacters (the schema rejects them). */
function randomSecret(): string {
  const chars = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";
  const bytes = new Uint8Array(14);
  crypto.getRandomValues(bytes);
  return Array.from(bytes, (b) => chars[b % chars.length]).join("");
}


export function NodePacksPanel({
  packs,
  cves,
  roles,
  provider,
  os,
  issues = [],
  onChange,
}: {
  packs: PackRef[];
  cves: string[];
  roles: string[];
  provider: string;
  os: string;
  /** Validator messages about this machine. */
  issues?: string[];
  onChange: (next: PackRef[]) => void;
}): React.ReactElement {
  const catalog = usePacks();
  const all = React.useMemo(() => catalog.data?.packs ?? [], [catalog.data]);
  const byId = React.useMemo(() => new Map(all.map((p) => [p.id, p])), [all]);
  const [open, setOpen] = React.useState<Set<string>>(new Set());
  const [adding, setAdding] = React.useState(false);
  const [query, setQuery] = React.useState("");
  const [dismissed, setDismissed] = React.useState<Set<string>>(new Set());
  const [suggested, setSuggested] = React.useState<NodePackSuggestion[]>([]);

  const attachedKey = packs.map((p) => p.id).join(",");
  const rolesKey = roles.join(",");
  const cvesKey = cves.join(",");
  React.useEffect(() => {
    let live = true;
    void api
      .suggestPacksForNode({ cves, roles, attached: packs.map((p) => p.id), os, provider })
      .then((r) => live && setSuggested(r.suggestions))
      .catch(() => live && setSuggested([]));
    return () => {
      live = false;
    };
    // The keys stand for the arrays.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [attachedKey, rolesKey, cvesKey, os, provider]);

  const clashes = issues.map(portClash).filter((c): c is NonNullable<ReturnType<typeof portClash>> => c !== null);
  const clashing = new Set(clashes.flatMap((c) => c.packs));
  const shownSuggestions = suggested.filter((s) => !dismissed.has(s.pack_id));

  const attach = (id: string, params: Record<string, unknown> = {}): void => {
    onChange([...packs, { id, params }]);
    setOpen((o) => new Set(o).add(id));
  };
  const setParam = (id: string, name: string, v: unknown): void =>
    onChange(
      packs.map((p) => {
        if (p.id !== id) return p;
        const params = { ...(p.params ?? {}) };
        if (v === undefined) delete params[name];
        else params[name] = v;
        return { ...p, params };
      }),
    );
  const toggle = (id: string): void =>
    setOpen((o) => {
      const next = new Set(o);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });

  const attachedIds = new Set(packs.map((p) => p.id));
  const choices = all
    .filter((p) => !attachedIds.has(p.id) && packSupports(p, provider, os))
    .filter((p) => {
      if (!query) return true;
      const q = query.toLowerCase();
      return p.id.includes(q) || p.title.toLowerCase().includes(q) || p.cves.some((c) => c.toLowerCase().includes(q));
    });

  return (
    <div className="space-y-3">
      {clashes.map((c) => (
        <Callout
          key={c.port}
          tone="bad"
          title={`Port ${c.port} is used twice`}
          action={
            <Button size="sm" variant="secondary" onClick={() => onChange(packs.filter((p) => p.id !== c.packs[1]))}>
              Fix
            </Button>
          }
        >
          Packs {c.packs.join(" and ")} both use port {c.port}. Fix removes {c.packs[1]}.
        </Callout>
      ))}

      {shownSuggestions.length > 0 && (
        <Callout tone="info" title="Suggested for this machine">
          <ul className="m-0 mt-1 list-none space-y-2 p-0">
            {shownSuggestions.map((s) => (
              <li key={s.pack_id} className="flex items-center gap-2">
                <div className="min-w-0 flex-1">
                  <div className="truncate text-[13px] font-medium text-ink">{s.title}</div>
                  <div className="truncate text-xs text-ink-mute">{s.detail}</div>
                </div>
                <Button size="sm" variant="secondary" onClick={() => attach(s.pack_id, s.params)}>
                  Add
                </Button>
                <Button
                  size="icon"
                  variant="ghost"
                  aria-label={`Dismiss ${s.title}`}
                  onClick={() => setDismissed((d) => new Set(d).add(s.pack_id))}
                >
                  <X aria-hidden="true" />
                </Button>
              </li>
            ))}
          </ul>
        </Callout>
      )}

      <p className="text-xs text-ink-mute">A pack sets this machine up with a vulnerable service.</p>

      {packs.map((ref) => {
        const pack = byId.get(ref.id);
        const supported = pack ? packSupports(pack, provider, os) : false;
        const isOpen = open.has(ref.id);
        const fixed = pack ? Object.entries(pack.fixed) : [];
        return (
          <section key={ref.id} className={cn("rounded-lg border bg-bg-1", clashing.has(ref.id) ? "border-warn" : "border-line")}>
            <header className="flex items-center gap-2 px-3 py-2.5">
              <span
                aria-hidden="true"
                className={cn("size-2 shrink-0 rounded-full", pack && supported ? "bg-ok" : "bg-warn")}
              />
              <button
                type="button"
                className="flex min-w-0 flex-1 items-center gap-2 text-left text-[13px] font-semibold"
                aria-expanded={isOpen}
                onClick={() => toggle(ref.id)}
              >
                <span className="truncate">{pack?.title ?? ref.id}</span>
                {pack && <span className="ml-auto shrink-0 font-mono text-[11px] font-normal text-ink-mute">v{pack.version}</span>}
                {isOpen ? <ChevronDown className="size-4 shrink-0" aria-hidden="true" /> : <ChevronRight className="size-4 shrink-0" aria-hidden="true" />}
              </button>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <Button size="icon" variant="ghost" aria-label={`More for ${pack?.title ?? ref.id}`}>
                    <MoreHorizontal aria-hidden="true" />
                  </Button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  <DropdownMenuItem onSelect={() => onChange(packs.filter((p) => p.id !== ref.id))}>Remove pack</DropdownMenuItem>
                  {pack && Object.keys(ref.params ?? {}).length > 0 && (
                    <DropdownMenuItem onSelect={() => onChange(packs.map((p) => (p.id === ref.id ? { ...p, params: {} } : p)))}>
                      Reset to defaults
                    </DropdownMenuItem>
                  )}
                </DropdownMenuContent>
              </DropdownMenu>
            </header>
            {isOpen && (
              <div className="space-y-3 border-t border-line px-3 py-3">
                {clashes
                  .filter((c) => c.packs.includes(ref.id))
                  .map((c) => (
                    <Callout key={c.port} tone="warn" title={`Port ${c.port} clash`}>
                      {c.packs.filter((p) => p !== ref.id).join(", ")} also uses port {c.port}. Remove it, or change the port.
                    </Callout>
                  ))}
                {!pack && catalog.isSuccess && <p className="text-xs text-err-fg">Unknown pack: the build will refuse it.</p>}
                {pack && !supported && (
                  <p className="text-xs text-err-fg">
                    Does not run on {provider === "docker" ? "Docker" : os}. Change the OS or provider, or remove it.
                  </p>
                )}
                {pack && (
                  <div className="flex items-center gap-2 text-[11px] text-ink-mute">
                    <FidelityBadge fidelity={pack.fidelity} />
                    <code className="font-mono">{ref.id}</code>
                  </div>
                )}
                {fixed.length > 0 && (
                  <p className="text-[11px] text-ink-mute">
                    Fixed by this pack:{" "}
                    {fixed.map(([k, v]) => `${k}=${typeof v === "object" ? JSON.stringify(v) : String(v)}`).join(", ")}
                  </p>
                )}
                {pack &&
                  Object.entries(pack.params).map(([name, spec]) => (
                    <ParamField key={name} name={name} spec={spec} value={(ref.params ?? {})[name]} onChange={(v) => setParam(ref.id, name, v)} />
                  ))}
                {pack && Object.keys(ref.params ?? {}).length > 0 && (
                  <button
                    type="button"
                    className="text-xs text-info-fg hover:underline"
                    onClick={() => onChange(packs.map((p) => (p.id === ref.id ? { ...p, params: {} } : p)))}
                  >
                    Reset to defaults
                  </button>
                )}
              </div>
            )}
          </section>
        );
      })}

      {packs.length === 0 && (
        <div className="rounded-lg border border-dashed border-line p-4 text-center text-xs text-ink-mute">No packs on this machine.</div>
      )}

      <Button variant="secondary" size="sm" onClick={() => setAdding(true)}>
        <Plus aria-hidden="true" /> Add pack
      </Button>

      <Dialog open={adding} onOpenChange={setAdding}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Add a pack</DialogTitle>
            <DialogDescription>Packs that run on {provider === "docker" ? "Docker" : os}.</DialogDescription>
          </DialogHeader>
          <div className="relative">
            <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-ink-mute" aria-hidden="true" />
            <Input className="pl-8" placeholder="Find a pack by name or CVE" aria-label="Find a pack" value={query} onChange={(e) => setQuery(e.target.value)} />
          </div>
          {catalog.isLoading && <p className="text-xs text-ink-mute">Loading packs…</p>}
          {catalog.isError && <p className="text-xs text-err-fg">Could not load packs from the API.</p>}
          <ul className="m-0 max-h-72 list-none space-y-1 overflow-auto p-0">
            {choices.map((p: PackSummary) => (
              <li key={p.id}>
                <button
                  type="button"
                  className="flex w-full items-center justify-between gap-2 rounded-md border border-line px-3 py-2 text-left hover:bg-bg-2"
                  onClick={() => {
                    attach(p.id);
                    setAdding(false);
                    setQuery("");
                  }}
                >
                  <span className="min-w-0">
                    <span className="block truncate text-[13px]">{p.title}</span>
                    <span className="block truncate text-[11px] text-ink-mute">
                      {p.kind}
                      {p.cves.length > 0 && ` · ${p.cves.join(", ")}`}
                    </span>
                  </span>
                  <FidelityBadge fidelity={p.fidelity} />
                </button>
              </li>
            ))}
            {catalog.isSuccess && choices.length === 0 && (
              <li className="flex items-center gap-2 text-xs text-ink-mute">
                <Info className="size-3.5" aria-hidden="true" /> No other pack runs here.
              </li>
            )}
          </ul>
        </DialogContent>
      </Dialog>
    </div>
  );
}
