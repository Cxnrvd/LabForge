import * as React from "react";
import { AlertOctagon, AlertTriangle, CheckCircle2, Info } from "lucide-react";

import { cn } from "@/lib/utils/cn";

type Tone = "info" | "ok" | "warn" | "bad" | "neutral";

/** Errors use an octagon, warnings a triangle, so the shape also says which it is. */
const STYLE: Record<Tone, { c: string; Icon: React.ComponentType<{ className?: string }>; role: "status" | "alert" }> = {
  info: { c: "[--c:var(--info)]", Icon: Info, role: "status" },
  ok: { c: "[--c:var(--ok)]", Icon: CheckCircle2, role: "status" },
  warn: { c: "[--c:var(--warn)]", Icon: AlertTriangle, role: "status" },
  bad: { c: "[--c:var(--err)]", Icon: AlertOctagon, role: "alert" },
  neutral: { c: "[--c:var(--ink-mute)]", Icon: Info, role: "status" },
};

interface CalloutProps extends Omit<React.HTMLAttributes<HTMLDivElement>, "title"> {
  tone?: Tone;
  title?: React.ReactNode;
  /** Right aligned control such as a Reset button. */
  action?: React.ReactNode;
}

/** Inline banner: icon, title, body and an optional action. */
export function Callout({ tone = "info", title, action, className, children, ...props }: CalloutProps): React.ReactElement {
  const { c, Icon, role } = STYLE[tone];
  return (
    <div
      role={role}
      className={cn(
        "flex items-start gap-2.5 rounded-lg border px-3 py-2.5",
        "border-[color-mix(in_srgb,var(--c)_30%,transparent)] bg-[color-mix(in_srgb,var(--c)_8%,transparent)]",
        c,
        className,
      )}
      {...props}
    >
      <Icon className="mt-px size-4 shrink-0 text-[color:var(--c)]" />
      <div className="min-w-0 flex-1">
        {title && <div className="text-[13px] font-semibold text-ink">{title}</div>}
        {children && <div className={cn("text-xs text-ink-dim", title && "mt-0.5")}>{children}</div>}
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
