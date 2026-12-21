"use client";

/** Settings, Notifications: which events reach which channel. In-app and webhook work. Desktop and email are not built. */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Skeleton } from "@/components/ui/skeleton";
import { DataTable, Td, Th } from "@/components/ui/table";
import { notify } from "@/components/ui/toaster";
import type { ApiError } from "@/lib/api/client";
import { hub, type Matrix, type NotificationsResponse } from "@/lib/api/hub";

type Channel = "in_app" | "webhook" | "desktop" | "email";
const LIVE: { id: Channel; label: string }[] = [
  { id: "in_app", label: "In the app" },
  { id: "webhook", label: "Webhook" },
];
const OFF: { id: Channel; label: string; why: string }[] = [
  { id: "desktop", label: "Desktop", why: "Desktop notifications are not built yet." },
  { id: "email", label: "Email", why: "Email needs a mail server, which LabForge does not have." },
];

export default function NotificationsPage(): React.ReactElement {
  const q = useQuery({ queryKey: ["notifications"], queryFn: hub.notifications });
  if (q.isLoading) return <Skeleton className="h-64 w-full" />;
  if (q.isError || !q.data) return <Callout tone="bad" title="Could not load notifications">Check that the API is running, then reload.</Callout>;
  return <Form initial={q.data} />;
}

function Form({ initial }: { initial: NotificationsResponse }): React.ReactElement {
  const qc = useQueryClient();
  const [matrix, setMatrix] = React.useState<Matrix>(initial.matrix);
  const dirty = JSON.stringify(matrix) !== JSON.stringify(initial.matrix);
  const save = useMutation<{ matrix: Matrix }, ApiError, Matrix>({
    mutationFn: hub.saveMatrix,
    onSuccess: (r) => {
      setMatrix(r.matrix);
      void qc.invalidateQueries({ queryKey: ["notifications"] });
      notify.success("Notification settings saved");
    },
    onError: (e) => void notify.error("Could not save", { description: e.detail }),
  });
  const toggle = (key: string, ch: Channel, on: boolean): void =>
    setMatrix((m) => ({ ...m, [key]: { ...(m[key] ?? { in_app: false, desktop: false, webhook: false, email: false }), [ch]: on } }));

  return (
    <>
      <PageHead title="Notifications" description="Pick which events show in the bell and which go to your webhooks." />
      <DataTable aria-label="Notification channels">
        <thead>
          <tr>
            <Th className="min-w-[200px]">Event</Th>
            {LIVE.map((c) => <Th key={c.id}>{c.label}</Th>)}
            {OFF.map((c) => <Th key={c.id}><span title={c.why}>{c.label}</span> <span className="block text-[11px] font-normal normal-case text-ink-mute">Not built</span></Th>)}
          </tr>
        </thead>
        <tbody>
          {initial.events.map((e) => (
            <tr key={e.key}>
              <Td>
                {e.label}
                {!e.emitted && <span className="block text-xs text-ink-mute">LabForge does not raise this event yet.</span>}
              </Td>
              {LIVE.map((c) => (
                <Td key={c.id}>
                  <input type="checkbox" className="size-4 accent-[var(--info)]" aria-label={`${e.label}, ${c.label}`} checked={!!matrix[e.key]?.[c.id]} onChange={(ev) => toggle(e.key, c.id, ev.target.checked)} />
                </Td>
              ))}
              {OFF.map((c) => (
                <Td key={c.id}>
                  <input type="checkbox" disabled className="size-4" aria-label={`${e.label}, ${c.label}, not built`} checked={false} readOnly />
                </Td>
              ))}
            </tr>
          ))}
        </tbody>
      </DataTable>
      <div className="flex gap-2">
        <Button disabled={!dirty} loading={save.isPending} loadingLabel="Saving" onClick={() => save.mutate(matrix)}>Save changes</Button>
        <Button variant="ghost" disabled={!dirty} onClick={() => setMatrix(initial.matrix)}>Discard</Button>
      </div>
    </>
  );
}
