"use client";

import * as React from "react";
import * as TabsPrimitive from "@radix-ui/react-tabs";

import { cn } from "@/lib/utils/cn";

/** Text tabs with a 2 px underline. Use `Segmented` for view switches inside a card. */
const Tabs = TabsPrimitive.Root;

const LIST = "flex gap-5 border-b border-line";
const TRIGGER =
  "-mb-px inline-flex h-9 cursor-pointer items-center gap-1.5 whitespace-nowrap border-b-2 border-transparent text-[13px] font-medium text-ink-mute hover:text-ink disabled:pointer-events-none disabled:opacity-45 data-[state=active]:border-ink data-[state=active]:text-ink";

const TabsList = React.forwardRef<
  React.ComponentRef<typeof TabsPrimitive.List>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.List>
>(({ className, ...props }, ref) => <TabsPrimitive.List ref={ref} className={cn(LIST, className)} {...props} />);
TabsList.displayName = TabsPrimitive.List.displayName;

const TabsTrigger = React.forwardRef<
  React.ComponentRef<typeof TabsPrimitive.Trigger>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.Trigger>
>(({ className, ...props }, ref) => <TabsPrimitive.Trigger ref={ref} className={cn(TRIGGER, className)} {...props} />);
TabsTrigger.displayName = TabsPrimitive.Trigger.displayName;

const TabsContent = React.forwardRef<
  React.ComponentRef<typeof TabsPrimitive.Content>,
  React.ComponentPropsWithoutRef<typeof TabsPrimitive.Content>
>(({ className, ...props }, ref) => <TabsPrimitive.Content ref={ref} className={cn("mt-3", className)} {...props} />);
TabsContent.displayName = TabsPrimitive.Content.displayName;

/** The design has one tab style; these names stay for older callers. */
const TabsListUnderline = TabsList;
const TabsTriggerUnderline = TabsTrigger;

/** Small count shown inside a tab. */
function TabCount({ children }: { children: React.ReactNode }): React.ReactElement {
  return (
    <span className="rounded-full border border-line bg-bg-2 px-1.5 text-[11px] font-medium leading-4 text-ink-mute">{children}</span>
  );
}

export { Tabs, TabsList, TabsTrigger, TabsContent, TabsListUnderline, TabsTriggerUnderline, TabCount };
