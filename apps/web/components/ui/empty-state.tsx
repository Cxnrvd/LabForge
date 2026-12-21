"use client";

import * as React from "react";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils/cn";

interface EmptyStateProps {
  Icon?: React.ComponentType<{ className?: string }>;
  title: string;
  description?: string;
  action?: { label: string; onClick?: () => void; href?: string };
  secondaryAction?: { label: string; href: string };
  className?: string;
}

/** An empty state has one primary action. Say what is missing and how to fix it. */
export function EmptyState({ Icon, title, description, action, secondaryAction, className }: EmptyStateProps) {
  return (
    <div className={cn("flex flex-col items-center gap-2 px-4 py-10 text-center", className)}>
      {Icon && <Icon className="size-8 text-ink-faint" />}
      <h3 className="text-sm font-semibold">{title}</h3>
      {description && <p className="max-w-[46ch] text-ink-mute">{description}</p>}
      {action &&
        (action.href ? (
          <Button asChild>
            <Link href={action.href}>{action.label}</Link>
          </Button>
        ) : (
          <Button onClick={action.onClick}>{action.label}</Button>
        ))}
      {secondaryAction && (
        <Link href={secondaryAction.href} className="text-info hover:underline">
          {secondaryAction.label}
        </Link>
      )}
    </div>
  );
}
