"use client";

import * as React from "react";
import {
  AlertOctagon,
  AlertTriangle,
  CheckCircle2,
  Download,
  Hammer,
  Info,
  Layers,
  MoreHorizontal,
  RefreshCw,
  Search,
  Terminal,
  Trash2,
  X,
} from "lucide-react";

import { DocSection, Specimen } from "@/components/design-system/DocSection";
import { Avatar } from "@/components/ui/avatar";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Checkbox, Radio } from "@/components/ui/checkbox";
import { ChipInput } from "@/components/ui/chip-input";
import { Chip } from "@/components/ui/chip";
import { CodeBlock, CODE_TOKEN } from "@/components/ui/code-block";
import { Combobox, ComboList, ComboOption, ComboSeparator, type ComboItem } from "@/components/ui/combobox";
import { Dot } from "@/components/ui/dot";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuSeparator, DropdownMenuTrigger, MenuShortcut } from "@/components/ui/dropdown-menu";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, Input, InputWithIcon, NativeSelect, Textarea } from "@/components/ui/input";
import { KeyValue } from "@/components/ui/kv";
import { Kbd } from "@/components/ui/kbd";
import { SeverityPill, ValidationBadge } from "@/components/ui/pills";
import { Progress, ProgressRow, Ring, SegmentedBar } from "@/components/ui/progress";
import { SecretField } from "@/components/ui/secret-field";
import { Segmented } from "@/components/ui/segmented";
import { ServiceLink } from "@/components/ui/service-link";
import { Sheet, SheetBody, SheetContent, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { SliderRow } from "@/components/ui/slider";
import { Skeleton } from "@/components/ui/skeleton";
import { Stepper } from "@/components/ui/stepper";
import { StatusBadge, FidelityBadge } from "@/components/ui/status-badge";
import { StepList, type Step } from "@/components/ui/step-list";
import { Switch, SwitchRow } from "@/components/ui/switch";
import { DataTable, Td, Th } from "@/components/ui/table";
import { TabCount, Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { TacticChip } from "@/components/ui/tactic-chip";
import { Tile } from "@/components/ui/tile";
import { Timeline } from "@/components/ui/timeline";
import { notify } from "@/components/ui/toaster";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { TACTICS } from "@/lib/attack";

/* Sample data below belongs to this page only. */

const MACHINES = [
  { host: "kali", role: "attacker", ip: "10.10.0.5", os: "Kali" },
  { host: "web01", role: "server", ip: "10.10.0.10", os: "Ubuntu 22.04" },
  { host: "db01", role: "database", ip: "10.10.0.20", os: "Ubuntu 22.04" },
  { host: "ws01", role: "workstation", ip: "10.10.0.30", os: "Windows 10" },
  { host: "dc01", role: "domain controller", ip: "10.10.0.40", os: "Windows Server 2019" },
  { host: "siem01", role: "server", ip: "10.10.0.50", os: "Ubuntu 22.04" },
];

const PACK_ITEMS: ComboItem[] = [
  { value: "apache", label: "Apache HTTP Server 2.4.49", text: "Apache HTTP Server 2.4.49", leading: <Dot kind="solid" className="text-ok" title="Real" /> },
  { value: "tomcat", label: "Apache Tomcat 9 (manager exposed)", text: "Apache Tomcat 9 manager", leading: <Dot kind="half" className="text-info" title="Equivalent" /> },
  { value: "artifacts", label: "Linux intrusion artifacts", text: "Linux intrusion artifacts", leading: <Dot kind="hollow" className="text-ink-mute" title="Evidence only" />, unavailable: "Linux only" },
];

const RUNNING_STEPS: Step[] = [
  { id: "1", title: "Create network 10.10.0.0/24", state: "done", time: "4 s" },
  { id: "2", title: "Download boxes", detail: "3.1 GB already in cache", state: "done", time: "1 min 20 s" },
  { id: "3", title: "Create kali, web01, db01", state: "done", time: "5 min 10 s" },
  { id: "4", title: "Provisioning ws01", detail: "Installing windows-ir-baseline", state: "current", time: "2 min 4 s" },
  { id: "5", title: "Provisioning dc01", state: "todo" },
  { id: "6", title: "Run pack checks", state: "todo" },
];
const FAILED_STEPS: Step[] = [
  { id: "1", title: "Create network 10.10.0.0/24", state: "done", time: "3 s" },
  { id: "2", title: "Provisioning plc01", detail: "Exit code 100 from the shell provisioner", state: "failed", time: "41 s" },
  { id: "3", title: "Run pack checks", state: "todo" },
];

const YAML = `# pack.yaml
id: apache-2.4.49
extends: apache-2.4
fidelity: real
checks:
  - type: http
    path: /cgi-bin/.%2e/.%2e/etc/passwd
    matches: "root:"`;

export function ButtonsSection(): React.ReactElement {
  return (
    <DocSection
      id="buttons"
      title="Buttons"
      lead="Accent is reserved for Launch, Build and Start scenario. Destructive is a tinted button; the solid red version appears only in confirm dialogs. A loading button swaps its icon for a spinner and changes its label."
      design={{ file: "components", anchor: "buttons" }}
    >
      <Specimen caption="Variants">
        <Button>Primary</Button>
        <Button variant="secondary">Secondary</Button>
        <Button variant="ghost">Ghost</Button>
        <Button variant="destructive">Destructive</Button>
        <Button variant="dangerSolid">Delete lab</Button>
        <Button variant="accent">Start scenario</Button>
      </Specimen>
      <Specimen caption="Sizes: 28, 32 and 36 px">
        <Button variant="secondary" size="sm">Small</Button>
        <Button variant="secondary">Default</Button>
        <Button variant="secondary" size="lg">Large</Button>
        <Button size="sm">Small primary</Button>
        <Button size="lg">Large primary</Button>
      </Specimen>
      <Specimen caption="With icon, icon only, loading, disabled">
        <Button variant="accent"><Hammer aria-hidden="true" />Build lab</Button>
        <Button variant="secondary"><Download aria-hidden="true" />Download pcap</Button>
        <Button variant="ghost"><Terminal aria-hidden="true" />Copy SSH command</Button>
        <Button variant="secondary" size="icon" aria-label="More actions"><MoreHorizontal aria-hidden="true" /></Button>
        <Button variant="ghost" size="icon" aria-label="Refresh"><RefreshCw aria-hidden="true" /></Button>
        <Button variant="destructive" size="icon" aria-label="Remove"><Trash2 aria-hidden="true" /></Button>
        <Button variant="accent" loading loadingLabel="Building…">Build lab</Button>
        <Button loading loadingLabel="Saving…">Save</Button>
        <Button variant="secondary" disabled>Run all checks</Button>
        <Button variant="accent" disabled>Launch</Button>
      </Specimen>
    </DocSection>
  );
}

export function InputsSection(): React.ReactElement {
  const [count, setCount] = React.useState(12);
  const [ws, setWs] = React.useState(5);
  const [speed, setSpeed] = React.useState("1x");
  const [tactics, setTactics] = React.useState(["Initial access", "Execution", "Discovery"]);
  const [sw, setSw] = React.useState({ a: true, b: false, c: false });
  const [picked, setPicked] = React.useState<string | null>(null);
  const [rg, setRg] = React.useState("allow");
  return (
    <DocSection
      id="inputs"
      title="Inputs"
      lead="32 px tall, 6 px radius. Labels sit above in 12 px, hints below in 11 px. An error turns the border red and adds a message that says what to do."
      design={{ file: "components", anchor: "inputs" }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Lab name" htmlFor="ds-name" hint="Shown in the sidebar and breadcrumbs.">
          <Input id="ds-name" placeholder="Name your lab" defaultValue="Acme IR lab" />
        </Field>
        <Field
          label="Hostname"
          htmlFor="ds-host"
          error={<><AlertOctagon aria-hidden="true" className="size-3.5" />Hostnames can&apos;t contain spaces. Use web01.</>}
        >
          <Input id="ds-host" className="font-mono" defaultValue="web 01" aria-invalid="true" />
        </Field>
        <Field label="Search" htmlFor="ds-search">
          <InputWithIcon id="ds-search" placeholder="Search packs, CVEs, products" />
        </Field>
        <Field label="IP address" htmlFor="ds-ip" hint="Auto from zone 10.10.0.0/24">
          <Input id="ds-ip" className="font-mono" defaultValue="10.10.0.10" />
        </Field>
        <Field label="Provider" htmlFor="ds-provider">
          <NativeSelect id="ds-provider" defaultValue="VirtualBox">
            <option>VirtualBox</option>
            <option>Docker</option>
            <option>libvirt</option>
          </NativeSelect>
        </Field>
        <Field label="Disabled input" htmlFor="ds-dis">
          <Input id="ds-dis" placeholder="Not available" disabled />
        </Field>
        <Combobox
          label="Add pack"
          placeholder="Search packs"
          items={PACK_ITEMS}
          unavailableHeading="Not available for Windows 10 on VirtualBox"
          onSelect={(i) => setPicked(i.text)}
        />
        <ChipInput label="ATT&CK tactics" values={tactics} onChange={setTactics} placeholder="Add a tactic" hint="Pick one or more." />
        <Field label="Notes" htmlFor="ds-notes" className="sm:col-span-2">
          <Textarea id="ds-notes" placeholder="What is this machine for?" />
        </Field>
      </div>
      {picked && <p className="text-xs text-ink-mute">Picked: {picked}</p>}

      <Specimen caption="The combobox list, always open">
        <div className="w-full max-w-sm">
          <ComboList aria-label="Packs">
            <ComboOption selected><Dot kind="solid" className="text-ok" />Apache HTTP Server 2.4.49</ComboOption>
            <ComboOption><Dot kind="half" className="text-info" />Apache Tomcat 9 (manager exposed)</ComboOption>
            <ComboSeparator>Not available for Windows 10 on VirtualBox</ComboSeparator>
            <ComboOption disabled><Dot kind="hollow" className="text-ink-mute" />Linux intrusion artifacts</ComboOption>
          </ComboList>
        </div>
      </Specimen>

      <Specimen caption="Number stepper"><Stepper aria-label="Count" value={count} onChange={setCount} min={1} max={64} /><span className="text-xs text-ink-mute">teams, 1 to 64</span></Specimen>
      <Specimen caption="Slider with value"><div className="w-full"><SliderRow aria-label="Workstations" value={ws} onValueChange={setWs} min={1} max={20} /></div></Specimen>
      <Specimen caption="Segmented control">
        <Segmented aria-label="Speed" value={speed} onChange={setSpeed} options={[{ value: "1x", label: "Real time" }, { value: "2x", label: "2×" }, { value: "5x", label: "5×" }, { value: "10x", label: "10×" }]} />
      </Specimen>
      <Specimen caption="Switches" col>
        <SwitchRow label="Pause on failed step" checked={sw.a} onCheckedChange={(v) => setSw((s) => ({ ...s, a: v }))} />
        <SwitchRow label="Show steps to analysts" checked={sw.b} onCheckedChange={(v) => setSw((s) => ({ ...s, b: v }))} />
        <SwitchRow label="Use only the mirror (air-gapped mode)" hint="Downloads are blocked. LabForge only uses files already in the mirror." checked={sw.c} onCheckedChange={(v) => setSw((s) => ({ ...s, c: v }))} />
        <SwitchRow label="Disabled" checked={false} onCheckedChange={() => undefined} disabled />
      </Specimen>
      <Specimen caption="Checkboxes" col>
        <Checkbox label="Has checks" defaultChecked />
        <Checkbox label="Real only" />
        <Checkbox label="Some machines selected" indeterminate />
        <Checkbox label="Disabled" disabled />
      </Specimen>
      <Specimen caption="Radio group" col>
        <Radio name="ds-rg" label="Allow" checked={rg === "allow"} onChange={() => setRg("allow")} />
        <Radio name="ds-rg" label="Deny" checked={rg === "deny"} onChange={() => setRg("deny")} />
        <Radio name="ds-rg" label="Disabled option" disabled />
      </Specimen>
      <Specimen caption="Secret field. Revealing a secret writes to the audit log.">
        <div className="w-80"><SecretField label="Admin password" value="Acme#Lab2026" /></div>
        <div className="w-80"><SecretField label="Generated password" value="k7Qp-4vNs-Zt2w" /></div>
      </Specimen>
    </DocSection>
  );
}

export function ChipsSection(): React.ReactElement {
  const [chips, setChips] = React.useState(["Platform: Docker", "Fidelity: Real", "Has checks"]);
  return (
    <DocSection
      id="chips"
      title="Chips and badges"
      lead="Colour is reserved for meaning. Every colour is paired with a dot, an icon or text, so no signal depends on hue alone."
      design={{ file: "components", anchor: "chips" }}
    >
      <Specimen caption="Neutral and status chips">
        <Chip>Linux</Chip>
        <Chip mono>ws01</Chip>
        <Chip tone="mute">Built-in</Chip>
        <Chip tone="ok"><CheckCircle2 aria-hidden="true" />Passed</Chip>
        <Chip tone="warn"><AlertTriangle aria-hidden="true" />Warning</Chip>
        <Chip tone="err"><AlertOctagon aria-hidden="true" />Failed</Chip>
        <Chip tone="info"><Info aria-hidden="true" />Info</Chip>
        <Chip tone="purple">Attacker step</Chip>
        <Chip tone="teal">Detection</Chip>
        <Chip tone="pink">Inject</Chip>
        <Chip tone="accent">New</Chip>
      </Specimen>
      <Specimen caption="Removable chips">
        {chips.map((c) => (
          <Chip key={c} onRemove={() => setChips((cs) => cs.filter((x) => x !== c))} removeLabel={`Remove ${c}`}>{c}</Chip>
        ))}
        <Button variant="ghost" size="sm" onClick={() => setChips(["Platform: Docker", "Fidelity: Real", "Has checks"])}>Clear all</Button>
      </Specimen>
      <Specimen caption="Status badges. Each pairs a dot with a label.">
        {["running", "building", "stopped", "failed", "partial", "paused", "notbuilt", "queued"].map((s) => (
          <StatusBadge key={s} state={s} />
        ))}
      </Specimen>
      <Specimen caption="Fidelity. Real is a solid dot, equivalent half filled, evidence only hollow.">
        <FidelityBadge fidelity="real" />
        <FidelityBadge fidelity="equivalent" />
        <FidelityBadge fidelity="evidence" />
      </Specimen>
      <Specimen caption="ATT&CK tactic chips, in kill-chain order">
        {TACTICS.map((t) => <TacticChip key={t.id} tactic={t} />)}
      </Specimen>
      <Specimen caption="CVSS pills and validation badges">
        <SeverityPill score={9.8} />
        <SeverityPill score={7.5} />
        <SeverityPill score={5.3} />
        <SeverityPill score={3.1} />
        <ValidationBadge kind="error" count={1} />
        <ValidationBadge kind="warn" count={2} />
        <ValidationBadge kind="info" count={1} />
        <Avatar initials="AO" />
        <Avatar initials="MK" size="lg" />
        <Kbd>⌘K</Kbd>
        <Kbd>G</Kbd>
        <Kbd>L</Kbd>
        <Badge variant="neutral">Badge</Badge>
        <Badge variant="ok" dot>Healthy</Badge>
      </Specimen>
    </DocSection>
  );
}

export function CardsSection(): React.ReactElement {
  return (
    <DocSection
      id="cards"
      title="Cards and tiles"
      lead="Borders separate areas; shadows are for floating layers only. A tile carries one number, one hint and an optional sparkline."
      design={{ file: "components", anchor: "cards" }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="rounded-lg border border-line bg-elev p-4">
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="text-sm font-semibold">Acme IR lab</h2>
            <Button variant="ghost" size="sm">Open monitor</Button>
          </div>
          <KeyValue items={[
            { label: "Template", value: "AD incident response" },
            { label: "Provider", value: "VirtualBox" },
            { label: "Network", value: <span className="font-mono">10.10.0.0/24</span> },
            { label: "Built", value: "2 h 14 min ago" },
          ]} />
          <div className="-mx-4 -mb-4 mt-4 flex items-center justify-between gap-2 border-t border-line px-4 py-3">
            <span className="text-xs text-ink-mute">5 of 5 machines up</span>
            <Button variant="destructive" size="sm">Stop</Button>
          </div>
        </div>
        <div className="rounded-lg border border-line bg-elev p-4">
          <h2 className="mb-3 text-sm font-semibold">Offline mirror</h2>
          <ProgressRow aria-label="Mirror storage" tone="info" value={6} caption="3.2 GB of 50 GB" />
          <p className="mt-2 text-xs text-ink-mute">Stored in <span className="font-mono">~/labforge/mirror</span></p>
        </div>
      </div>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(180px,1fr))] gap-4">
        <Tile label="Machines up" value="5 / 5" hint="Built 2 h 14 min ago" spark={[3, 4, 4, 5, 5, 5, 5]} />
        <Tile label="Checks passing" value="14 / 16" hint="Last run 2 min ago" spark={[10, 12, 13, 12, 14, 14]} />
        <Tile label="Host RAM" value="18 GB" hint="of 32 GB free" spark={[24, 22, 21, 19, 18]} />
        <Tile label="Failed builds" value="1" hint="OT plant, 5 h ago" tone="bad" />
      </div>
    </DocSection>
  );
}

export function TablesSection(): React.ReactElement {
  const [sel, setSel] = React.useState("web01");
  return (
    <DocSection
      id="tables"
      title="Table"
      lead="Rows are 36 px (44 px with two lines). Headers stick, mono columns hold addresses, and numbers align right. The selected row is the darker one."
      design={{ file: "components", anchor: "tables" }}
    >
      <DataTable>
        <thead>
          <tr><Th>Hostname</Th><Th>Role</Th><Th>IP</Th><Th>OS</Th><Th>Status</Th><Th align="right">Actions</Th></tr>
        </thead>
        <tbody>
          {MACHINES.map((m) => (
            <tr key={m.host} aria-selected={sel === m.host} onClick={() => setSel(m.host)} className="cursor-pointer">
              <Td><b className="font-mono">{m.host}</b></Td>
              <Td>{m.role}</Td>
              <Td mono>{m.ip}</Td>
              <Td>{m.os}</Td>
              <Td><StatusBadge state="running" /></Td>
              <Td actions><Button variant="ghost" size="iconSm" aria-label={`Actions for ${m.host}`}><MoreHorizontal aria-hidden="true" /></Button></Td>
            </tr>
          ))}
        </tbody>
      </DataTable>
    </DocSection>
  );
}

export function TabsSection(): React.ReactElement {
  const [view, setView] = React.useState("grid");
  const [mon, setMon] = React.useState("live");
  return (
    <DocSection
      id="tabs"
      title="Tabs"
      lead="Text tabs with a 2 px underline switch page sections. Use the segmented control for view switches inside a card."
      design={{ file: "components", anchor: "tabs" }}
    >
      <Specimen caption="Page tabs" col>
        <Tabs defaultValue="ov">
          <TabsList>
            <TabsTrigger value="ov">Overview</TabsTrigger>
            <TabsTrigger value="pa">Parameters<TabCount>6</TabCount></TabsTrigger>
            <TabsTrigger value="ck">Checks<TabCount>4</TabCount></TabsTrigger>
            <TabsTrigger value="fi">Files</TabsTrigger>
            <TabsTrigger value="us">Used in<TabCount>2</TabCount></TabsTrigger>
          </TabsList>
          <TabsContent value="ov"><p className="py-3 text-xs text-ink-mute">Overview content shows here. Use the arrow keys to move between tabs.</p></TabsContent>
          <TabsContent value="pa"><p className="py-3 text-xs text-ink-mute">Six parameters, each with a default.</p></TabsContent>
          <TabsContent value="ck"><p className="py-3 text-xs text-ink-mute">Four checks that run after each build.</p></TabsContent>
          <TabsContent value="fi"><p className="py-3 text-xs text-ink-mute">A read-only tree of the pack files.</p></TabsContent>
          <TabsContent value="us"><p className="py-3 text-xs text-ink-mute">Acme IR lab and AD incident response.</p></TabsContent>
        </Tabs>
      </Specimen>
      <Specimen caption="Segmented control for a view switch">
        <Segmented aria-label="View" value={view} onChange={setView} options={[{ value: "grid", label: "Grid" }, { value: "list", label: "List" }]} />
        <Segmented aria-label="Monitor view" value={mon} onChange={setMon} options={[{ value: "live", label: "Live" }, { value: "topology", label: "Topology" }, { value: "events", label: "Events" }]} />
      </Specimen>
    </DocSection>
  );
}

export function OverlaysSection(): React.ReactElement {
  const [drawer, setDrawer] = React.useState(false);
  const [dialog, setDialog] = React.useState(false);
  const [confirm, setConfirm] = React.useState("");
  return (
    <DocSection
      id="overlays"
      title="Drawer, dialog, menu and toast"
      lead="Floating layers are the only things with shadows. Use the buttons to open the real drawer and dialog."
      design={{ file: "components", anchor: "overlays" }}
    >
      <div className="flex gap-2">
        <Button variant="secondary" onClick={() => setDialog(true)}>Open dialog</Button>
        <Button onClick={() => setDrawer(true)}>Open drawer</Button>
      </div>

      <Specimen caption="Drawer, 480 px (720 px for wide)" col>
        <div className="relative flex h-[330px] justify-end overflow-hidden rounded-lg border border-line bg-scrim">
          <aside className="flex w-[480px] max-w-full flex-col gap-4 border-l border-line bg-bg-1 p-4">
            <div className="-mx-4 -mt-4 flex min-h-14 items-center border-b border-line px-4"><h2 className="flex-1 text-sm font-semibold">Apache HTTP Server 2.4.49</h2><Button variant="ghost" size="iconSm" aria-label="Close"><X aria-hidden="true" /></Button></div>
            <div className="min-h-0 flex-1 overflow-auto">
              <KeyValue items={[
                { label: "ID", value: <span className="font-mono">apache-2.4.49</span> },
                { label: "Fidelity", value: <FidelityBadge fidelity="real" /> },
                { label: "Extends", value: <span className="font-mono">apache-2.4</span> },
                { label: "CVE", value: <Chip tone="err" mono>CVE-2021-41773</Chip> },
              ]} />
              <p className="mt-4 text-xs text-ink-mute">Header with title and close, a body that scrolls, and a sticky footer for the actions.</p>
            </div>
            <div className="-mx-4 -mb-4 flex justify-end gap-2 border-t border-line px-4 py-3"><Button variant="ghost">Copy ID</Button><Button>Add to canvas</Button></div>
          </aside>
        </div>
      </Specimen>

      <Specimen caption="Dialog, 480 px (640 px for wide)" col>
        <div className="grid h-[330px] place-items-center overflow-hidden rounded-lg border border-line bg-scrim">
          <div className="w-[420px] max-w-full rounded-lg border border-line-2 bg-bg-1 p-4 shadow-pop">
            <h2 className="text-sm font-semibold">Remove ws01 from the lab?</h2>
            <p className="mt-2 text-[13px]">Removing <b className="font-mono">ws01</b> from the lab deletes its disk. Snapshots stay.</p>
            <div className="-mx-4 -mb-4 mt-4 flex justify-end gap-2 border-t border-line px-4 py-3"><Button variant="ghost">Cancel</Button><Button variant="dangerSolid">Remove machine</Button></div>
          </div>
        </div>
      </Specimen>

      <Specimen caption="Menu. Danger items go last, under a separator. Unavailable items stay visible with a reason.">
        <DropdownMenu>
          <DropdownMenuTrigger asChild><Button variant="secondary">Open a live menu</Button></DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="w-56">
            <DropdownMenuItem>Duplicate<MenuShortcut>⌘D</MenuShortcut></DropdownMenuItem>
            <DropdownMenuItem>Startup order…</DropdownMenuItem>
            <DropdownMenuItem aria-disabled="true" title="Machine is stopped" onSelect={(e) => e.preventDefault()} className="text-ink-faint">Upload file…</DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem data-danger=""><Trash2 aria-hidden="true" />Delete</DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </Specimen>

      <Specimen caption="Toasts. They sit bottom right, hide after 5 s, and errors stay until closed.">
        <Button variant="secondary" onClick={() => notify.success("Snapshot taken", { description: "before exploit on web01" })}>Show a toast</Button>
        <Button variant="secondary" onClick={() => notify.error("Build failed: OT plant", { description: "Provisioning plc01 stopped with exit code 100. Errors stay until closed.", action: { label: "Retry plc01 only", onClick: () => undefined } })}>Show an error</Button>
        <Button variant="secondary" onClick={() => notify.info("Snapshot taken: before exploit", { description: "9 Dec, 16:42", action: { label: "Open snapshots", onClick: () => undefined } })}>Toast with an action</Button>
      </Specimen>

      <Specimen caption="Tooltip. Shows on hover and on keyboard focus.">
        <Tooltip>
          <TooltipTrigger asChild><Button variant="secondary">Hover for a tooltip</Button></TooltipTrigger>
          <TooltipContent>Opens the command palette</TooltipContent>
        </Tooltip>
      </Specimen>

      <Sheet open={drawer} onOpenChange={setDrawer}>
        <SheetContent>
          <SheetHeader><SheetTitle>Apache HTTP Server 2.4.49</SheetTitle></SheetHeader>
          <SheetBody>
            <KeyValue items={[
              { label: "ID", value: <span className="font-mono">apache-2.4.49</span> },
              { label: "Fidelity", value: <FidelityBadge fidelity="real" /> },
            ]} />
          </SheetBody>
          <SheetFooter><Button variant="ghost" onClick={() => setDrawer(false)}>Close</Button><Button>Add to canvas</Button></SheetFooter>
        </SheetContent>
      </Sheet>
      <Dialog open={dialog} onOpenChange={(o) => { setDialog(o); if (!o) setConfirm(""); }}>
        <DialogContent>
          <DialogHeader><DialogTitle>Destroy Acme IR lab?</DialogTitle><DialogDescription>This permanently deletes Acme IR lab, all 6 machines and their snapshots. You can&apos;t undo this.</DialogDescription></DialogHeader>
          <Field label="Type the lab name to confirm" htmlFor="ds-confirm"><Input id="ds-confirm" placeholder="Acme IR lab" value={confirm} onChange={(e) => setConfirm(e.target.value)} /></Field>
          <DialogFooter><Button variant="ghost" onClick={() => setDialog(false)}>Cancel</Button><Button variant="dangerSolid" disabled={confirm !== "Acme IR lab"}>Destroy lab</Button></DialogFooter>
        </DialogContent>
      </Dialog>
    </DocSection>
  );
}

export function CalloutsSection(): React.ReactElement {
  return (
    <DocSection
      id="callouts"
      title="Callouts, empty states and skeletons"
      lead="A callout is an inline banner: icon, title, body and an optional action. An empty state has one primary action. A skeleton copies the layout it stands in for."
      design={{ file: "components", anchor: "callouts" }}
    >
      <div className="grid gap-3 sm:grid-cols-2">
        <Callout tone="info" title="Suggested for this machine" action={<Button size="sm" variant="secondary">Add</Button>}>Matches CVE-2021-41773 on web01.</Callout>
        <Callout tone="warn" title="Windows evaluation expires in 9 days" action={<Button size="sm" variant="secondary">Rebuild</Button>}>ws01 uses a trial image.</Callout>
        <Callout tone="bad" title="Wazuh isn&apos;t answering on 55000" action={<Button size="sm" variant="secondary">Rebuild siem01</Button>}>Check the Logs tab, or rebuild this machine.</Callout>
        <Callout tone="ok" title="All slots matched">Every machine the scenario needs was found in this lab.</Callout>
        <Callout tone="neutral" title="Certificates are made inside the lab">They are only trusted by lab machines and computers where you install the CA.</Callout>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Specimen caption="Empty state">
          <EmptyState Icon={Search} title="No packs match these filters" description="Try removing a filter, or search for a CVE or product name." action={{ label: "Clear filters" }} secondaryAction={{ label: "Import a pack", href: "#" }} />
        </Specimen>
        <Specimen caption="Skeleton, matching the card it replaces">
          <div className="flex w-[296px] flex-col gap-2.5 rounded-lg border border-line bg-elev p-4">
            <Skeleton className="h-6 w-3/5" />
            <Skeleton className="h-3" />
            <Skeleton className="h-3 w-4/5" />
            <div className="flex gap-2"><Skeleton className="h-5 w-16" /><Skeleton className="h-5 w-12" /></div>
          </div>
        </Specimen>
      </div>
    </DocSection>
  );
}

export function ProgressSection(): React.ReactElement {
  return (
    <DocSection
      id="progress"
      title="Steps, code, key-value and progress"
      lead="These four appear in drawers, dialogs and the long-running job pattern."
      design={{ file: "components", anchor: "progress" }}
    >
      <Specimen caption="Step list, running" col>
        <StepList steps={RUNNING_STEPS} />
        <div className="flex items-center"><span className="text-xs text-ink-mute">Elapsed 8 min 38 s · about 10 min left</span><span className="flex-1" /><Button variant="ghost" size="sm">Cancel</Button></div>
      </Specimen>
      <Specimen caption="Step list, failed" col><StepList steps={FAILED_STEPS} /></Specimen>
      <Specimen caption="Code block" col>
        <CodeBlock lang="yaml" text={YAML}>
          <span className={CODE_TOKEN.comment}># pack.yaml</span>{"\n"}
          <span className={CODE_TOKEN.key}>id</span>: apache-2.4.49{"\n"}
          <span className={CODE_TOKEN.key}>extends</span>: apache-2.4{"\n"}
          <span className={CODE_TOKEN.key}>fidelity</span>: real{"\n"}
          <span className={CODE_TOKEN.key}>checks</span>:{"\n"}
          {"  - "}<span className={CODE_TOKEN.key}>type</span>: http{"\n"}
          {"    "}<span className={CODE_TOKEN.key}>path</span>: <span className={CODE_TOKEN.string}>/cgi-bin/.%2e/.%2e/etc/passwd</span>{"\n"}
          {"    "}<span className={CODE_TOKEN.key}>matches</span>: <span className={CODE_TOKEN.string}>&quot;root:&quot;</span>
        </CodeBlock>
      </Specimen>
      <Specimen caption="Key-value list" col>
        <KeyValue items={[
          { label: "Hostname", value: <span className="font-mono">web01</span> },
          { label: "IP", value: <span className="font-mono">10.10.0.10</span> },
          { label: "OS", value: "Ubuntu 22.04" },
          { label: "Role", value: <Chip>server</Chip> },
        ]} />
      </Specimen>
      <Specimen caption="Progress: bar, ring, segmented bar" col>
        <ProgressRow aria-label="Build" value={62} tone="warn" caption="62%" />
        <div className="flex items-center gap-4">
          <Ring label="Checks passing" value={88} />
          <Ring label="Disk used" value={64} tone="warn" />
          <Ring label="Failures" value={22} tone="bad" />
        </div>
        <SegmentedBar label="Checks" parts={[{ value: 14, tone: "ok", label: "passed" }, { value: 1, tone: "warn", label: "warning" }, { value: 1, tone: "bad", label: "failed" }]} />
      </Specimen>
    </DocSection>
  );
}

export function TimelineSection(): React.ReactElement {
  return (
    <DocSection
      id="timeline"
      title="Timeline"
      lead="Events in order, each with a time, a kind label and a coloured edge."
      design={{ file: "components", anchor: "timeline" }}
    >
      <Timeline items={[
        { id: "1", time: "14:02:11", kind: "step", title: "Exploit CVE-2021-41773 on web01", body: <p className="text-xs text-ink-mute">kali sent the request.</p> },
        { id: "2", time: "14:02:12", kind: "detection", title: "Wazuh rule 31106 fired on web01" },
        { id: "3", time: "14:03:40", kind: "message", title: "Message from the instructor: check the access log" },
        { id: "4", time: "14:04:02", kind: "system", title: "Snapshot taken: before exploit" },
        { id: "5", time: "14:05:19", kind: "error", title: "Check failed: HTTP 500 on db01" },
      ]} />
    </DocSection>
  );
}

export function ServiceLinksSection(): React.ReactElement {
  return (
    <DocSection
      id="links"
      title="Service links"
      lead="Each pill has a health mark, the service name, its address in mono and an external-link glyph. Services with a login get a key."
      design={{ file: "components", anchor: "links" }}
    >
      <Specimen caption="Healthy, degraded and not answering">
        <ServiceLink name="Wazuh dashboard" address="https://10.10.0.50" href="#" health="healthy" onShowLogin={() => undefined} />
        <ServiceLink name="Mail" address="http://10.10.0.10:8025" href="#" health="healthy" />
        <ServiceLink name="Keycloak admin" address="https://10.10.0.10:8443" href="#" health="degraded" onShowLogin={() => undefined} />
        <ServiceLink name="Webmail" address="http://10.10.0.10:8080" href="#" health="down" />
      </Specimen>
    </DocSection>
  );
}

export function ThemesSection(): React.ReactElement {
  return (
    <DocSection
      id="themes"
      title="Both themes"
      lead="Every component renders in dark and light from the same tokens."
      design={{ file: "components", anchor: "themes" }}
    >
      <div className="grid overflow-hidden rounded-lg border border-line sm:grid-cols-2">
        {(["dark", "light"] as const).map((t) => (
          <div key={t} data-theme={t} className="flex min-w-0 flex-col gap-4 bg-bg p-5 text-ink first:border-r first:border-line">
            <div className="text-[11px] font-semibold uppercase tracking-[.04em] text-ink-mute">{t === "dark" ? "Dark" : "Light"}</div>
            <div className="flex flex-wrap gap-2"><Button>Primary</Button><Button variant="secondary">Secondary</Button><Button variant="destructive">Destructive</Button></div>
            <div className="flex flex-wrap gap-2"><StatusBadge state="running" /><StatusBadge state="failed" /><StatusBadge state="partial" /><Chip tone="ok">Passed</Chip><Chip tone="warn">Warning</Chip></div>
            <Callout tone="warn" title="Windows evaluation expires in 9 days">ws01 uses a trial image.</Callout>
            <div className="flex items-center gap-3"><Layers aria-hidden="true" className="size-4 text-ink-mute" /><Progress aria-label={`${t} progress`} value={62} tone="info" /></div>
          </div>
        ))}
      </div>
    </DocSection>
  );
}
