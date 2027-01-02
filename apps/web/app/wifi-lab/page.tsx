"use client";

/**
 * /wifi-lab: overview of the WiFi range. The lab itself is the topology with the id `wifi-lab`;
 * this page answers "is it built, is the host ready, what can I run", then hands off to the run
 * sheet (/webinar) and the monitor.
 *
 *   GET  /api/v1/labs                         the built lab, if any
 *   GET  /api/v1/templates/wifi-lab           which USB adapters the nodes need
 *   GET  /api/v1/host/usb-devices             adapters VirtualBox can see (Rescan reruns it)
 *   GET  /api/v1/labs/build/preflight         Vagrant and VMware readiness
 *   POST resume / pause / halt on the lab
 */

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Play, RefreshCw, TriangleAlert, Wifi } from "lucide-react";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { LiveTopologyView } from "@/components/monitor/LiveTopologyView";
import { IsoIcon } from "@/components/icons/IsoIcon";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Chip } from "@/components/ui/chip";
import { StatusBadge } from "@/components/ui/status-badge";
import { api, type ApiError, type HostUsbDevice } from "@/lib/api/client";
import { fetchLabs } from "@/lib/labs";
import { SCENARIO_GROUPS, SEGMENTS } from "@/lib/wifi-run-sheet";
import { cn } from "@/lib/utils/cn";

interface Lab {
  id: number;
  name: string;
  topology_slug: string;
  provider: string;
  status: string;
}

const LAB_SLUG = "wifi-lab";

const NODE_LEGEND: { hostname: string; role: string; note: string }[] = [
  {
    hostname: "kali-wifi",
    role: "Attacker (GUI VM)",
    note: "Kali desktop with a passed-through USB WiFi adapter: monitor mode, injection, cracking.",
  },
  {
    hostname: "ap-target",
    role: "Target AP (hostapd)",
    note: "Real hostapd access point. The scenario buttons on the run sheet rewrite its config and restart the service.",
  },
  {
    hostname: "ap-second",
    role: "Second AP (hostapd)",
    note: "An independent access point on its own adapter, for the two-BSSID scenarios (evil twin, OWE transition).",
  },
  {
    hostname: "radius",
    role: "FreeRADIUS",
    note: "Backs the WPA2 and WPA3 Enterprise and 802.1x scenarios. Only used once a scenario needs it.",
  },
  {
    hostname: "siem",
    role: "Wazuh manager",
    note: "Ingests the AP's hostapd journal and raises alerts with MITRE ATT&CK tags.",
  },
];

/** SSIDs the lab broadcasts, as written by the hostapd roles and the OWE transition scenario. */
const SSIDS: { name: string; where: string; detail: string; tag: string }[] = [
  {
    name: "LabForge-Demo-AP",
    where: "ap-target",
    detail: "WPA2-PSK on channel 6 until you switch scenario",
    tag: "PSK",
  },
  {
    name: "LabForge-Second-AP",
    where: "ap-second",
    detail: "WPA2-PSK on channel 11",
    tag: "PSK",
  },
  {
    name: "LabForge-Open",
    where: "ap-target, second BSS",
    detail: "Appears in the OWE transition scenario only",
    tag: "OWE",
  },
];

/** Wireless tools the run sheet actually uses, found by name in its steps. */
const KNOWN_TOOLS = [
  "airmon-ng",
  "airodump-ng",
  "aireplay-ng",
  "airbase-ng",
  "aircrack-ng",
  "hcxdumptool",
  "hcxpcapngtool",
  "hashcat",
  "reaver",
  "bully",
  "wash",
  "mdk4",
  "wifiphisher",
  "hostapd",
  "dnsmasq",
  "eaphammer",
  "bettercap",
  "iw",
];

function toolsInRunSheet(): string[] {
  const text = SEGMENTS.flatMap((s) => s.steps).join("\n");
  return KNOWN_TOOLS.filter((t) =>
    new RegExp(`(^|[^a-z0-9-])${t}([^a-z0-9-]|$)`, "i").test(text),
  );
}

const LAB_STATE: Record<string, string> = {
  running: "running",
  building: "building",
  paused: "paused",
  stopped: "stopped",
  partial: "partial",
  failed: "failed",
};

interface Adapter {
  hostname: string;
  vendor: string;
  product: string;
}

interface Check {
  id: string;
  title: string;
  detail: string;
  state: "ok" | "warn";
}

export default function WifiLabPage(): React.ReactElement {
  const qc = useQueryClient();

  const labsQ = useQuery<Lab[]>({
    queryKey: ["labs"],
    queryFn: () => fetchLabs<Lab>(),
    refetchInterval: 8000,
  });
  const lab = React.useMemo(
    () => (labsQ.data ?? []).find((l) => l.topology_slug === LAB_SLUG) ?? null,
    [labsQ.data],
  );

  const templateQ = useQuery({
    queryKey: ["template", LAB_SLUG],
    queryFn: () => api.getTemplate(LAB_SLUG),
    staleTime: 5 * 60_000,
    retry: 0,
  });
  const adapters: Adapter[] = React.useMemo(
    () =>
      (templateQ.data?.nodes ?? [])
        .map((n) => ({
          hostname: String(n.config.hostname ?? n.id),
          vendor: String(n.config.usb_vendor_id ?? "").toLowerCase(),
          product: String(n.config.usb_product_id ?? "").toLowerCase(),
        }))
        .filter((a) => a.vendor && a.product),
    [templateQ.data],
  );

  const usbQ = useQuery({
    queryKey: ["host-usb-devices"],
    queryFn: () => api.hostUsbDevices(),
    retry: 0,
    staleTime: 30_000,
  });
  const vagrantQ = useQuery({
    queryKey: ["wifi-lab-preflight"],
    queryFn: () => api.buildPreflight("vmware"),
    retry: 0,
    staleTime: 30_000,
  });
  const [rescanning, setRescanning] = React.useState(false);
  const rescan = async (): Promise<void> => {
    setRescanning(true);
    try {
      await Promise.all([usbQ.refetch(), vagrantQ.refetch()]);
    } finally {
      setRescanning(false);
    }
  };

  const checks: Check[] = React.useMemo(() => {
    const out: Check[] = [];
    const pf = vagrantQ.data;
    if (pf) {
      out.push(
        pf.vagrant_available
          ? {
              id: "vagrant",
              title: "Vagrant",
              state: "ok",
              detail: pf.vagrant_version ?? "Installed",
            }
          : {
              id: "vagrant",
              title: "Vagrant",
              state: "warn",
              detail: "Not installed. This lab is built with Vagrant.",
            },
      );
      out.push(
        pf.provider_problem
          ? {
              id: "vmware",
              title: "VMware provider",
              state: "warn",
              detail: pf.provider_problem.message,
            }
          : {
              id: "vmware",
              title: "VMware provider",
              state: "ok",
              detail: "VMware Workstation and the Vagrant plugin were found.",
            },
      );
    } else if (vagrantQ.isError) {
      out.push({
        id: "vagrant",
        title: "Vagrant and VMware",
        state: "warn",
        detail: "The API did not answer, so this could not be checked.",
      });
    }
    const devices: HostUsbDevice[] = usbQ.data?.devices ?? [];
    for (const a of adapters) {
      const hit = devices.find(
        (d) =>
          d.vendor_id.toLowerCase() === a.vendor &&
          d.product_id.toLowerCase() === a.product,
      );
      out.push(
        hit
          ? {
              id: `usb-${a.hostname}`,
              title: `Adapter for ${a.hostname}`,
              state: "ok",
              detail: `${hit.name ?? hit.manufacturer ?? "USB device"} (${a.vendor}:${a.product}) detected.`,
            }
          : {
              id: `usb-${a.hostname}`,
              title: `Adapter for ${a.hostname}`,
              state: "warn",
              detail:
                `${a.vendor}:${a.product} not detected. Plug it in, then rescan.` +
                (a.hostname === "kali-wifi" ? " Not needed when you launch with your own machine." : ""),
            },
      );
    }
    return out;
  }, [vagrantQ.data, vagrantQ.isError, usbQ.data, adapters]);

  const usbListing = usbQ.data?.devices.length ?? 0;

  const lifecycle = (
    action: "resume" | "pause" | "halt",
  ): {
    mutate: () => void;
    isPending: boolean;
  } => {
    // eslint-disable-next-line react-hooks/rules-of-hooks
    const m = useMutation<unknown, ApiError>({
      mutationFn: () => {
        if (!lab) throw new Error("No lab");
        return action === "resume"
          ? api.resumeLab(lab.id)
          : action === "pause"
            ? api.pauseLab(lab.id)
            : api.haltLab(lab.id);
      },
      onSuccess: () => {
        void qc.invalidateQueries({ queryKey: ["labs"] });
        if (action === "resume")
          toast.success("Starting the WiFi lab", {
            description:
              lab?.status === "paused"
                ? "Resuming from suspend. Saved RAM state is restored, no reboot."
                : "Booting the VMs (vagrant up). Nothing is re-provisioned if they already exist.",
          });
        else if (action === "pause")
          toast.success("Lab paused", {
            description:
              "VM state is saved to disk. Press Resume for a fast restore.",
          });
        else
          toast.success("Lab stopped", {
            description:
              "The VMs are powered off. Data is kept; press Start to boot them again.",
          });
      },
      onError: (err) =>
        toast.error(
          action === "resume"
            ? "Could not start the lab"
            : action === "pause"
              ? "Could not pause the lab"
              : "Could not stop the lab",
          { description: err.detail },
        ),
    });
    return m;
  };
  const resumeMut = lifecycle("resume");
  const pauseMut = lifecycle("pause");
  const haltMut = lifecycle("halt");

  const canResume =
    lab !== null &&
    ["stopped", "paused", "failed", "partial", "unknown"].includes(lab.status);
  const canPause = lab !== null && lab.status === "running";
  const canHalt =
    lab !== null && lab.status !== "stopped" && lab.status !== "building";

  const handlePause = (): void => {
    if (pauseMut.isPending) return;
    if (
      window.confirm(
        "Pause the WiFi lab?\n\nThe VMs are suspended to disk (vagrant suspend), keeping their running state in memory. Resume restores them quickly rather than rebooting.",
      )
    )
      pauseMut.mutate();
  };
  const handleHalt = (): void => {
    if (haltMut.isPending) return;
    if (
      window.confirm(
        "Stop the WiFi lab?\n\nThe VMs are powered off (vagrant halt). Your data and the workspace are kept, and you can start it again later. For a faster round-trip that keeps RAM state, use Pause instead.",
      )
    )
      haltMut.mutate();
  };

  const tools = React.useMemo(() => toolsInRunSheet(), []);

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto max-w-6xl">
          <div className="mb-5 flex flex-wrap items-center gap-4">
            <div className="grid h-14 w-14 place-items-center rounded-xl border border-border bg-card">
              <IsoIcon name="ap" size={44} />
            </div>
            <div className="mr-auto min-w-0">
              <h1 className="text-lg font-semibold">WiFi Lab</h1>
              <p className="text-xs text-muted-foreground">
                A real hostapd access point, a second AP, a Kali attacker,
                RADIUS and a SIEM. No simulated traffic.
              </p>
            </div>
            {lab ? (
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge state={LAB_STATE[lab.status] ?? "unknown"} />
                <Button
                  disabled={!canResume || resumeMut.isPending}
                  onClick={() => resumeMut.mutate()}
                >
                  <Play className="h-4 w-4" aria-hidden="true" />
                  {resumeMut.isPending
                    ? "Starting..."
                    : lab.status === "paused"
                      ? "Resume lab"
                      : "Start WiFi range"}
                </Button>
                <Button
                  variant="outline"
                  disabled={!canPause || pauseMut.isPending}
                  onClick={handlePause}
                  title="Suspend to disk. Keeps RAM state for a fast resume."
                >
                  {pauseMut.isPending ? "Pausing..." : "Pause"}
                </Button>
                <Button
                  variant="outline"
                  disabled={!canHalt || haltMut.isPending}
                  onClick={handleHalt}
                  title="Full power off. Data and workspace are kept."
                >
                  {haltMut.isPending ? "Stopping..." : "Stop"}
                </Button>
              </div>
            ) : (
              !labsQ.isLoading && (
                <Button asChild>
                  <Link href={`/build?template=${LAB_SLUG}`}>
                    Build from template
                  </Link>
                </Button>
              )
            )}
          </div>

          <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
            <div className="space-y-4">
              <section
                aria-label="Range layout"
                className="rounded-xl border border-border bg-card p-4"
              >
                <div className="mb-3 flex items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold">Range layout</h2>
                  {lab && (
                    <span className="text-xs text-muted-foreground">
                      Live view of the actual VM state
                    </span>
                  )}
                </div>
                {labsQ.isLoading ? (
                  <p className="text-sm text-muted-foreground">Loading...</p>
                ) : lab ? (
                  <div className="relative h-[360px] overflow-hidden rounded-lg border border-border">
                    <LiveTopologyView labId={lab.id} />
                  </div>
                ) : (
                  <Callout title="No WiFi lab built yet">
                    This page tracks the lab whose topology is{" "}
                    <code className="font-mono text-xs">{LAB_SLUG}</code>. Build
                    it from the WiFi Lab template and this page will show its
                    layout and let you start it without rebuilding.
                  </Callout>
                )}
                <ul className="mt-4 grid gap-2">
                  {SSIDS.map((s) => (
                    <li
                      key={s.name}
                      className="flex items-center gap-3 rounded-lg border border-border p-3"
                    >
                      <Wifi
                        className="h-4 w-4 shrink-0 text-muted-foreground"
                        aria-hidden="true"
                      />
                      <div className="min-w-0 flex-1">
                        <div className="text-sm font-medium">{s.name}</div>
                        <div className="text-[11px] text-muted-foreground">
                          {s.where}: {s.detail}
                        </div>
                      </div>
                      <Badge variant="neutral">{s.tag}</Badge>
                    </li>
                  ))}
                </ul>
                <ul className="mt-5 grid gap-3 sm:grid-cols-2">
                  {NODE_LEGEND.map((n) => (
                    <li key={n.hostname}>
                      <div className="font-mono text-xs font-semibold">
                        {n.hostname}{" "}
                        <span className="font-normal text-muted-foreground">
                          {n.role}
                        </span>
                      </div>
                      <p className="mt-0.5 text-xs text-muted-foreground">
                        {n.note}
                      </p>
                    </li>
                  ))}
                </ul>
              </section>

              <section
                aria-label="Scenarios"
                className="rounded-xl border border-border bg-card"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3">
                  <h2 className="text-sm font-semibold">Run sheet segments</h2>
                  <div className="flex gap-2">
                    {lab && (
                      <Button asChild size="sm" variant="outline">
                        <Link href={`/monitor/${lab.id}`}>
                          Monitor and logs
                        </Link>
                      </Button>
                    )}
                    <Button asChild size="sm">
                      <Link href="/webinar">Launch walkthrough</Link>
                    </Button>
                  </div>
                </div>
                <ul className="divide-y divide-border">
                  {SEGMENTS.map((s) => (
                    <li
                      key={s.id}
                      className="flex items-center gap-3 px-4 py-2.5"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="text-sm font-medium">{s.title}</div>
                        {s.attack && (
                          <div className="font-mono text-[11px] text-muted-foreground">
                            {s.attack.tactic}, {s.attack.technique}
                          </div>
                        )}
                      </div>
                      <Badge variant={s.status === "live" ? "ok" : "neutral"}>
                        {s.status === "live" ? "Live" : "Narrated"}
                      </Badge>
                      <Button asChild size="sm" variant="outline">
                        <Link href={`/webinar#segment-${s.id}`}>
                          Open guide
                        </Link>
                      </Button>
                    </li>
                  ))}
                </ul>
                <div className="border-t border-border px-4 py-3">
                  <div className="mb-2 text-xs font-medium text-muted-foreground">
                    AP modes you can switch to live on ap-target
                  </div>
                  <div className="space-y-1.5">
                    {SCENARIO_GROUPS.map((g) => (
                      <div
                        key={g.label}
                        className="flex flex-wrap items-center gap-1.5"
                      >
                        <span className="w-40 shrink-0 text-xs text-muted-foreground">
                          {g.label}
                        </span>
                        {g.scenarios.map((s) => (
                          <Chip key={s.id}>{s.label}</Chip>
                        ))}
                      </div>
                    ))}
                  </div>
                </div>
              </section>
            </div>

            <div className="space-y-4">
              <section
                aria-label="Before you start"
                className="rounded-xl border border-border bg-card p-4"
              >
                <h2 className="mb-2 text-sm font-semibold">Before you start</h2>
                <ul className="divide-y divide-border">
                  {checks.length === 0 && (
                    <li className="py-2 text-sm text-muted-foreground">
                      Checking this machine...
                    </li>
                  )}
                  {checks.map((c) => (
                    <li key={c.id} className="flex items-start gap-3 py-2">
                      <span
                        className={cn(
                          "mt-0.5 grid h-5 w-5 flex-none place-items-center rounded-full",
                          c.state === "ok"
                            ? "bg-[var(--ok)] text-white"
                            : "bg-[var(--warn)] text-white",
                        )}
                      >
                        {c.state === "ok" ? (
                          <Check className="h-3 w-3" aria-label="ok" />
                        ) : (
                          <TriangleAlert
                            className="h-3 w-3"
                            aria-label="needs attention"
                          />
                        )}
                      </span>
                      <div className="min-w-0">
                        <div className="text-sm font-medium">{c.title}</div>
                        <div className="text-xs text-muted-foreground">
                          {c.detail}
                        </div>
                      </div>
                    </li>
                  ))}
                </ul>
                {usbQ.data && usbListing === 0 && (
                  <p className="mt-2 text-xs text-muted-foreground">
                    The adapter list comes from VirtualBox (VBoxManage). The lab
                    itself uses VMware, which has no equivalent listing, so a
                    missing adapter here is a hint, not a block.
                  </p>
                )}
                <Button
                  size="sm"
                  variant="outline"
                  className="mt-3"
                  onClick={() => void rescan()}
                  disabled={rescanning}
                >
                  <RefreshCw
                    className={cn("h-4 w-4", rescanning && "animate-spin")}
                    aria-hidden="true"
                  />
                  Rescan adapters
                </Button>
              </section>

              <section
                aria-label="Attacker toolkit"
                className="rounded-xl border border-border bg-card p-4"
              >
                <h2 className="mb-1 text-sm font-semibold">Attacker toolkit</h2>
                <p className="mb-3 text-xs text-muted-foreground">
                  Tools the run sheet uses on kali-wifi, or on your own Kali.
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {tools.map((t) => (
                    <Chip key={t} mono>
                      {t}
                    </Chip>
                  ))}
                </div>
              </section>
            </div>
          </div>
        </div>
      </div>
    </>
  );
}
