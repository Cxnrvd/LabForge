import * as React from "react";
import { AlertTriangle, CheckCircle2, Info, XCircle } from "lucide-react";

import { cn } from "@/lib/utils/cn";

type Tone = "info" | "ok" | "warn" | "bad";

const STYLE: Record<Tone, { box: string; Icon: React.ComponentType<{ className?: string }> }> = {
  info: { box: "border-border bg-muted/50", Icon: Info },
  ok: { box: "border-[hsl(var(--ok)/0.4)] bg-[hsl(var(--ok)/0.08)]", Icon: CheckCircle2 },
  warn: { box: "border-[hsl(var(--warn)/0.45)] bg-[hsl(var(--warn)/0.08)]", Icon: AlertTriangle },
  bad: { box: "border-destructive/40 bg-destructive/5", Icon: XCircle },
};

interface CalloutProps extends Omit<React.HTMLAttributes<HTMLDivElement>, "title"> {
  tone?: Tone;
  title?: React.ReactNode;
  /** Right aligned control such as a Reset button. */
  action?: React.ReactNode;
}

export function Callout({ tone = "info", title, action, className, children, ...props }: CalloutProps): React.ReactElement {
  const { box, Icon } = STYLE[tone];
  return (
    <div role={tone === "bad" || tone === "warn" ? "alert" : "note"} className={cn("flex items-start gap-3 rounded-lg border p-3 text-sm", box, className)} {...props}>
      <Icon className="mt-0.5 h-4 w-4 shrink-0" />
      <div className="min-w-0 flex-1">
        {title && <div className="font-medium">{title}</div>}
        {children && <div className={cn("text-muted-foreground", title && "mt-0.5")}>{children}</div>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
