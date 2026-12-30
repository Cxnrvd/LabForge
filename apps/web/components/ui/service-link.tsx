import * as React from "react";
import { AlertOctagon, ExternalLink, KeyRound } from "lucide-react";

import { Dot } from "@/components/ui/dot";
import { cn } from "@/lib/utils/cn";

export type ServiceHealth = "healthy" | "degraded" | "down";

const HEALTH: Record<ServiceHealth, string> = {
  healthy: "healthy",
  degraded: "degraded",
  down: "not answering",
};

/** Health mark: solid is healthy, half is degraded, an octagon is not answering. */
export function HealthMark({ name, health }: { name: string; health: ServiceHealth }): React.ReactElement {
  const label = `${name} ${HEALTH[health]}`;
  return (
    <span title={label} role="img" aria-label={label} className="grid size-2.5 shrink-0 place-items-center">
      {health === "down" ? (
        <AlertOctagon aria-hidden="true" className="size-2.5 text-err" />
      ) : health === "degraded" ? (
        <Dot kind="half" className="size-2 text-warn" />
      ) : (
        <Dot kind="solid" className="size-2 text-ok" />
      )}
    </span>
  );
}

interface ServiceLinkProps {
  name: string;
  /** The address shown in mono. */
  address: string;
  /** Leave out for a port that a browser cannot open: the address is shown without a link. */
  href?: string;
  /** Leave out when no check has looked at this service yet: no mark is shown rather than a guess. */
  health?: ServiceHealth;
  /** Services with a login get a key button that opens the credentials popover. */
  onShowLogin?: () => void;
  className?: string;
}

/** Service pill: health mark, name, address, external-link glyph, and a key when there is a login. */
export function ServiceLink({ name, address, href, health, onShowLogin, className }: ServiceLinkProps): React.ReactElement {
  const Pill = href ? "a" : "span";
  return (
    <span className={cn("inline-flex min-w-0 max-w-full items-center gap-0.5", className)}>
      <Pill
        {...(href ? { href, target: "_blank", rel: "noreferrer" } : {})}
        className={cn(
          "inline-flex h-6 min-w-0 max-w-full items-center gap-1.5 whitespace-nowrap rounded-md border border-line bg-bg-2 px-2 text-xs text-ink-dim no-underline",
          href && "hover:border-line-2 hover:text-ink",
        )}
      >
        {health && <HealthMark name={name} health={health} />}
        <span>{name}</span>
        <span className="min-w-0 truncate font-mono text-[11px] text-ink-mute">{address}</span>
        {href && <ExternalLink aria-label="opens in a new tab" className="size-3 shrink-0" />}
      </Pill>
      {onShowLogin && (
        <button
          type="button"
          onClick={onShowLogin}
          aria-label={`Show login for ${name}`}
          className="ml-0.5 grid cursor-pointer place-items-center bg-transparent text-ink-mute hover:text-ink"
        >
          <KeyRound aria-hidden="true" className="size-3.5" />
        </button>
      )}
    </span>
  );
}
