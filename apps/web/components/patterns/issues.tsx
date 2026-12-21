import * as React from "react";
import { AlertOctagon, AlertTriangle, Info } from "lucide-react";

import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { ValidationBadge } from "@/components/ui/pills";
import { cn } from "@/lib/utils/cn";

export type IssueSeverity = "error" | "warn" | "info";

const TONE = { error: "bad", warn: "warn", info: "info" } as const;
const ICON = { error: AlertOctagon, warn: AlertTriangle, info: Info } as const;

interface IssueCalloutProps {
  severity: IssueSeverity;
  title: string;
  body?: string;
  /** Hostname of the machine this is about. The chip focuses it on the canvas. */
  machine?: string;
  onFocusMachine?: () => void;
  /** Suggested fix, shown as a button. */
  action?: { label: string; onClick: () => void };
}

/** Validation callout row. Errors use an octagon, warnings a triangle, notes a circle. */
export function IssueCallout({ severity, title, body, machine, onFocusMachine, action }: IssueCalloutProps): React.ReactElement {
  const Icon = ICON[severity];
  return (
    <Callout
      tone={TONE[severity]}
      title={title}
      action={
        action ? (
          <button
            type="button"
            onClick={action.onClick}
            className="inline-flex h-7 cursor-pointer items-center rounded-md border border-line bg-bg-2 px-2.5 text-xs font-medium hover:border-line-2 hover:bg-bg-3"
          >
            {action.label}
          </button>
        ) : undefined
      }
    >
      {body}
      {machine && (
        <div className="mt-1.5">
          <Chip mono onClick={onFocusMachine}>
            <Icon aria-hidden="true" />
            {machine}
          </Chip>
        </div>
      )}
    </Callout>
  );
}

/** 16 px count badge for the top right of a machine on the canvas. Hover shows the first issue. */
export function IssueMarker({
  severity,
  count,
  firstIssue,
  className,
}: {
  severity: IssueSeverity;
  count: number;
  firstIssue: string;
  className?: string;
}): React.ReactElement {
  return (
    <span title={firstIssue} className={cn("absolute -right-1.5 -top-1.5", className)}>
      <ValidationBadge kind={severity} count={count} />
    </span>
  );
}
