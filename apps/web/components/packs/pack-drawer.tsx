"use client";

import * as React from "react";
import { AlertTriangle, Check, Copy, FileText, Globe, KeyRound, Network, Terminal, Wrench, type LucideIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { CodeBlock } from "@/components/ui/code-block";
import { KeyValue } from "@/components/ui/kv";
import { Sheet, SheetBody, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger, TabCount } from "@/components/ui/tabs";
import { FidelityBadge } from "@/components/ui/status-badge";
import { TacticChip } from "@/components/ui/tactic-chip";
import type { PackDetail, PackSummary, PackUsage } from "@/lib/api/client";
import { usePackDetail, usePackFile, usePackFiles } from "@/lib/api/hooks";
import { describeCheck, tacticsOf, toFidelity, type CheckKind } from "@/lib/packs";
import { notify } from "@/components/ui/toaster";

const CHECK_ICON: Record<CheckKind, LucideIcon> = {
  tcp: Network,
  http: Globe,
  command: Terminal,
  file: FileText,
  service: Wrench,
};

function Overview({ pack, detail }: { pack: PackSummary; detail: PackDetail | undefined }): React.ReactElement {
  const tactics = tacticsOf(pack);
  const needs = detail ? needsOf(detail) : [];
  return (
    <div className="flex flex-col gap-4">
      {pack.description && <p className="text-[13px] text-ink-dim">{pack.description}</p>}
      <div className="flex flex-wrap gap-1.5">
        {pack.cves.map((c) => (
          <Chip key={c} tone="err" mono>
            {c}
          </Chip>
        ))}
        {pack.extends && <Chip mono>extends {pack.extends}</Chip>}
      </div>
      {pack.notes && (
        <section>
          <h4 className="mb-1.5 text-xs font-semibold">What makes it vulnerable</h4>
          <ul className="m-0 list-disc space-y-1 pl-4 text-[13px] text-ink-dim">
            {pack.notes
              .split(/\n+/)
              .map((l) => l.replace(/^[-*]\s*/, "").trim())
              .filter(Boolean)
              .map((l) => (
                <li key={l}>{l}</li>
              ))}
          </ul>
        </section>
      )}
      {pack.attack_tags.length > 0 && (
        <section>
          <h4 className="mb-1.5 text-xs font-semibold">ATT&amp;CK techniques</h4>
          <div className="flex flex-wrap gap-1.5">
            {pack.attack_tags.map((t) => {
              const def = tactics.find((d) => d.id === t.tactic.replace(/[-_ ]+/g, "") || d.label.toLowerCase().replace(/ /g, "") === t.tactic.replace(/[-_ ]+/g, ""));
              return def ? (
                <TacticChip key={`${t.tactic}-${t.technique}`} tactic={{ ...def, technique: t.technique ?? def.technique }} showTechnique={!!t.technique} />
              ) : (
                <Chip key={`${t.tactic}-${t.technique}`}>
                  {t.tactic}
                  {t.technique && <span className="font-mono text-ink-mute">{t.technique}</span>}
                </Chip>
              );
            })}
          </div>
        </section>
      )}
      {pack.exposes.length > 0 && (
        <section>
          <h4 className="mb-1.5 text-xs font-semibold">Exposes</h4>
          <ul className="m-0 list-none space-y-1 p-0 font-mono text-xs text-ink-dim">
            {pack.exposes.map((e) => (
              <li key={`${e.port}/${e.proto}/${e.path}`}>
                {e.port}/{e.proto}
                {e.label && <span className="font-sans text-ink-mute"> · {e.label}</span>}
              </li>
            ))}
          </ul>
        </section>
      )}
      {needs.length > 0 && (
        <section>
          <h4 className="mb-1.5 text-xs font-semibold">Requirements</h4>
          <ul className="m-0 list-disc space-y-1 pl-4 text-[13px] text-ink-dim">
            {needs.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

function needsOf(d: PackDetail): string[] {
  const r = d.requires as { roles_in_lab?: string[]; node_types_in_lab?: string[]; packs_on_node?: string[]; reachable_from_attacker?: boolean };
  const out: string[] = [];
  for (const role of r.roles_in_lab ?? []) out.push(`Needs a machine with role ${role}`);
  for (const t of r.node_types_in_lab ?? []) out.push(`Needs a ${t} machine in the lab`);
  for (const p of r.packs_on_node ?? []) out.push(`Needs pack ${p} on the same machine`);
  if (r.reachable_from_attacker && d.exposes.length > 0) out.push(`An attacker must be able to reach port${d.exposes.length === 1 ? "" : "s"} ${d.exposes.map((e) => e.port).join(", ")}`);
  for (const a of d.requires_absent) out.push(`Cannot share a machine with ${a}`);
  return out;
}

function Parameters({ pack }: { pack: PackSummary }): React.ReactElement {
  const rows = Object.entries(pack.params);
  if (rows.length === 0) return <p className="text-ink-mute">This pack has no parameters. It installs the same way every time.</p>;
  return (
    <DataTable>
      <thead>
        <tr>
          <Th>Name</Th>
          <Th>Type</Th>
          <Th>Default</Th>
          <Th>Description</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map(([name, spec]) => (
          <tr key={name}>
            <Td mono>
              {spec.type === "secret" && <KeyRoundIcon />}
              {name}
              {spec.required && <span className="ml-1 text-err-fg" title="Required">*</span>}
            </Td>
            <Td mono>{spec.type}</Td>
            <Td mono>{spec.type === "secret" ? "generated" : spec.default == null ? "none" : String(spec.default)}</Td>
            <Td className="whitespace-normal text-xs text-ink-mute">{spec.description}</Td>
          </tr>
        ))}
      </tbody>
    </DataTable>
  );
}

function KeyRoundIcon(): React.ReactElement {
  return <KeyRound aria-label="Secret" className="mr-1 inline size-3 text-ink-mute" />;
}

function Checks({ detail, pack }: { detail: PackDetail; pack: PackSummary }): React.ReactElement {
  if (detail.verify.length === 0) return <p className="text-ink-mute">No checks. LabForge cannot prove this pack worked after a build.</p>;
  return (
    <ul className="m-0 flex list-none flex-col gap-2 p-0">
      {detail.verify.map((c, i) => {
        const d = describeCheck(c, pack);
        const Icon = CHECK_ICON[d.kind] ?? Terminal;
        return (
          <li key={i} className="flex items-start gap-2.5 rounded-md border border-line bg-bg-1 px-3 py-2">
            <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-ink-mute" />
            <div className="min-w-0">
              <div className="text-[13px] font-medium">{d.name}</div>
              {d.name !== d.target && <div className="break-all font-mono text-[11px] text-ink-mute">{d.target}</div>}
            </div>
            <Chip className="ml-auto" mono>
              {d.kind}
            </Chip>
          </li>
        );
      })}
    </ul>
  );
}

function Files({ packId }: { packId: string }): React.ReactElement {
  const files = usePackFiles(packId, true);
  const [path, setPath] = React.useState<string | null>(null);
  const first = files.data?.files.find((f) => f.path === "pack.yaml")?.path ?? files.data?.files[0]?.path ?? null;
  const current = path ?? first;
  const file = usePackFile(packId, current);
  if (files.isPending) return <Skeleton className="h-40" />;
  if (files.isError) return <p className="text-err-fg">Could not read this pack&apos;s files.</p>;
  return (
    <div className="grid grid-cols-[200px_minmax(0,1fr)] gap-3">
      <ul className="m-0 max-h-[420px] list-none space-y-0.5 overflow-auto rounded-md border border-line bg-bg-1 p-1 font-mono text-xs" aria-label="Files">
        {files.data.files.map((f) => (
          <li key={f.path}>
            <button
              type="button"
              aria-current={f.path === current ? "true" : undefined}
              onClick={() => setPath(f.path)}
              className="w-full cursor-pointer truncate rounded px-2 py-1 text-left hover:bg-bg-2 aria-[current=true]:bg-bg-3"
              title={f.path}
            >
              {f.path}
            </button>
          </li>
        ))}
      </ul>
      <div className="min-w-0">
        {file.isPending && <Skeleton className="h-40" />}
        {file.isError && <p className="text-err-fg">Could not open this file.</p>}
        {file.data &&
          (file.data.text !== null ? (
            <CodeBlock text={file.data.text} lang={file.data.path} className="max-h-[420px]" />
          ) : (
            <Callout tone="neutral" title="Not shown">
              {file.data.truncated ? "This file is larger than 200 KB." : "This file is not text."}
            </Callout>
          ))}
      </div>
    </div>
  );
}

function UsedIn({ usage }: { usage: PackUsage | undefined }): React.ReactElement {
  const rows = [
    ...(usage?.labs ?? []).map((l) => ({ ...l, kind: "Lab" as const, href: `/labs/${l.id}` })),
    ...(usage?.templates ?? []).map((t) => ({ ...t, kind: "Template" as const, href: `/templates` })),
  ];
  if (rows.length === 0) return <p className="text-ink-mute">No lab or template uses this pack yet.</p>;
  return (
    <DataTable>
      <thead>
        <tr>
          <Th>Name</Th>
          <Th>Type</Th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={`${r.kind}-${r.id}`}>
            <Td>
              <a href={r.href} className="text-info-fg hover:underline">
                {r.name}
              </a>
            </Td>
            <Td>{r.kind}</Td>
          </tr>
        ))}
      </tbody>
    </DataTable>
  );
}

export function PackDrawer({
  pack,
  usage,
  onClose,
  onSelfTest,
}: {
  pack: PackSummary | null;
  usage: PackUsage | undefined;
  onClose: () => void;
  /** Runs the library check, which covers this pack along with the rest. */
  onSelfTest: () => void;
}): React.ReactElement {
  const [tab, setTab] = React.useState("overview");
  const [copied, setCopied] = React.useState(false);
  const detail = usePackDetail(pack?.id ?? null);
  React.useEffect(() => setTab("overview"), [pack?.id]);
  const usedCount = (usage?.labs.length ?? 0) + (usage?.templates.length ?? 0);

  const copyId = async (): Promise<void> => {
    if (!pack) return;
    try {
      await navigator.clipboard.writeText(pack.id);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      notify.error("Could not copy", { description: "The browser blocked clipboard access." });
    }
  };

  return (
    <Sheet open={!!pack} onOpenChange={(o) => !o && onClose()}>
      <SheetContent wide aria-describedby={undefined}>
        {pack && (
          <>
            <SheetHeader>
              <div className="flex items-center gap-2">
                <SheetTitle>{pack.title}</SheetTitle>
                <span className="font-mono text-[11px] text-ink-mute">v{pack.version}</span>
                <FidelityBadge fidelity={toFidelity(pack.fidelity)} className="ml-auto" />
              </div>
              <SheetDescription className="font-mono">{pack.id}</SheetDescription>
            </SheetHeader>
            <SheetBody className="py-3">
              {detail.isError && (
                <Callout tone="bad" title="Could not load this pack&apos;s details">
                  The overview below is all the library list holds. Close the drawer and try again.
                </Callout>
              )}
              <Tabs value={tab} onValueChange={setTab}>
                <TabsList>
                  <TabsTrigger value="overview">Overview</TabsTrigger>
                  <TabsTrigger value="params">Parameters</TabsTrigger>
                  <TabsTrigger value="checks">
                    Checks <TabCount>{pack.checks}</TabCount>
                  </TabsTrigger>
                  <TabsTrigger value="files">Files</TabsTrigger>
                  <TabsTrigger value="used">
                    Used in <TabCount>{usedCount}</TabCount>
                  </TabsTrigger>
                </TabsList>
                <TabsContent value="overview">
                  <Overview pack={pack} detail={detail.data} />
                </TabsContent>
                <TabsContent value="params">
                  <Parameters pack={pack} />
                </TabsContent>
                <TabsContent value="checks">
                  {detail.data ? <Checks detail={detail.data} pack={pack} /> : detail.isPending ? <Skeleton className="h-24" /> : null}
                </TabsContent>
                <TabsContent value="files">{tab === "files" && <Files packId={pack.id} />}</TabsContent>
                <TabsContent value="used">
                  <UsedIn usage={usage} />
                </TabsContent>
              </Tabs>
            </SheetBody>
            <SheetFooter>
              <Button variant="ghost" onClick={onSelfTest}>
                <AlertTriangle aria-hidden="true" /> Run self-test
              </Button>
              <Button variant="secondary" onClick={copyId}>
                {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
                {copied ? "Copied" : "Copy ID"}
              </Button>
            </SheetFooter>
          </>
        )}
      </SheetContent>
    </Sheet>
  );
}
