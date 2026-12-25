"use client";

/**
 * /templates: gallery of the bundled labs. Category and difficulty come from the
 * template files through GET /api/v1/templates, so filters and counts are real.
 *   GET  /api/v1/templates, GET /api/v1/templates/{id}
 *   POST /api/v1/topologies/validate, POST /api/v1/topologies (Import JSON)
 */

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { FileUp, Plus, Search } from "lucide-react";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { ILLUSTRATIONS } from "@/components/icons/iso-illustrations";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { api, type TemplateSummary } from "@/lib/api/client";
import { useTemplates } from "@/lib/api/hooks";
import { CommunityTemplates } from "@/components/templates/CommunityTemplates";
import { useCommunityTemplates } from "@/lib/api/community";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { UseTemplateDialog } from "@/components/templates/UseTemplateDialog";
import type { LabConfig, NodeType } from "@labforge/schema";

const DIFFICULTY_LABEL = {
  beginner: "Beginner",
  intermediate: "Intermediate",
  advanced: "Advanced",
} as const;
const DIFFICULTY_VARIANT = {
  beginner: "ok",
  intermediate: "warn",
  advanced: "bad",
} as const;

/* ============================================================
   RAM + OS-mix helpers
   ============================================================ */

/** Total RAM (GB) computed from the full template's nodes. Returns `null`
 *  while the template is still loading. */
function computeRamGb(full: LabConfig | undefined): number | null {
  if (!full?.nodes?.length) return null;
  const totalMb = full.nodes.reduce(
    (acc, n) => acc + (n.config?.memory_mb ?? 2048),
    0,
  );
  return Math.max(1, Math.round(totalMb / 1024));
}

/** Short OS-mix descriptor derived from the full template's node OS values.
 *  Returns `null` while loading. */
function osMixLabel(full: LabConfig | undefined): string | null {
  if (!full?.nodes?.length) return null;
  const families = new Set<string>();
  for (const n of full.nodes) {
    const os = n.config?.os ?? "";
    if (os.startsWith("windows")) families.add("windows");
    else if (os.startsWith("kali")) families.add("kali");
    else if (
      os.startsWith("ubuntu") ||
      os.startsWith("debian") ||
      os.startsWith("fedora") ||
      os.startsWith("centos")
    )
      families.add("linux");
    else if (os.startsWith("pfsense") || os.startsWith("opnsense"))
      families.add("pfsense");
    else if (
      os.startsWith("openwrt") ||
      os.startsWith("vyos") ||
      os.startsWith("frr")
    )
      families.add("linux");
    else if (os) families.add("linux");
  }
  return Array.from(families).slice(0, 3).join(" + ") || "linux";
}

/* ============================================================
   Mini topology preview — real node illustrations
   ============================================================ */

const PREVIEW_W = 240; // matches `.tpl .preview` width at default card width
const PREVIEW_H = 120; // from `.lf .tpl .preview { height: 120px }`
const NODE_SIZE = 42; // illustration box after the scale transform

/** Renders the full template's topology, scaled to fit the 120-px preview.
 *  Falls back to a 6-dot skeleton while `getTemplate` is loading or if it
 *  errors out (the list-level card stays usable either way). */
function TemplateMiniDiagram({
  templateId,
}: {
  templateId: string;
}): React.ReactElement {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["template", templateId],
    queryFn: () => api.getTemplate(templateId),
    staleTime: Infinity,
  });

  if (isLoading || isError || !data) {
    return <MiniSkeleton />;
  }

  // Zones are drawn as frames on the canvas, not as devices, so they take no
  // part in the layout or the links.
  const visibleNodes = data.nodes.filter(
    (n) => ILLUSTRATIONS[n.type as NodeType] !== undefined,
  );
  if (!visibleNodes.length) return <MiniSkeleton />;

  const xs = visibleNodes.map((n) => n.position.x);
  const ys = visibleNodes.map((n) => n.position.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const spanX = maxX - minX;
  const spanY = maxY - minY;

  // Everything is placed in percentages of the same box, so the links and the
  // devices stay lined up at any card width. A flat row or column is centred.
  const padX = ((NODE_SIZE / 2 + 4) / PREVIEW_W) * 100;
  const padY = ((NODE_SIZE / 2 + 4) / PREVIEW_H) * 100;
  const place = (v: number, min: number, span: number, pad: number): number =>
    span < 1 ? 50 : pad + ((v - min) / span) * (100 - pad * 2);

  const placed = visibleNodes.map((n) => ({
    node: n,
    cx: place(n.position.x, minX, spanX, padX),
    cy: place(n.position.y, minY, spanY, padY),
  }));
  const lookup = new Map(placed.map((p) => [p.node.id, p]));

  return (
    <div style={{ position: "absolute", inset: 0 }}>
      {/* Links first so they sit behind the devices */}
      <svg
        viewBox="0 0 100 100"
        preserveAspectRatio="none"
        style={{
          position: "absolute",
          inset: 0,
          width: "100%",
          height: "100%",
          pointerEvents: "none",
        }}
        aria-hidden
      >
        {data.edges.map((e) => {
          const a = lookup.get(e.source);
          const b = lookup.get(e.target);
          if (!a || !b) return null;
          return (
            <line
              key={e.id}
              x1={a.cx}
              y1={a.cy}
              x2={b.cx}
              y2={b.cy}
              stroke="rgba(150,155,165,0.7)"
              strokeWidth={1.4}
              strokeLinecap="round"
              vectorEffect="non-scaling-stroke"
            />
          );
        })}
      </svg>
      {placed.map(({ node, cx, cy }) => {
        const Illustration = ILLUSTRATIONS[node.type as NodeType];
        return (
          <div
            key={node.id}
            style={{
              position: "absolute",
              left: `${cx}%`,
              top: `${cy}%`,
              width: NODE_SIZE,
              height: NODE_SIZE,
              transform: "translate(-50%, -50%)",
              pointerEvents: "none",
            }}
          >
            <Illustration
              os={node.config?.os}
              roles={node.config?.roles ?? []}
              className="lf-tpl-mini-illu"
            />
          </div>
        );
      })}
    </div>
  );
}

function MiniSkeleton(): React.ReactElement {
  const dots = [
    { cx: "20%", cy: "30%" },
    { cx: "50%", cy: "25%" },
    { cx: "80%", cy: "30%" },
    { cx: "30%", cy: "70%" },
    { cx: "60%", cy: "75%" },
    { cx: "85%", cy: "65%" },
  ];
  return (
    <svg
      viewBox="0 0 100 100"
      preserveAspectRatio="none"
      style={{ position: "absolute", inset: 0, width: "100%", height: "100%" }}
      aria-hidden
    >
      {dots.map((d, i) => (
        <circle
          key={i}
          cx={d.cx}
          cy={d.cy}
          r={4}
          fill="rgba(150,155,165,0.25)"
        />
      ))}
    </svg>
  );
}

/* ============================================================
   Page
   ============================================================ */

function DifficultyBadge({
  value,
}: {
  value: TemplateSummary["difficulty"];
}): React.ReactElement | null {
  if (!value) return null;
  return (
    <Badge variant={DIFFICULTY_VARIANT[value]}>{DIFFICULTY_LABEL[value]}</Badge>
  );
}

function useFullTemplate(id: string): LabConfig | undefined {
  return useQuery({
    queryKey: ["template", id],
    queryFn: () => api.getTemplate(id),
    staleTime: Infinity,
  }).data;
}

function TemplateCard({
  t,
  onPreview,
  onUse,
}: {
  t: TemplateSummary;
  onPreview: () => void;
  onUse: () => void;
}): React.ReactElement {
  const full = useFullTemplate(t.id);
  const ram = computeRamGb(full);
  return (
    <li className="flex flex-col rounded-xl border border-border bg-card text-card-foreground">
      <div className="relative h-[120px] overflow-hidden rounded-t-xl bg-muted/40">
        <TemplateMiniDiagram templateId={t.id} />
      </div>
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold">{t.name}</h2>
            {t.experimental && (
              <span
                title={t.experimental_reason ?? "Not yet validated for v1."}
                className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-300"
              >
                Experimental
              </span>
            )}
          </div>
          <p className="mt-1 line-clamp-3 text-xs text-muted-foreground">
            {t.description}
          </p>
          {t.experimental && t.experimental_reason && (
            <p className="mt-1 text-[11px] text-amber-700 dark:text-amber-300">
              {t.experimental_reason}
            </p>
          )}
        </div>
        <div className="mt-auto flex flex-wrap items-center gap-1.5">
          <DifficultyBadge value={t.difficulty} />
          <Chip>
            {t.node_count} {t.node_count === 1 ? "machine" : "machines"}
          </Chip>
          {ram !== null && <Chip>{ram} GB RAM</Chip>}
          {t.category && <Chip>{t.category}</Chip>}
          {(t.chips ?? []).map((c) => (
            <Chip key={c}>{c}</Chip>
          ))}
        </div>
        <div className="flex gap-2">
          <Button size="sm" onClick={onUse}>
            Use template
          </Button>
          <Button variant="outline" size="sm" onClick={onPreview}>
            Preview
          </Button>
        </div>
      </div>
    </li>
  );
}

function PreviewDialog({
  t,
  onClose,
  onUse,
}: {
  t: TemplateSummary | null;
  onClose: () => void;
  onUse: () => void;
}): React.ReactElement {
  const full = useFullTemplate(t?.id ?? "");
  const ram = computeRamGb(full);
  const os = osMixLabel(full);
  return (
    <Dialog open={t !== null} onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-2xl">
        {t && (
          <>
            <DialogHeader>
              <DialogTitle className="flex items-center gap-2">
                {t.name}
                {t.experimental && (
                  <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-300">
                    Experimental
                  </span>
                )}
              </DialogTitle>
              <DialogDescription>{t.description}</DialogDescription>
              {t.experimental && t.experimental_reason && (
                <p className="text-xs text-amber-700 dark:text-amber-300">
                  {t.experimental_reason}
                </p>
              )}
            </DialogHeader>
            <div className="relative h-56 overflow-hidden rounded-lg bg-muted/40">
              <TemplateMiniDiagram templateId={t.id} />
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <DifficultyBadge value={t.difficulty} />
              {t.category && <Chip>{t.category}</Chip>}
              <Chip>{t.node_count} machines</Chip>
              <Chip>
                {t.edge_count} {t.edge_count === 1 ? "link" : "links"}
              </Chip>
              {ram !== null && <Chip>{ram} GB RAM</Chip>}
              {os && <Chip>{os}</Chip>}
              {full?.provider && <Chip>default provider {full.provider}</Chip>}
            </div>
            <div className="flex justify-end gap-2">
              <Button variant="outline" onClick={onClose}>
                Close
              </Button>
              <Button onClick={onUse}>
                Use template
              </Button>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}

export default function TemplatesPage(): React.ReactElement {
  const { data: templates, isLoading } = useTemplates();
  const router = useRouter();
  const [tab, setTab] = React.useState<string>("bundled");
  const communityQ = useCommunityTemplates();
  const [category, setCategory] = React.useState<string>("all");
  const [query, setQuery] = React.useState<string>("");
  const [preview, setPreview] = React.useState<TemplateSummary | null>(null);
  const [using, setUsing] = React.useState<TemplateSummary | null>(null);

  const all: TemplateSummary[] = React.useMemo(
    () => templates ?? [],
    [templates],
  );

  const categories = React.useMemo(() => {
    const m = new Map<string, number>();
    for (const t of all)
      if (t.category) m.set(t.category, (m.get(t.category) ?? 0) + 1);
    return Array.from(m.entries()).sort((a, b) => a[0].localeCompare(b[0]));
  }, [all]);

  const visible = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    return all.filter((t) => {
      if (category !== "all" && t.category !== category) return false;
      if (!q) return true;
      return `${t.name} ${t.description} ${t.id} ${t.category ?? ""}`
        .toLowerCase()
        .includes(q);
    });
  }, [all, category, query]);

  /** Read a JSON file, validate it on the server, save it, open it on the canvas. */
  const handleImport = React.useCallback(
    async (file: File): Promise<void> => {
      try {
        const text = await file.text();
        const parsed = JSON.parse(text) as LabConfig;
        const result = await api.validateTopology(parsed);
        if (!result.valid) {
          const first = result.issues[0]?.message ?? "unknown error";
          toast.error("Topology failed validation", { description: first });
          return;
        }
        const saved = await api.saveTopology(parsed);
        const slug =
          (saved.name || "imported")
            .toLowerCase()
            .replace(/[^a-z0-9-]+/g, "-")
            .replace(/^-+|-+$/g, "") || "imported";
        toast.success(`Imported "${saved.name}"`, {
          description: "Loaded into the canvas.",
        });
        router.push(`/build?topology=${encodeURIComponent(slug)}`);
      } catch (err) {
        const msg = err instanceof Error ? err.message : String(err);
        toast.error("Could not import topology", {
          description: msg.length < 200 ? msg : msg.slice(0, 200) + "...",
        });
      }
    },
    [router],
  );

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <div className="mr-2">
            <h1 className="text-lg font-semibold">Templates</h1>
            <p className="text-xs text-muted-foreground">
              Start from a working range and change what you need. Every
              template opens on the canvas as a copy.
            </p>
          </div>
          <div className="relative ml-auto w-64">
            <Search
              className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              className="pl-8"
              placeholder={`Search ${all.length || ""} templates`.replace(
                "  ",
                " ",
              )}
              aria-label="Search templates"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <Button variant="outline" asChild>
            <label className="cursor-pointer">
              <FileUp className="h-4 w-4" aria-hidden="true" /> Import
              <input
                type="file"
                accept="application/json,.json"
                hidden
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void handleImport(f);
                  e.target.value = "";
                }}
              />
            </label>
          </Button>
          <Button asChild>
            <Link href="/build">
              <Plus className="h-4 w-4" aria-hidden="true" /> New lab
            </Link>
          </Button>
        </div>

        <Tabs value={tab} onValueChange={setTab} className="mb-4">
          <TabsList aria-label="Template source">
            <TabsTrigger value="bundled">Bundled {all.length}</TabsTrigger>
            <TabsTrigger value="community">
              Community{communityQ.data ? ` ${communityQ.data.length}` : ""}
            </TabsTrigger>
          </TabsList>
        </Tabs>

        {tab === "community" ? (
          <CommunityTemplates query={query} />
        ) : (
        <>
        <div
          className="mb-5 flex flex-wrap gap-2"
          role="group"
          aria-label="Category"
        >
          <Chip active={category === "all"} onClick={() => setCategory("all")}>
            All {all.length}
          </Chip>
          {categories.map(([c, n]) => (
            <Chip
              key={c}
              active={category === c}
              onClick={() => setCategory(c)}
            >
              {c} {n}
            </Chip>
          ))}
        </div>

        {!isLoading && visible.length === 0 ? (
          <EmptyState
            title="No templates match"
            description="Try another word or clear the category."
            action={{
              label: "Clear filters",
              onClick: () => {
                setQuery("");
                setCategory("all");
              },
            }}
          />
        ) : (
          <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
            {visible.map((t) => (
              <TemplateCard key={t.id} t={t} onPreview={() => setPreview(t)} onUse={() => setUsing(t)} />
            ))}
          </ul>
        )}
        </>
        )}
      </div>
      <PreviewDialog t={preview} onClose={() => setPreview(null)} onUse={() => { setUsing(preview); setPreview(null); }} />
      <UseTemplateDialog templateId={using?.id ?? null} name={using?.name ?? ""} onClose={() => setUsing(null)} />
    </>
  );
}
