"use client";

/**
 * /labs/[id]/journal: the lab's journal as a printable report. Print (Ctrl or Cmd P) hides the app,
 * so "Save as PDF" in the print dialog gives a PDF. Entries print as written: Markdown is not rendered.
 */

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { createPortal } from "react-dom";
import { ArrowLeft, Printer } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { LAB_SHEET_CSS } from "@/components/labs/LabSheet";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { api, type JournalEntry } from "@/lib/api/client";
import { journalStamp } from "@/lib/journal-print";

function Report({ name, entries }: { name: string; entries: JournalEntry[] }): React.ReactElement {
  return (
    <div className="lab-sheets">
      <article className="ls-sheet" style={{ minHeight: 0 }}>
        <h1>{name}: journal</h1>
        <p className="ls-mute">{entries.length} {entries.length === 1 ? "entry" : "entries"}</p>
        {entries.map((e) => (
          <section key={e.id} style={{ breakInside: "avoid-page" }}>
            <h2>{e.title}</h2>
            <p className="ls-note">
              {journalStamp(e.created)}
              {e.machine ? ` · ${e.machine}` : ""}
            </p>
            {e.techniques.length > 0 && <p className="ls-note">ATT&amp;CK: {e.techniques.join(", ")}</p>}
            <p style={{ whiteSpace: "pre-wrap" }}>{e.body}</p>
          </section>
        ))}
      </article>
    </div>
  );
}

export default function JournalPrintPage(): React.ReactElement {
  const params = useParams<{ id: string }>();
  const id = Number(params?.id);
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  const journal = useQuery({ queryKey: ["journal", id], queryFn: () => api.labJournal(id), enabled: Number.isFinite(id), retry: 0 });
  const lab = useQuery({ queryKey: ["lab-sheet", id, false], queryFn: () => api.labSheet(id, false), enabled: Number.isFinite(id), retry: 0 });
  const entries = React.useMemo(() => [...(journal.data?.entries ?? [])].sort((a, b) => a.created - b.created), [journal.data]);
  const name = lab.data?.name ?? `Lab ${id}`;
  const ready = !!journal.data && entries.length > 0;

  return (
    <>
      <PageToolbars noTabs noActions />
      <style>{LAB_SHEET_CSS}</style>
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto flex max-w-[860px] flex-col gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <Button asChild variant="ghost" size="sm">
              <Link href={`/monitor/${id}`}>
                <ArrowLeft aria-hidden="true" />
                Monitor
              </Link>
            </Button>
            <span className="flex-1" />
            <Button onClick={() => window.print()} disabled={!ready}>
              <Printer aria-hidden="true" />
              Print or save as PDF
            </Button>
          </div>
          {journal.isLoading ? (
            <p className="text-sm text-ink-mute">Loading the journal</p>
          ) : journal.isError ? (
            <EmptyState title="Could not load the journal" description="Check that the API is running, then reload." />
          ) : entries.length === 0 ? (
            <EmptyState title="Nothing to print yet" description="Write a journal entry on the Monitor page first." action={{ label: "Open the monitor", href: `/monitor/${id}` }} />
          ) : (
            <Report name={name} entries={entries} />
          )}
        </div>
      </div>
      {mounted &&
        ready &&
        createPortal(
          <div id="lab-sheet-print" style={{ display: "none" }}>
            <Report name={name} entries={entries} />
          </div>,
          document.body,
        )}
    </>
  );
}
