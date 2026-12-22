"use client";

/** System check: which lab providers work on this computer, why the others do not, and the fix. */

import * as React from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/chip";
import { CodeBlock } from "@/components/ui/code-block";
import { api } from "@/lib/api/client";

/** A fix that is a command to paste, as opposed to a sentence of advice. */
function isCommand(text: string): boolean {
  return !/[.:] [A-Z]/.test(text) && /^(sudo |brew |docker |vagrant |Get-Service |Start-Service |winget |choco |systemctl )/.test(text);
}

export function ProvidersCard(): React.ReactElement {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["host-providers"], queryFn: () => api.hostProviders(), retry: 0 });
  const [busy, setBusy] = React.useState(false);
  const recheck = async (): Promise<void> => {
    setBusy(true);
    try {
      const fresh = await api.hostProviders(true);
      qc.setQueryData(["host-providers"], fresh);
    } finally {
      setBusy(false);
    }
  };
  const rows = q.data?.providers ?? [];
  return (
    <section aria-labelledby="dr-providers" className="mb-5 rounded-xl border border-border bg-card p-4">
      <div className="flex items-center gap-2">
        <h2 id="dr-providers" className="text-sm font-semibold">Where labs can run</h2>
        <Button className="ml-auto" variant="outline" size="sm" onClick={() => void recheck()} disabled={busy}>
          <RefreshCw className={busy ? "h-3.5 w-3.5 animate-spin" : "h-3.5 w-3.5"} aria-hidden="true" /> Check again
        </Button>
      </div>
      {q.isError ? (
        <p className="mt-2 text-xs text-muted-foreground">The API did not answer.</p>
      ) : (
        <ul className="mt-3 list-none divide-y divide-border p-0">
          {rows.map((p) => (
            <li key={p.id} className="py-2">
              <div className="flex flex-wrap items-center gap-2">
                <b className="text-sm">{p.name}</b>
                <Chip tone={p.usable ? "ok" : "warn"}>{p.usable ? "Works" : "Not available"}</Chip>
                {p.recommended && <Chip>Recommended</Chip>}
              </div>
              {p.reason && <p className="mt-1 text-xs text-muted-foreground">{p.reason}</p>}
              {p.fix && (isCommand(p.fix) ? <div className="mt-2"><CodeBlock text={p.fix} lang="bash" /></div> : <p className="mt-1 text-xs">{p.fix}</p>)}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
