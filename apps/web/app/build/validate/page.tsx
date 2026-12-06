"use client";

import * as React from "react";

import { PageToolbars, type TabSpec } from "@/components/dashboard/AppShell";
import { LaunchValidate } from "@/components/launch/LaunchValidate";

const TABS: TabSpec[] = [
  { id: "canvas", label: "Canvas", href: "/build" },
  { id: "validate", label: "Validate", active: true, href: "/build/validate" },
  { id: "generate", label: "Launch", href: "/build/generate" },
];

/** Build > Validation. Shares its screen with /build/generate. */
export default function ValidatePage(): React.ReactElement {
  return (
    <>
      <PageToolbars tabs={TABS} noActions />
      <LaunchValidate focus="validate" />
    </>
  );
}
