"use client";

import * as React from "react";

import { PageToolbars, type TabSpec } from "@/components/dashboard/AppShell";
import { LaunchValidate } from "@/components/launch/LaunchValidate";

const TABS: TabSpec[] = [
  { id: "canvas", label: "Canvas", href: "/build" },
  { id: "validate", label: "Validate", href: "/build/validate" },
  { id: "generate", label: "Launch", active: true, href: "/build/generate" },
];

/** Build > Launch. Shares its screen with /build/validate. */
export default function LaunchPage(): React.ReactElement {
  return (
    <>
      <PageToolbars tabs={TABS} noActions />
      <LaunchValidate focus="launch" />
    </>
  );
}
