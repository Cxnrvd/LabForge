"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Plug } from "lucide-react";

import { api, type OwnMachineOptions } from "@/lib/api/client";

const KEY_OK = /^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(256|384|521))\s+[A-Za-z0-9+/=]+(\s+\S.*)?$/;

/** Returns a reason the options cannot be used, or null. Kept here so the dialog and this panel agree. */
export function ownMachineProblem(o: OwnMachineOptions, addresses: string[] | null): string | null {
  if (!o.enabled) return null;
  const key = (o.public_key ?? "").trim();
  if (key) {
    if (key.startsWith("-----BEGIN")) return "That is a private key. Paste the public key (the .pub file) instead.";
    if (key.includes("\n")) return "Paste one key only, on one line.";
    if (!KEY_OK.test(key)) return "That does not look like a public key. It starts with ssh-ed25519 or ssh-rsa.";
  }
  if (o.bind !== "loopback" && o.bind !== "all" && addresses && !addresses.includes(o.bind)) {
    return "That address is not on this computer right now. Pick another one.";
  }
  return null;
}

export function OwnMachineSection({
  value,
  onChange,
  provider,
  internalOnly,
  attacker,
  needsWifi,
}: {
  value: OwnMachineOptions;
  onChange: (v: OwnMachineOptions) => void;
  provider: string;
  internalOnly: boolean;
  /** The lab's own attacker, which is left out when your machine takes its place. */
  attacker: { hostname: string; memoryMb: number } | null;
  /** The attacker works over Wi-Fi, so your machine needs an adapter. */
  needsWifi: boolean;
}): React.ReactElement {
  const addressesQ = useQuery({
    queryKey: ["host-addresses"],
    queryFn: () => api.hostAddresses(),
    enabled: value.enabled && provider === "docker",
    staleTime: 10_000,
  });
  const addresses = addressesQ.data?.addresses ?? [];
  const problem = ownMachineProblem(value, addressesQ.data ? addresses.map((a) => a.ip) : null);
  const isDocker = provider === "docker";
  const unavailable =
    isDocker && internalOnly
      ? "This lab has an analysis role, so its network is internal-only and cannot take a connection from outside."
      : null;
  const vmChoice = addresses.find((a) => a.kind === "vmware" || a.kind === "virtualbox");

  return (
    <section aria-label="Your own machine">
      <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Your own machine</h3>
      <div className="rounded-xl border border-border p-3">
        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 h-4 w-4"
            checked={value.enabled && !unavailable}
            disabled={unavailable !== null}
            onChange={(e) => onChange({ ...value, enabled: e.target.checked })}
          />
          <span>
            <span className="flex items-center gap-1.5 font-medium">
              <Plug className="h-4 w-4" aria-hidden /> Use my own machine
            </span>
            <span className="block text-xs text-muted-foreground">
              {attacker
                ? `Use the Kali (or any machine) you already have. ${attacker.hostname} is not built, which saves ${(attacker.memoryMb / 1024).toFixed(1).replace(/\.0$/, "")} GB of memory, and your machine takes its place.`
                : "Bring the Kali (or any machine) you already have into this lab."}{" "}
              {isDocker ? "LabForge adds one small gateway machine. " : ""}The Monitor page shows how to connect once the lab is up.
            </span>
          </span>
        </label>
        {value.enabled && needsWifi && (
          <p className="mt-2 text-xs text-muted-foreground">
            Your machine needs its own USB Wi-Fi adapter with monitor mode. The two access points still need theirs on this computer.
          </p>
        )}
        {unavailable && <p className="mt-2 text-xs text-muted-foreground">{unavailable}</p>}

        {value.enabled && !unavailable && isDocker && (
          <div className="mt-3 grid grid-cols-1 gap-3 border-t border-border pt-3 text-sm">
            <label className="grid grid-cols-1 gap-1">
              <span className="text-xs font-medium">Where is your machine?</span>
              <select
                className="h-8 w-full min-w-0 rounded-md border border-input bg-background px-2 text-sm"
                value={value.bind}
                onChange={(e) => onChange({ ...value, bind: e.target.value })}
                aria-label="Where your machine runs"
              >
                <option value="loopback">On this computer, not in a VM (this computer only)</option>
                {addresses.map((a) => (
                  <option key={a.ip} value={a.ip} disabled={a.kind === "docker"}>
                    In a VM, through {a.label} ({a.ip})
                  </option>
                ))}
                <option value="all">Anywhere on my network (all adapters, least safe)</option>
              </select>
              {value.bind === "loopback" && (
                <span className="text-xs text-amber-600 dark:text-amber-400">
                  A VM cannot reach &quot;this computer only&quot;.{" "}
                  {vmChoice ? (
                    <button type="button" className="underline underline-offset-2" onClick={() => onChange({ ...value, bind: vmChoice.ip })}>
                      Use {vmChoice.ip} for a VMware or VirtualBox VM
                    </button>
                  ) : addressesQ.isLoading ? null : (
                    "No VMware or VirtualBox network was found. Start VMware, then reopen this dialog."
                  )}
                </span>
              )}
            </label>

            <label className="grid grid-cols-1 gap-1">
              <span className="text-xs font-medium">Your public key (optional)</span>
              <textarea
                className="min-h-16 rounded-md border border-input bg-background p-2 font-mono text-xs"
                placeholder="ssh-ed25519 AAAA... (leave empty and LabForge makes a key you can download)"
                value={value.public_key ?? ""}
                onChange={(e) => onChange({ ...value, public_key: e.target.value })}
                aria-label="Your public key"
                spellCheck={false}
              />
            </label>

            {problem && (
              <p role="alert" className="flex items-start gap-1.5 text-xs text-red-600 dark:text-red-400">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden /> {problem}
              </p>
            )}
            {value.bind === "all" && !problem && (
              <p className="flex items-start gap-1.5 text-xs text-amber-600 dark:text-amber-400">
                <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
                Anyone on your network with the key could reach the lab. Pick one adapter if you can.
              </p>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
