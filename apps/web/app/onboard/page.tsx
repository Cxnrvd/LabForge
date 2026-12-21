"use client";

/**
 * /onboard (Setup guide): five steps from nothing to a running lab. A step marks itself done from
 * real state, never from clicks alone:
 *   1 prerequisites   the Docker and Compose rows of the system check
 *   2 start LabForge  the API answering (this page is only reachable once the web app is up)
 *   3 images          every image the chosen template needs is ready
 *   4 defaults        settings were saved once, or the user confirmed the built-in ones
 *   5 first lab       a lab exists on the server
 */

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Check, Copy } from "lucide-react";
import { toast } from "sonner";

import { PageToolbars } from "@/components/dashboard/AppShell";
import { IsoIcon } from "@/components/icons/IsoIcon";
import { Button } from "@/components/ui/button";
import { Callout } from "@/components/ui/callout";
import { Progress } from "@/components/ui/progress";
import { Segmented } from "@/components/ui/segmented";
import { StatusBadge } from "@/components/ui/status-badge";
import { DataTable, Td } from "@/components/ui/table";
import { useSettings, useSummary, useTemplates } from "@/lib/api/hooks";
import { formatGb, useFit } from "@/lib/api/system";
import {
  formatSize,
  useImageActions,
  useImages,
  type ImageEntry,
} from "@/lib/api/images";
import { BUILTIN_FALLBACK } from "@/lib/settings/defaults";
import { buildRows, runChecks, type Row } from "@/lib/system-check";
import { cn } from "@/lib/utils/cn";

type Os = "macos" | "linux" | "windows";

interface CommandSpec {
  cmd: string;
  note?: string;
}

const OS_COMMANDS: Record<Os, CommandSpec[]> = {
  macos: [
    { cmd: "brew install --cask docker" },
    { cmd: "brew install node pnpm uv python@3.12" },
    { cmd: "brew install --cask vagrant", note: "optional, for VM labs only" },
  ],
  linux: [
    { cmd: "curl -fsSL https://get.docker.com | sh" },
    { cmd: "sudo usermod -aG docker $USER", note: "log out and in afterwards" },
    { cmd: "curl -LsSf https://astral.sh/uv/install.sh | sh" },
    { cmd: "npm install -g pnpm", note: "needs Node 20 or newer" },
  ],
  windows: [
    { cmd: "winget install Docker.DockerDesktop" },
    {
      cmd: "winget install OpenJS.NodeJS.LTS pnpm.pnpm astral-sh.uv",
    },
    {
      cmd: "winget install Hashicorp.Vagrant",
      note: "optional, for VM labs only",
    },
  ],
};

const START_COMMANDS: CommandSpec[] = [
  { cmd: "pnpm install" },
  { cmd: "pnpm run setup", note: "installs the API dependencies with uv" },
  { cmd: "pnpm dev", note: "web app on port 3000" },
];

/** The first lab the guide suggests, and the template whose images step 3 downloads. */
const STARTER_TEMPLATE = "cve-lab-log4shell";

const DEFAULTS_ACK = "labforge.guide.defaults-ok";

function detectOs(): Os {
  if (typeof navigator === "undefined") return "macos";
  const p = `${navigator.userAgent} ${navigator.platform}`.toLowerCase();
  if (p.includes("win")) return "windows";
  if (p.includes("linux") || p.includes("x11")) return "linux";
  return "macos";
}

function CommandLine({ spec }: { spec: CommandSpec }): React.ReactElement {
  const copy = async (): Promise<void> => {
    try {
      await navigator.clipboard.writeText(spec.cmd);
      toast.success("Copied");
    } catch {
      toast.error("Copy failed");
    }
  };
  return (
    <div className="flex items-center gap-2 rounded-md border border-border bg-muted/50 py-1 pl-3 pr-1">
      <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap py-1 font-mono text-xs">
        {spec.cmd}
        {spec.note && (
          <span className="ml-2 text-muted-foreground"># {spec.note}</span>
        )}
      </code>
      <Button
        variant="ghost"
        size="icon"
        aria-label={`Copy ${spec.cmd}`}
        onClick={() => void copy()}
      >
        <Copy className="h-4 w-4" aria-hidden="true" />
      </Button>
    </div>
  );
}

interface StepInfo {
  id: string;
  title: string;
  hint: string;
  done: boolean;
}

export default function SetupGuidePage(): React.JSX.Element {
  const checkQ = useQuery({
    queryKey: ["system-check"],
    queryFn: () => runChecks(false),
    retry: 0,
    staleTime: 15_000,
  });
  const imagesQ = useImages();
  const { pull, prepare } = useImageActions();
  const templatesQ = useTemplates();
  const settingsQ = useSettings();
  const summaryQ = useSummary();

  const [os, setOs] = React.useState<Os>("macos");
  const [step, setStep] = React.useState(0);
  const [picked, setPicked] = React.useState(false);
  const [acked, setAcked] = React.useState(false);
  const [chosen, setChosen] = React.useState<string | null>(null);
  const fitQ = useFit();

  React.useEffect(() => {
    setOs(detectOs());
    setAcked(window.localStorage.getItem(DEFAULTS_ACK) === "1");
  }, []);

  const rows: Row[] = React.useMemo(
    () => (checkQ.data ? buildRows(checkQ.data) : []),
    [checkQ.data],
  );
  const row = (id: string): Row | undefined => rows.find((r) => r.id === id);
  const docker = row("docker");
  const compose = row("compose");
  const api = row("api");

  const templates = templatesQ.data ?? [];
  const starter =
    templates.find((t) => t.id === chosen) ??
    templates.find((t) => t.id === STARTER_TEMPLATE) ??
    templates[0] ??
    null;

  const images: ImageEntry[] = React.useMemo(
    () =>
      starter
        ? (imagesQ.data?.images ?? []).filter((i) =>
            i.used_by.includes(starter.id),
          )
        : [],
    [imagesQ.data, starter],
  );
  const imagesReady =
    images.length > 0 && images.every((i) => i.status === "ready");
  const readyCount = images.filter((i) => i.status === "ready").length;
  const engineDown = imagesQ.data?.unavailable === true;

  const settings = settingsQ.data;
  const defaultsDone = Boolean(settings && (!settings.untouched || acked));
  const labsTotal = summaryQ.data?.labs_total ?? 0;

  const steps: StepInfo[] = [
    {
      id: "prereq",
      title: "Install prerequisites",
      hint: "Docker and Compose",
      done: docker?.state === "ok" && compose?.state === "ok",
    },
    {
      id: "start",
      title: "Start LabForge",
      hint: "Three commands",
      done: api?.state === "ok",
    },
    {
      id: "images",
      title: "Download images",
      hint: images.length
        ? `${readyCount} of ${images.length} ready`
        : "For your first lab",
      done: imagesReady,
    },
    {
      id: "defaults",
      title: "Set your defaults",
      hint: "Network and passwords",
      done: defaultsDone,
    },
    {
      id: "lab",
      title: "Build your first lab",
      hint: "Template or blank",
      done: labsTotal > 0,
    },
  ];
  const doneCount = steps.filter((s) => s.done).length;

  // Open on the first step that still needs work, until the user picks one themselves.
  const loaded =
    !checkQ.isLoading && !imagesQ.isLoading && !settingsQ.isLoading;
  React.useEffect(() => {
    if (!loaded || picked) return;
    const first = steps.findIndex((s) => !s.done);
    setStep(first === -1 ? steps.length - 1 : first);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded, picked, doneCount]);

  const go = (i: number): void => {
    setPicked(true);
    setStep(Math.max(0, Math.min(steps.length - 1, i)));
  };

  const fail = (e: Error): void => {
    toast.error("Could not start the download", { description: e.message });
  };

  const keepDefaults = (): void => {
    window.localStorage.setItem(DEFAULTS_ACK, "1");
    setAcked(true);
    toast.success("Keeping the built-in defaults");
  };

  const net = settings?.network_defaults;
  const fallback = settings?.credential_defaults.fallback ?? BUILTIN_FALLBACK;

  return (
    <>
      <PageToolbars noTabs noActions />
      <div className="min-h-0 flex-1 overflow-auto p-6">
        <div className="mx-auto max-w-5xl">
          <div className="mb-5">
            <h1 className="text-lg font-semibold">Setup guide</h1>
            <p className="text-xs text-muted-foreground">
              Five steps from nothing to a running lab. Each step marks itself
              done when the system check agrees.
            </p>
          </div>

          <div className="grid grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-[260px_minmax(0,1fr)]">
            <nav
              aria-label="Setup steps"
              className="self-start rounded-xl border border-border bg-card p-2"
            >
              <div className="flex items-center justify-between px-3 pb-2 pt-1.5 text-sm">
                <b>Setup</b>
                <span className="font-mono text-xs text-muted-foreground">
                  {doneCount} of {steps.length}
                </span>
              </div>
              <Progress
                aria-label="Setup progress"
                value={(doneCount / steps.length) * 100}
                tone="ok"
                className="mx-3 mb-2 w-auto"
              />
              <ol className="flex flex-col">
                {steps.map((s, i) => (
                  <li key={s.id}>
                    <button
                      type="button"
                      onClick={() => go(i)}
                      aria-current={i === step ? "step" : undefined}
                      className={cn(
                        "flex w-full items-start gap-3 rounded-lg p-3 text-left hover:bg-accent",
                        i === step && "bg-foreground/[0.08]",
                      )}
                    >
                      <span
                        className={cn(
                          "grid h-6 w-6 flex-none place-items-center rounded-full border font-mono text-[11px] font-semibold",
                          s.done
                            ? "border-[var(--ok)] bg-[var(--ok)] text-white"
                            : i === step
                              ? "border-foreground"
                              : "border-border",
                        )}
                      >
                        {s.done ? (
                          <Check className="h-3.5 w-3.5" aria-hidden="true" />
                        ) : (
                          i + 1
                        )}
                      </span>
                      <span className="min-w-0">
                        <span className="block text-sm font-medium">
                          {s.title}
                          {s.done && <span className="sr-only"> (done)</span>}
                        </span>
                        <span className="block text-xs text-muted-foreground">
                          {s.hint}
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ol>
            </nav>

            <section
              aria-label={steps[step]?.title}
              className="rounded-xl border border-border bg-card p-5"
            >
              {step === 0 && (
                <div className="space-y-3">
                  <div>
                    <h2 className="text-base font-semibold">
                      Install prerequisites
                    </h2>
                    <p className="text-sm text-muted-foreground">
                      LabForge needs Docker with Compose, plus Node, pnpm and uv
                      to run from source. Vagrant is optional and only used for
                      VM based labs.
                    </p>
                  </div>
                  <Segmented<Os>
                    aria-label="Operating system"
                    value={os}
                    onChange={setOs}
                    options={[
                      { value: "macos", label: "macOS" },
                      { value: "linux", label: "Linux" },
                      { value: "windows", label: "Windows" },
                    ]}
                  />
                  <div className="space-y-2">
                    {OS_COMMANDS[os].map((c) => (
                      <CommandLine key={c.cmd} spec={c} />
                    ))}
                  </div>
                  {os === "windows" && (
                    <p className="text-xs text-muted-foreground">
                      Docker Desktop (WSL2) is the main path. VM labs also need Vagrant plus
                      VirtualBox or VMware Workstation; if VirtualBox fails with
                      VERR_NEM_VM_CREATE_FAILED, Hyper-V is sharing the CPU.
                    </p>
                  )}
                  {checkQ.isLoading ? (
                    <Callout>Checking this machine...</Callout>
                  ) : docker?.state === "ok" && compose?.state === "ok" ? (
                    <Callout tone="ok">
                      Detected: {docker.detail}. {compose.detail}.{" "}
                      <Link href="/doctor" className="underline">
                        Open system check
                      </Link>
                    </Callout>
                  ) : (
                    <Callout
                      tone="warn"
                      title={docker?.title ?? "Docker was not detected"}
                    >
                      {docker?.state !== "ok"
                        ? docker?.detail
                        : compose?.detail}{" "}
                      <Link href="/doctor" className="underline">
                        Open system check
                      </Link>
                    </Callout>
                  )}
                </div>
              )}

              {step === 1 && (
                <div className="space-y-3">
                  <div>
                    <h2 className="text-base font-semibold">Start LabForge</h2>
                    <p className="text-sm text-muted-foreground">
                      From the repository folder. The web app opens on port 3000
                      and talks to the API on its own.
                    </p>
                  </div>
                  <div className="space-y-2">
                    {START_COMMANDS.map((c) => (
                      <CommandLine key={c.cmd} spec={c} />
                    ))}
                  </div>
                  {api?.state === "ok" ? (
                    <Callout tone="ok">
                      The API is running. {api.detail}.
                    </Callout>
                  ) : (
                    <Callout tone="warn" title="The API did not answer">
                      Run the last command and keep that terminal open.
                    </Callout>
                  )}
                </div>
              )}

              {step === 2 && (
                <div className="space-y-3">
                  <div>
                    <h2 className="text-base font-semibold">Download images</h2>
                    <p className="text-sm text-muted-foreground">
                      Pick a template and LabForge downloads only the images it
                      needs. Large Windows images can wait.
                    </p>
                  </div>
                  {fitQ.data && (
                    <>
                      <section aria-labelledby="ob-computer" className="space-y-2">
                        <h3 id="ob-computer" className="text-sm font-semibold">
                          Your computer
                        </h3>
                        <dl className="grid gap-2 sm:grid-cols-3">
                          {[
                            [
                              "CPU",
                              fitQ.data.cpu.model
                                ? `${fitQ.data.cpu.model}${fitQ.data.cpu.cores ? `, ${fitQ.data.cpu.cores} cores` : ""}`
                                : fitQ.data.cpu.cores
                                  ? `${fitQ.data.cpu.cores} cores`
                                  : "Not reported",
                            ],
                            ["RAM", fitQ.data.ram_total_mb ? formatGb(fitQ.data.ram_total_mb) : "Not reported"],
                            [
                              "Free disk",
                              fitQ.data.disk_free_gb != null ? `${Math.round(fitQ.data.disk_free_gb)} GB` : "Not reported",
                            ],
                          ].map(([k, v]) => (
                            <div key={k} className="rounded-md border border-border px-3 py-2">
                              <dt className="text-xs text-muted-foreground">{k}</dt>
                              <dd className="text-sm font-medium">{v}</dd>
                            </div>
                          ))}
                        </dl>
                        {fitQ.data.max_machines != null && (
                          <p className="text-xs text-muted-foreground">
                            Good for labs up to {fitQ.data.max_machines}{" "}
                            {fitQ.data.max_machines === 1 ? "machine" : "machines"}.
                          </p>
                        )}
                      </section>
                      <section aria-labelledby="ob-fit" className="space-y-2">
                        <h3 id="ob-fit" className="text-sm font-semibold">
                          Templates that fit
                        </h3>
                        <ul className="divide-y divide-border rounded-lg border border-border">
                          {fitQ.data.templates.map((t) => (
                            <li key={t.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2">
                              <div className="min-w-0 flex-1">
                                <div className="truncate text-sm font-medium">{t.name}</div>
                                <div className="text-xs text-muted-foreground">
                                  {t.machines} {t.machines === 1 ? "machine" : "machines"} · {formatGb(t.ram_mb)}
                                </div>
                              </div>
                              <StatusBadge
                                state={t.fits ? "ok" : "warn"}
                                label={t.fits ? "Fits" : t.reason === "disk" ? "Needs more disk" : "Needs more memory"}
                                size="sm"
                              />
                              <Button
                                size="sm"
                                variant={starter?.id === t.id ? "default" : "outline"}
                                aria-pressed={starter?.id === t.id}
                                onClick={() => setChosen(t.id)}
                              >
                                {starter?.id === t.id ? "Selected" : "Use template"}
                              </Button>
                            </li>
                          ))}
                        </ul>
                      </section>
                    </>
                  )}
                  {engineDown ? (
                    <Callout tone="warn" title="Docker is not answering">
                      Start Docker, then come back. Image status is unknown
                      until it runs.
                    </Callout>
                  ) : images.length === 0 ? (
                    <p className="text-sm text-muted-foreground">
                      {imagesQ.isLoading
                        ? "Loading images..."
                        : "This template needs no downloads."}
                    </p>
                  ) : (
                    <div className="overflow-x-auto rounded-lg border border-border">
                      <DataTable>
                        <tbody>
                          {images.map((i) => (
                            <tr key={i.id}>
                              <Td className="font-medium">{i.name}</Td>
                              <Td className="tabular-nums text-muted-foreground">
                                {formatSize(i.size_mb)}
                              </Td>
                              <Td className="text-right">
                                {i.status === "ready" ? (
                                  <StatusBadge
                                    state="ok"
                                    label="Ready"
                                    size="sm"
                                  />
                                ) : i.status === "pulling" ? (
                                  <StatusBadge
                                    state="building"
                                    label={
                                      i.progress != null
                                        ? `${Math.round(i.progress)}%`
                                        : "Downloading"
                                    }
                                    size="sm"
                                  />
                                ) : (
                                  <Button
                                    size="sm"
                                    variant="outline"
                                    onClick={() =>
                                      pull.mutate(i.id, { onError: fail })
                                    }
                                  >
                                    Download
                                  </Button>
                                )}
                              </Td>
                            </tr>
                          ))}
                        </tbody>
                      </DataTable>
                    </div>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {starter && !imagesReady && !engineDown && (
                      <Button
                        onClick={() =>
                          prepare.mutate(starter.id, {
                            onSuccess: () => toast.success("Downloads queued"),
                            onError: fail,
                          })
                        }
                        disabled={prepare.isPending}
                      >
                        Download all for this lab
                      </Button>
                    )}
                    <Button asChild variant="outline">
                      <Link href="/images">All images</Link>
                    </Button>
                  </div>
                </div>
              )}

              {step === 3 && (
                <div className="space-y-3">
                  <div>
                    <h2 className="text-base font-semibold">
                      Set your defaults
                    </h2>
                    <p className="text-sm text-muted-foreground">
                      Pick a network range and the passwords new nodes should
                      get. Leave them alone to keep the built-in ones.
                    </p>
                  </div>
                  <dl className="grid gap-3 sm:grid-cols-2">
                    <div>
                      <dt className="text-xs font-medium text-muted-foreground">
                        Base CIDR
                      </dt>
                      <dd className="mt-1 rounded-md border border-border bg-muted/50 px-3 py-2 font-mono text-sm">
                        {net?.cidr ?? "..."}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-xs font-medium text-muted-foreground">
                        Fallback login
                      </dt>
                      <dd className="mt-1 rounded-md border border-border bg-muted/50 px-3 py-2 font-mono text-sm">
                        {fallback.username} / {fallback.password}
                      </dd>
                    </div>
                  </dl>
                  {defaultsDone && (
                    <Callout tone="ok">
                      {settings && !settings.untouched
                        ? "Your defaults are saved on the server."
                        : "You are keeping the built-in defaults."}
                    </Callout>
                  )}
                  <div className="flex flex-wrap gap-2">
                    <Button asChild>
                      <Link href="/settings#network">Open settings</Link>
                    </Button>
                    {!defaultsDone && (
                      <Button variant="outline" onClick={keepDefaults}>
                        Keep the built-in defaults
                      </Button>
                    )}
                  </div>
                </div>
              )}

              {step === 4 && (
                <div className="space-y-3">
                  <div>
                    <h2 className="text-base font-semibold">
                      Build your first lab
                    </h2>
                    <p className="text-sm text-muted-foreground">
                      Start from a template that matches what you want to
                      practise.
                    </p>
                  </div>
                  {labsTotal > 0 && (
                    <Callout tone="ok">
                      You have {labsTotal} {labsTotal === 1 ? "lab" : "labs"} on
                      the server.{" "}
                      <Link href="/labs" className="underline">
                        Open Labs
                      </Link>
                    </Callout>
                  )}
                  <div className="grid gap-3 sm:grid-cols-2">
                    {starter && (
                      <Link
                        href={`/build?template=${starter.id}`}
                        className="rounded-xl border border-border p-4 hover:bg-accent"
                      >
                        <div className="flex gap-1">
                          <IsoIcon name="attacker" size={44} />
                          <IsoIcon name="target" size={44} />
                        </div>
                        <h3 className="mt-3 text-sm font-semibold">
                          {starter.name}
                        </h3>
                        <p className="text-xs text-muted-foreground">
                          {starter.node_count} nodes.
                        </p>
                      </Link>
                    )}
                    <Link
                      href="/build"
                      className="rounded-xl border border-border p-4 hover:bg-accent"
                    >
                      <div className="flex gap-1">
                        <IsoIcon name="server" size={44} />
                        <IsoIcon name="firewall" size={44} />
                        <IsoIcon name="workstation" size={44} />
                      </div>
                      <h3 className="mt-3 text-sm font-semibold">
                        Blank canvas
                      </h3>
                      <p className="text-xs text-muted-foreground">
                        Draw your own network.
                      </p>
                    </Link>
                  </div>
                </div>
              )}

              <div className="mt-6 flex items-center justify-between">
                <Button
                  variant="ghost"
                  onClick={() => go(step - 1)}
                  disabled={step === 0}
                >
                  Back
                </Button>
                {step < steps.length - 1 ? (
                  <Button onClick={() => go(step + 1)}>Next</Button>
                ) : (
                  <Button asChild>
                    <Link href="/">Finish</Link>
                  </Button>
                )}
              </div>
            </section>
          </div>
        </div>
      </div>
    </>
  );
}
