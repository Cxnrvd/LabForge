"use client";

import * as React from "react";

import { IsoIcon } from "@/components/icons/IsoIcon";
import { Badge } from "@/components/ui/badge";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Kbd } from "@/components/ui/kbd";
import { PopoverList } from "@/components/ui/popover-list";
import { Progress } from "@/components/ui/progress";
import { Segmented } from "@/components/ui/segmented";
import { StepList } from "@/components/ui/step-list";
import { Switch } from "@/components/ui/switch";
import { DataTable, Td, Th } from "@/components/ui/table";
import {
  Tabs,
  TabsContent,
  TabsListUnderline,
  TabsTriggerUnderline,
} from "@/components/ui/tabs";
import { Tile } from "@/components/ui/tile";
import { ISO_BY_NODE_TYPE } from "@/lib/icons/iso";

/** Samples of the shared components, shown at the end of /design-system. Sample values only. */
export function FoundationShowcase(): React.ReactElement {
  const [seg, setSeg] = React.useState("all");
  const [on, setOn] = React.useState(true);
  const [chip, setChip] = React.useState(false);
  return (
    <section
      style={{ padding: 24, display: "grid", gap: 20, maxWidth: 900 }}
      aria-label="Shared components"
    >
      <h2 style={{ fontSize: 16, fontWeight: 600 }}>Shared components</h2>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        <Badge variant="ok" dot>
          Running
        </Badge>
        <Badge variant="warn" dot>
          Starting
        </Badge>
        <Badge variant="bad" dot>
          Failed
        </Badge>
        <Badge variant="neutral" dot>
          Stopped
        </Badge>
        <Chip>Docker</Chip>
        <Chip mono>HTTPS 443</Chip>
        <Chip active={chip} onClick={() => setChip((v) => !v)}>
          Filter chip
        </Chip>
        <Kbd>Ctrl</Kbd>
        <Kbd>K</Kbd>
      </div>
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(3, 1fr)",
          gap: 12,
        }}
      >
        <Tile label="Labs" value={3} hint="2 running" />
        <Tile label="Failed" value={1} tone="bad" />
        <Tile label="Ready" value="3 / 22" tone="ok" />
      </div>
      <div style={{ display: "flex", gap: 16, alignItems: "center" }}>
        <Segmented
          aria-label="Lab filter"
          value={seg}
          onChange={setSeg}
          options={[
            { value: "all", label: "All", count: 3 },
            { value: "running", label: "Running", count: 2 },
            { value: "failed", label: "Failed", count: 1 },
          ]}
        />
        <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
          <Switch
            checked={on}
            onCheckedChange={setOn}
            aria-label="Snap to grid"
          />{" "}
          Snap to grid
        </label>
      </div>
      <Tabs defaultValue="a">
        <TabsListUnderline>
          <TabsTriggerUnderline value="a">Overview</TabsTriggerUnderline>
          <TabsTriggerUnderline value="b">Nodes</TabsTriggerUnderline>
        </TabsListUnderline>
        <TabsContent value="a">Overview content</TabsContent>
        <TabsContent value="b">Nodes content</TabsContent>
      </Tabs>
      <DataTable>
        <thead>
          <tr>
            <Th>Lab</Th>
            <Th>Provider</Th>
            <Th>Status</Th>
          </tr>
        </thead>
        <tbody>
          <tr>
            <Td>Sample lab</Td>
            <Td>Docker</Td>
            <Td>
              <Badge variant="ok" dot>
                Running
              </Badge>
            </Td>
          </tr>
        </tbody>
      </DataTable>
      <Callout
        tone="warn"
        title="Windows guests need /dev/kvm"
        action={<Chip>Learn more</Chip>}
      >
        Sample message.
      </Callout>
      <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 24 }}>
        <StepList
          steps={[
            { id: "1", title: "Generate files", state: "done" },
            {
              id: "2",
              title: "Pull images",
              state: "current",
              detail: "1 of 4",
            },
            { id: "3", title: "Start containers", state: "todo" },
          ]}
        />
        <div style={{ display: "grid", gap: 12, alignContent: "start" }}>
          <Progress aria-label="Known progress" value={62} />
          <Progress aria-label="Unknown progress" />
          <PopoverList
            trigger={
              <button type="button">
                <Badge variant="warn" dot>
                  2 warnings
                </Badge>
              </button>
            }
            title="Validation"
            items={[
              {
                id: "a",
                label: "Sample issue",
                detail: "Detail",
                tone: "warn",
              },
            ]}
          />
        </div>
      </div>
      <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
        {Object.values(ISO_BY_NODE_TYPE).map((n) => (
          <IsoIcon key={n} name={n} size={56} />
        ))}
      </div>
    </section>
  );
}
