"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ConsolePane } from "@/components/monitor/live/console-pane";

/** A machine's shell on its own page, with room to work. */
export default function ConsolePage(): React.ReactElement {
  const { id, host } = useParams<{ id: string; host: string }>();
  const labId = Number(id);
  const hostname = decodeURIComponent(host);
  return (
    <main className="mx-auto flex w-full max-w-[1400px] flex-col gap-3 p-4">
      <div className="flex items-center gap-3">
        <Link className="btn sm" href={`/monitor/${id}`}>Back to the lab</Link>
        <h1 className="text-base font-semibold">Console: <span className="font-mono">{hostname}</span></h1>
      </div>
      <div className="min-h-0 flex-1">
        {Number.isFinite(labId) ? <ConsolePane labId={labId} hostname={hostname} active height="calc(100vh - 220px)" /> : <p>That lab does not exist.</p>}
      </div>
    </main>
  );
}
