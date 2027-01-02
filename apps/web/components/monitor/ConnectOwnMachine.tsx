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
import { api, type ApiError, type VmJoinInfo } from "@/lib/api/client";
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

function JoinVmLab({ info, labId }: { info: VmJoinInfo; labId: number }): React.ReactElement {
  const network = info.network ?? "the network the lab machines use";
  return (
    <section aria-label="Connect your own machine" className="mb-4 rounded-xl border border-border p-4">
      <details open={info.replaced !== null}>
        <summary className="cursor-pointer text-sm font-semibold">
          Connect your own machine{" "}
          <span className="font-normal text-muted-foreground">
            ({info.network ? `${info.network}, ` : ""}
            {info.subnet})
          </span>
        </summary>
        <div className="mt-3 grid gap-3">
          {info.wifi && (
            <div className="grid gap-3 rounded-lg bg-muted/40 p-3">
              <p className="text-xs">
                <strong>First, the Wi-Fi.</strong> This lab is attacked over the air, so your machine needs a USB Wi-Fi adapter that can do monitor
                mode and packet injection on 2.4 GHz. Plug it in, then hand it to your VM: in VMware, VM, Removable Devices, your adapter, Connect.
                Leave the adapters of ap-target and ap-second where they are.
              </p>
              {info.commands.wifi_tools && <CopyLine label="Install the tools this lab uses" text={info.commands.wifi_tools} />}
              {info.commands.wifi_test && <CopyLine label="See if your adapter is there (it shows an interface such as wlan0)" text={info.commands.wifi_test} />}
              <p className="text-xs">The steps below add the cable side: the portal, RADIUS and Wazuh.</p>
            </div>
          )}
          <p className="text-xs">
            1. In VMware or VirtualBox, add a second network adapter to your own VM and connect it to <strong>{network}</strong>.
            {info.network === null && " Look at the second adapter of any lab machine to see which one that is."}
          </p>
          <CopyLine label="2. On Kali or another Linux, find the new adapter (often eth1)" text={info.commands.find} />
          <CopyLine label={`3. Give it the free address ${info.address} (change eth1 if yours has another name)`} text={info.commands.join} />
          <CopyLine label="4. Test it" text={info.commands.test} />
          <CopyLine label="5. Add the names of the lab machines to your hosts file" text={info.commands.names} />
          {info.has_checks && (
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-xs font-medium">6. Check the lab from your machine (optional)</span>
              <Button
                size="sm"
                variant="outline"
                onClick={() => {
                  api
                    .labOwnMachineChecks(labId)
                    .then((blob) => downloadBlob(blob, "labforge-checks.sh"))
                    .catch((e: ApiError) => toast.error("Could not get the checks", { description: e.detail }));
                }}
              >
                <Download className="mr-1 h-4 w-4" aria-hidden /> Download checks
              </Button>
              <span className="text-xs text-muted-foreground">
                Copy the file to your machine and run: <code className="font-mono">sudo bash labforge-checks.sh</code>
              </span>
            </div>
          )}
          <details className="text-xs">
            <summary className="cursor-pointer font-medium">My machine runs Windows</summary>
            <div className="mt-2 grid gap-2">
              <p className="text-muted-foreground">Run these in PowerShell as administrator. Change Ethernet1 if yours has another name.</p>
              <CopyLine label="Find the new adapter" text={info.commands.windows_find} />
              <CopyLine label="Give it the free address" text={info.commands.windows_join} />
              {info.commands.windows_domain && <CopyLine label="Join the lab's domain (optional)" text={info.commands.windows_domain} />}
            </div>
          </details>
          {info.hosts.length > 0 && (
            <details className="text-xs">
              <summary className="cursor-pointer font-medium">Machines in the lab ({info.hosts.length})</summary>
              <pre className="mt-2 overflow-x-auto rounded-lg bg-muted/50 p-2 font-mono">{info.hosts.join("\n")}</pre>
            </details>
          )}
          <CopyLine label="When you are done with the lab" text={info.commands.leave} />
          <ul className="list-disc pl-5 text-xs text-muted-foreground">
            {info.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </div>
      </details>
    </section>
  );
}

export function ConnectOwnMachine({ labId, labStatus }: { labId: number; labStatus: string | undefined }): React.ReactElement | null {
  const q = useQuery({
    queryKey: ["lab-gateway", labId],
    queryFn: () => api.labGateway(labId),
    retry: 0,
    refetchInterval: (query) => (query.state.data && query.state.data.kind !== "vm" && !query.state.data.reachable ? 4_000 : 20_000),
  });
  if (q.isError || !q.data) return null;
  if (q.data.kind === "vm") return <JoinVmLab info={q.data} labId={labId} />;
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
        Run these on your own machine (your Kali). After step 3 your tools can reach {g.subnet} directly.
        {g.replaced ? ` ${g.replaced} was not started, your machine has its place. The checks still run, from the gateway.` : ""}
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
        {g.from_a_vm && (
          <details className="text-xs">
            <summary className="cursor-pointer font-medium">No answer? Windows Firewall may be blocking port {g.port}</summary>
            <div className="mt-2 grid gap-2">
              <p className="text-muted-foreground">
                On the Windows computer that runs the lab, open PowerShell as administrator. The rule lets in only machines on that computer&apos;s own networks.
              </p>
              <CopyLine
                label="Allow it"
                text={`New-NetFirewallRule -DisplayName 'LabForge gateway' -Direction Inbound -Protocol TCP -LocalPort ${g.port} -RemoteAddress LocalSubnet -Action Allow`}
              />
              <CopyLine label="Take the rule away when you are done" text="Remove-NetFirewallRule -DisplayName 'LabForge gateway'" />
            </div>
          </details>
        )}
        <CopyLine label="3. Open the tunnel to the lab (needs sshuttle: sudo apt install sshuttle)" text={g.commands.sshuttle} />
        <details className="text-xs">
          <summary className="cursor-pointer font-medium">No sshuttle? Use a SOCKS proxy instead</summary>
          <div className="mt-2 grid gap-2">
            <CopyLine label="Start the proxy" text={g.commands.socks} />
            <p className="text-muted-foreground">Then run tools through it, for example: proxychains4 nmap -sT -Pn {g.hosts[0]?.split(/\s+/)[0] ?? "10.x.x.x"}</p>
          </div>
        </details>
        <details className="text-xs">
          <summary className="cursor-pointer font-medium">Let the lab connect back to your machine</summary>
          <div className="mt-2 grid gap-2">
            <p className="text-muted-foreground">
              Start your listener on port {g.callback_port} on your machine, then run this in a second terminal. Lab machines reach your listener at{" "}
              {g.gateway_ip ?? "the gateway"}:{g.callback_port}. For another port, change all three numbers. It has to be above 1023.
            </p>
            <CopyLine label="Open the way back" text={g.commands.receive} />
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
