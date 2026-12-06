import * as React from "react";

import { cn } from "@/lib/utils/cn";

/** Bordered, scrollable wrapper around a plain table. Use Th and Td for consistent cells. */
export function DataTable({ className, children, ...props }: React.HTMLAttributes<HTMLTableElement>): React.ReactElement {
  return (
    <div className="overflow-x-auto rounded-lg border border-border bg-card">
      <table className={cn("w-full border-collapse text-sm", className)} {...props}>
        {children}
      </table>
    </div>
  );
}

export function Th({ className, ...props }: React.ThHTMLAttributes<HTMLTableCellElement>): React.ReactElement {
  return (
    <th
      scope="col"
      className={cn("border-b border-border bg-muted/50 px-3 py-2 text-left text-xs font-medium text-muted-foreground", className)}
      {...props}
    />
  );
}

export function Td({ className, ...props }: React.TdHTMLAttributes<HTMLTableCellElement>): React.ReactElement {
  return <td className={cn("border-b border-border px-3 py-2.5 align-middle", className)} {...props} />;
}
