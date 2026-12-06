import * as React from "react";

import type { NodeType, OsType } from "@labforge/schema";

import { IsoIcon } from "@/components/icons/IsoIcon";
import { ISO_BY_NODE_TYPE, pickIsoSymbol } from "@/lib/icons/iso";

export interface IllustrationProps {
  className?: string;
  size?: number;
  /** Kept so existing call sites compile. The isometric icons are themed by CSS variables. */
  accent?: string;
  os?: OsType;
  roles?: readonly string[];
}

function make(type: NodeType): React.ComponentType<IllustrationProps> {
  function Illustration({ className, size, roles }: IllustrationProps): React.ReactElement {
    return <IsoIcon name={pickIsoSymbol(type, roles)} size={size} className={className} />;
  }
  Illustration.displayName = `IsoIllustration(${ISO_BY_NODE_TYPE[type]})`;
  return Illustration;
}

/** Drop-in replacement for the old character illustrations registry. */
export const ILLUSTRATIONS: Record<NodeType, React.ComponentType<IllustrationProps>> = {
  workstation: make("workstation"),
  server: make("server"),
  domain_controller: make("domain_controller"),
  router: make("router"),
  firewall: make("firewall"),
  attacker: make("attacker"),
  target: make("target"),
  database: make("database"),
  ics_plc: make("ics_plc"),
  ics_hmi: make("ics_hmi"),
  camera: make("camera"),
  internet: make("internet"),
};
