"use client";

/**
 * /vendors: every product the canvas can attach to a node. The list, versions, image
 * counts and template counts come from GET /api/v1/vendors. Only the logo is drawn in
 * the browser, from the icon set in lib/icons/catalog.
 */

import * as React from "react";
import Link from "next/link";
import { Box, Search } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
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
import type { Vendor } from "@/lib/api/client";
import { useVendors } from "@/lib/api/hooks";
import { lookupVendor } from "@/lib/icons/catalog";

const PAGE = 24;

function VendorLogo({
  vendor,
  size = 40,
}: {
  vendor: Vendor;
  size?: number;
}): React.ReactElement {
  const brand = lookupVendor(vendor.id);
  let glyph: React.ReactNode;
  if (brand?.renderer.kind === "simple") {
    const Brand = brand.renderer.component;
    glyph = <Brand size={size * 0.5} color="#ffffff" title={vendor.label} />;
  } else if (brand?.renderer.kind === "lucide") {
    const Brand = brand.renderer.component;
    glyph = (
      <Brand
        className="text-white"
        style={{ width: size * 0.5, height: size * 0.5 }}
        aria-hidden="true"
      />
    );
  } else {
    glyph = (
      <Box
        className="text-white"
        style={{ width: size * 0.5, height: size * 0.5 }}
        aria-hidden="true"
      />
    );
  }
  return (
    <span
      className="flex shrink-0 items-center justify-center rounded-lg"
      style={{
        width: size,
        height: size,
        background: brand?.color ?? "#52525b",
      }}
      aria-hidden="true"
    >
      {glyph}
    </span>
  );
}

function platforms(v: Vendor): string {
  const out: string[] = [];
  if (v.installers.docker) out.push("Docker");
  if (v.installers.linux) out.push("Linux");
  if (v.installers.windows) out.push("Windows");
  return out.length ? out.join(", ") : "No installer yet";
}

export default function VendorsPage(): React.ReactElement {
  const { data, isLoading, isError } = useVendors();
  const [showHidden, setShowHidden] = React.useState(false);
  const hiddenCount = React.useMemo(
    () => (data ?? []).filter((v) => v.hidden).length,
    [data],
  );
  const all = React.useMemo(
    () => (data ?? []).filter((v) => showHidden || !v.hidden),
    [data, showHidden],
  );
  const [category, setCategory] = React.useState("all");
  const [query, setQuery] = React.useState("");
  const [shown, setShown] = React.useState(PAGE);
  const [open, setOpen] = React.useState<Vendor | null>(null);

  const categories = React.useMemo(() => {
    const m = new Map<string, number>();
    for (const v of all) m.set(v.category, (m.get(v.category) ?? 0) + 1);
    return Array.from(m.entries()).sort(
      (a, b) => b[1] - a[1] || a[0].localeCompare(b[0]),
    );
  }, [all]);

  const visible = React.useMemo(() => {
    const q = query.trim().toLowerCase();
    return all.filter((v) => {
      if (category !== "all" && v.category !== category) return false;
      if (!q) return true;
      return `${v.label} ${v.id} ${v.category} ${v.aliases.join(" ")}`
        .toLowerCase()
        .includes(q);
    });
  }, [all, category, query]);

  React.useEffect(() => setShown(PAGE), [category, query]);

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mb-5 flex flex-wrap items-center gap-3">
          <div className="mr-2">
            <h1 className="text-lg font-semibold">Vendors</h1>
            <p className="text-xs text-muted-foreground">
              {all.length ? `${all.length} vendors` : "Vendors"} the canvas can
              attach to a node. The count in the sidebar comes from this list.
            </p>
          </div>
          <div className="relative ml-auto w-64">
            <Search
              className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground"
              aria-hidden="true"
            />
            <Input
              className="pl-8"
              placeholder={
                all.length ? `Search ${all.length} vendors` : "Search vendors"
              }
              aria-label="Search vendors"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          {hiddenCount > 0 && (
            <Chip active={showHidden} onClick={() => setShowHidden((v) => !v)}>
              Show {hiddenCount} hidden
            </Chip>
          )}
          <Button variant="outline" asChild>
            <Link href="/settings#catalog">Catalog overrides</Link>
          </Button>
        </div>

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

        {isError ? (
          <EmptyState
            title="Could not load the vendor catalog"
            description="The API did not answer. Check that it is running, then reload."
          />
        ) : !isLoading && visible.length === 0 ? (
          <EmptyState
            title="No vendors match"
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
          <>
            <ul className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {visible.slice(0, shown).map((v) => (
                <li key={v.id}>
                  <button
                    type="button"
                    onClick={() => setOpen(v)}
                    className="flex w-full items-center gap-3 rounded-xl border border-border bg-card p-4 text-left text-card-foreground transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <VendorLogo vendor={v} />
                    <span className="min-w-0 flex-1">
                      <span className="block truncate text-sm font-semibold">
                        {v.label}
                      </span>
                      <span className="block text-xs text-muted-foreground">
                        {v.category}
                        {v.hidden && " · Hidden"}
                        {v.pinned_image && " · Pinned image"}
                      </span>
                      <span className="mt-1 block text-xs text-muted-foreground">
                        {v.images} {v.images === 1 ? "image" : "images"} ·{" "}
                        {v.templates}{" "}
                        {v.templates === 1 ? "template" : "templates"}
                      </span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {visible.length > shown && (
              <div className="mt-5 flex justify-center">
                <Button
                  variant="outline"
                  onClick={() => setShown((n) => n + PAGE)}
                >
                  Show more ({visible.length - shown} left)
                </Button>
              </div>
            )}
          </>
        )}
      </div>

      <Dialog open={open !== null} onOpenChange={(o) => !o && setOpen(null)}>
        <DialogContent className="max-w-lg">
          {open && (
            <>
              <DialogHeader>
                <div className="flex items-center gap-3">
                  <VendorLogo vendor={open} />
                  <div>
                    <DialogTitle>{open.label}</DialogTitle>
                    <DialogDescription>{open.category}</DialogDescription>
                  </div>
                </div>
              </DialogHeader>
              <p className="text-sm">{open.description}</p>
              <dl className="grid grid-cols-[8rem_1fr] gap-y-2 text-sm">
                <dt className="text-muted-foreground">Role id</dt>
                <dd className="font-mono">{open.id}</dd>
                <dt className="text-muted-foreground">Runs on</dt>
                <dd>{platforms(open)}</dd>
                <dt className="text-muted-foreground">Used by</dt>
                <dd>
                  {open.templates}{" "}
                  {open.templates === 1 ? "template" : "templates"}
                </dd>
                <dt className="text-muted-foreground">Images</dt>
                <dd>{open.images}</dd>
                {open.pinned_image && (
                  <>
                    <dt className="text-muted-foreground">Pinned image</dt>
                    <dd className="break-all font-mono text-xs">
                      {open.pinned_image}
                    </dd>
                  </>
                )}
                <dt className="text-muted-foreground">Versions</dt>
                <dd className="flex flex-wrap gap-1">
                  {open.versions.length === 0 ? (
                    <span className="text-muted-foreground">
                      No version choice
                    </span>
                  ) : (
                    open.versions.map((x) => (
                      <Badge key={x} variant="neutral" className="font-mono">
                        {x}
                      </Badge>
                    ))
                  )}
                </dd>
              </dl>
            </>
          )}
        </DialogContent>
      </Dialog>
    </>
  );
}
