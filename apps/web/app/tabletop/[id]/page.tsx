"use client";

/** /tabletop/[id]: run an exercise. Current message, the queue, prompts, and the decisions log. */

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, ArrowUp, Download, Pencil } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { TabletopEditor } from "@/components/tabletop/TabletopEditor";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type Tabletop, type TabletopDraft } from "@/lib/api/client";
import { clock } from "@/lib/chaos-plan";
import { moveId, runView, utcClock } from "@/lib/tabletop";

function useNow(active: boolean): number {
  const [now, setNow] = React.useState(() => Date.now() / 1000);
  React.useEffect(() => {
    if (!active) return;
    const t = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(t);
  }, [active]);
  return now;
}

export default function TabletopRunPage(): React.ReactElement {
  const params = useParams<{ id: string }>();
  const id = String(params?.id ?? "");
  const qc = useQueryClient();
  const q = useQuery<Tabletop, ApiError>({ queryKey: ["tabletop", id], queryFn: () => api.tabletop(id), retry: 0 });
  const t = q.data;
  const running = t?.run?.status === "running";
  const now = useNow(running);
  const [text, setText] = React.useState("");
  const [editing, setEditing] = React.useState(false);
  const [editError, setEditError] = React.useState<string | null>(null);
  const done = (next: Tabletop): void => { qc.setQueryData(["tabletop", id], next); };
  const fail = (title: string) => (e: ApiError): void => { notify.error(title, { description: e.detail }); };
  const start = useMutation<Tabletop, ApiError>({ mutationFn: () => api.startTabletop(id), onSuccess: done, onError: fail("Could not start") });
  const end = useMutation<Tabletop, ApiError>({ mutationFn: () => api.endTabletop(id), onSuccess: done, onError: fail("Could not end") });
  const send = useMutation<Tabletop, ApiError, string>({ mutationFn: (m) => api.sendTabletopMessage(id, m), onSuccess: done, onError: fail("Could not send") });
  const reorder = useMutation<Tabletop, ApiError, string[]>({ mutationFn: (o) => api.reorderTabletop(id, o), onSuccess: done, onError: fail("Could not reorder") });
  const decide = useMutation<Tabletop, ApiError, string>({
    mutationFn: (s) => api.addTabletopDecision(id, s),
    onSuccess: (n) => { done(n); setText(""); },
    onError: fail("Could not log the decision"),
  });
  const save = useMutation<Tabletop, ApiError, TabletopDraft>({
    mutationFn: (d) => api.saveTabletop(id, d),
    onSuccess: (n) => { done(n); setEditing(false); },
    onError: (e) => setEditError(e.detail),
  });

  if (q.isError) {
    return (
      <>
        <PageToolbars noTabs noActions />
        <div className="p-6"><EmptyState title="No such exercise" description="It may have been deleted." action={{ label: "All exercises", href: "/tabletop" }} /></div>
      </>
    );
  }
  if (!t) return <><PageToolbars noTabs noActions /><p className="p-6 text-sm text-ink-mute">Loading</p></>;

  const run = t.run;
  const view = runView(t);
  const elapsed = run ? (run.ended ?? now) - run.started : 0;
  const order = view.queue.map((m) => m.id);
  const decisions = run?.decisions ?? [];

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto flex max-w-6xl flex-col gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <Button asChild variant="ghost" size="sm"><Link href="/tabletop"><ArrowLeft aria-hidden="true" /> All exercises</Link></Button>
            <div className="min-w-0 flex-1">
              <h1 className="text-lg font-semibold">Tabletop: {t.title}</h1>
              <p className="text-xs text-ink-mute">No lab. The facilitator sends messages and records decisions.</p>
            </div>
            {run && <span className="font-mono text-sm" aria-label="Time since the start">{clock(elapsed)}</span>}
            {!running && (
              <Button variant="ghost" size="sm" onClick={() => { setEditError(null); setEditing(true); }}><Pencil aria-hidden="true" /> Edit</Button>
            )}
            {run && <Button asChild variant="outline" size="sm"><a href={api.tabletopNotesUrl(id)} download><Download aria-hidden="true" /> Export notes</a></Button>}
            {running && <Button loading={end.isPending} loadingLabel="Ending" onClick={() => end.mutate()}>End and export notes</Button>}
            {!running && <Button loading={start.isPending} loadingLabel="Starting" onClick={() => start.mutate()}>{run ? "Run again" : "Start exercise"}</Button>}
          </div>

          {run?.status === "finished" && (
            <section aria-label="Summary" className="rounded-xl border border-line bg-elev p-4">
              <h2 className="text-sm font-semibold">Exercise finished</h2>
              <p className="text-[13px] text-ink-dim">{view.sent} messages sent, {decisions.length} decisions logged, {Math.max(1, Math.round(elapsed / 60))} min.</p>
            </section>
          )}

          {!run && (
            <p className="rounded-xl border border-line bg-elev p-4 text-[13px] text-ink-dim">
              {t.messages.length} messages are ready. Start the exercise when the team is in the room. Running it again later starts fresh notes.
            </p>
          )}

          {run && (
            <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_320px]">
              <div className="flex min-w-0 flex-col gap-4">
                <section aria-label="Current message" className="rounded-xl border border-line p-4" style={{ background: "var(--elev)" }}>
                  {view.current ? (
                    <>
                      <div className="flex items-baseline gap-3">
                        <h2 className="flex-1 text-base font-semibold">{view.current.title}</h2>
                        <span className="font-mono text-xs text-ink-mute">{clock(view.current.sentAt - run.started)} · sent {utcClock(view.current.sentAt)} UTC</span>
                      </div>
                      <p className="mt-2 whitespace-pre-wrap text-sm">{view.current.body}</p>
                    </>
                  ) : (
                    <p className="text-[13px] text-ink-mute">No message sent yet. Send the first one from the queue.</p>
                  )}
                </section>

                {t.prompts.length > 0 && (
                  <section aria-label="Discussion prompts" className="rounded-xl border border-line bg-elev p-4">
                    <h2 className="mb-2 text-sm font-semibold">Discussion prompts</h2>
                    <ul className="list-disc space-y-1 pl-5 text-sm">{t.prompts.map((p) => <li key={p}>{p}</li>)}</ul>
                  </section>
                )}

                <section aria-label="Decisions log" className="rounded-xl border border-line bg-elev p-4">
                  <h2 className="mb-2 text-sm font-semibold">Decisions log</h2>
                  {decisions.length === 0 ? (
                    <p className="text-[13px] text-ink-mute">Nothing logged yet.</p>
                  ) : (
                    <ul className="mb-3 list-none space-y-1 p-0 text-sm">
                      {decisions.map((d, i) => (
                        <li key={`${d.at}-${i}`} className="flex gap-3"><span className="font-mono text-xs text-ink-mute">{utcClock(d.at)}</span><span>{d.text}</span></li>
                      ))}
                    </ul>
                  )}
                  {running && (
                    <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) decide.mutate(text.trim()); }}>
                      <Input aria-label="Decision" placeholder="What did the team decide?" value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} />
                      <Button type="submit" disabled={!text.trim()} loading={decide.isPending} loadingLabel="Adding">Add decision</Button>
                    </form>
                  )}
                </section>
              </div>

              <section aria-label="Next messages" className="h-fit rounded-xl border border-line bg-elev p-4">
                <h2 className="mb-2 text-sm font-semibold">Next messages</h2>
                {view.queue.length === 0 ? (
                  <p className="text-[13px] text-ink-mute">Every message has been sent.</p>
                ) : (
                  <ul className="list-none space-y-2 p-0">
                    {view.queue.map((m, i) => (
                      <li key={m.id} className="rounded-md border border-line bg-bg-1 p-2.5">
                        <div className="flex items-start gap-2">
                          <div className="min-w-0 flex-1">
                            <div className="truncate text-[13px] font-medium">{m.title}</div>
                            <div className={`font-mono text-xs ${running && elapsed >= m.at ? "text-warn-fg" : "text-ink-mute"}`}>{clock(m.at)}{running && elapsed >= m.at ? " · due" : ""}</div>
                          </div>
                          {running && (
                            <>
                              <Button size="icon" variant="ghost" aria-label={`Move ${m.title} up`} disabled={i === 0 || reorder.isPending} onClick={() => reorder.mutate([...moveId(order, m.id, -1), ...sentIds(t)])}><ArrowUp aria-hidden="true" /></Button>
                              <Button size="icon" variant="ghost" aria-label={`Move ${m.title} down`} disabled={i === view.queue.length - 1 || reorder.isPending} onClick={() => reorder.mutate([...moveId(order, m.id, 1), ...sentIds(t)])}><ArrowDown aria-hidden="true" /></Button>
                              <Button size="sm" variant="outline" disabled={send.isPending} onClick={() => send.mutate(m.id)}>Send now</Button>
                            </>
                          )}
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </section>
            </div>
          )}
        </div>
      </div>
      <TabletopEditor open={editing} initial={t} busy={save.isPending} error={editError} onClose={() => setEditing(false)} onSave={(d) => { setEditError(null); save.mutate(d); }} />
    </>
  );
}

/** Ids of messages already sent, kept at the front of the order the server stores. */
function sentIds(t: Tabletop): string[] {
  return (t.run?.sent ?? []).map((s) => s.message);
}
