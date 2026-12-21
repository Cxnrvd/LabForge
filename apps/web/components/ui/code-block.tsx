"use client";

import * as React from "react";
import { Check, Copy } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils/cn";

/** Token classes for hand-highlighted code. Wrap spans with these names. */
export const CODE_TOKEN = {
  comment: "text-ink-mute",
  string: "text-ok",
  key: "text-info",
  number: "text-brand",
  hit: "text-err",
} as const;

/** Code with a language label and a copy button. `text` is what gets copied. */
export function CodeBlock({
  text,
  lang,
  children,
  className,
}: {
  text: string;
  lang?: string;
  /** Optional highlighted version of `text`. */
  children?: React.ReactNode;
  className?: string;
}): React.ReactElement {
  const [copied, setCopied] = React.useState(false);
  const copy = async (): Promise<void> => {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* clipboard unavailable */
    }
  };
  return (
    <div
      className={cn(
        "relative overflow-auto whitespace-pre rounded-md border border-line bg-bg-2 p-3 pr-11 font-mono text-xs leading-[1.55] text-ink-dim",
        lang && "pt-7",
        className,
      )}
    >
      {lang && <span className="absolute left-3 top-2 text-[10px] uppercase tracking-[.04em] text-ink-mute">{lang}</span>}
      <Button type="button" variant="ghost" size="iconSm" className="absolute right-1.5 top-1.5" aria-label={copied ? "Copied" : "Copy"} onClick={copy}>
        {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
      </Button>
      {children ?? text}
    </div>
  );
}
