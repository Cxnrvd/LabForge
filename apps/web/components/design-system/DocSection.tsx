"use client";

import * as React from "react";
import { useTheme } from "next-themes";

import { cn } from "@/lib/utils/cn";

/** Which design page and anchor a section is compared against. */
export interface DesignRef {
  file: "components" | "patterns";
  anchor: string;
}

export type CompareMode = "side" | "app";

const CompareContext = React.createContext<CompareMode>("side");
export const CompareProvider = CompareContext.Provider;

/** One section of the page: the live components on the left, the design on the right. */
export function DocSection({
  id,
  title,
  lead,
  design,
  children,
}: {
  id: string;
  title: string;
  lead: string;
  design: DesignRef;
  children: React.ReactNode;
}): React.ReactElement {
  const mode = React.useContext(CompareContext);
  return (
    <section id={id} className="mb-12 scroll-mt-4">
      <h2 className="mb-1 text-base font-semibold">{title}</h2>
      <p className="mb-4 max-w-[80ch] text-ink-mute">{lead}</p>
      <div className={cn("grid gap-4", mode === "side" && "2xl:grid-cols-2")}>
        <div className="min-w-0">
          <div className="mb-2 text-[11px] font-semibold uppercase tracking-[.04em] text-ink-mute">In the app</div>
          <div className="flex flex-col gap-6">{children}</div>
        </div>
        {mode === "side" && (
          <div className="min-w-0">
            <div className="mb-2 text-[11px] font-semibold uppercase tracking-[.04em] text-ink-mute">Design</div>
            <DesignFrame title={title} design={design} />
          </div>
        )}
      </div>
    </section>
  );
}

/** A captioned example, as on the design pages. */
export function Specimen({
  caption,
  children,
  col,
  className,
}: {
  caption: string;
  children: React.ReactNode;
  col?: boolean;
  className?: string;
}): React.ReactElement {
  return (
    <div className="flex flex-col gap-2">
      <div className="text-[11px] font-semibold uppercase tracking-[.04em] text-ink-mute">{caption}</div>
      <div className={cn("flex flex-wrap items-center gap-3 rounded-lg border border-line bg-bg-1 p-4", col && "flex-col items-stretch", className)}>
        {children}
      </div>
    </div>
  );
}

/**
 * The design page, scrolled to a section. The scroll is set inside the
 * frame, because a #hash in the address makes the browser scroll this page too.
 */
function DesignFrame({ title, design }: { title: string; design: DesignRef }): React.ReactElement {
  const { resolvedTheme } = useTheme();
  const onLoad = (e: React.SyntheticEvent<HTMLIFrameElement>): void => {
    try {
      const doc = e.currentTarget.contentDocument;
      doc?.documentElement.setAttribute("data-theme", resolvedTheme === "light" ? "light" : "dark");
      const target = doc?.getElementById(design.anchor);
      const scroller = doc?.querySelector<HTMLElement>(".content");
      if (target && scroller) scroller.scrollTop = target.getBoundingClientRect().top - scroller.getBoundingClientRect().top + scroller.scrollTop - 8;
    } catch {
      /* the frame is not same-origin; leave it at the top */
    }
  };
  return (
    <iframe
      title={`Design reference: ${title}`}
      loading="lazy"
      src={`/design-reference/${design.file}.html`}
      onLoad={onLoad}
      className="h-[640px] w-full rounded-lg border border-line bg-bg"
    />
  );
}
