"use client";

/**
 * Settings, API: tokens for the local API, webhooks to addresses on this computer, the event
 * stream, and command-line examples. Nothing here talks to another computer.
 */

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy } from "lucide-react";

import { PageHead } from "@/components/patterns/catalog";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Checkbox } from "@/components/ui/checkbox";
import { Chip } from "@/components/ui/chip";
import { CodeBlock } from "@/components/ui/code-block";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field, Input, NativeSelect } from "@/components/ui/input";
import { Sheet, SheetBody, SheetContent, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Skeleton } from "@/components/ui/skeleton";
import { DataTable, Td, Th } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { notify } from "@/components/ui/toaster";
import type { ApiError } from "@/lib/api/client";
import { hub, type Delivery, type EventItem, type TokenRow, type WebhookRow } from "@/lib/api/hub";
import { ago, shortWhen } from "@/lib/settings/hub-format";

export default function ApiPage(): React.ReactElement {
  const [tab, setTab] = React.useState("tokens");
  const [newToken, setNewToken] = React.useState(false);
  return (
    <>
      <PageHead
        title="API"
        description="Tokens, webhooks, the event stream and the command line."
        actions={<Button onClick={() => { setTab("tokens"); setNewToken(true); }}>New token</Button>}
      />
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList aria-label="API">
          <TabsTrigger value="tokens">Tokens</TabsTrigger>
          <TabsTrigger value="webhooks">Webhooks</TabsTrigger>
          <TabsTrigger value="stream">Event stream</TabsTrigger>
          <TabsTrigger value="cli">CLI</TabsTrigger>
        </TabsList>
        <TabsContent value="tokens"><Tokens /></TabsContent>
        <TabsContent value="webhooks"><Webhooks /></TabsContent>
        <TabsContent value="stream"><Stream active={tab === "stream"} /></TabsContent>
        <TabsContent value="cli"><Cli /></TabsContent>
      </Tabs>
      <NewTokenDialog open={newToken} onClose={() => setNewToken(false)} />
    </>
  );
}

// ------------------------------------------------------------------ tokens

function Tokens(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["tokens"], queryFn: hub.tokens });
  const [revoking, setRevoking] = React.useState<TokenRow | null>(null);
  const revoke = useMutation({
    mutationFn: (id: number) => hub.revokeToken(id),
    onSuccess: () => {
      setRevoking(null);
      void qc.invalidateQueries({ queryKey: ["tokens"] });
      notify.success("Token revoked");
    },
    onError: (e: ApiError) => notify.error("Could not revoke", { description: e.detail }),
  });
  if (q.isLoading) return <Skeleton className="h-24 w-full" />;
  if (q.isError || !q.data) return <Callout tone="bad" title="Could not load tokens">Check that the API is running, then reload.</Callout>;
  const rows = q.data.tokens;
  return (
    <div className="flex flex-col gap-3">
      {!q.data.enforced && (
        <Callout tone="info" title="Tokens are not checked right now">
          The API is open on this computer because no agent token is set. Start it with LABFORGE_AGENT_TOKEN to require a token on changes.
        </Callout>
      )}
      {rows.length === 0 ? (
        <p className="rounded-lg border border-line bg-elev px-4 py-8 text-center text-ink-mute">No tokens yet. Use New token to make one.</p>
      ) : (
        <DataTable>
          <caption className="sr-only">API tokens</caption>
          <thead>
            <tr>
              <Th>Name</Th>
              <Th>Scopes</Th>
              <Th>Created</Th>
              <Th>Last used</Th>
              <Th>Expires</Th>
              <Th><span className="sr-only">Actions</span></Th>
            </tr>
          </thead>
          <tbody>
            {rows.map((t) => (
              <tr key={t.id}>
                <Td>
                  <b>{t.name}</b> <span className="font-mono text-[11px] text-ink-mute">…{t.hint}</span>
                  {t.state !== "active" && <Chip tone="mute" className="ml-2">{t.state === "revoked" ? "Revoked" : "Expired"}</Chip>}
                </Td>
                <Td>
                  <div className="flex flex-wrap gap-1">
                    {t.scopes.map((s) => <Chip key={s} mono>{s}</Chip>)}
                  </div>
                </Td>
                <Td>{shortWhen(t.created_at)}</Td>
                <Td>{shortWhen(t.last_used_at)}</Td>
                <Td>{t.expires_at ? shortWhen(t.expires_at) : "Never"}</Td>
                <Td className="text-right">
                  {t.state === "active" && (
                    <Button size="sm" variant="ghost" onClick={() => setRevoking(t)} aria-label={`Revoke ${t.name}`}>
                      Revoke
                    </Button>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
      <Dialog open={revoking !== null} onOpenChange={(o) => !o && setRevoking(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Revoke {revoking?.name}?</DialogTitle>
            <DialogDescription>Anything using this token stops working. This cannot be undone.</DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setRevoking(null)}>Cancel</Button>
            <Button variant="dangerSolid" loading={revoke.isPending} onClick={() => revoking && revoke.mutate(revoking.id)}>
              Revoke token
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function NewTokenDialog({ open, onClose }: { open: boolean; onClose: () => void }): React.ReactElement {
  const qc = useQueryClient();
  const meta = useQuery({ queryKey: ["tokens"], queryFn: hub.tokens, enabled: open });
  const [name, setName] = React.useState("");
  const [scopes, setScopes] = React.useState<string[]>(["labs:read"]);
  const [expires, setExpires] = React.useState("90 days");
  const [error, setError] = React.useState<string | null>(null);
  const [made, setMade] = React.useState<string | null>(null);
  const nameId = React.useId();
  const create = useMutation({
    mutationFn: () => hub.createToken({ name, scopes, expires }),
    onSuccess: (r) => {
      setMade(r.token);
      void qc.invalidateQueries({ queryKey: ["tokens"] });
    },
    onError: (e: ApiError) => setError(e.detail),
  });
  const close = (): void => {
    setName("");
    setScopes(["labs:read"]);
    setExpires("90 days");
    setError(null);
    setMade(null);
    onClose();
  };
  return (
    <Dialog open={open} onOpenChange={(o) => !o && close()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>New token</DialogTitle>
          <DialogDescription>A token lets a script use this computer&apos;s API.</DialogDescription>
        </DialogHeader>
        {made ? (
          <div className="flex flex-col gap-3">
            <Callout tone="warn" title="Copy it now">You won&apos;t see it again.</Callout>
            <CodeBlock text={made} lang="token">{made}</CodeBlock>
            <DialogFooter><Button onClick={close}>Close</Button></DialogFooter>
          </div>
        ) : (
          <form
            className="flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              setError(null);
              create.mutate();
            }}
          >
            <Field label="Name" htmlFor={nameId} error={error}>
              <Input id={nameId} value={name} onChange={(e) => setName(e.target.value)} aria-invalid={error ? true : undefined} />
            </Field>
            <fieldset className="flex flex-col gap-1.5">
              <legend className="mb-1 text-xs font-medium">Scopes</legend>
              {(meta.data?.scopes ?? []).map((s) => (
                <Checkbox
                  key={s.id}
                  label={<><span className="font-mono">{s.id}</span> <span className="text-ink-mute">{s.label}</span></>}
                  checked={scopes.includes(s.id)}
                  onChange={(e) => setScopes((cur) => (e.target.checked ? [...cur, s.id] : cur.filter((x) => x !== s.id)))}
                />
              ))}
            </fieldset>
            <Field label="Expires" htmlFor="token-expiry">
              <NativeSelect id="token-expiry" value={expires} onChange={(e) => setExpires(e.target.value)}>
                {(meta.data?.expiries ?? ["90 days", "30 days", "Never"]).map((x) => <option key={x}>{x}</option>)}
              </NativeSelect>
            </Field>
            <DialogFooter>
              <Button type="button" variant="ghost" onClick={close}>Cancel</Button>
              <Button type="submit" loading={create.isPending} disabled={!name.trim() || scopes.length === 0}>Create token</Button>
            </DialogFooter>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

// ------------------------------------------------------------------ webhooks

function deliveryChip(d: Delivery | null): React.ReactElement {
  if (!d) return <Chip tone="mute">No deliveries yet</Chip>;
  const when = ago(d.at);
  if (d.ok) return <Chip tone="ok">{d.status} OK, {when}</Chip>;
  return <Chip tone="err">{d.status ?? "No answer"}, {when}</Chip>;
}

function Webhooks(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["webhooks"], queryFn: hub.webhooks });
  const [adding, setAdding] = React.useState(false);
  const [log, setLog] = React.useState<WebhookRow | null>(null);
  const refresh = (): Promise<void> => qc.invalidateQueries({ queryKey: ["webhooks"] });
  const test = useMutation({
    mutationFn: (id: number) => hub.testWebhook(id),
    onSuccess: (d) => {
      void refresh();
      (d.ok ? notify.success : notify.warning)(d.ok ? "Test delivered" : "Test failed", {
        description: d.ok ? `The address answered ${d.status}.` : d.error || `The address answered ${d.status}.`,
      });
    },
    onError: (e: ApiError) => notify.error("Could not send the test", { description: e.detail }),
  });
  const del = useMutation({
    mutationFn: (id: number) => hub.deleteWebhook(id),
    onSuccess: () => void refresh(),
    onError: (e: ApiError) => notify.error("Could not remove", { description: e.detail }),
  });
  if (q.isLoading) return <Skeleton className="h-24 w-full" />;
  if (q.isError || !q.data) return <Callout tone="bad" title="Could not load webhooks">Check that the API is running, then reload.</Callout>;
  const rows = q.data.webhooks;
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-0 flex-1 basis-64 text-xs text-ink-mute">
          Webhooks go to addresses on this computer only, such as http://127.0.0.1:9000/hook. A webhook also needs the Webhook box ticked for that event in Notifications.
        </p>
        <Button variant="secondary" onClick={() => setAdding(true)}>Add webhook</Button>
      </div>
      {rows.length === 0 ? (
        <p className="rounded-lg border border-line bg-elev px-4 py-8 text-center text-ink-mute">No webhooks yet.</p>
      ) : (
        <DataTable>
          <caption className="sr-only">Webhooks</caption>
          <thead>
            <tr><Th>URL</Th><Th>Events</Th><Th>Last delivery</Th><Th><span className="sr-only">Actions</span></Th></tr>
          </thead>
          <tbody>
            {rows.map((h) => (
              <tr key={h.id}>
                <Td className="break-all font-mono text-xs">{h.url}</Td>
                <Td><div className="flex flex-wrap gap-1">{h.events.map((e) => <Chip key={e} mono>{e}</Chip>)}</div></Td>
                <Td>{deliveryChip(h.last_delivery)}</Td>
                <Td>
                  <div className="flex justify-end gap-1.5">
                    <Button size="sm" variant="secondary" loading={test.isPending && test.variables === h.id} onClick={() => test.mutate(h.id)} aria-label={`Send test to ${h.url}`}>
                      Send test
                    </Button>
                    <Button size="sm" variant="ghost" onClick={() => setLog(h)}>Delivery log</Button>
                    <Button size="sm" variant="ghost" onClick={() => del.mutate(h.id)} aria-label={`Remove ${h.url}`}>Remove</Button>
                  </div>
                </Td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
      <WebhookDialog open={adding} events={q.data.events} emitted={q.data.emitted} onClose={() => setAdding(false)} onDone={() => void refresh()} />
      <DeliveryLog hook={log} onClose={() => setLog(null)} />
    </div>
  );
}

function WebhookDialog(p: { open: boolean; events: string[]; emitted: string[]; onClose: () => void; onDone: () => void }): React.ReactElement {
  const [url, setUrl] = React.useState("");
  const [chosen, setChosen] = React.useState<string[]>(["build.finished", "build.failed"]);
  const [error, setError] = React.useState<string | null>(null);
  const id = React.useId();
  const add = useMutation({
    mutationFn: () => hub.addWebhook({ url, events: chosen }),
    onSuccess: () => {
      p.onDone();
      setUrl("");
      p.onClose();
    },
    onError: (e: ApiError) => setError(e.detail),
  });
  const quiet = p.events.filter((e) => !p.emitted.includes(e));
  return (
    <Dialog open={p.open} onOpenChange={(o) => !o && p.onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Add webhook</DialogTitle>
          <DialogDescription>LabForge posts a JSON message to this address when the event happens.</DialogDescription>
        </DialogHeader>
        <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); setError(null); add.mutate(); }}>
          <Field label="URL" htmlFor={id} error={error} hint="An address on this computer.">
            <Input id={id} className="font-mono" value={url} placeholder="http://127.0.0.1:9000/hook" onChange={(e) => setUrl(e.target.value)} aria-invalid={error ? true : undefined} spellCheck={false} />
          </Field>
          <fieldset className="flex flex-col gap-1.5">
            <legend className="mb-1 text-xs font-medium">Events</legend>
            {p.events.map((ev) => (
              <Checkbox key={ev} label={<span className="font-mono">{ev}</span>} checked={chosen.includes(ev)}
                onChange={(e) => setChosen((c) => (e.target.checked ? [...c, ev] : c.filter((x) => x !== ev)))} />
            ))}
            {quiet.length > 0 && <p className="text-[11px] text-ink-mute">Not raised yet: {quiet.join(", ")}.</p>}
          </fieldset>
          <DialogFooter>
            <Button type="button" variant="ghost" onClick={p.onClose}>Cancel</Button>
            <Button type="submit" loading={add.isPending} disabled={!url.trim() || chosen.length === 0}>Add webhook</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function DeliveryLog({ hook, onClose }: { hook: WebhookRow | null; onClose: () => void }): React.ReactElement {
  const q = useQuery({ queryKey: ["deliveries", hook?.id], queryFn: () => hub.deliveries(hook?.id ?? 0), enabled: hook !== null });
  return (
    <Sheet open={hook !== null} onOpenChange={(o) => !o && onClose()}>
      <SheetContent side="right" wide>
        <SheetHeader><SheetTitle>Delivery log</SheetTitle></SheetHeader>
        <SheetBody className="flex flex-col gap-3 py-3">
          {q.isLoading && <Skeleton className="h-20 w-full" />}
          {q.data?.deliveries.length === 0 && <p className="text-ink-mute">Nothing has been sent to this address yet. Use Send test.</p>}
          {q.data?.deliveries.map((d) => {
            const text = `POST ${hook?.url}\nstatus: ${d.status ?? "no answer"}${d.error ? `\nerror: ${d.error}` : ""}\n\n${d.request}${d.response ? `\n\nresponse:\n${d.response}` : ""}`;
            return (
              <div key={d.id} className="flex flex-col gap-1">
                <div className="text-[11px] text-ink-mute">{shortWhen(d.at)} · {d.event} · {d.duration_ms} ms</div>
                <CodeBlock text={text} lang="http"><span className="whitespace-pre-wrap break-all">{text}</span></CodeBlock>
              </div>
            );
          })}
        </SheetBody>
        <SheetFooter><Button variant="ghost" onClick={onClose}>Close</Button></SheetFooter>
      </SheetContent>
    </Sheet>
  );
}

// ------------------------------------------------------------------ event stream

function Stream({ active }: { active: boolean }): React.ReactElement {
  const [paused, setPaused] = React.useState(false);
  const q = useQuery({ queryKey: ["events"], queryFn: () => hub.events(50), refetchInterval: paused || !active ? false : 3000, enabled: active });
  const wsUrl = typeof window === "undefined" ? "" : `${window.location.protocol === "https:" ? "wss:" : "ws:"}//${window.location.host}/api/v1/events/ws`;
  const list: EventItem[] = q.data?.events ?? [];
  return (
    <div className="rounded-lg border border-line bg-elev p-4">
      <div className="flex items-center gap-2">
        <div className="min-w-0 flex-1">
          <div className="text-[11px] text-ink-mute">WebSocket URL</div>
          <div className="break-all font-mono text-xs">{wsUrl}</div>
        </div>
        <Button variant="ghost" size="iconSm" aria-label="Copy URL" onClick={() => void navigator.clipboard?.writeText(wsUrl).then(() => notify.success("Copied"))}>
          <Copy aria-hidden="true" />
        </Button>
      </div>
      <div className="my-2.5 flex flex-wrap gap-1.5">
        {(["build.finished", "build.failed", "machine.down", "scenario.step", "detection.fired"]).map((e) => <Chip key={e} mono>{e}</Chip>)}
      </div>
      <div className="flex items-center">
        <b className="flex-1 text-xs">Live tail, last 50 events</b>
        <Button size="sm" variant="secondary" aria-pressed={paused} onClick={() => setPaused((p) => !p)}>{paused ? "Resume" : "Pause"}</Button>
      </div>
      <div role="log" aria-live="off" tabIndex={0} aria-label="Recent events" className="mt-2 max-h-72 overflow-auto rounded-lg border border-line bg-bg p-3 font-mono text-xs leading-relaxed">
        {list.length === 0 ? (
          <span className="text-ink-mute">No events yet. They appear here when a build finishes or fails, or a machine goes down.</span>
        ) : (
          list.map((e) => (
            <div key={e.id}>
              <span className="text-ink-mute">{new Date(e.at).toLocaleTimeString("en-GB")}</span> {e.event} {e.title}
            </div>
          ))
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ CLI

function Cli(): React.ReactElement {
  const base = typeof window === "undefined" ? "http://127.0.0.1:8100" : window.location.origin;
  const list = `curl ${base}/api/v1/labs`;
  const events = `curl "${base}/api/v1/events?limit=10"`;
  const authed = `curl -H "Authorization: Bearer $LABFORGE_TOKEN" -X POST ${base}/api/v1/labs/1/pause`;
  return (
    <div className="flex flex-col gap-3">
      <Callout tone="info" title="The labforge command, SDKs, Terraform and the GitHub Action are not built">
        None of them exist yet. The API itself works from any tool that can send a request, as below.
      </Callout>
      <h3 className="text-[13px] font-semibold">Read labs and events</h3>
      <CodeBlock text={`${list}\n${events}`} lang="bash"><span className="whitespace-pre-wrap break-all">{`${list}\n${events}`}</span></CodeBlock>
      <h3 className="text-[13px] font-semibold">Change something with a token</h3>
      <CodeBlock text={authed} lang="bash"><span className="whitespace-pre-wrap break-all">{authed}</span></CodeBlock>
    </div>
  );
}
