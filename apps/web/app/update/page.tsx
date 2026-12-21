"use client";

/**
 * Update: what can be known on this computer. The installed version and the data folder come from the API
 * (GET /api/v1/system/about). Whether a newer version exists, release notes, channels and a one-click backup
 * all need the internet or an installer, and LabForge contacts neither, so the page says they are not built.
 */

import * as React from "react";
import { Copy } from "lucide-react";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { useAbout } from "@/lib/api/system";

const STEPS = [
  { cmd: "git pull", note: "get the newer source" },
  { cmd: "pnpm install", note: "web dependencies" },
  { cmd: "pnpm run setup", note: "API dependencies" },
];

function Copyable({ text, note, label }: { text: string; note: string; label: string }): React.ReactElement {
  return (
    <div className="flex items-center gap-2 rounded-md border border-border bg-muted/50 py-1 pl-3 pr-1">
      <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap py-1 font-mono text-xs">
        {text}
        <span className="ml-2 text-muted-foreground"># {note}</span>
      </code>
      <Button
        variant="ghost"
        size="icon"
        aria-label={label}
        onClick={() => {
          navigator.clipboard.writeText(text).then(
            () => toast.success("Copied"),
            () => toast.error("Copy failed"),
          );
        }}
      >
        <Copy className="h-4 w-4" aria-hidden="true" />
      </Button>
    </div>
  );
}

export default function UpdatePage(): React.JSX.Element {
  const q = useAbout();
  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto max-w-2xl space-y-5">
          <div>
            <h1 className="text-xl font-semibold">Update LabForge</h1>
            <p className="text-sm text-muted-foreground">What this computer can tell about your installed version.</p>
          </div>

          <section aria-labelledby="up-version" className="rounded-xl border border-border bg-card p-5">
            <h2 id="up-version" className="mb-2 text-sm font-semibold">
              Installed version
            </h2>
            {q.isLoading ? (
              <p className="text-sm text-muted-foreground">Reading the version...</p>
            ) : q.isError || !q.data ? (
              <p role="alert" className="text-sm">
                The API did not answer, so the version is not known.
              </p>
            ) : (
              <>
                <p className="font-mono text-lg">{q.data.version}</p>
                <dl className="mt-3 grid gap-x-4 gap-y-1 text-xs sm:grid-cols-[auto_1fr]">
                  <dt className="text-muted-foreground">Data folder</dt>
                  <dd className="break-all font-mono">{q.data.workspace_root}</dd>
                  <dt className="text-muted-foreground">Computer</dt>
                  <dd>
                    {q.data.platform}, Python {q.data.python}
                  </dd>
                </dl>
                <Callout tone="neutral" title="Newer versions are not checked" className="mt-4">
                  {q.data.update_check.reason}
                </Callout>
              </>
            )}
          </section>

          <section aria-labelledby="up-how" className="space-y-3 rounded-xl border border-border bg-card p-5">
            <div>
              <h2 id="up-how" className="text-sm font-semibold">
                Updating a source install
              </h2>
              <p className="text-sm text-muted-foreground">
                Run these in the repository folder. Stop the app first. Labs that are running keep running.
              </p>
            </div>
            <div className="space-y-2">
              {STEPS.map((s) => (
                <Copyable key={s.cmd} text={s.cmd} note={s.note} label={`Copy ${s.cmd}`} />
              ))}
            </div>
            <Callout tone="info" title="Back up first">
              Copy the data folder above to a safe place before you update.
            </Callout>
          </section>

          <section aria-labelledby="up-nb" className="rounded-xl border border-border bg-card p-5">
            <h2 id="up-nb" className="mb-2 text-sm font-semibold">
              Not built
            </h2>
            <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
              <li>The update available pill, because it needs to ask the internet for the latest version.</li>
              <li>Release notes grouped as New, Fixed and Changed, and the Stable and Beta channels.</li>
              <li>Back up and update in one step, and the what is new window after an update.</li>
            </ul>
          </section>
        </div>
      </div>
    </>
  );
}
