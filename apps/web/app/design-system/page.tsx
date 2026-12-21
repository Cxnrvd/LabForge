"use client";

import * as React from "react";

import { CompareProvider, type CompareMode } from "@/components/design-system/DocSection";
import {
  ButtonsSection,
  CalloutsSection,
  CardsSection,
  ChipsSection,
  InputsSection,
  OverlaysSection,
  ProgressSection,
  ServiceLinksSection,
  TablesSection,
  TabsSection,
  ThemesSection,
  TimelineSection,
} from "@/components/design-system/sections-a";
import {
  CatalogSection,
  IssuesSection,
  JobsSection,
  MachineMenuSection,
  MachinePanelSection,
  MonitorSection,
  ServicePatternSection,
} from "@/components/design-system/sections-b";
import { PageHead } from "@/components/patterns/catalog";
import { Segmented } from "@/components/ui/segmented";

const TOC: [string, string][] = [
  ["buttons", "Buttons"],
  ["inputs", "Inputs"],
  ["chips", "Chips and badges"],
  ["cards", "Cards and tiles"],
  ["tables", "Table"],
  ["tabs", "Tabs"],
  ["overlays", "Drawer, dialog, menu, toast"],
  ["callouts", "Callouts, empty, skeleton"],
  ["progress", "Steps, code, key-value, progress"],
  ["timeline", "Timeline"],
  ["links", "Service links"],
  ["themes", "Both themes"],
  ["b1", "B.1 Catalog page"],
  ["b2", "B.2 Machine panel"],
  ["b3", "B.3 Monitor lab view"],
  ["b4", "B.4 Machine menu"],
  ["b5", "B.5 Service links"],
  ["b6", "B.6 Issues"],
  ["b7", "B.7 Long-running jobs"],
];

/**
 * Every component and pattern next to its design. The app shell around
 * this page is the shell. Sample data on this page is for display only.
 */
export default function DesignSystemPage(): React.ReactElement {
  const [mode, setMode] = React.useState<CompareMode>("side");
  return (
    <div className="min-h-0 flex-1 overflow-auto bg-bg">
      <div className="mx-auto max-w-[1680px] p-6">
        <PageHead
          title="Design system"
          description="Every component and pattern, drawn in the app next to its design. Switch the theme in the top bar to check both."
          actions={
            <Segmented
              aria-label="Comparison"
              value={mode}
              onChange={setMode}
              options={[{ value: "side", label: "Side by side" }, { value: "app", label: "App only" }]}
            />
          }
        />
        <nav aria-label="Sections" className="mb-6 flex flex-wrap gap-1.5">
          {TOC.map(([id, label]) => (
            <a
              key={id}
              href={`#${id}`}
              className="inline-flex h-6 items-center rounded-md border border-line px-2 text-xs text-ink-dim no-underline hover:border-line-2 hover:text-ink"
            >
              {label}
            </a>
          ))}
        </nav>
        <CompareProvider value={mode}>
          <ButtonsSection />
          <InputsSection />
          <ChipsSection />
          <CardsSection />
          <TablesSection />
          <TabsSection />
          <OverlaysSection />
          <CalloutsSection />
          <ProgressSection />
          <TimelineSection />
          <ServiceLinksSection />
          <ThemesSection />
          <CatalogSection />
          <MachinePanelSection />
          <MonitorSection />
          <MachineMenuSection />
          <ServicePatternSection />
          <IssuesSection />
          <JobsSection />
        </CompareProvider>
      </div>
    </div>
  );
}
