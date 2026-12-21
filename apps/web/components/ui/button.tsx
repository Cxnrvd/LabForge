import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";

import { cn } from "@/lib/utils/cn";

/**
 * Buttons from components.html. Accent is reserved for Launch, Build and
 * Start scenario. The tinted `destructive` variant is the everyday one; the
 * solid `dangerSolid` appears only in confirm dialogs.
 */
const buttonVariants = cva(
  "inline-flex shrink-0 cursor-pointer items-center justify-center gap-1.5 whitespace-nowrap rounded-md border text-[13px] font-medium leading-none no-underline transition-colors duration-100 disabled:pointer-events-none disabled:opacity-45 data-[loading=true]:opacity-100! aria-disabled:pointer-events-none aria-disabled:opacity-45 [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "border-primary bg-primary text-primary-ink hover:opacity-90",
        accent: "border-primary bg-primary text-primary-ink hover:opacity-90",
        secondary: "border-line bg-bg-2 text-ink hover:border-line-2 hover:bg-bg-3",
        outline: "border-line bg-bg-2 text-ink hover:border-line-2 hover:bg-bg-3",
        ghost: "border-transparent bg-transparent text-ink hover:bg-bg-2",
        destructive:
          "border-transparent bg-err-t text-err hover:bg-[color-mix(in_srgb,var(--err)_20%,transparent)]",
        dangerSolid: "border-err bg-err text-err-ink hover:opacity-90",
        link: "h-auto border-transparent bg-transparent p-0 text-info underline-offset-4 hover:underline",
      },
      size: {
        sm: "h-7 px-2.5 text-xs",
        default: "h-8 px-3",
        lg: "h-9 px-4",
        icon: "h-8 w-8 px-0",
        iconSm: "h-7 w-7 px-0",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {
  asChild?: boolean;
  /** Swaps the content for a spinner and the given label, and disables the button. */
  loading?: boolean;
  loadingLabel?: React.ReactNode;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  (
    { className, variant, size, asChild = false, loading, loadingLabel, children, disabled, ...props },
    ref,
  ) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp
        className={cn(buttonVariants({ variant, size }), className)}
        ref={ref}
        disabled={disabled || loading}
        aria-busy={loading || undefined}
        data-loading={loading || undefined}
        {...props}
      >
        {loading && !asChild ? (
          <>
            <span
              aria-hidden="true"
              className="lf-spin inline-block size-3 shrink-0 animate-spin rounded-full border-[1.5px] border-current border-r-transparent"
            />
            {loadingLabel ?? children}
          </>
        ) : (
          children
        )}
      </Comp>
    );
  },
);
Button.displayName = "Button";

export { Button, buttonVariants };
