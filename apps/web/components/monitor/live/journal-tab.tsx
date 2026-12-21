"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { X } from "lucide-react";

import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { Input } from "@/components/ui/input";
import { notify } from "@/components/ui/toaster";
import { api, type ApiError, type JournalDraft, type JournalEntry } from "@/lib/api/client";
import { cn } from "@/lib/utils/cn";

const TECH = /^T\d{4}(\.\d{3})?$/;
const EMPTY: JournalDraft = { title: "", body: "", machine: null, techniques: [] };

function clock(sec: number): string {
  return new Date(sec * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

export function JournalTab({ labId, hosts }: { labId: number; hosts: string[] }): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["journal", labId], queryFn: () => api.labJournal(labId), retry: 0 });
  const evidence = useQuery({ queryKey: ["evidence", labId], queryFn: () => api.labEvidence(labId), retry: 0 });
  const entries = q.data?.entries ?? [];
  /** The id being edited, "new" for an unsaved entry, or null when nothing is open. */
  const [openId, setOpenId] = React.useState<string | null>(null);
  const [draft, setDraft] = React.useState<JournalDraft>(EMPTY);
  const [saved, setSaved] = React.useState<JournalDraft>(EMPTY);
  const [tech, setTech] = React.useState("");
  const area = React.useRef<HTMLTextAreaElement>(null);
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);

  const open = (e: JournalEntry | null): void => {
    const d = e ? { title: e.title, body: e.body, machine: e.machine, techniques: e.techniques } : EMPTY;
    setOpenId(e ? e.id : "new");
    setDraft(d);
    setSaved(d);
    setTech("");
  };
  const save = useMutation<JournalEntry, ApiError, void>({
    mutationFn: () => (openId === "new" ? api.createJournal(labId, draft) : api.updateJournal(labId, openId ?? "", draft)),
    onSuccess: (e) => {
      setOpenId(e.id);
      setSaved(draft);
      void qc.invalidateQueries({ queryKey: ["journal", labId] });
      notify.success("Entry saved");
    },
    onError: (e) => notify.error("Could not save the entry", { description: e.detail }),
  });
  const del = useMutation<unknown, ApiError, string>({
    mutationFn: (id) => api.deleteJournal(labId, id),
    onSuccess: () => {
      setOpenId(null);
      void qc.invalidateQueries({ queryKey: ["journal", labId] });
    },
    onError: (e) => notify.error("Could not delete the entry", { description: e.detail }),
  });

  const insert = (before: string, after = "", fallback = ""): void => {
    const el = area.current;
    const start = el?.selectionStart ?? draft.body.length;
    const end = el?.selectionEnd ?? start;
    const mid = draft.body.slice(start, end) || fallback;
    const body = draft.body.slice(0, start) + before + mid + after + draft.body.slice(end);
    setDraft((d) => ({ ...d, body }));
    window.setTimeout(() => {
      el?.focus();
      el?.setSelectionRange(start + before.length, start + before.length + mid.length);
    }, 0);
  };
  const addTech = (): void => {
    const t = tech.trim().toUpperCase();
    if (!TECH.test(t) || draft.techniques.includes(t)) return;
    setDraft((d) => ({ ...d, techniques: [...d.techniques, t] }));
    setTech("");
  };
  const badTech = tech.trim() !== "" && !TECH.test(tech.trim().toUpperCase());
  const tool = "h-7 cursor-pointer rounded-md border border-line px-2 text-xs text-ink-dim outline-none hover:bg-bg-2 hover:text-ink focus-visible:ring-2 focus-visible:ring-info";

  return (
    <div className="grid min-h-[420px] lg:grid-cols-[300px_minmax(0,1fr)]">
      <div className="grid content-start gap-2 border-b border-line bg-bg-1 p-3 lg:border-b-0 lg:border-r">
        <div className="flex gap-2">
          <Button className="grow" onClick={() => open(null)}>
            New entry
          </Button>
          <Button asChild variant="secondary" aria-disabled={entries.length === 0}>
            <a href={entries.length ? api.journalExportUrl(labId) : undefined} download>
              Markdown
            </a>
          </Button>
          <Button asChild variant="secondary" aria-disabled={entries.length === 0}>
            <a href={entries.length ? `/labs/${labId}/journal` : undefined}>PDF</a>
          </Button>
        </div>
        {q.isError ? (
          <p role="alert" className="text-sm text-err-fg">{(q.error as unknown as ApiError).detail}</p>
        ) : q.isLoading ? (
          <p className="text-sm text-ink-dim">Loading…</p>
        ) : entries.length === 0 && openId !== "new" ? (
          <p className="px-1 py-3 text-sm text-ink-dim">No journal entries yet. Write down what you find as you go. Entries can link to machines and evidence.</p>
        ) : (
          <ul className="grid gap-1">
            {entries.map((e) => (
              <li key={e.id}>
                <button
                  type="button"
                  aria-current={openId === e.id}
                  onClick={() => open(e)}
                  className={cn("w-full cursor-pointer rounded-md border px-2.5 py-1.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-info", openId === e.id ? "border-line-2 bg-bg-2" : "border-line hover:bg-bg-2")}
                >
                  <span className="flex items-baseline justify-between gap-2">
                    <span className="truncate text-sm text-ink">{e.title}</span>
                    <span className="shrink-0 font-mono text-[11px] text-ink-mute">{clock(e.created)}</span>
                  </span>
                  {e.machine && <span className="mt-0.5 inline-block rounded bg-bg-3 px-1.5 font-mono text-[11px] text-ink-dim">{e.machine}</span>}
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="min-w-0 p-4">
        {openId === null ? (
          <EmptyState title="Pick an entry or start a new one" description="Journal entries are saved with the lab and can be exported as Markdown." />
        ) : (
          <div className="grid gap-3">
            <div className="grid gap-2 sm:grid-cols-[minmax(0,1fr)_180px]">
              <Input aria-label="Entry title" placeholder="Title" value={draft.title} maxLength={120} onChange={(e) => setDraft((d) => ({ ...d, title: e.target.value }))} />
              <select
                aria-label="Machine"
                value={draft.machine ?? ""}
                onChange={(e) => setDraft((d) => ({ ...d, machine: e.target.value || null }))}
                className="h-9 rounded-md border border-line bg-bg-1 px-2 text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-info"
              >
                <option value="">No machine</option>
                {hosts.map((h) => (
                  <option key={h}>{h}</option>
                ))}
              </select>
            </div>
            <div role="toolbar" aria-label="Formatting" className="flex flex-wrap gap-1.5">
              <button type="button" className={tool} onClick={() => insert("**", "**", "bold")}>
                Bold
              </button>
              <button type="button" className={tool} onClick={() => insert("_", "_", "italic")}>
                Italic
              </button>
              <button type="button" className={tool} onClick={() => insert("`", "`", "code")}>
                Code
              </button>
              <button type="button" className={tool} onClick={() => insert("\n- ", "", "item")}>
                List
              </button>
              <select
                aria-label="Insert machine link"
                value=""
                onChange={(e) => e.target.value && insert(`\`${e.target.value}\``)}
                className={tool}
              >
                <option value="">Insert machine link</option>
                {hosts.map((h) => (
                  <option key={h}>{h}</option>
                ))}
              </select>
              <select
                aria-label="Insert evidence item"
                value=""
                onChange={(e) => {
                  const it = evidence.data?.items.find((i) => i.id === e.target.value);
                  if (it) insert(`${it.item} from ${it.host} (sha256 ${it.sha256.slice(0, 12)})`);
                }}
                className={tool}
              >
                <option value="">Insert evidence item</option>
                {(evidence.data?.items ?? []).map((i) => (
                  <option key={i.id} value={i.id}>
                    {i.item} · {i.host}
                  </option>
                ))}
              </select>
            </div>
            <textarea
              ref={area}
              aria-label="Entry text"
              value={draft.body}
              onChange={(e) => setDraft((d) => ({ ...d, body: e.target.value }))}
              rows={12}
              placeholder="What did you see? Markdown works."
              className="w-full resize-y rounded-md border border-line bg-bg-1 p-3 font-mono text-sm text-ink outline-none focus-visible:ring-2 focus-visible:ring-info"
            />
            <div className="flex flex-wrap items-center gap-1.5">
              {draft.techniques.map((t) => (
                <span key={t} className="inline-flex h-6 items-center gap-1 rounded bg-bg-3 px-1.5 font-mono text-xs text-ink">
                  {t}
                  <button type="button" aria-label={`Remove ${t}`} className="cursor-pointer text-ink-mute hover:text-ink" onClick={() => setDraft((d) => ({ ...d, techniques: d.techniques.filter((x) => x !== t) }))}>
                    <X aria-hidden="true" className="size-3" />
                  </button>
                </span>
              ))}
              <Input
                aria-label="Add ATT&CK technique"
                aria-invalid={badTech}
                className="h-7 w-44 font-mono text-xs"
                placeholder="+ Add technique, T1190"
                value={tech}
                onChange={(e) => setTech(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && (e.preventDefault(), addTech())}
                onBlur={addTech}
              />
              {badTech && <span role="alert" className="text-xs text-err-fg">Use an id such as T1190 or T1505.003</span>}
            </div>
            <div className="flex items-center gap-2">
              <Button disabled={!dirty || !draft.title.trim()} loading={save.isPending} loadingLabel="Saving" onClick={() => save.mutate()}>
                Save entry
              </Button>
              {openId !== "new" && (
                <Button variant="ghost" loading={del.isPending} onClick={() => del.mutate(openId)}>
                  Delete
                </Button>
              )}
              <span className="text-xs text-ink-mute" aria-live="polite">
                {dirty ? "Unsaved changes" : openId === "new" ? "" : "Saved"}
              </span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
