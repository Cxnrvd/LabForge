"use client";

import * as React from "react";
import { Maximize2 } from "lucide-react";
import type { Terminal as XTerm } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";

import { Button } from "@/components/ui/button";
import { wsAuthProtocols } from "@/lib/api/ws-origin";

type Phase = "connecting" | "open" | "ended" | "error";

/** One machine's shell in the browser. The terminal is black in both themes, as the design shows it. */
export function ConsolePane({ labId, hostname, onClose, active, height = 260 }: { labId: number; hostname: string; onClose?: () => void; active: boolean; height?: number | string }): React.ReactElement {
  const host = React.useRef<HTMLDivElement>(null);
  const [phase, setPhase] = React.useState<Phase>("connecting");
  const [message, setMessage] = React.useState<string | null>(null);
  const [attempt, setAttempt] = React.useState(0);
  const fitRef = React.useRef<(() => void) | null>(null);

  React.useEffect(() => {
    let disposed = false;
    let socket: WebSocket | null = null;
    let term: XTerm | null = null;
    let observer: ResizeObserver | null = null;
    setPhase("connecting");
    setMessage(null);

    void (async () => {
      const [{ Terminal }, { FitAddon }] = await Promise.all([import("@xterm/xterm"), import("@xterm/addon-fit")]);
      if (disposed || !host.current) return;
      term = new Terminal({
        fontFamily: "var(--font-mono, ui-monospace, monospace)",
        fontSize: 12,
        cursorBlink: true,
        allowProposedApi: false,
        theme: { background: "#0a0a0a", foreground: "#e6e6e6", cursor: "#e6e6e6" },
      });
      const fit = new FitAddon();
      term.loadAddon(fit);
      term.open(host.current);
      const refit = (): void => {
        try {
          fit.fit();
          if (socket?.readyState === WebSocket.OPEN && term) socket.send(JSON.stringify({ type: "resize", rows: term.rows, cols: term.cols }));
        } catch {
          /* the pane is not visible yet */
        }
      };
      fitRef.current = refit;
      observer = new ResizeObserver(refit);
      observer.observe(host.current);

      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const url = `${proto}//${window.location.host}/api/v1/labs/${labId}/nodes/${encodeURIComponent(hostname)}/console`;
      const subprotos = wsAuthProtocols();
      socket = subprotos ? new WebSocket(url, subprotos) : new WebSocket(url);
      socket.binaryType = "arraybuffer";
      socket.onopen = () => {
        setPhase("open");
        refit();
        term?.focus();
      };
      socket.onmessage = (ev: MessageEvent) => {
        if (typeof ev.data === "string") {
          try {
            const m = JSON.parse(ev.data) as { type: string; message?: string };
            if (m.type === "error") {
              setPhase("error");
              setMessage(m.message ?? "Could not open the console");
            } else if (m.type === "exit") setPhase("ended");
          } catch {
            /* ignore */
          }
          return;
        }
        term?.write(new Uint8Array(ev.data as ArrayBuffer));
      };
      socket.onerror = () => {
        setPhase("error");
        setMessage("The console connection failed.");
      };
      socket.onclose = () => setPhase((p) => (p === "open" || p === "connecting" ? "ended" : p));
      term.onData((d) => socket?.readyState === WebSocket.OPEN && socket.send(new TextEncoder().encode(d)));
    })();

    return () => {
      disposed = true;
      observer?.disconnect();
      socket?.close();
      term?.dispose();
      fitRef.current = null;
    };
  }, [labId, hostname, attempt]);

  React.useEffect(() => {
    if (active) window.setTimeout(() => fitRef.current?.(), 30);
  }, [active]);

  return (
    <div className={active ? "block" : "hidden"} role="region" aria-label={`Console on ${hostname}`}>
      <div className="relative rounded-md bg-[#0a0a0a] p-2" style={{ height }}>
        <div ref={host} className="size-full" />
        {phase !== "open" && (
          <div role="status" className="absolute inset-0 grid place-items-center rounded-md bg-[#0a0a0a]/90 p-4 text-center text-xs text-[#e6e6e6]">
            <div className="space-y-2">
              <p>{phase === "connecting" ? `Connecting to ${hostname}…` : phase === "ended" ? "The session ended." : (message ?? "Could not open the console.")}</p>
              {phase !== "connecting" && (
                <Button size="sm" variant="secondary" onClick={() => setAttempt((a) => a + 1)}>
                  Reconnect
                </Button>
              )}
              {onClose && phase === "error" && (
                <Button size="sm" variant="ghost" className="text-[#e6e6e6]" onClick={onClose}>
                  Close
                </Button>
              )}
            </div>
          </div>
        )}
        {onClose && (
          <a href={`/monitor/${labId}/console/${encodeURIComponent(hostname)}`} className="absolute right-8 top-1 text-xs text-[#9a9a9a] underline hover:text-[#e6e6e6]">Full page</a>
        )}
        <Button
          size="icon"
          variant="ghost"
          aria-label="Fit the terminal"
          className="absolute right-1 top-1 text-[#9a9a9a] hover:text-[#e6e6e6]"
          onClick={() => fitRef.current?.()}
        >
          <Maximize2 aria-hidden="true" />
        </Button>
      </div>
    </div>
  );
}
