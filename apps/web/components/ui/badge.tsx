import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils/cn";

const badgeVariants = cva(
  "inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold transition-colors",
  {
    variants: {
      variant: {
        default: "border-transparent bg-primary text-primary-ink",
        secondary: "border-transparent bg-bg-2 text-ink",
        destructive: "border-transparent bg-err text-err-ink",
        outline: "border-line text-ink",
        critical: "border-transparent bg-err text-err-ink",
        high: "border-transparent bg-[color-mix(in_srgb,var(--t-exec)_16%,transparent)] text-[var(--t-exec)]",
        medium: "border-transparent bg-warn-t text-warn-fg",
        low: "border-transparent bg-ok-t text-ok-fg",
        ok: "border-transparent bg-ok-t text-ok-fg",
        warn: "border-transparent bg-warn-t text-warn-fg",
        bad: "border-transparent bg-err-t text-err-fg",
        neutral: "border-line bg-bg-2 text-ink-mute",
      },
    },
    defaultVariants: { variant: "default" },
  },
);

export interface BadgeProps
  extends React.HTMLAttributes<HTMLDivElement>,
    VariantProps<typeof badgeVariants> {
  /** Leading status dot in the badge colour. */
  dot?: boolean;
}

function Badge({ className, variant, dot, children, ...props }: BadgeProps) {
  return (
    <div className={cn(badgeVariants({ variant }), dot && "gap-1.5", className)} {...props}>
      {dot && <span aria-hidden="true" className="size-1.5 rounded-full bg-current" />}
      {children}
    </div>
  );
}

export { Badge, badgeVariants };
