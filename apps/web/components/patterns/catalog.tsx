"use client";

import * as React from "react";
import { ChevronDown } from "lucide-react";

import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils/cn";

/** Page title, one-line description and the page actions on the right. */
export function PageHead({
  title,
  description,
  actions,
  className,
  as: Heading = "h1",
}: {
  title: React.ReactNode;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  className?: string;
  /** Heading level. Pages use h1; specimens shown inside another page use h2 or lower. */
  as?: "h1" | "h2" | "h3";
}): React.ReactElement {
  return (
    <div className={cn("mb-4 flex flex-col items-start justify-between gap-3 sm:flex-row sm:gap-4", className)}>
      <div className="min-w-0">
        <Heading className="text-xl font-semibold leading-tight">{title}</Heading>
        {description && <p className="mt-1 max-w-[80ch] text-ink-mute">{description}</p>}
      </div>
      {actions && <div className="flex shrink-0 items-center gap-2">{actions}</div>}
    </div>
  );
}

/** Sticky bar under the page head: search, filter chips, sort and view switch. */
export function FilterBar({ children, className }: { children: React.ReactNode; className?: string }): React.ReactElement {
  return <div className={cn("sticky top-0 z-[5] flex flex-col gap-2 bg-frame pb-3 pt-2", className)}>{children}</div>;
}

/** The pill that opens a filter menu: "Platform: Any". */
export const FilterChip = React.forwardRef<
  HTMLButtonElement,
  React.ButtonHTMLAttributes<HTMLButtonElement> & { name: string; value: string; pressed?: boolean }
>(({ name, value, pressed, className, ...props }, ref) => (
  <button
    ref={ref}
    type="button"
    aria-pressed={pressed}
    className={cn(
      "inline-flex h-[30px] cursor-pointer items-center gap-1.5 rounded-full border px-3 text-xs font-medium",
      pressed
        ? "border-primary bg-primary text-primary-ink"
        : "border-line bg-elev text-ink-mute hover:border-line-2",
      className,
    )}
    {...props}
  >
    {name}:
    <b className={cn("text-[11px] font-medium", pressed ? "opacity-80" : "text-ink-dim")}>{value}</b>
    <ChevronDown aria-hidden="true" className="size-3.5" />
  </button>
));
FilterChip.displayName = "FilterChip";

/** Auto-fill grid, cards 296 px minimum. */
export function CatalogGrid({ children, className }: { children: React.ReactNode; className?: string }): React.ReactElement {
  return <div className={cn("grid grid-cols-[repeat(auto-fill,minmax(296px,1fr))] gap-4", className)}>{children}</div>;
}

interface CatalogCardProps {
  title: string;
  /** Mono id under the title. */
  id?: string;
  version?: string;
  icon?: React.ReactNode;
  /** Platform icons and the fidelity badge. */
  meta?: React.ReactNode;
  description?: string;
  chips?: React.ReactNode;
  footer?: React.ReactNode;
  /** ATT&CK tactic colour for the left edge, a design token name such as `--t-initial`. */
  tacticColor?: string;
  onOpen?: () => void;
  className?: string;
}

/** Catalog card: lifts 2 px on hover and opens the detail drawer. */
export function CatalogCard({
  title,
  id,
  version,
  icon,
  meta,
  description,
  chips,
  footer,
  tacticColor,
  onOpen,
  className,
}: CatalogCardProps): React.ReactElement {
  return (
    <article
      className={cn(
        "relative flex min-w-0 flex-col gap-2.5 rounded-lg border border-line bg-bg-1 p-4 transition-[border-color,transform] duration-100 hover:-translate-y-0.5 hover:border-line-2 motion-reduce:hover:translate-y-0",
        tacticColor && "pl-[19px]",
        className,
      )}
    >
      {tacticColor && (
        <span aria-hidden="true" className="absolute inset-y-0 left-0 w-[3px] rounded-l-lg" style={{ background: `var(${tacticColor})` }} />
      )}
      <div className="flex items-start gap-2.5">
        {icon && <span className="size-6 text-ink-dim [&_svg]:size-6">{icon}</span>}
        <div className="min-w-0 flex-1">
          <h3 className="text-sm leading-tight">
            {onOpen ? (
              <button type="button" onClick={onOpen} className="cursor-pointer text-left font-semibold after:absolute after:inset-0 after:content-['']">
                {title}
              </button>
            ) : (
              title
            )}
          </h3>
          {id && <div className="font-mono text-[11px] text-ink-mute">{id}</div>}
        </div>
        {version && <span className="ml-auto font-mono text-[11px] text-ink-mute">{version}</span>}
      </div>
      {meta && <div className="flex items-center gap-2">{meta}</div>}
      {description && <p className="line-clamp-2 text-xs text-ink-mute">{description}</p>}
      {chips && <div className="flex flex-wrap gap-1">{chips}</div>}
      {footer && <div className="mt-auto flex items-center gap-2 border-t border-line pt-2.5 text-xs text-ink-mute">{footer}</div>}
    </article>
  );
}

/** Loading state: the same grid, with skeleton cards. */
export function CatalogLoading({ count = 6 }: { count?: number }): React.ReactElement {
  return (
    <div role="status" aria-label="Loading" className="grid grid-cols-[repeat(auto-fill,minmax(296px,1fr))] gap-4">
      {Array.from({ length: count }).map((_, i) => (
        <div key={i} className="flex flex-col gap-2.5 rounded-lg border border-line bg-bg-1 p-4">
          <Skeleton className="h-6 w-3/5" />
          <Skeleton className="h-3" />
          <Skeleton className="h-3 w-4/5" />
          <div className="flex gap-2">
            <Skeleton className="h-5 w-16" />
            <Skeleton className="h-5 w-12" />
          </div>
        </div>
      ))}
    </div>
  );
}
