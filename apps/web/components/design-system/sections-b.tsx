"use client";

import * as React from "react";
import { Camera, Container, Grid2x2, List, MoreHorizontal, Pause, Plus, Server, Square, Terminal, Trash2, Monitor as MonitorIcon } from "lucide-react";

import { DocSection, Specimen } from "@/components/design-system/DocSection";
import {
  CatalogCard,
  CatalogGrid,
  CatalogLoading,
  FilterBar,
  FilterChip,
  PageHead,
} from "@/components/patterns/catalog";
import { IssueCallout, IssueMarker } from "@/components/patterns/issues";
import { JobProgress, JobsPill } from "@/components/patterns/jobs";
import { MachineActionMenu, MachineMenuStatic } from "@/components/patterns/machine-menu";
import {
  IssueStrip,
  MachinePanel,
  MachinePanelBody,
  MachinePanelHeader,
  PackRow,
  PanelSection,
} from "@/components/patterns/machine-panel";
import { MachineCard, MonitorBody, MonitorHeader } from "@/components/patterns/monitor";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Dot } from "@/components/ui/dot";
import { EmptyState } from "@/components/ui/empty-state";
import { Field, Input, InputWithIcon, NativeSelect } from "@/components/ui/input";
import { SecretField } from "@/components/ui/secret-field";
import { Segmented } from "@/components/ui/segmented";
import { ServiceLink } from "@/components/ui/service-link";
import { StatusBadge, FidelityBadge } from "@/components/ui/status-badge";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { TACTICS } from "@/lib/attack";
import { TacticChip } from "@/components/ui/tactic-chip";
import type { Step } from "@/components/ui/step-list";
import { CodeBlock } from "@/components/ui/code-block";
import { Search } from "lucide-react";

/* Sample data below belongs to this page only. */

const PACKS = [
  { id: "apache-2.4.49", title: "Apache HTTP Server 2.4.49", ver: "v1.2", fid: "real" as const, desc: "Path traversal and file read through mod_cgi, as in CVE-2021-41773.", tactic: "--t-initial", cve: "CVE-2021-41773" },
  { id: "tomcat-9-manager", title: "Apache Tomcat 9 (manager exposed)", ver: "v1.0", fid: "equivalent" as const, desc: "Manager application reachable with a default credential.", tactic: "--t-exec", cve: "" },
  { id: "linux-intrusion-artifacts", title: "Linux intrusion artifacts", ver: "v0.4", fid: "evidence" as const, desc: "Seeded logs and files that an analyst finds after an intrusion.", tactic: "--t-persist", cve: "" },
];

const JOB_STEPS: Step[] = [
  { id: "1", title: "Create network 10.10.0.0/24", state: "done", time: "4 s" },
  { id: "2", title: "Download boxes", detail: "3.1 GB already in cache", state: "done", time: "1 min 20 s" },
  { id: "3", title: "Create machines", detail: "6 of 6 created", state: "done", time: "5 min 10 s" },
  { id: "4", title: "Provisioning ws01", detail: "Installing windows-ir-baseline", state: "current", time: "2 min 4 s" },
  { id: "5", title: "Provisioning dc01", state: "todo" },
  { id: "6", title: "Run pack checks", state: "todo" },
];
const FAIL_STEPS: Step[] = [
  { id: "1", title: "Create network 10.200.0.0/24", state: "done", time: "3 s" },
  { id: "2", title: "Provisioning plc01", detail: "Exit code 100 from the shell provisioner", state: "failed", time: "41 s" },
  { id: "3", title: "Run pack checks", state: "todo" },
];

function PlatformIcons(): React.ReactElement {
  return (
    <span className="inline-flex items-center gap-1.5 text-ink">
      <span title="Docker"><Container aria-label="Docker" className="size-4" /></span>
      <span title="Linux VM"><Server aria-label="Linux VM" className="size-4" /></span>
      <span title="Windows VM (not supported)" className="opacity-55 text-ink-faint"><MonitorIcon aria-label="Windows VM, not supported" className="size-4" /></span>
    </span>
  );
}

export function CatalogSection(): React.ReactElement {
  const [view, setView] = React.useState("grid");
  const [state, setState] = React.useState("list");
  return (
    <DocSection
      id="b1"
      title="B.1 Catalog page"
      lead="Packs, Roles, Scenarios, CVEs and Templates share this page. The filter bar sticks under the header. Cards are 296 px minimum, auto-fill, with a 2 px lift on hover."
      design={{ file: "patterns", anchor: "b1" }}
    >
      <Segmented
        aria-label="State to show"
        value={state}
        onChange={setState}
        options={[{ value: "list", label: "Filtered" }, { value: "loading", label: "Loading" }, { value: "empty", label: "Empty" }, { value: "error", label: "Error" }]}
      />
      <div className="rounded-lg border border-line bg-bg p-4">
        <PageHead
          as="h3"
          title="Packs"
          description="Vulnerable and realistic building blocks you can put on a machine. 17 packs · 9 real · 5 equivalent · 3 evidence only."
          actions={<><Button variant="ghost">Reload library</Button><Button variant="secondary">Import…</Button></>}
        />
        <FilterBar>
          <div className="flex flex-wrap items-center gap-2">
            <InputWithIcon aria-label="Search packs" placeholder="Search packs, CVEs, products" wrapperClassName="w-72" />
            <FilterChip name="Platform" value="Any" />
            <FilterChip name="Fidelity" value="Real" pressed />
            <FilterChip name="Tactic" value="Any" />
            <span className="flex-1" />
            <NativeSelect aria-label="Sort" wrapperClassName="w-36"><option>Sort: Name</option></NativeSelect>
            <Segmented aria-label="Layout" value={view} onChange={setView} options={[{ value: "grid", label: <Grid2x2 aria-label="Grid" className="size-4" /> }, { value: "list", label: <List aria-label="List" className="size-4" /> }]} />
          </div>
          <div className="flex flex-wrap items-center gap-2"><Chip onRemove={() => undefined} removeLabel="Remove Fidelity: Real">Fidelity: Real</Chip><Button variant="ghost" size="sm">Clear all</Button></div>
        </FilterBar>

        {state === "loading" && <CatalogLoading count={3} />}
        {state === "empty" && <EmptyState Icon={Search} title="No packs match these filters" description="Try removing a filter, or search for a CVE or product name." action={{ label: "Clear filters" }} secondaryAction={{ label: "Import a pack", href: "#" }} />}
        {state === "error" && <Callout tone="bad" title="The pack library didn't load" action={<Button size="sm" variant="secondary">Try again</Button>}>The API answered with an error. Check that it is running, then try again.</Callout>}
        {state === "list" && view === "grid" && (
          <CatalogGrid>
            {PACKS.map((p) => (
              <CatalogCard
                key={p.id}
                title={p.title}
                id={p.id}
                version={p.ver}
                tacticColor={p.tactic}
                icon={<Server aria-hidden="true" />}
                meta={<><PlatformIcons /><FidelityBadge fidelity={p.fid} /></>}
                description={p.desc}
                chips={<>{p.cve && <Chip tone="err" mono>{p.cve}</Chip>}<TacticChip tactic={TACTICS.find((t) => `--t-${t.id}` === p.tactic) ?? TACTICS[2]!} showTechnique={false} /></>}
                footer={<><span className="flex-1">Used in 2 templates</span><Button size="sm" variant="secondary"><Plus aria-hidden="true" />Add</Button></>}
                onOpen={() => undefined}
              />
            ))}
          </CatalogGrid>
        )}
        {state === "list" && view === "list" && (
          <DataTable>
            <thead><tr><Th>Pack</Th><Th>Platforms</Th><Th>Fidelity</Th><Th>CVE</Th></tr></thead>
            <tbody>
              {PACKS.map((p) => (
                <tr key={p.id}><Td><b>{p.title}</b><div className="font-mono text-[11px] text-ink-mute">{p.id}</div></Td><Td><PlatformIcons /></Td><Td><FidelityBadge fidelity={p.fid} /></Td><Td mono>{p.cve || "None"}</Td></tr>
              ))}
            </tbody>
          </DataTable>
        )}
      </div>
    </DocSection>
  );
}

export function MachinePanelSection(): React.ReactElement {
  const [open, setOpen] = React.useState<Record<string, boolean>>({ packs: true });
  const set = (k: string) => (v: boolean) => setOpen((o) => ({ ...o, [k]: v }));
  return (
    <DocSection
      id="b2"
      title="B.2 Canvas machine side panel"
      lead="A 360 px panel on the right of the canvas. Sections are accordion rows with count badges, and the open ones are remembered per user. Issues for this machine sit in a strip at the top."
      design={{ file: "patterns", anchor: "b2" }}
    >
      <div className="rounded-lg border border-line bg-bg-1 p-4">
        <MachinePanel aria-label="Machine web01" className="max-h-[720px]">
          <MachinePanelHeader>
            <Server aria-hidden="true" className="size-5 text-ink-dim" />
            <input aria-label="Hostname" defaultValue="web01" className="w-[120px] flex-1 rounded border border-transparent bg-transparent px-1 py-0.5 font-mono text-sm font-semibold hover:border-line-2" />
            <Chip>server</Chip>
            <Button variant="ghost" size="iconSm" aria-label="Machine menu"><MoreHorizontal aria-hidden="true" /></Button>
          </MachinePanelHeader>
          <MachinePanelBody>
            <IssueStrip>
              <IssueCallout severity="error" title="Port 80 is used twice" body="Pack apache-2.4.49 and role nginx both use port 80." action={{ label: "Fix", onClick: () => undefined }} />
            </IssueStrip>
            <PanelSection title="General" open={!!open.general} onOpenChange={set("general")}><Field label="Hostname" htmlFor="mp-h"><Input id="mp-h" className="font-mono" defaultValue="web01" /></Field></PanelSection>
            <PanelSection title="Network" open={!!open.network} onOpenChange={set("network")}><Field label="IP address" htmlFor="mp-ip"><Input id="mp-ip" className="font-mono" defaultValue="10.10.0.10" /></Field></PanelSection>
            <PanelSection title="Roles" count={1} open={!!open.roles} onOpenChange={set("roles")}><Chip mono>nginx</Chip></PanelSection>
            <PanelSection title="Packs" count={2} open={!!open.packs} onOpenChange={set("packs")}>
              <PackRow
                fidelityMark={<Dot kind="solid" className="text-ok" title="Real" />}
                name="Apache HTTP Server 2.4.49"
                version="v1.2"
                actions={<><Button variant="ghost" size="iconSm" aria-label="Collapse"><MoreHorizontal aria-hidden="true" /></Button><Button variant="ghost" size="iconSm" aria-label="Remove pack"><Trash2 aria-hidden="true" /></Button></>}
              >
                <Field label="Server name" htmlFor="pk-sn"><Input id="pk-sn" className="font-mono" defaultValue="web01.acme.lab" /></Field>
                <SecretField label="Admin password" value="Acme#Lab2026" />
                <a href="#" className="text-xs text-info">Reset to defaults</a>
              </PackRow>
              <PackRow fidelityMark={<Dot kind="half" className="text-info" title="Equivalent" />} name="Mail server" version="v1.0" />
              <Button variant="ghost" size="sm" className="self-start">+ Add pack</Button>
            </PanelSection>
            <PanelSection title="CVEs" count={1} open={!!open.cves} onOpenChange={set("cves")}><Chip tone="err" mono>CVE-2021-41773</Chip></PanelSection>
            <PanelSection title="Startup" open={!!open.startup} onOpenChange={set("startup")}><p className="text-xs text-ink-mute">Starts after db01.</p></PanelSection>
            <PanelSection title="Credentials" open={!!open.creds} onOpenChange={set("creds")}><SecretField label="Admin password" value="Acme#Lab2026" /></PanelSection>
            <PanelSection title="Notes" open={!!open.notes} onOpenChange={set("notes")}><p className="text-xs text-ink-mute">No notes yet.</p></PanelSection>
          </MachinePanelBody>
        </MachinePanel>
      </div>
    </DocSection>
  );
}

export function MonitorSection(): React.ReactElement {
  const [tab, setTab] = React.useState("live");
  const [sel, setSel] = React.useState<string | null>("web01");
  const tabs = ["Live", "Topology", "Events", "Timeline", "Network", "Checks", "Scenario", "Evidence", "Journal", "Logs"];
  return (
    <DocSection
      id="b3"
      title="B.3 Monitor lab view"
      lead="A 64 px lab header, a tab bar that remembers the last tab per lab, a 280 px machine rail on the left and a 400 px inspector on the right when something is selected."
      design={{ file: "patterns", anchor: "b3" }}
    >
      <div className="overflow-hidden rounded-lg border border-line bg-bg">
        <MonitorHeader>
          <h3 className="text-lg font-semibold">Acme IR lab</h3>
          <StatusBadge state="running" />
          <Chip>VirtualBox</Chip>
          <span className="font-mono text-xs text-ink-mute">10.10.0.0/24</span>
          <span className="text-xs text-ink-mute">Built 2 h 14 min ago</span>
          <span className="flex-1" />
          <Button variant="secondary"><Square aria-hidden="true" />Stop</Button>
          <Button variant="secondary"><Pause aria-hidden="true" />Pause</Button>
          <Button variant="secondary"><Camera aria-hidden="true" />Snapshot</Button>
        </MonitorHeader>
        <div className="border-b border-line px-6">
          <Tabs value={tab} onValueChange={setTab}>
            <TabsList className="overflow-x-auto border-b-0">{tabs.map((t) => <TabsTrigger key={t} value={t.toLowerCase()}>{t}</TabsTrigger>)}</TabsList>
          </Tabs>
        </div>
        <div className="flex h-[420px]">
          <MonitorBody
            rail={
              <>
                {[
                  { h: "kali", ip: "10.10.0.5", cpu: 8, ram: 31 },
                  { h: "web01", ip: "10.10.0.10", cpu: 22, ram: 44 },
                ].map((m) => (
                  <MachineCard
                    key={m.h}
                    hostname={m.h}
                    ip={m.ip}
                    running
                    cpu={m.cpu}
                    ram={m.ram}
                    selected={sel === m.h}
                    onSelect={() => setSel(m.h)}
                    menu={
                      <MachineActionMenu machine={{ hostname: m.h, running: true, os: "linux" }} onAction={() => undefined}>
                        <Button variant="ghost" size="iconSm" aria-label={`Actions for ${m.h}`}><MoreHorizontal aria-hidden="true" /></Button>
                      </MachineActionMenu>
                    }
                    services={m.h === "web01" ? <ServiceLink name="Mail" address="http://10.10.0.10:8025" href="#" health="healthy" /> : undefined}
                  />
                ))}
              </>
            }
            inspector={sel ? <div><b className="font-mono text-sm">{sel}</b><p className="mt-2 text-xs text-ink-mute">Inspector for the selected machine.</p></div> : undefined}
          >
            <div className="p-4 text-xs text-ink-mute">The {tab} view fills this area.</div>
          </MonitorBody>
        </div>
      </div>
    </DocSection>
  );
}

export function MachineMenuSection(): React.ReactElement {
  return (
    <DocSection
      id="b4"
      title="B.4 Machine action menu"
      lead="One menu everywhere a machine appears: the monitor card, a right-click on the topology and the machine detail. Unavailable items stay visible and say why on hover."
      design={{ file: "patterns", anchor: "b4" }}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Specimen caption="web01, running, Linux"><MachineMenuStatic machine={{ hostname: "web01", running: true, os: "linux" }} /></Specimen>
        <Specimen caption="ws01, stopped, Windows"><MachineMenuStatic machine={{ hostname: "ws01", running: false, os: "windows" }} /></Specimen>
      </div>
    </DocSection>
  );
}

export function ServicePatternSection(): React.ReactElement {
  return (
    <DocSection
      id="b5"
      title="B.5 Service links"
      lead="Each pill has a health mark, the service name, its address in mono and an external-link glyph. Services with a login get a key that opens the credentials popover."
      design={{ file: "patterns", anchor: "b5" }}
    >
      <Specimen caption="Pills and the credentials popover" col>
        <div className="flex flex-wrap gap-1.5">
          <ServiceLink name="Wazuh dashboard" address="https://10.10.0.50" href="#" health="healthy" onShowLogin={() => undefined} />
          <ServiceLink name="Mail" address="http://10.10.0.10:8025" href="#" health="healthy" />
          <ServiceLink name="Keycloak admin" address="https://10.10.0.10:8443" href="#" health="degraded" onShowLogin={() => undefined} />
          <ServiceLink name="Webmail" address="http://10.10.0.10:8080" href="#" health="down" />
        </div>
        <div className="flex w-72 flex-col gap-3 rounded-lg border border-line-2 bg-bg-1 p-3 shadow-pop">
          <div className="text-xs">Wazuh dashboard login</div>
          <Field label="Username"><div className="flex h-8 items-center rounded-md border border-line bg-bg-2 px-2.5 font-mono text-[13px]">admin</div></Field>
          <SecretField label="Password" value="Acme#Lab2026" />
        </div>
      </Specimen>
    </DocSection>
  );
}

export function IssuesSection(): React.ReactElement {
  return (
    <DocSection
      id="b6"
      title="B.6 Validation callouts and issue markers"
      lead="Errors use an octagon, warnings a triangle, notes a circle. On the canvas, a 16 px badge sits top right of the machine and shows the count."
      design={{ file: "patterns", anchor: "b6" }}
    >
      <Specimen caption="Callout rows. The machine chip focuses it on the canvas." col>
        <IssueCallout severity="error" title="Port 80 is used twice" body="Pack apache-2.4.49 and role nginx both use port 80." machine="web01" onFocusMachine={() => undefined} action={{ label: "Remove role nginx", onClick: () => undefined }} />
        <IssueCallout severity="warn" title="Pack needs a Wazuh manager" body="This pack needs a machine with role wazuh-manager." machine="siem01" onFocusMachine={() => undefined} action={{ label: "Add a Wazuh manager", onClick: () => undefined }} />
        <IssueCallout severity="warn" title="No attacker can reach port 3306" body="Add an edge from kali to db01, or allow the port." machine="db01" onFocusMachine={() => undefined} action={{ label: "Add an edge from kali", onClick: () => undefined }} />
        <IssueCallout severity="info" title="Windows evaluation expires in 9 days" body="ws01 uses a trial image." machine="ws01" onFocusMachine={() => undefined} />
      </Specimen>
      <Specimen caption="Markers on canvas machines. Hover a badge to see its first issue.">
        {[
          { h: "web01", ip: "10.10.0.10", s: "error" as const, first: "Port 80 is used twice" },
          { h: "siem01", ip: "10.10.0.50", s: "warn" as const, first: "Pack needs a Wazuh manager" },
          { h: "ws01", ip: "10.10.0.30", s: "info" as const, first: "Windows evaluation expires in 9 days" },
          { h: "kali", ip: "10.10.0.5", s: null, first: "" },
        ].map((m) => (
          <div key={m.h} className="relative flex w-28 flex-col items-center gap-0.5 rounded-lg p-2 text-center">
            {m.s && <IssueMarker severity={m.s} count={1} firstIssue={m.first} />}
            <Server aria-hidden="true" className="size-9 text-ink-dim" />
            <b className="font-mono text-xs">{m.h}</b>
            <span className="font-mono text-[11px] text-ink-mute">{m.ip}</span>
          </div>
        ))}
      </Specimen>
    </DocSection>
  );
}

export function JobsSection(): React.ReactElement {
  return (
    <DocSection
      id="b7"
      title="B.7 Long-running jobs"
      lead="Builds, collections, imports and health checks share one pattern: a step list with the current step spinning, elapsed time and an ETA when one is known, and a way to cancel. Jobs carry on in the background."
      design={{ file: "patterns", anchor: "b7" }}
    >
      <Specimen caption="Inline progress" col>
        <JobProgress steps={JOB_STEPS} elapsed="8 min 38 s" eta="about 10 min left" onCancel={() => undefined} />
      </Specimen>
      <Specimen caption="Background" col>
        <p className="text-xs text-ink-mute">When you leave the page, the job keeps running. A pill appears in the top bar, and a toast and a notification tell you when it finishes.</p>
        <div className="flex min-h-[170px] justify-start">
          <JobsPill jobs={[
            { id: "1", title: "Build Acme IR lab", percent: 62, detail: "Provisioning ws01 · 8 min elapsed" },
            { id: "2", title: "Memory dump from web01", percent: 35, detail: "Step 2 of 3 · 40 s elapsed" },
          ]} />
        </div>
      </Specimen>
      <Specimen caption="Failure" col>
        <JobProgress
          steps={FAIL_STEPS}
          elapsed="44 s"
          failure={<CodeBlock lang="log" text={"==> plc01: Running provisioner: shell...\nE: Unable to locate package modbus-tools"} className="max-h-40" />}
        />
      </Specimen>
    </DocSection>
  );
}
