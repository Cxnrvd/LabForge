import * as React from "react";

import { cn } from "@/lib/utils/cn";

interface ChipProps extends React.HTMLAttributes<HTMLSpanElement> {
  /** Selected state for filter chips. */
  active?: boolean;
  /** Render as a mono label such as `HTTPS 443`. */
  mono?: boolean;
}

/** Small rounded label. Pass onClick to make it a toggle (it renders a button). */
export function Chip({ className, active, mono, onClick, children, ...props }: ChipProps): React.ReactElement {
  const cls = cn(
    "inline-flex h-6 items-center gap-1 rounded-full border px-2.5 text-xs transition-colors",
    mono && "font-mono",
    active
      ? "border-foreground bg-foreground text-background"
      : "border-border bg-background text-muted-foreground",
    onClick && "cursor-pointer hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
    active && onClick && "hover:text-background",
    className,
  );
  if (onClick) {
    return (
      <button type="button" className={cls} aria-pressed={active} onClick={onClick as React.MouseEventHandler<HTMLButtonElement>}>
        {children}
      </button>
    );
  }
  return (
    <span className={cls} {...props}>
      {children}
    </span>
  );
}
