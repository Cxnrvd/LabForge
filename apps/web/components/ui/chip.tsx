import * as React from "react";
import { X } from "lucide-react";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils/cn";

/** Colour is reserved for meaning; pair every tone with an icon or text. */
export const chipVariants = cva(
  "inline-flex h-5 items-center gap-1 whitespace-nowrap rounded border px-1.5 align-middle text-[11px] leading-none [&_svg]:size-3 [&_svg]:shrink-0",
  {
    variants: {
      tone: {
        neutral: "border-line bg-bg-2 text-ink-dim",
        mute: "border-transparent bg-mute-t text-ink-mute",
        ok: "border-transparent bg-ok-t text-ok-fg",
        warn: "border-transparent bg-warn-t text-warn-fg",
        err: "border-transparent bg-err-t text-err-fg",
        info: "border-transparent bg-info-t text-info-fg",
        purple: "border-transparent bg-purple-t text-purple-fg",
        teal: "border-transparent bg-teal-t text-teal-fg",
        pink: "border-transparent bg-pink-t text-pink-fg",
        accent: "border-transparent bg-brand-t text-brand-fg",
      },
      mono: { true: "font-mono", false: "" },
    },
    defaultVariants: { tone: "neutral", mono: false },
  },
);

type ChipTone = NonNullable<VariantProps<typeof chipVariants>["tone"]>;

interface ChipProps extends Omit<React.HTMLAttributes<HTMLSpanElement>, "color"> {
  tone?: ChipTone;
  /** Selected state for filter chips. */
  active?: boolean;
  /** Render in the mono face, for ids and addresses. */
  mono?: boolean;
  /** Shows a remove button and calls this when it is pressed. */
  onRemove?: () => void;
  removeLabel?: string;
}

/** Small label. Pass onClick to make it a toggle (it renders a button). */
export function Chip({
  className,
  tone,
  active,
  mono,
  onClick,
  onRemove,
  removeLabel,
  children,
  ...props
}: ChipProps): React.ReactElement {
  const cls = cn(
    chipVariants({ tone, mono }),
    active && "border-primary bg-primary text-primary-ink",
    onClick && "cursor-pointer hover:border-line-2",
    className,
  );
  const remove = onRemove ? (
    <button
      type="button"
      onClick={onRemove}
      aria-label={removeLabel ?? "Remove"}
      className="ml-0.5 grid size-3 cursor-pointer place-items-center text-ink-mute hover:text-ink"
    >
      <X aria-hidden="true" />
    </button>
  ) : null;
  if (onClick) {
    return (
      <button type="button" className={cls} aria-pressed={active} onClick={onClick as React.MouseEventHandler<HTMLButtonElement>}>
        {children}
        {remove}
      </button>
    );
  }
  return (
    <span className={cls} {...props}>
      {children}
      {remove}
    </span>
  );
}
