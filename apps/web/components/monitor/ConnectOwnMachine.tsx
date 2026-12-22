"use client";

/**
 * Connection steps for a lab launched with "Let my own machine reach this lab". It shows nothing for a
 * lab without a gateway (the API answers 404 no_gateway). Commands are copy-and-paste, one per step.
 */

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { Check, Copy, Download, KeyRound, Plug } from "lucide-react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { api, type ApiError } from "@/lib/api/client";
import { downloadBlob } from "@/lib/utils/download";

function CopyLine({ label, text }: { label: string; text: string }): React.ReactElement {
  const [done, setDone] = React.useState(false);
  return (
    <div>
      <div className="mb-1 text-xs font-medium">{label}</div>
      <div className="flex items-start gap-2 rounded-lg border border-border bg-muted/50 p-2">
        <code className="min-w-0 flex-1 break-all font-mono text-xs">{text}</code>
        <Button
          size="sm"
          variant="ghost"
          aria-label={`Copy: ${label}`}
          onClick={() => {
            void navigator.clipboard?.writeText(text).then(
              () => {
                setDone(true);
                window.setTimeout(() => setDone(false), 1500);
              },
              () => toast.error("Could not copy. Select the text and copy it by hand."),
            );
          }}
        >
          {done ? <Check className="h-4 w-4" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
        </Button>
      </div>
    </div>
  );
}

export function ConnectOwnMachine({ labId, labStatus }: { labId: number; labStatus: string | undefined }): React.ReactElement | null {
  const q = useQuery({
    queryKey: ["lab-gateway", labId],
    queryFn: () => api.labGateway(labId),
    retry: 0,
    refetchInterval: (query) => (query.state.data && !query.state.data.reachable ? 4_000 : 20_000),
  });
  if (q.isError || !q.data) return null;
  const g = q.data;
  const stopped = labStatus === "stopped" || labStatus === "destroyed" || labStatus === "failed";
  const up = g.reachable && !stopped;

  return (
    <section aria-label="Connect your own machine" className="mb-4 rounded-xl border border-border p-4">
      <div className="flex flex-wrap items-center gap-2">
        <Plug className="h-4 w-4" aria-hidden />
        <h2 className="text-sm font-semibold">Connect your own machine</h2>
        <span
          className={`ml-auto rounded-full px-2 py-0.5 text-[11px] font-semibold ${up ? "bg-emerald-500/15 text-emerald-600 dark:text-emerald-400" : "bg-amber-500/15 text-amber-600 dark:text-amber-400"}`}
        >
          {up ? "Gateway is up" : stopped ? "Lab is not running" : "Gateway is still starting"}
        </span>
      </div>
      <p className="mt-1 text-xs text-muted-foreground">
        Run these on your own machine (your Kali). After step 2 your tools can reach {g.subnet} directly.
      </p>
      {!g.from_a_vm && (
        <p role="note" className="mt-2 rounded-lg bg-amber-500/10 p-2 text-xs text-amber-700 dark:text-amber-300">
          This gateway only listens on this computer. A VM cannot reach it. Destroy the lab and launch again with your VMware or VirtualBox address
          selected, or use an SSH port forward from the VM to this computer.
        </p>
      )}
      {g.clashes.length > 0 && (
        <p role="alert" className="mt-2 rounded-lg bg-red-500/10 p-2 text-xs text-red-700 dark:text-red-300">
          This computer already has {g.clashes.join(", ")} inside the lab network {g.subnet}. Traffic to the lab may go to that network instead of the
          tunnel. Destroy the lab and launch it again with a different network range.
        </p>
      )}
      {stopped && (
        <p role="note" className="mt-2 text-xs text-muted-foreground">
          Start the lab again first. The gateway address stays the same, but the tunnel on your machine has to be started again.
        </p>
      )}
      <div className="mt-3 grid gap-3">
        {g.has_key ? (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium">1. Get the key onto your machine</span>
            <Button
              size="sm"
              variant="outline"
              onClick={() => {
                api
                  .labGatewayKey(labId)
                  .then((blob) => downloadBlob(blob, "labforge_gateway_key"))
                  .catch((e: ApiError) => toast.error("Could not get the key", { description: e.detail }));
              }}
            >
              <Download className="mr-1 h-4 w-4" aria-hidden /> Download key
            </Button>
            <span className="text-xs text-muted-foreground">Save it as ~/labforge_gateway_key on your Kali.</span>
          </div>
        ) : (
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <KeyRound className="h-3.5 w-3.5" aria-hidden /> You gave your own public key, so use your own private key in the commands below.
          </p>
        )}
        {g.commands.key && <CopyLine label="Lock the key file" text={g.commands.key} />}
        <CopyLine label="2. Test the connection" text={g.commands.test} />
        <CopyLine label="3. Open the tunnel to the lab (needs sshuttle: sudo apt install sshuttle)" text={g.commands.sshuttle} />
        <details className="text-xs">
          <summary className="cursor-pointer font-medium">No sshuttle? Use a SOCKS proxy instead</summary>
          <div className="mt-2 grid gap-2">
            <CopyLine label="Start the proxy" text={g.commands.socks} />
            <p className="text-muted-foreground">Then run tools through it, for example: proxychains4 nmap -sT -Pn {g.hosts[0]?.split(/\s+/)[0] ?? "10.x.x.x"}</p>
          </div>
        </details>
        {g.hosts.length > 0 && (
          <details className="text-xs">
            <summary className="cursor-pointer font-medium">Machines in the lab ({g.hosts.length})</summary>
            <pre className="mt-2 overflow-x-auto rounded-lg bg-muted/50 p-2 font-mono">{g.hosts.join("\n")}</pre>
          </details>
        )}
        <ul className="list-disc pl-5 text-xs text-muted-foreground">
          {g.limits.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      </div>
    </section>
  );
}
