"use client";

/**
 * First run: the window the desktop installer opens, shown without the app shell.
 * What it lists is read from this computer (GET /api/v1/host/metrics): Docker, VMware and Vagrant,
 * each found or missing with a way to install it. Only the VMware labs need the last two.
 */

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Moon, Sun, Wrench } from "lucide-react";
import { useTheme } from "next-themes";

import { Button } from "@/components/ui/button";
import { api } from "@/lib/api/client";

export default function FirstRunPage(): React.JSX.Element {
  const q = useQuery({ queryKey: ["first-run-metrics"], queryFn: () => api.hostMetrics(), retry: 0 });
  const { resolvedTheme, setTheme } = useTheme();
  const [mounted, setMounted] = React.useState(false);
  React.useEffect(() => setMounted(true), []);
  const dark = mounted && resolvedTheme === "dark";

  const e = q.data?.engine;
  const tools: Array<{ id: string; name: string; found: boolean; version?: string | null; vmOnly?: boolean }> = e
    ? [
        { id: "docker", name: "Docker", found: !!e.docker_version, version: e.docker_version },
        { id: "vmware", name: "VMware", found: !!e.vmware_installed, vmOnly: true },
        { id: "vagrant", name: "Vagrant", found: !!e.vagrant_version, version: e.vagrant_version, vmOnly: true },
      ]
    : [];

  return (
    <main
      id="main"
      tabIndex={-1}
      className="relative grid min-h-screen place-items-center bg-page p-4 text-ink"
    >
      <button
        type="button"
        onClick={() => setTheme(dark ? "light" : "dark")}
        aria-label={dark ? "Switch to light theme" : "Switch to dark theme"}
        className="absolute right-4 top-4 grid size-9 place-items-center rounded-md text-ink-mute hover:bg-muted hover:text-ink"
      >
        {dark ? <Sun className="size-4" aria-hidden="true" /> : <Moon className="size-4" aria-hidden="true" />}
      </button>
      <section
        aria-labelledby="fr-title"
        className="flex min-h-[min(480px,100vh-32px)] w-full max-w-[640px] flex-col rounded-2xl border border-border bg-card p-7 shadow-lg"
      >
        <header className="flex items-center gap-3">
          <span className="grid size-10 shrink-0 place-items-center rounded-[11px] bg-ink text-bg">
            <Wrench aria-hidden="true" className="size-5" />
          </span>
          <div>
            <h1 id="fr-title" className="text-xl font-semibold leading-tight">
              Welcome to LabForge
            </h1>
            <p className="text-xs text-muted-foreground">Here is what we found on your computer.</p>
          </div>
        </header>

        <div className="mt-5 flex-1" aria-live="polite">
          {q.isLoading ? (
            <p className="text-sm text-muted-foreground">Looking at your computer...</p>
          ) : q.isError ? (
            <p role="alert" className="text-sm">
              LabForge could not look at this computer because the API did not answer. Start it, then reload this page.
            </p>
          ) : (
            <ul className="divide-y divide-border border-y border-border">
              {tools.map((t) => (
                <li key={t.id} className="flex items-center gap-2.5 py-2.5 text-sm">
                  {t.found ? (
                    <CircleCheck className="size-4 shrink-0 text-[var(--ok)]" aria-hidden="true" />
                  ) : (
                    <CircleAlert className="size-4 shrink-0 text-[var(--warn)]" aria-hidden="true" />
                  )}
                  <span className="min-w-0 flex-1">
                    {t.found ? (
                      <>
                        {t.name} {t.version}
                        <span className={t.version ? "sr-only" : undefined}> found</span>
                      </>
                    ) : (
                      <>
                        {t.name} is not installed
                        {t.vmOnly && <span className="text-muted-foreground"> (only for the VMware labs)</span>}
                      </>
                    )}
                  </span>
                  {!t.found && (
                    <Button asChild size="sm" variant="outline">
                      <Link href="/onboard" aria-label={`Install ${t.name}`}>
                        Install
                      </Link>
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>

        <footer className="mt-6 flex justify-end">
          <Button asChild>
            <Link href="/">Open LabForge</Link>
          </Button>
        </footer>
      </section>
    </main>
  );
}
