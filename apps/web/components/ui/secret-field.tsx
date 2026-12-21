"use client";

import * as React from "react";
import { Check, Copy, Eye, EyeOff } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/input";
import { cn } from "@/lib/utils/cn";

interface SecretFieldProps {
  label: string;
  /** The secret. It stays masked until the user reveals it. */
  value: string;
  /** Called when the secret is revealed or copied, so the caller can write the audit log. */
  onReveal?: () => void;
  onCopy?: () => void;
  className?: string;
}

/** Masked value with reveal and copy. Revealing a secret writes to the audit log. */
export function SecretField({ label, value, onReveal, onCopy, className }: SecretFieldProps): React.ReactElement {
  const [shown, setShown] = React.useState(false);
  const [copied, setCopied] = React.useState(false);
  const id = React.useId();
  const toggle = (): void => {
    if (!shown) onReveal?.();
    setShown((s) => !s);
  };
  const copy = async (): Promise<void> => {
    onReveal?.();
    onCopy?.();
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      /* the clipboard is not available; the reveal button still works */
    }
  };
  return (
    <Field label={label} htmlFor={id} className={className}>
      <div className="flex h-8 items-center gap-0.5 rounded-md border border-line bg-bg-2 pl-2.5 pr-0.5">
        <span
          id={id}
          className={cn("min-w-0 flex-1 truncate font-mono text-[13px]", !shown && "tracking-[.08em]")}
          aria-live="polite"
        >
          {shown ? value : "•".repeat(Math.min(Math.max(value.length, 8), 14))}
        </span>
        <Button type="button" variant="ghost" size="iconSm" aria-label={shown ? "Hide secret" : "Reveal secret"} onClick={toggle}>
          {shown ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
        </Button>
        <Button type="button" variant="ghost" size="iconSm" aria-label={copied ? "Copied" : "Copy secret"} onClick={copy}>
          {copied ? <Check aria-hidden="true" /> : <Copy aria-hidden="true" />}
        </Button>
      </div>
    </Field>
  );
}
