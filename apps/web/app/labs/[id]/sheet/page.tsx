"use client";

/**
 * /labs/[id]/sheet: printable A4 lab sheet, built from the lab's saved topology.
 *   GET /api/v1/lab-insights/{id}/sheet
 * Print (Ctrl or Cmd P) hides the app and leaves only the two pages.
 */

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { createPortal } from "react-dom";
import { ArrowLeft, Printer } from "lucide-react";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { LAB_SHEET_CSS, LabSheetPages } from "@/components/labs/LabSheet";
import { Button } from "@/components/ui/button";
import { EmptyState } from "@/components/ui/empty-state";
import { SwitchRow } from "@/components/ui/switch";
import { api } from "@/lib/api/client";

export default function LabSheetPage(): React.ReactElement {
  const params = useParams<{ id: string }>();
  const id = Number(params?.id);
  const [hide, setHide] = React.useState(false);
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  const q = useQuery({
    queryKey: ["lab-sheet", id, hide],
    queryFn: () => api.labSheet(id, hide),
    enabled: Number.isFinite(id),
    retry: 0,
    placeholderData: (prev) => prev,
  });

  return (
    <>
      <PageToolbars noTabs noActions />
      <style>{LAB_SHEET_CSS}</style>
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto flex max-w-[860px] flex-col gap-4">
          <div className="flex flex-wrap items-center gap-3">
            <Button asChild variant="ghost" size="sm">
              <Link href="/labs">
                <ArrowLeft aria-hidden="true" />
                Labs
              </Link>
            </Button>
            <span className="flex-1" />
            <SwitchRow label="Hide passwords" checked={hide} onCheckedChange={setHide} />
            <Button onClick={() => window.print()} disabled={!q.data}>
              <Printer aria-hidden="true" />
              Print or save as PDF
            </Button>
          </div>
          {q.isLoading ? (
            <p className="text-sm text-ink-mute">Loading the lab sheet</p>
          ) : q.isError || !q.data ? (
            <EmptyState
              title="No sheet for this lab"
              description="The lab has no saved topology to print. Build it again from the canvas."
              action={{ label: "Back to labs", href: "/labs" }}
            />
          ) : (
            <LabSheetPages data={q.data} />
          )}
        </div>
      </div>
      {mounted &&
        q.data &&
        createPortal(
          <div id="lab-sheet-print" style={{ display: "none" }}>
            <LabSheetPages data={q.data} />
          </div>,
          document.body,
        )}
    </>
  );
}
