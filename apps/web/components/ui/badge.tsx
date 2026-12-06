import * as React from "react";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils/cn";

const badgeVariants = cva(
  "inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-semibold transition-colors focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2",
  {
    variants: {
      variant: {
        default:
          "border-transparent bg-primary text-primary-foreground shadow hover:bg-primary/80",
        secondary:
          "border-transparent bg-secondary text-secondary-foreground hover:bg-secondary/80",
        destructive:
          "border-transparent bg-destructive text-destructive-foreground shadow hover:bg-destructive/80",
        outline: "text-foreground",
        critical: "border-transparent bg-red-600 text-white",
        high: "border-transparent bg-orange-600 text-white",
        medium: "border-transparent bg-yellow-500 text-black",
        low: "border-transparent bg-emerald-600 text-white",
        // State badges. Tinted, readable in light and dark.
        ok: "border-[hsl(var(--ok)/0.35)] bg-[hsl(var(--ok)/0.12)] text-[hsl(var(--ok))]",
        warn: "border-[hsl(var(--warn)/0.4)] bg-[hsl(var(--warn)/0.12)] text-[hsl(var(--warn))]",
        bad: "border-destructive/40 bg-destructive/10 text-destructive",
        neutral: "border-border bg-muted text-muted-foreground",
      },
    },
    defaultVariants: {
      variant: "default",
    },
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
      {dot && <span aria-hidden="true" className="h-1.5 w-1.5 rounded-full bg-current" />}
      {children}
    </div>
  );
}

export { Badge, badgeVariants };
