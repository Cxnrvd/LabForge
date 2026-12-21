"use client";

/**
 * Settings, Limits. Idle: pause a lab after N minutes with no use, delete old stopped labs, and
 * leave chosen labs out. Quotas: caps checked when a lab is launched. There are no user accounts
 * yet, so there is one row that covers everyone on this computer.
 */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { Field, Input, NativeSelect } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { Stepper } from "@/components/ui/stepper";
import { Switch } from "@/components/ui/switch";
import { DataTable, Td, Th } from "@/components/ui/table";
import { notify } from "@/components/ui/toaster";
import type { ApiError } from "@/lib/api/client";
import { hub, type Limits, type LimitsResponse } from "@/lib/api/hub";
import { parseQuota, quotaText } from "@/lib/settings/hub-format";

const QUOTA_FIELDS = [
  { key: "max_labs", label: "Max labs", unit: "" },
  { key: "max_machines", label: "Max machines", unit: "" },
  { key: "max_cpu", label: "Max CPU", unit: "" },
  { key: "max_ram_gb", label: "Max RAM", unit: "GB" },
  { key: "max_disk_gb", label: "Max disk", unit: "GB" },
] as const;

export default function LimitsPage(): React.ReactElement {
  const q = useQuery({ queryKey: ["limits"], queryFn: hub.limits });
  if (q.isLoading) return <Skeleton className="h-64 w-full" />;
  if (q.isError || !q.data) return <Callout tone="bad" title="Could not load limits">Check that the API is running, then reload.</Callout>;
  return <LimitsForm initial={q.data} />;
}

function LimitsForm({ initial }: { initial: LimitsResponse }): React.ReactElement {
  const qc = useQueryClient();
  const [idle, setIdle] = React.useState(initial.idle);
  const [cells, setCells] = React.useState<Record<string, string>>(
    Object.fromEntries(QUOTA_FIELDS.map((f) => [f.key, quotaText(initial.quota[f.key], f.unit)])),
  );
  const [days, setDays] = React.useState(initial.idle.delete_stopped_days === null ? "" : String(initial.idle.delete_stopped_days));
  const [addLab, setAddLab] = React.useState("");

  const parsed = Object.fromEntries(QUOTA_FIELDS.map((f) => [f.key, parseQuota(cells[f.key] ?? "")]));
  const daysParsed = parseQuota(days);
  const invalid = Object.entries(parsed).filter(([, v]) => v === undefined).map(([k]) => k);
  const daysBad = daysParsed === undefined || daysParsed === 0;
  const dirty =
    JSON.stringify({ idle, days: daysParsed, cells: parsed }) !==
    JSON.stringify({
      idle: initial.idle,
      days: initial.idle.delete_stopped_days,
      cells: Object.fromEntries(QUOTA_FIELDS.map((f) => [f.key, initial.quota[f.key]])),
    });

  const save = useMutation({
    mutationFn: () => {
      const body: Limits = {
        idle: { ...idle, delete_stopped_days: (daysParsed as number | null) ?? null },
        quota: parsed as unknown as Limits["quota"],
      };
      return hub.saveLimits(body);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["limits"] });
      void qc.invalidateQueries({ queryKey: ["lab-insights"] });
      notify.success("Limits saved");
    },
    onError: (e: ApiError) => notify.error("Could not save", { description: e.detail }),
  });

  const name = (id: number): string => initial.labs.find((l) => l.id === id)?.name ?? `Lab ${id}`;
  const free = initial.labs.filter((l) => !idle.exclude_lab_ids.includes(l.id));

  return (
    <>
      <PageHead
        title="Limits"
        description="Pause idle labs and cap what each person can use."
        actions={
          <Button loading={save.isPending} disabled={!dirty || invalid.length > 0 || daysBad} onClick={() => save.mutate()}>
            Save changes
          </Button>
        }
      />
      <section className="rounded-lg border border-line bg-elev p-4" aria-labelledby="idle-h">
        <h3 id="idle-h" className="text-[13px] font-semibold">Idle</h3>
        <div className="mt-2.5 flex flex-col gap-3">
          <div className="flex items-center gap-2 text-[13px]">
            <Switch checked={idle.enabled} onCheckedChange={(enabled) => setIdle((i) => ({ ...i, enabled }))} aria-labelledby="idle-sw" />
            <span id="idle-sw">Pause a lab after N minutes with no console or monitor activity</span>
          </div>
          <Field label="Minutes">
            <Stepper aria-label="Minutes" value={idle.minutes} min={5} max={1440} onChange={(minutes) => setIdle((i) => ({ ...i, minutes }))} />
          </Field>
          <Field label="Delete stopped labs after (days)" htmlFor="del-days"
            error={daysBad ? "Use a whole number of days, or leave it empty to keep stopped labs." : undefined}
            hint={days === "" ? "Empty keeps stopped labs until you delete them." : undefined}>
            <Input id="del-days" className="w-24 font-mono" inputMode="numeric" value={days} onChange={(e) => setDays(e.target.value)} aria-invalid={daysBad || undefined} />
          </Field>
          <div className="flex flex-col gap-1.5">
            <span className="text-xs font-medium" id="excl">Exclude labs</span>
            <div className="flex flex-wrap items-center gap-1.5" role="group" aria-labelledby="excl">
              {idle.exclude_lab_ids.map((id) => (
                <Chip key={id} onRemove={() => setIdle((i) => ({ ...i, exclude_lab_ids: i.exclude_lab_ids.filter((x) => x !== id) }))} removeLabel={`Remove ${name(id)}`}>
                  {name(id)}
                </Chip>
              ))}
              {free.length > 0 && (
                <NativeSelect aria-label="Add lab" wrapperClassName="w-44" value={addLab}
                  onChange={(e) => {
                    const id = Number(e.target.value);
                    if (id) setIdle((i) => ({ ...i, exclude_lab_ids: [...i.exclude_lab_ids, id] }));
                    setAddLab("");
                  }}>
                  <option value="">+ Add lab</option>
                  {free.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
                </NativeSelect>
              )}
              {initial.labs.length === 0 && <span className="text-xs text-ink-mute">No labs yet.</span>}
            </div>
          </div>
        </div>
      </section>
      <section className="rounded-lg border border-line bg-elev p-4" aria-labelledby="quota-h">
        <h3 id="quota-h" className="text-[13px] font-semibold">Quotas</h3>
        <p className="mt-1 text-xs text-ink-mute">
          Checked when a lab is launched. Labs counts labs that are building or running; machines, CPU, RAM and disk are limits for one lab. Leave a cell empty for no limit; 0 allows none.
        </p>
        <div className="mt-2.5">
          <DataTable>
            <caption className="sr-only">Quotas</caption>
            <thead>
              <tr>
                <Th>Role or user</Th>
                {QUOTA_FIELDS.map((f) => <Th key={f.key}>{f.label}</Th>)}
              </tr>
            </thead>
            <tbody>
              <tr>
                <Td><b>Everyone</b></Td>
                {QUOTA_FIELDS.map((f) => (
                  <Td key={f.key}>
                    <Input
                      className="w-[84px] font-mono"
                      aria-label={`${f.label} for Everyone`}
                      aria-invalid={invalid.includes(f.key) || undefined}
                      inputMode="numeric"
                      placeholder="No limit"
                      value={cells[f.key]}
                      onChange={(e) => setCells((c) => ({ ...c, [f.key]: e.target.value }))}
                    />
                  </Td>
                ))}
              </tr>
            </tbody>
          </DataTable>
        </div>
        {invalid.length > 0 && <p role="alert" className="mt-2 text-[11px] text-err">Use whole numbers, such as 6 or 16 GB.</p>}
        <p className="mt-2 text-xs text-ink-mute">Limits per role or person need user accounts, which are not built. This row applies to everyone.</p>
      </section>
    </>
  );
}
