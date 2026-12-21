import * as React from "react";
import { ChevronDown, Search } from "lucide-react";

import { cn } from "@/lib/utils/cn";

const CONTROL =
  "h-8 w-full rounded-md border border-line bg-bg-2 px-2.5 text-[13px] text-ink transition-colors placeholder:text-ink-faint hover:border-line-2 disabled:cursor-not-allowed disabled:text-ink-faint aria-[invalid=true]:border-err";

export type InputProps = React.InputHTMLAttributes<HTMLInputElement>;

const Input = React.forwardRef<HTMLInputElement, InputProps>(({ className, type, ...props }, ref) => (
  <input type={type} className={cn(CONTROL, className)} ref={ref} {...props} />
));
Input.displayName = "Input";

const Textarea = React.forwardRef<HTMLTextAreaElement, React.TextareaHTMLAttributes<HTMLTextAreaElement>>(
  ({ className, ...props }, ref) => (
    <textarea
      ref={ref}
      className={cn(CONTROL, "h-auto min-h-[72px] resize-y py-2 leading-[1.45]", className)}
      {...props}
    />
  ),
);
Textarea.displayName = "Textarea";

/** Text input with a leading icon. Defaults to the search icon. */
const InputWithIcon = React.forwardRef<
  HTMLInputElement,
  InputProps & { icon?: React.ReactNode; wrapperClassName?: string }
>(({ icon, className, wrapperClassName, ...props }, ref) => (
  <div className={cn("relative", wrapperClassName)}>
    <span className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink-mute [&_svg]:size-4">
      {icon ?? <Search aria-hidden="true" />}
    </span>
    <Input ref={ref} className={cn("pl-8", className)} {...props} />
  </div>
));
InputWithIcon.displayName = "InputWithIcon";

/** The design's select: a native element with a chevron. */
const NativeSelect = React.forwardRef<
  HTMLSelectElement,
  React.SelectHTMLAttributes<HTMLSelectElement> & { wrapperClassName?: string }
>(({ className, wrapperClassName, children, ...props }, ref) => (
  <div className={cn("relative", wrapperClassName)}>
    <select
      ref={ref}
      className={cn(CONTROL, "cursor-pointer appearance-none pr-8", className)}
      {...props}
    >
      {children}
    </select>
    <ChevronDown
      aria-hidden="true"
      className="pointer-events-none absolute right-2.5 top-1/2 size-4 -translate-y-1/2 text-ink-mute"
    />
  </div>
));
NativeSelect.displayName = "NativeSelect";

interface FieldProps {
  label?: React.ReactNode;
  htmlFor?: string;
  hint?: React.ReactNode;
  /** Says what to do, not just what went wrong. */
  error?: React.ReactNode;
  className?: string;
  children: React.ReactNode;
}

/** Label above, hint or error below. */
function Field({ label, htmlFor, hint, error, className, children }: FieldProps): React.ReactElement {
  return (
    <div className={cn("flex min-w-0 flex-col gap-1.5", className)}>
      {label && (
        <label htmlFor={htmlFor} className="text-xs font-medium text-ink">
          {label}
        </label>
      )}
      {children}
      {error ? (
        <div role="alert" className="flex items-center gap-1 text-[11px] text-err">
          {error}
        </div>
      ) : hint ? (
        <div className="text-[11px] text-ink-mute">{hint}</div>
      ) : null}
    </div>
  );
}

export { Input, Textarea, InputWithIcon, NativeSelect, Field };
