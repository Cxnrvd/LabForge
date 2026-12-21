import * as React from "react";

import { cn } from "@/lib/utils/cn";

/**
 * Table from the design: 36 px rows (44 px with `twoLine`), sticky header,
 * mono columns for addresses, numbers aligned right, the selected row darker.
 */
export function DataTable({
  className,
  children,
  twoLine,
  wrapperClassName,
  ...props
}: React.HTMLAttributes<HTMLTableElement> & { twoLine?: boolean; wrapperClassName?: string }): React.ReactElement {
  return (
    <div className={cn("overflow-auto rounded-lg border border-line bg-elev", wrapperClassName)}>
      <table
        className={cn(
          "w-full border-separate border-spacing-0 text-[13px]",
          "[&_tbody_tr:hover_td]:bg-bg-2 [&_tbody_tr:last-child_td]:border-b-0 [&_tbody_tr[aria-selected=true]_td]:bg-bg-3",
          twoLine && "[&_td]:h-11",
          className,
        )}
        {...props}
      >
        {children}
      </table>
    </div>
  );
}

export function Th({ className, align, ...props }: React.ThHTMLAttributes<HTMLTableCellElement> & { align?: "right" }): React.ReactElement {
  return (
    <th
      scope="col"
      className={cn(
        "sticky top-0 z-[1] h-8 whitespace-nowrap border-b border-line bg-bg-2 px-3 text-left text-[11px] font-semibold uppercase tracking-[.04em] text-ink-mute",
        align === "right" && "text-right",
        className,
      )}
      {...props}
    />
  );
}

export function Td({
  className,
  mono,
  num,
  actions,
  ...props
}: React.TdHTMLAttributes<HTMLTableCellElement> & { mono?: boolean; num?: boolean; actions?: boolean }): React.ReactElement {
  return (
    <td
      className={cn(
        "h-9 border-b border-line px-3 align-middle",
        mono && "font-mono text-xs",
        num && "text-right font-mono",
        actions && "whitespace-nowrap text-right",
        className,
      )}
      {...props}
    />
  );
}
