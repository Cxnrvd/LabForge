"use client";

import * as React from "react";
import { AlertOctagon, CheckCircle2, Info, AlertTriangle } from "lucide-react";
import { useTheme } from "next-themes";
import { Toaster as Sonner, toast } from "sonner";

/**
 * Toasts sit bottom right and hide after 5 s. Errors stay until closed.
 * Use `notify` so that rule holds everywhere.
 */
export function Toaster(): React.ReactElement {
  const { resolvedTheme } = useTheme();
  return (
    <Sonner
      // Sonner writes data-theme on its own list, which the design tokens key off, so it must match the app.
      theme={resolvedTheme === "light" ? "light" : "dark"}
      position="bottom-right"
      duration={5000}
      closeButton
      icons={{
        success: <CheckCircle2 aria-hidden="true" className="size-4 text-ok" />,
        error: <AlertOctagon aria-hidden="true" className="size-4 text-err" />,
        warning: <AlertTriangle aria-hidden="true" className="size-4 text-warn" />,
        info: <Info aria-hidden="true" className="size-4 text-info" />,
      }}
      toastOptions={{
        unstyled: true,
        // The library's own stylesheet is unlayered and would beat the utility classes below.
        style: { background: "var(--bg-1)", color: "var(--ink)", borderColor: "var(--line-2)" },
        classNames: {
          toast:
            "flex w-[360px] max-w-[calc(100vw-32px)] items-start gap-2.5 rounded-lg border border-line-2 bg-bg-1 p-3 text-ink shadow-pop",
          title: "text-[13px] font-semibold",
          description: "text-xs text-ink-mute",
          actionButton:
            "ml-auto inline-flex h-7 shrink-0 cursor-pointer items-center rounded-md border border-line bg-bg-2 px-2.5 text-xs font-medium text-ink hover:border-line-2",
          closeButton:
            "absolute right-2 top-2 grid size-5 cursor-pointer place-items-center rounded text-ink-mute hover:text-ink",
        },
      }}
    />
  );
}

interface NotifyOptions {
  description?: string;
  action?: { label: string; onClick: () => void };
}

export const notify = {
  success: (title: string, o?: NotifyOptions) => toast.success(title, o),
  info: (title: string, o?: NotifyOptions) => toast.info(title, o),
  warning: (title: string, o?: NotifyOptions) => toast.warning(title, o),
  /** Errors stay until the user closes them. */
  error: (title: string, o?: NotifyOptions) => toast.error(title, { ...o, duration: Infinity }),
};
